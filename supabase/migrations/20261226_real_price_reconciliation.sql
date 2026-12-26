-- Add-only audit storage; transaction IDs and original publication periods stay stable.
create table if not exists banqiao_real_estate.reconcile_runs (
 period text primary key, archive_sha text not null, received integer not null,
 inserted integer not null, corrected integer not null, missing integer not null, foreign_ids integer not null,
 checked_at timestamptz not null default now()
);
create table if not exists banqiao_real_estate.transaction_revisions (
 id bigint generated always as identity primary key, listing_id text not null,
 source_period text not null, archive_sha text not null,
 old_data jsonb not null, new_data jsonb not null, corrected_at timestamptz not null default now()
);
create index if not exists bqm_transaction_revisions_id_idx on banqiao_real_estate.transaction_revisions(listing_id);
create table if not exists banqiao_real_estate.transaction_source_state (
 listing_id text primary key, source_rank text not null
);
alter table banqiao_real_estate.reconcile_runs enable row level security;
alter table banqiao_real_estate.transaction_revisions enable row level security;
alter table banqiao_real_estate.transaction_source_state enable row level security;
revoke all on banqiao_real_estate.reconcile_runs, banqiao_real_estate.transaction_revisions, banqiao_real_estate.transaction_source_state from public,anon,authenticated;
grant select,insert,update on banqiao_real_estate.reconcile_runs,banqiao_real_estate.transaction_source_state to service_role;
grant select,insert on banqiao_real_estate.transaction_revisions to service_role;
grant usage,select on sequence banqiao_real_estate.transaction_revisions_id_seq to service_role;
grant update on banqiao_real_estate.transactions to service_role;

create or replace function banqiao_real_estate.publication_quarter(p text)
returns text language sql immutable security invoker set search_path=pg_catalog as $$
 select case when p ~ '^[0-9]{3}S[1-4]$' then p
 when p ~ '^[0-9]{8}$' then (left(p,4)::int-1911)::text||'S'||((substring(p,5,2)::int-1)/3+1)::text end
$$;
create or replace function banqiao_real_estate.publication_rank(p text)
returns text language sql immutable security invoker set search_path=pg_catalog as $$
 select case when p ~ '^[0-9]{3}S[1-4]$' then to_char(make_date(left(p,3)::int+1911,right(p,1)::int*3-2,1)+interval '3 months'-interval '1 day','YYYYMMDD')
 when p ~ '^[0-9]{8}$' then p end
$$;
revoke all on function banqiao_real_estate.publication_quarter(text),banqiao_real_estate.publication_rank(text) from public,anon,authenticated;
grant execute on function banqiao_real_estate.publication_quarter(text),banqiao_real_estate.publication_rank(text) to service_role;

create or replace function public.banqiao_import_moi_batch(p_period text,p_archive_sha text,p_rows jsonb)
returns jsonb language plpgsql security invoker set search_path=pg_catalog as $fn$
declare
 n integer; matched integer; same_matched integer; prior integer; ins integer; corr integer; missing_count integer; foreign_count integer;
 latest text; today text; expected text; src_rank text; quarterly boolean; out jsonb; road_export boolean;
