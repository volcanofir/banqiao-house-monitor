from pathlib import Path
import re

PATH = Path('docs/preview/index.html')
text = PATH.read_text(encoding='utf-8')

text = text.replace(
    '<div class="compare-card unavailable"><span>尚未比對</span><strong id="cUnavailable">-</strong></div>',
    '<div class="compare-card unavailable"><span>已下架</span><strong id="cUnavailable">-</strong></div>',
)
text = text.replace(
    '<select id="state"><option value="all">全部上架狀態</option><option value="new">新進案件</option><option value="active">已上架</option></select>',
    '<select id="state"><option value="all">全部上架狀態</option><option value="new">新進案件</option><option value="active">已上架</option><option value="changed">本次異動</option><option value="removed">已下架</option></select>',
)
text = text.replace(
    '<select id="state"><option value="all">全部上架狀態</option><option value="new">新進案件</option><option value="active">已上架</option><option value="removed">已下架</option></select>',
    '<select id="state"><option value="all">全部上架狀態</option><option value="new">新進案件</option><option value="active">已上架</option><option value="changed">本次異動</option><option value="removed">已下架</option></select>',
)
# Rental patch recreates the sale-state options when switching back from rent.
text = text.replace(
    "'<option value=\"all\">全部上架狀態</option><option value=\"new\">新進案件</option><option value=\"active\">已上架</option><option value=\"removed\">已下架</option>'",
    "'<option value=\"all\">全部上架狀態</option><option value=\"new\">新進案件</option><option value=\"active\">已上架</option><option value=\"changed\">本次異動</option><option value=\"removed\">已下架</option>'",
)
text = text.replace(
    "const companyLabel=s=>({company_match:'庫存',review:'待確認',missing:'未接回',unavailable:'尚未比對'}[s]||s||'尚未比對');",
    "const companyLabel=s=>({company_match:'庫存',review:'待確認',missing:'未接回',unavailable:'尚未比對',offmarket:'已下架'}[s]||s||'尚未比對');",
)
text = text.replace(
    "const companyClass=s=>s==='company_match'?'stock':s==='review'?'review':s==='missing'?'missing':'unavailable';",
    "const companyClass=s=>s==='company_match'?'stock':s==='review'?'review':(s==='missing'||s==='offmarket')?'missing':'unavailable';",
)
text = text.replace(
    "document.querySelector('#cUnavailable').textContent=`${c.unavailable??0} 戶`;",
    "document.querySelector('#cUnavailable').textContent=`${GAP.recentOffMarketCount??0} 戶`;",
)
text = text.replace('｜Preview 比對：', '｜委託比對：')

change_css = r'''
.pill.change-new{background:#dcefe7;color:#14503c;border:1px solid #b8daca}
.pill.change-down{background:#f7dadd;color:#972a35;border:1px solid #e9b8bf}
.pill.change-up{background:#e8eef9;color:#35577d;border:1px solid #cad8ef}
.pill.change-removed{background:#eceff1;color:#50575e;border:1px solid #d4d9dd}
.change-price-line{margin-top:8px;padding:8px 10px;border-radius:10px;background:#fff7e1;font-size:13px;font-weight:850;color:#6d5b20}
.change-price-line.down{background:#fff0f1;color:#972a35}
.change-price-line.up{background:#eef4ff;color:#35577d}
.compare-card strong.metric-filter-link,.metric strong.metric-filter-link{cursor:pointer;text-decoration:underline;text-decoration-thickness:2px;text-underline-offset:4px}
.compare-card strong.metric-filter-link:focus-visible,.metric strong.metric-filter-link:focus-visible{outline:3px solid #124b37;outline-offset:4px;border-radius:8px}
'''
# Remove only the exact generated rules, including copies in the temporary
# login shield. Put them once in the persistent main stylesheet.
metric_css = change_css[change_css.index('.compare-card strong.metric-filter-link,'):].strip()
text = text.replace(metric_css, '')
text = re.sub(r'(html\{visibility:hidden!important\})\s*(?=</style>)', r'\1', text, count=1)
main = text.index('<style>')
end = text.index('</style>', main)
css_to_install = metric_css if '.pill.change-new{' in text[main:end] else change_css.strip()
text = text[:end].rstrip() + '\n' + css_to_install + '\n' + text[end:]

