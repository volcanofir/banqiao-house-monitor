// Preview only. Compare in memory; never persist inferred listing addresses.
(()=>{
'use strict';
const numeric=v=>Number(String(v??'').replaceAll(',','').match(/\d+(?:\.\d+)?/)?.[0])||0;
function digits(s){const d='零一二三四五六七八九';return s.includes('十')?(s.startsWith('十')?1:d.indexOf(s[0]))*10+Math.max(0,d.indexOf(s.at(-1))):s.length===1?d.indexOf(s):s}
const norm=v=>String(v||'').normalize('NFKC').replace(/\s/g,'').replace(/^(新北市)?板橋區/,'').replace(/[一二三四五六七八九十]+(?=[段巷弄樓層])/g,digits).replaceAll('層','樓');
function floor(v){const t=norm(v).trim().replace(/\s/g,'');const m=t.match(/^(?:第)?(\d+)(?:樓|層|F)?$/i);if(m)return +m[1];const c=t.match(/^([一二三四五六七八九十兩]+)(?:樓|層)?$/);if(!c)return 0;const n={'一':1,'二':2,'兩':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9};const a=c[1].split('十');return a.length===2?(n[a[0]]||1)*10+(n[a[1]]||0):n[c[1]]||0}
let promise;
async function read(path){let r=await fetch('preview/'+path,{credentials:'omit'});if(!r.ok)throw Error('unavailable');return r.json()}
async function prepare(){
 const [sales,...feeds]=await Promise.all([read('door-areas-v2.json'),...['rakuya-seven-roads.json','houseprice-seven-roads.json'].map(path=>read(path).catch(()=>null))]);
 const extras=new Map,byRoad=new Map;
 feeds.forEach((feed,i)=>{for(const x of feed?.listings||[])if(x.active!==false)extras.set((i?'5168:':'樂屋:')+x.listingId,x)});
 for(const r of sales){
   const addr=norm(r[0]),road=addr.match(/^(三民路[12]段|中山路2段|光復街|林森街|翠華街|萬安街)/)?.[0];
   if(!road||!addr.includes('號')||/[~至]/.test(addr))continue;
   if(!byRoad.has(road))byRoad.set(road,[]);
   byRoad.get(road).push({addr,total:r[1],main:r[2],aux:r[3],balcony:r[4],f:floor(r[5]),h:floor(r[6]),parking:r[7],car:r[8],year:r[9]});
 }
 return {extras,byRoad};
}
const near=(x,y)=>Math.abs(x-y)<=.010001;
function compare(g,{extras,byRoad}){
 const road=norm(g.road),total=numeric(g.size),pool=byRoad.get(road);
 if(!pool||!total)return {note:'缺少路段或總坪數'};
 const clues={f:new Set,h:new Set,main:new Set,aux:new Set,lane:new Set,parking:new Set};
 let park=false,multi=false;
 const ages=[],add=(k,v)=>{if(v)clues[k].add(v)};
 const members=(g.sourceListings||[]).flatMap(m=>[m,...(m.mergedListings||[])]);
 for(const m of [g,...members]){
   let x=extras.get(m.id)||{};
   if(numeric(m.size)&&!near(numeric(m.size),total))continue;
   if(!near(numeric(x.areaBuilding),total))x={};
   const parts=String(m.floor||m.structuredFloor||x.floor||'').split('/');
   const f=floor(parts[0]);
   if(!f&&/[-~至、]|地下|B\d/i.test(parts[0]))multi=true;
   add('f',f);add('h',floor(m.structuredTotalFloor||parts[1]||x.totalFloor));
   const address=norm(m.address);
   if(address.startsWith(road)){
     const lane=address.slice(road.length).match(/^([^號~]*?巷(?:\d+弄)?|\d+弄)/)?.[0];
     if(lane)add('lane',road+lane);
   }
   add('main',numeric(x.mainArea));add('aux',numeric(x.attachedArea));
   const age=numeric(x.age||x.buildingAge||m.sourceHouseAge||m.housepriceBuildingAge);
   if(age>0&&age<120)ages.push(age);
   const area=numeric(x.parkingLotArea);
   if(area>0&&area<total)add('parking',area);
   park=park||m.sourceParkingFlag===true||x.hasParkingLot===true||area>0;
 }
 if(multi)return {note:'複合樓層或地下樓層，無法可靠比對'};
 const q={};
 for(const [k,set] of Object.entries(clues)){
   const values=[...set];if(!values.length)continue;
   if(k==='lane'){
     q.lane=values.sort((a,b)=>b.length-a.length)[0];
     if(values.every(v=>v===q.lane||v.endsWith('巷')&&q.lane.startsWith(v)&&/^\d+弄$/.test(q.lane.slice(v.length))))continue;
   }else if(values.length===1||(['main','aux','parking'].includes(k)&&near(Math.min(...values),Math.max(...values)))){
     q[k]=values.reduce((s,n)=>s+n,0)/values.length;continue;
   }
   return {note:'跨平台條件不一致，暫不推算'};
 }
 const ageConflict=ages.length>1&&Math.max(...ages)-Math.min(...ages)>2;
 const age=ages.length&&!ageConflict?ages.reduce((a,b)=>a+b,0)/ages.length:0;
 const now=new Date(),year=now.getFullYear()+now.getMonth()/12;
 if(!q.f)return {note:'缺少可辨識的單一樓層，請人工確認門牌'};
 const apartment=[g,...members].some(m=>m.sinyiObjectType===1||String(m.sinyiObjectType)==='1'||/公寓/.test([m.title,m.sourceKind,m.housepriceCaseType,m.structuredCommunity].join(' ')))||!!(q.h&&q.h<=5);
 const exact=new Map,backup=new Map,other=new Map;
 for(const r of pool){
   if(q.lane&&!r.addr.startsWith(q.lane))continue;
   if(q.h&&r.h&&q.h!==r.h)continue;
   const addrFloor=r.addr.match(/號(?:之\d+)?(\d+)樓(?:之\d+)?$/);const rf=addrFloor?Number(addrFloor[1]):r.f;if(q.f&&!rf)continue;if(q.f&&r.f&&addrFloor&&r.f!==rf)continue;const different=q.f&&rf&&q.f!==rf;
   const gap=Math.abs(total-r.total),same=near(total,r.total);
   const main=q.main&&r.main>0,aux=q.aux&&(r.aux>0||r.balcony>0);
   if(main&&!near(q.main,r.main))continue;
   if(aux&&!near(q.aux,r.aux)&&!near(q.aux,r.aux+r.balcony))continue;
   const rp=r.parking>0&&r.parking<r.total?r.parking:0;
   const net=!same&&(q.parking||rp)&&(!park||q.parking)&&(!r.car||rp)&&near(total-(q.parking||0),r.total-rp);
   if(apartment&&main&&(!aux||!(near(q.aux,r.aux)||near(q.aux,r.aux+r.balcony))))continue;
   if(apartment&&!same&&!net&&(!main||!aux))continue;
   if(!same&&!net&&!main)continue;
   const diff=age&&r.year?Math.abs(year-r.year-age):null;
   const ageOK=diff!==null&&diff<=2,ageBad=diff!==null&&diff>2;
   const parkRisk=!net&&(park!==!!r.car||!!(q.parking&&rp&&!near(q.parking,rp)));
   const risk=parkRisk||ageBad||ageConflict;
   if(different){
     // Infer only a building + floor. Never copy a unit number from another floor.
     if(!same||risk||!q.h||q.h!==r.h||q.f<2||q.f>q.h||r.f<2||r.f>q.h)continue;
     const parts=r.addr.match(/^(.+號(?:之\d+)?)(\d+)樓(?:之\d+)?$/);
     if(!parts||+parts[2]!==r.f||parts[1].includes('號之'))continue;
     const key=parts[1];
     if(!other.has(key))other.set(key,new Set());
     other.get(key).add(r.f);continue;
   }
   let reasons=[same?'總坪差 '+gap.toFixed(2)+' 坪':net?'扣除已知車位後相近':'總坪有差，主建物回查'];
   if(q.lane)reasons.push('巷弄');
   if(q.f&&r.f)reasons.push('樓層');
   if(q.h&&r.h)reasons.push('總樓層');
   if(main)reasons.push('主建物');
   if(aux)reasons.push('附屬或含陽台');
   if(ageOK)reasons.push('屋齡相近');
   if(ageBad||ageConflict)reasons.push('屋齡有差異');
   if(parkRisk)reasons.push('車位口徑待查');
   const both=!!(q.f&&r.f&&q.h&&r.h);
   const points=(same?10:net?4:0)+(both?4:0)+(main?2:0)+(aux?1:0)+(ageOK?2:0)-(risk?5:0);
   const map=same||net?exact:backup;
   if(!map.has(r.addr)||map.get(r.addr).points<points)map.set(r.addr,{addr:r.addr,points,reasons,same,both,risk,extra:!!(main||q.lane)});
 }
 const hits=[...(exact.size?exact:backup).values()].sort((a,b)=>b.points-a.points||a.addr.localeCompare(b.addr,'zh-TW',{numeric:true}));
 for(const x of hits)x.rank=x.same&&x.both&&!x.risk?(hits.length===1&&x.extra?'較高':'中'):'低';
 if(!exact.size)for(const [base,floors] of other){
   if(floors.size<2||hits.some(x=>x.addr.startsWith(base+q.f+'樓')))continue;
   hits.push({addr:base+q.f+'樓（同棟推算）',rank:'低',inferred:true,reasons:['同門牌 '+[...floors].sort((a,b)=>a-b).join('、')+' 樓總坪相近','總樓層符合','未確認該戶']});
 }
 return {hits};
}

const endpoint='https://ebamqlnchakpwyuxzmnk.supabase.co/functions/v1/bq-preview-correct';
async function request(key,op='read',addr='',rev=0){
 const auth=JSON.parse(sessionStorage.getItem('bqm-preview-correction-v1')||'null');
 if(!auth?.token||auth.until<=Date.now())throw Error('login');
 const res=await fetch(endpoint,{method:'POST',cache:'no-store',headers:{apikey:'sb_publishable_38LhI3s8eZNKkfMz4ID98A_JgR2SpJR','Content-Type':'application/json'},body:JSON.stringify(op==='batch_read'?{session:auth.token,op,keys:key}:{session:auth.token,key,op,addr,rev}),signal:AbortSignal.timeout(12000)});
 if(!res.ok)throw Error(({401:'login',409:'conflict',429:'rate'})[res.status]||'offline');
 return res.json()
}
function node(parent,tag,text,css=''){
 const n=document.createElement(tag);n.textContent=text;n.style.cssText=css;parent.append(n);return n
}
function action(parent,text,fn,primary=false){
 const b=node(parent,'button',text,'border:1px solid #a2c7bf;border-radius:8px;padding:8px 11px;cursor:pointer;font-size:14px;min-height:38px;margin:5px 6px 2px 0;background:'+(primary?'#096956;color:#fff':'#fff;color:#23544e'));
 b.type='button';b.onclick=fn;return b
}
function renderCorrections(box,key,hits,note,state,error='',message=''){
 box.replaceChildren();
 const pending=state===null;
 const current=state?.confirmed,addresses=state?.confirmed_addresses||(current?[current]:[]),excluded=state?.excluded||[];
 const visible=hits.filter(h=>!excluded.includes(norm(h.addr.split('（')[0]))&&!addresses.includes(norm(h.addr.split('（')[0])));
 const info=node(box,'div',message,'color:#13735d;font-weight:600;margin-bottom:4px');
 const draw=(value,msg)=>renderCorrections(box,key,hits,note,value,'',msg);
 async function save(op,addr){
   const seq=box.dataset.seq;
   if(op==='confirm'&&current&&current!==addr&&!confirm('將已確認的「'+current+'」改成「'+addr+'」？'))return;
   if(box.dataset.busy==='1')return;
   box.dataset.busy='1';info.textContent='儲存中…';
   try{
     const v=await request(key,op,addr,state.revision);
     if(box.dataset.seq===seq){draw(v,'已同步至共用帳號');box.scrollTop=0;document.dispatchEvent(new CustomEvent('bqm-door-saved',{detail:{key,state:v}}))}
   }catch(e){
     if(box.dataset.seq!==seq)return;
     if(e.message==='conflict'||e.message==='login')renderCorrections(box,key,hits,note,null,e.message);
     else info.textContent=e.message==='rate'?'操作太頻繁，請稍後再試':'未能確認儲存結果，請重新開啟核對';
     box.scrollTop=0
   }finally{box.dataset.busy=''}
 }
 function edit(parent,addr=''){
 box.querySelector('.doorEdit')?.remove();const row=node(parent,'div','');row.className='doorEdit';const fields=node(row,'div','');
 function append(value=''){if(fields.children.length>=20)return;const line=node(fields,'div','','display:flex;gap:6px;margin:6px 0');const input=node(line,'input','','flex:1;min-width:0;padding:10px;font-size:16px;border:1px solid #7ba89b;border-radius:8px');input.value=value;input.placeholder='路段、門牌及樓層';input.maxLength=90;input.oninput=()=>input.setCustomValidity('');action(line,'移除',()=>{if(fields.children.length>1)line.remove()});}
 for(const v of (Array.isArray(addr)?addr:[addr]))append(v);
 action(row,'＋ 新增門牌／樓層',()=>append());
 action(row,'儲存全部門牌',()=>{const inputs=[...fields.querySelectorAll('input')],values=inputs.map(i=>norm(i.value));for(let i=0;i<values.length;i++){if(!/[\u4e00-\u9fff].*\d.*號/.test(values[i])||/[<>~～、，,；;]/.test(values[i])||values.indexOf(values[i])!==i){inputs[i].setCustomValidity('請填寫單一完整且不重複的門牌');inputs[i].reportValidity();return}}save('confirm_many',values)},true);
 action(row,'取消',()=>row.remove());fields.querySelector('input')?.focus();
 }

 if(error){
   info.textContent=error==='login'?'登入後可同步校正門牌。':error==='conflict'?'另一台裝置已修改，這次未儲存。':error==='rate'?'操作過於頻繁，請稍後再試。':'無法讀取共用校正紀錄。';
   if(error==='login'){
     const a=node(info,'a','重新登入');a.href='/banqiao-house-monitor/access.html?v=door3&next='+encodeURIComponent(location.pathname+location.search)
   }else action(info,'重新讀取',()=>reload(box,key,hits,note))
 }
 if(current){
   const area=node(box,'div','','padding:10px;background:#e5f6ec;color:#134b3f;border-radius:8px');
   node(area,'strong','✓ 人工已確認 '+addresses.length+' 個門牌');for(const a of addresses)node(area,'div',a);
   action(area,'修正／新增門牌',()=>edit(area,addresses));action(area,'取消確認',()=>save('clear',''))
 }
 const summary=node(box,'div',note||(!hits.length?'無符合門牌':visible.length+' 個其他候選 · 尚未確認'),'margin:6px 0');
 if(!current)summary.textContent=summary.textContent.replace('個其他候選','個候選');
 if(!pending&&!current)action(summary,'填寫正確門牌',()=>edit(summary));
 for(const h of visible){
   const addr=norm(h.addr.split('（')[0]);
   const line=node(box,'div','','padding:8px 0;border-top:1px solid #d2dfda;margin-top:6px');
   node(line,'b',h.addr+'　可信程度：'+h.rank);
   node(line,'div',h.reasons.join(' · '),'font-size:13px;opacity:.84');
   if(!pending){
     action(line,'✓ 確認正確',()=>current?edit(line,[...addresses,addr]):save('confirm_many',[addr]),true);
     action(line,'排除',()=>save('exclude',addr));
     action(line,'修正',()=>edit(line,current?[...addresses,addr]:[addr]))
   }
 }
 if(excluded.length){
   const details=node(box,'details','');node(details,'summary','已排除 '+excluded.length+' 個門牌 · 展開復原','cursor:pointer;padding:8px 0');
   for(const addr of excluded){const row=node(details,'div',addr+'　');action(row,'復原',()=>save('restore',addr))}
 }
}
async function reload(box,key,hits,note){
 const seq=String(Number(box.dataset.seq||0)+1);box.dataset.seq=seq;
 renderCorrections(box,key,hits,note,null,'','讀取校正紀錄中…');
 try{
   const state=await request(key);
   if(box.dataset.seq===seq)renderCorrections(box,key,hits,note,state)
 }catch(e){if(box.dataset.seq===seq)renderCorrections(box,key,hits,note,null,e.message)}
}
window.bqmDoorCenter={batch:keys=>request(keys,'batch_read'),read:key=>request(key),compare:async g=>compare(g,await(promise??=prepare())),open:async(box,g)=>{const {hits=[],note}=compare(g,await(promise??=prepare()));await reload(box,String(g.groupId||g.primaryId),hits,note)}};
document.addEventListener('click',async ev=>{
 const btn=ev.target.closest('button.bqDoor');if(!btn)return;
 const box=btn.nextElementSibling;
 if(box.dataset.busy==='1')return;
 if(!box.hidden){box.hidden=true;btn.setAttribute('aria-expanded','false');return}
 btn.setAttribute('aria-expanded','true');box.hidden=false;box.textContent='比對中…';
 try{
  const g=GAP.propertyGroups.find(x=>String(x.groupId||x.primaryId)===btn.dataset.group);
  if(!g)throw Error();
  const {hits=[],note}=compare(g,await(promise??=prepare()));
  await reload(box,btn.dataset.group,hits,note);
 }catch{promise=null;box.textContent='暫時無法載入門牌資料，請稍後再試'}
});
})();