begin
 quarterly:=p_period ~ '^[0-9]{3}S[1-4]$';
 if p_period is null or not (quarterly or p_period ~ '^[0-9]{6}(01|11|21)$') or p_archive_sha is null or p_archive_sha !~ '^[a-f0-9]{64}$' or jsonb_typeof(p_rows) is distinct from 'array' then raise exception 'invalid batch metadata';end if;
 today:=to_char(now() at time zone 'Asia/Taipei','YYYYMMDD');
 src_rank:=banqiao_real_estate.publication_rank(p_period);
 expected:=left(today,6)||case when right(today,2)>='21' then '21' when right(today,2)>='11' then '11' else '01' end;
 if (quarterly and (src_rank>=today or p_period<'101S4')) or (not quarterly and p_period<>expected) then raise exception 'unpublished or incorrect release period';end if;
 n:=jsonb_array_length(p_rows);
 if n<10 or n>5000 then raise exception 'unexpected batch size';end if;
 if exists(select 1 from jsonb_array_elements(p_rows) x where x->>'鄉鎮市區' is distinct from '板橋區' or x->>'公布期別' is distinct from p_period or coalesce(x->>'編號','')='' or length(x->>'編號')>100 or coalesce(x->>'建物移轉總面積平方公尺','') !~ '^[0-9]+(\.[0-9]+)?$' or coalesce(x->>'交易年月日','') !~ (case when quarterly then '^[0-9]{5,7}$' else '^[0-9]{7}$' end)) then raise exception 'invalid row';end if;
 if (select count(distinct x->>'編號') from jsonb_array_elements(p_rows) x)<>n then raise exception 'duplicate IDs in source';end if;
 perform pg_advisory_xact_lock(716221);
 select max("公布期別") into latest from banqiao_real_estate.transactions where "公布期別" ~ '^[0-9]{8}$';
 if not quarterly and latest is not null and p_period<latest then raise exception 'stale release';end if;
 select count(*) into prior from banqiao_real_estate.transactions t where case when quarterly then banqiao_real_estate.publication_quarter(t."公布期別")=p_period else t."公布期別"=p_period end;
 select count(*),count(*) filter(where case when quarterly then banqiao_real_estate.publication_quarter(t."公布期別")=p_period else t."公布期別"=p_period end)
 into matched,same_matched from jsonb_array_elements(p_rows) x join banqiao_real_estate.transactions t on t."編號"=x->>'編號';
 foreign_count:=matched-same_matched;
 if prior>0 and (n<prior*0.70 or same_matched<least(prior,n)*0.70) then raise exception 'existing release ID mismatch or suspiciously small archive';end if;
 if foreign_count>n*0.20 then raise exception 'archive may belong to another release';end if;
 -- An official later re-publication may correct an already-known ID. A quarterly
 -- archive may only revise IDs in its own publication quarter. Never allow older
 -- quarterly evidence to undo an already-verified later daily correction.
 create temporary table bqm_moi_draft on commit drop as
 select x->>'編號' as listing_id,
        t."編號" is null as is_new,
        to_jsonb(t) as old_data,
        jsonb_populate_record(
          coalesce(t,jsonb_populate_record(null::banqiao_real_estate.transactions,'{"公布期別":"","鄉鎮市區":"","交易標的":"","土地位置建物門牌":"","土地移轉總面積平方公尺":"","都市土地使用分區":"","非都市土地使用分區":"","非都市土地使用編定":"","交易年月日":"","交易筆棟數":"","移轉層次":"","總樓層數":"","建物型態":"","主要用途":"","主要建材":"","建築完成年月":"","建物移轉總面積平方公尺":"","建物現況格局-房":"","建物現況格局-廳":"","建物現況格局-衛":"","建物現況格局-隔間":"","有無管理組織":"","總價元":"","單價元平方公尺":"","車位類別":"","車位移轉總面積(平方公尺)":"","車位總價元":"","備註":"","編號":"","主建物面積":"","附屬建物面積":"","陽台面積":"","電梯":"","移轉編號":"","車位移轉總面積平方公尺":""}'::jsonb)),
          x||jsonb_build_object('公布期別',coalesce(t."公布期別",p_period))
        ) as new_row,
        (t."編號" is null or (
          (not quarterly or banqiao_real_estate.publication_quarter(t."公布期別")=p_period)
          and coalesce(s.source_rank,banqiao_real_estate.publication_rank(t."公布期別"),'00000000')<=src_rank
        )) as eligible
 from jsonb_array_elements(p_rows) x
 left join banqiao_real_estate.transactions t on t."編號"=x->>'編號'
 left join banqiao_real_estate.transaction_source_state s on s.listing_id=x->>'編號';
 -- Save old/new snapshots before changing any existing transaction.
 insert into banqiao_real_estate.transaction_revisions(listing_id,source_period,archive_sha,old_data,new_data)
 select listing_id,p_period,p_archive_sha,old_data,to_jsonb(new_row) from pg_temp.bqm_moi_draft
 where eligible and not is_new and old_data is distinct from to_jsonb(new_row);
 get diagnostics corr=row_count;
 update banqiao_real_estate.transactions t set
   "鄉鎮市區"=(d.new_row)."鄉鎮市區",
   "交易標的"=(d.new_row)."交易標的",
   "土地位置建物門牌"=(d.new_row)."土地位置建物門牌",
   "土地移轉總面積平方公尺"=(d.new_row)."土地移轉總面積平方公尺",
   "都市土地使用分區"=(d.new_row)."都市土地使用分區",
   "非都市土地使用分區"=(d.new_row)."非都市土地使用分區",
   "非都市土地使用編定"=(d.new_row)."非都市土地使用編定",
   "交易年月日"=(d.new_row)."交易年月日",
   "交易筆棟數"=(d.new_row)."交易筆棟數",
   "移轉層次"=(d.new_row)."移轉層次",
   "總樓層數"=(d.new_row)."總樓層數",
   "建物型態"=(d.new_row)."建物型態",
   "主要用途"=(d.new_row)."主要用途",
   "主要建材"=(d.new_row)."主要建材",
   "建築完成年月"=(d.new_row)."建築完成年月",
   "建物移轉總面積平方公尺"=(d.new_row)."建物移轉總面積平方公尺",
   "建物現況格局-房"=(d.new_row)."建物現況格局-房",
   "建物現況格局-廳"=(d.new_row)."建物現況格局-廳",
   "建物現況格局-衛"=(d.new_row)."建物現況格局-衛",
   "建物現況格局-隔間"=(d.new_row)."建物現況格局-隔間",
   "有無管理組織"=(d.new_row)."有無管理組織",
   "總價元"=(d.new_row)."總價元",
   "單價元平方公尺"=(d.new_row)."單價元平方公尺",
   "車位類別"=(d.new_row)."車位類別",
   "車位移轉總面積(平方公尺)"=(d.new_row)."車位移轉總面積(平方公尺)",
   "車位總價元"=(d.new_row)."車位總價元",
   "備註"=(d.new_row)."備註",
   "主建物面積"=(d.new_row)."主建物面積",
   "附屬建物面積"=(d.new_row)."附屬建物面積",
   "陽台面積"=(d.new_row)."陽台面積",
   "電梯"=(d.new_row)."電梯",
   "移轉編號"=(d.new_row)."移轉編號",
   "車位移轉總面積平方公尺"=(d.new_row)."車位移轉總面積平方公尺"
 from pg_temp.bqm_moi_draft d
 where d.eligible and not d.is_new and d.listing_id=t."編號" and d.old_data is distinct from to_jsonb(d.new_row);
 insert into banqiao_real_estate.transactions select (d.new_row).* from pg_temp.bqm_moi_draft d where d.eligible and d.is_new on conflict("編號") do nothing;
 get diagnostics ins=row_count;
 insert into banqiao_real_estate.transaction_source_state(listing_id,source_rank)
 select listing_id,src_rank from pg_temp.bqm_moi_draft where eligible
 on conflict(listing_id) do update set source_rank=excluded.source_rank where banqiao_real_estate.transaction_source_state.source_rank<excluded.source_rank;
 select count(*) into missing_count from banqiao_real_estate.transactions t
 where (case when quarterly then banqiao_real_estate.publication_quarter(t."公布期別")=p_period else t."公布期別"=p_period end)
 and not exists(select 1 from pg_temp.bqm_moi_draft d where d.listing_id=t."編號");
 insert into banqiao_real_estate.sync_runs(period,archive_sha,received,inserted) values(p_period,p_archive_sha,n,ins)
 on conflict(period,archive_sha) do update set checked_at=now(),received=excluded.received,inserted=banqiao_real_estate.sync_runs.inserted+excluded.inserted;
 insert into banqiao_real_estate.reconcile_runs(period,archive_sha,received,inserted,corrected,missing,foreign_ids)
 values(p_period,p_archive_sha,n,ins,corr,missing_count,foreign_count)
 on conflict(period) do update set archive_sha=excluded.archive_sha,received=excluded.received,
 inserted=case when banqiao_real_estate.reconcile_runs.archive_sha=excluded.archive_sha then banqiao_real_estate.reconcile_runs.inserted+excluded.inserted else excluded.inserted end,
 corrected=case when banqiao_real_estate.reconcile_runs.archive_sha=excluded.archive_sha then banqiao_real_estate.reconcile_runs.corrected+excluded.corrected else excluded.corrected end,
 missing=excluded.missing,foreign_ids=excluded.foreign_ids,checked_at=now();
 drop table pg_temp.bqm_moi_draft;
 out:=jsonb_build_object('period',p_period,'received',n,'inserted',ins,'corrected',corr,'existing',matched,'missing',missing_count,'foreign_ids',foreign_count);
 road_export:=coalesce(p_rows->0->>'__export','')='true';
 if road_export then
   out:=out||jsonb_build_object(
    'period_counts',(select coalesce(jsonb_object_agg(period,c),'{}'::jsonb) from (select "公布期別" period,count(*) c from banqiao_real_estate.transactions group by 1) a),
    'checks',(select coalesce(jsonb_agg(to_jsonb(a) order by period),'[]'::jsonb) from banqiao_real_estate.reconcile_runs a),
    'road_rows',(select coalesce(jsonb_agg(jsonb_build_array(t."公布期別",t."編號",t."鄉鎮市區",t."交易標的",t."土地位置建物門牌",t."交易年月日",t."建物型態",t."移轉層次",t."總樓層數",t."建物移轉總面積平方公尺",t."主建物面積",t."附屬建物面積",t."陽台面積",t."車位移轉總面積平方公尺",t."車位移轉總面積(平方公尺)",t."建築完成年月",t."總價元",t."單價元平方公尺") order by t."編號"),'[]'::jsonb) from banqiao_real_estate.transactions t
      where regexp_replace(regexp_replace(t."土地位置建物門牌",'\s','','g'),'^(新北市)?板橋區','') ~ '^(中山路(2|二)段|三民路(1|一|2|二)段|光復街|林森街|翠華街|萬安街)'),
    'superseded_road_rows',(select coalesce(jsonb_agg(distinct jsonb_build_array(r.old_data->>'公布期別',r.old_data->>'編號',r.old_data->>'鄉鎮市區',r.old_data->>'交易標的',r.old_data->>'土地位置建物門牌',r.old_data->>'交易年月日',r.old_data->>'建物型態',r.old_data->>'移轉層次',r.old_data->>'總樓層數',r.old_data->>'建物移轉總面積平方公尺',r.old_data->>'主建物面積',r.old_data->>'附屬建物面積',r.old_data->>'陽台面積',r.old_data->>'車位移轉總面積平方公尺',r.old_data->>'車位移轉總面積(平方公尺)',r.old_data->>'建築完成年月',r.old_data->>'總價元',r.old_data->>'單價元平方公尺')),'[]'::jsonb) from banqiao_real_estate.transaction_revisions r
      where regexp_replace(regexp_replace(r.old_data->>'土地位置建物門牌','\s','','g'),'^(新北市)?板橋區','') ~ '^(中山路(2|二)段|三民路(1|一|2|二)段|光復街|林森街|翠華街|萬安街)')
   );
 end if;
 return out;
end $fn$;
revoke all on function public.banqiao_import_moi_batch(text,text,jsonb) from public,anon,authenticated;
grant execute on function public.banqiao_import_moi_batch(text,text,jsonb) to service_role;