change_helpers = r'''function monitorRunMs(){
  const raw=DATA?.runs?.priceTracking?.checkedAt||DATA?.updatedAt;
  const ms=new Date(raw||0).getTime();
  return Number.isFinite(ms)?ms:0;
}
function sameMonitorRun(value){
  const a=new Date(value||0).getTime(),b=monitorRunMs();
  return Number.isFinite(a)&&a>0&&b>0&&Math.abs(a-b)<=180000;
}
// Top-level listings carry the history. Nested copies of those IDs often do not.
function listingIndex(listings){
  const index=new Map();
  const visit=row=>{
    if(!row)return;
    if(row.id&&!index.has(String(row.id)))index.set(String(row.id),row);
    for(const child of row.mergedListings||[])visit(child);
  };
  for(const row of listings||[])if(row?.id)index.set(String(row.id),row);
  for(const row of listings||[])visit(row);
  return index;
}
let indexedListings,monitorIndex;
function latestPriceChange(row){
  const h=row?.priceHistory||[];
  if(h.length<2)return null;
  const last=h[h.length-1],prev=h[h.length-2];
  if(!prev?.at||!sameMonitorRun(last?.at))return null;
  const from=Number(prev.price),to=Number(last.price),delta=to-from;
  if(!Number.isFinite(from)||!Number.isFinite(to)||from<=0||to<=0||delta===0)return null;
  return {from,to,delta,at:last.at,id:row.id,source:row.source};
}
// 591 may retain a historic ID as the group's stable key. Never change the
// identity used by price history, company matching or door confirmations.
function currentSaleAd(m){
  if(m.source!=='591'||!m.mergedListings?.length)return m;
  const live=m.mergedListings.filter(x=>x.active!==false&&!x.removedAt&&x.url);
  const samePrice=live.filter(x=>priceValue({price:x.price})===priceValue(m));
  const ad=samePrice.find(x=>x.id===m.id)||samePrice[0];
  if(!ad)return {...m,id:'',url:'',title:'刊登開價待核對｜'+(m.title||m.id)};
  return {...ad,source:m.source,effectivePrice:priceValue(m),mergedListings:m.mergedListings};
}
function saleCardAd(g){
  if(g.offMarket)return g;
  const m=g.sourceListings?.find(x=>x.id===g.primaryId);
  return m?.source==='591'&&m.mergedListings?.length?currentSaleAd(m):g;
}
function groupChangeInfo(g){
  if(!monitorIndex||indexedListings!==DATA.listings){
    indexedListings=DATA.listings;
    monitorIndex=listingIndex(indexedListings);
  }
  const members=listingIndex(g.sourceListings),primaryId=String(g.primaryId||'');
  if(primaryId&&!members.has(primaryId))members.set(primaryId,g);
  const rows=[],priceChanges=[],quotes=new Set();
  for(const [id,member] of members){
    const row=monitorIndex.get(id)||member,primary=id===primaryId;
    rows.push(row);
    if(g.offMarket||member.active===false||row.active===false||member.removedAt||row.removedAt)continue;
    const amount=priceValue(primary?g:member);
    if(!Number.isFinite(amount)||amount<=0)continue;
    quotes.add(amount);
    const event=latestPriceChange(row);
    if(!event||event.to!==amount)continue;
    if([row,member].some(x=>priceValue(x)>0&&priceValue(x)!==amount))continue;
    const ad=currentSaleAd(member);
    // A change in the group's effective offer is not necessarily a price edit
    // on the replacement ad. Keep this history explicitly at group level.
    priceChanges.push({...event,primary,groupOffer:ad.id!==member.id,source:member.source||row.source});
  }
  priceChanges.sort((a,b)=>Number(b.primary)-Number(a.primary)||Math.abs(b.delta)-Math.abs(a.delta));
  const priceChange=priceChanges.find(p=>p.primary)||null;
  const range=quotes.size>1?[Math.min(...quotes),Math.max(...quotes)]:null;
  // A property group is current-run new only when every underlying listing is new
  // in this run. Adding a new 591/Sinyi source to an already-known property is not new.
  const hasNew=rows.length>0&&rows.every(x=>sameMonitorRun(x?.newAt));
  const hasRemoved=!!(g?.offMarket&&sameMonitorRun(g?.removedAt))||rows.some(x=>sameMonitorRun(x?.removedAt));
  const stamps=priceChanges.map(p=>new Date(p.at).getTime());
  if(hasNew)for(const x of rows)if(sameMonitorRun(x?.newAt))stamps.push(new Date(x.newAt).getTime());
  if(hasRemoved){
    if(g?.removedAt)stamps.push(new Date(g.removedAt).getTime());
    for(const x of rows)if(sameMonitorRun(x?.removedAt))stamps.push(new Date(x.removedAt).getTime());
  }
  return {changed:!!(hasNew||hasRemoved||priceChanges.length),hasNew,hasRemoved,priceChange,priceChanges,range,timestamp:Math.max(0,...stamps.filter(Number.isFinite))};
}
function currentChangedGroups(){
  const active=(GAP.propertyGroups||[]).filter(g=>groupChangeInfo(g).changed);
  const removed=(GAP.recentOffMarketGroups||[]).filter(g=>groupChangeInfo(g).changed);
  return [...active,...removed];
}
function priceChangeLabel(p){
  if(p.groupOffer)return '591 整併開價';
  return p.primary?'主刊登':'其他刊登';
}
function changeBadges(g){
  const info=groupChangeInfo(g),out=[];
  if(info.hasNew)out.push('<span class="pill change-new">本次新進</span>');
  for(const p of info.priceChanges){
    const d=p.delta;
    out.push(`<span class="pill ${d<0?'change-down':'change-up'}">${priceChangeLabel(p)}${d<0?'降價':'漲價'} ${Math.abs(d).toLocaleString('zh-TW')}萬</span>`);
  }
  if(info.hasRemoved)out.push('<span class="pill change-removed">本次下架</span>');
  return out.join('');
}
function changePriceLine(g){
  const {range,priceChanges}=groupChangeInfo(g);
  const money=n=>n.toLocaleString('zh-TW');
  const lines=[];
  const main=saleCardAd(g),id=main===g?g.primaryId:main.id;
  if(range)lines.push(`<div class="change-price-line price-range">各刊登開價 ${money(range[0])}～${money(range[1])} 萬｜主刊登 ${esc(id||'待核對')}</div>`);
  for(const p of priceChanges){
    const down=p.delta<0;
    lines.push(`<div class="change-price-line ${down?'down':'up'}">${priceChangeLabel(p)}${p.groupOffer?'':' '+esc(p.id)}｜${money(p.from)} → ${money(p.to)} 萬（${down?'降':'漲'} ${money(Math.abs(p.delta))} 萬）</div>`);
  }
  return lines.join('');
}'''

# Refresh existing helpers on every rebuild.
anchor = 'function bindRoadAccordion(){' if 'function bindRoadAccordion(){' in text else 'function renderGroups(){'
idx = text.index(anchor)
start = text.find('function monitorRunMs(){')
if start < 0:
    start = idx
elif start >= idx or 'function changePriceLine(g)' not in text[start:idx]:
    raise RuntimeError('Unexpected current-change helper boundaries')
text = text[:start] + change_helpers + '\n' + text[idx:]

new_render_groups = r'''function renderGroups(){
  if(typeof MARKET_MODE!=='undefined' && MARKET_MODE==='rent' && typeof renderRentGroups==='function') return renderRentGroups();
  const source=SOURCE_FILTER,state=document.querySelector('#state').value,cs=document.querySelector('#companyState').value,sort=document.querySelector('#sort').value;
  const baseRows=state==='changed'?currentChangedGroups():state==='removed'?(GAP.recentOffMarketGroups||[]):(GAP.propertyGroups||[]);
  let rows=baseRows.filter(g=>{
    const c=cmp(g);
    const sourceOK=source==='all'||(source==='sinyi'&&(g.sources||[]).includes('信義房屋'))||(source==='591'&&(g.sources||[]).includes('591'));
    const stateOK=state==='changed'?groupChangeInfo(g).changed:state==='removed'?g.offMarket===true:(state==='all'||(state==='new'&&isNew(g))||(state==='active'&&!isNew(g)));
    const compOK=(state==='removed'||g.offMarket)?true:(cs==='all'||c?.status===cs);
    return sourceOK&&stateOK&&compOK;
  });
  let html='';
  for(const road of (DATA.watchRoads||defaultRoads)){
    let items=rows.filter(g=>g.road===road);
    if(state==='changed'&&sort==='default')items=[...items].sort((a,b)=>groupChangeInfo(b).timestamp-groupChangeInfo(a).timestamp);
    else if(state==='removed'&&sort==='default')items=[...items].sort((a,b)=>new Date(b.removedAt||0)-new Date(a.removedAt||0));
    else items=sortGroups(items,sort);
    if(!items.length)continue;
    html+=`<details class="road-group"><summary><span>${esc(road)}</span><span class="count">${items.length} 戶</span></summary><div class="list">${items.map(g=>{
      const c=cmp(g),st=g.offMarket?'offmarket':(c?.status||'unavailable'),change=groupChangeInfo(g);
      const removedLine=g.offMarket&&g.removedAt?`<span>下架：${fmt(g.removedAt)}</span>`:'';
      return `<article class="item" data-change="${change.changed?'1':'0'}"><a class="item-title" href="${esc(g.url||'#')}" target="_blank" rel="noopener noreferrer">${esc(g.title||g.primaryId)}</a><div class="row">${sourcePills(g)}<span class="pill ${companyClass(st)}">${companyLabel(st)}</span>${changeBadges(g)}${g.crossPlatformMerged?'<span class="pill merged">信義主資料＋591整併</span>':''}${!g.offMarket&&isNew(g)?'<span class="pill sinyi">新進案件</span>':''}<span>${esc(displayPrice(g))}</span><span>${esc(g.size||'-')}</span><span>${esc(g.address||'-')}</span>${removedLine}</div>${changePriceLine(g)}${g.offMarket?'':candidateLine(g)}${sourceDetails(g)}</article>`;
    }).join('')}</div></details>`;
  }
  document.querySelector('#groups').innerHTML=html||'<div class="empty">目前沒有符合條件的房屋群組。</div>';
  bindRoadAccordion();
}'''

render_contract = [
    "state==='changed'?currentChangedGroups()",
    "state==='removed'?(GAP.recentOffMarketGroups||[]):(GAP.propertyGroups||[])",
    "g.offMarket?'offmarket'",
    'changeBadges(g)',
    'changePriceLine(g)',
    '下架：${fmt(g.removedAt)}',
]
already_patched = all(x in text for x in render_contract)

if not already_patched:
    patterns = [
        r"function renderGroups\(\)\{.*?\}(?=\ndocument\.querySelectorAll\('\.source-tab'\))",
        r"function renderGroups\(\)\{.*?\n\}(?=\n+(?:function\s+[A-Za-z_$][\w$]*\s*\(|document\.querySelectorAll\('\.source-tab'\)))",
    ]
    replaced = 0
    for pattern in patterns:
        text, replaced = re.subn(pattern, new_render_groups, text, count=1, flags=re.S)
        if replaced == 1:
            break
    if replaced != 1:
        raise RuntimeError(f'Off-market/current-change UI patch failed to replace renderGroups: {replaced}')

# Resolve links at display time. Archived ads remain in the source history.
if "const ad=saleCardAd(g);" not in text:
    text = text.replace("const removedLine=g.offMarket", "const ad=saleCardAd(g);\n      const removedLine=g.offMarket", 1)
text = text.replace("${esc(g.url||'#')}", "${esc(ad.url||'#')}", 1)
text = text.replace("${esc(g.title||g.primaryId)}", "${esc(ad.title||g.primaryId)}", 1)
text = text.replace(
    'const primary=m.id===g.primaryId;const nested=(m.mergedListings||[]);',
    'const primary=m.id===g.primaryId;if(!g.offMarket)m=currentSaleAd(m);'
    'const nested=[...(m.mergedListings||[])].sort((a,b)=>Number(a.active===false)-Number(b.active===false));',
    1,
)
text = text.replace('nested.map(n=>`<li><a ', "nested.map(n=>`<li>${n.active===false?'【歷史刊登】':''}<a ", 1)
if not all(x in text for x in ('const ad=saleCardAd(g);', "${esc(ad.url||'#')}", 'm=currentSaleAd(m);', '【歷史刊登】')):
    raise RuntimeError("Sale link or history annotation missing")

accordion_helper = r'''function bindRoadAccordion(){
  document.querySelectorAll('#groups details.road-group').forEach(group=>{
    if(group.dataset.singleOpenBound==='1')return;
    group.dataset.singleOpenBound='1';
    group.addEventListener('toggle',()=>{
      if(!group.open)return;
      document.querySelectorAll('#groups details.road-group[open]').forEach(other=>{
        if(other!==group)other.open=false;
      });
    });
  });
}'''
if 'function bindRoadAccordion()' not in text:
    anchor = 'function renderGroups(){'
    idx = text.find(anchor)
    if idx < 0:
        raise RuntimeError('Road accordion helper anchor not found')
    text = text[:idx] + accordion_helper + '\n' + text[idx:]

metric_filter_helper = r'''function showCompanyMetricFilter(kind){
  const saleOnly=kind==='review'||kind==='removed';
  if(saleOnly&&typeof MARKET_MODE!=='undefined'&&MARKET_MODE!=='sale'&&typeof setMarket==='function')setMarket('sale');
  SOURCE_FILTER='all';
  document.querySelectorAll('.source-tab').forEach(btn=>btn.classList.toggle('active',btn.dataset.source==='all'));
  const state=document.querySelector('#state');
  const company=document.querySelector('#companyState');
  if(!state||!company)return;
  if(kind==='new'){
    state.value='new';
    company.value='all';
  }else if(kind==='review'){
    state.value='all';
    company.value='review';
  }else if(kind==='removed'){
    state.value='removed';
    company.value='all';
  }else{
    return;
  }
  renderGroups();
  document.querySelector('#listTitle')?.scrollIntoView({behavior:'smooth',block:'start'});
}
function bindCompanyMetricFilters(){
  const targets=[
    ['mNew','new','查看新進案件'],
    ['cReview','review','查看待確認案件'],
    ['cUnavailable','removed','查看已下架案件'],
  ];
  for(const [id,kind,label] of targets){
    const el=document.getElementById(id);
    if(!el||el.dataset.metricFilterBound==='1')continue;
    el.dataset.metricFilterBound='1';
    el.classList.add('metric-filter-link');
    el.setAttribute('role','button');
    el.setAttribute('tabindex','0');
    el.setAttribute('aria-label',label);
    el.addEventListener('click',()=>showCompanyMetricFilter(kind));
    el.addEventListener('keydown',event=>{
      if(event.key!=='Enter'&&event.key!==' ')return;
      event.preventDefault();
      showCompanyMetricFilter(kind);
    });
  }
}
bindCompanyMetricFilters();'''
if 'function showCompanyMetricFilter(kind)' not in text:
    idx = text.rfind('</script>')
    if idx < 0:
        raise RuntimeError('Company metric filter helper anchor not found')
    text = text[:idx] + metric_filter_helper + '\n' + text[idx:]

sale_render_line = "  document.querySelector('#groups').innerHTML=html||'<div class=\"empty\">目前沒有符合條件的房屋群組。</div>';"
rent_render_line = "  document.querySelector('#groups').innerHTML=html||'<div class=\"empty\">目前這 7 條路沒有抓到符合條件的租屋案件。</div>';"
if sale_render_line + "\n  bindRoadAccordion();" not in text:
    text = text.replace(sale_render_line, sale_render_line + "\n  bindRoadAccordion();", 1)
if rent_render_line + "\n  bindRoadAccordion();" not in text:
    text = text.replace(rent_render_line, rent_render_line + "\n  bindRoadAccordion();", 1)

required = [
    '<span>已下架</span><strong id="cUnavailable">',
    '<option value="changed">本次異動</option>',
    'GAP.recentOffMarketCount??0',
    "state==='changed'?currentChangedGroups()",
    "state==='removed'?(GAP.recentOffMarketGroups||[]):(GAP.propertyGroups||[])",
    'function groupChangeInfo(g)',
    'const hasNew=rows.length>0&&rows.every(x=>sameMonitorRun(x?.newAt));',
    'function currentChangedGroups()',
    'function changeBadges(g)',
    'function changePriceLine(g)',
    '本次新進',
    '本次下架',
    'change-down',
    'change-up',
    'data-change="${change.changed?',
    'function bindRoadAccordion()',
    "group.dataset.singleOpenBound='1'",
    "document.querySelectorAll('#groups details.road-group[open]')",
    sale_render_line + "\n  bindRoadAccordion();",
    rent_render_line + "\n  bindRoadAccordion();",
    '.compare-card strong.metric-filter-link,.metric strong.metric-filter-link{',
    'function showCompanyMetricFilter(kind)',
    'function bindCompanyMetricFilters()',
    "['mNew','new','查看新進案件']",
    "['cReview','review','查看待確認案件']",
    "['cUnavailable','removed','查看已下架案件']",
    "state.value='new';",
    "company.value='review';",
    "state.value='removed';",
    "scrollIntoView({behavior:'smooth',block:'start'})",
]
missing = [x for x in required if x not in text]
if missing:
    raise RuntimeError(f'Off-market/current-change UI patch contract failed: {missing}')

PATH.write_text(text, encoding='utf-8')
print('10-day off-market + current-change Preview UI patched with clickable new/review/off-market counts, property-group new semantics and single-open road accordion')
