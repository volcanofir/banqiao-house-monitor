// Preview only. Compare in memory; never persist inferred listing addresses.
(()=>{
'use strict';
const numeric=v=>Number(String(v??'').replaceAll(',','').match(/\d+(?:\.\d+)?/)?.[0])||0;
function digits(s){const d='零一二三四五六七八九';return s.includes('十')?(s.startsWith('十')?1:d.indexOf(s[0]))*10+Math.max(0,d.indexOf(s.at(-1))):s.length===1?d.indexOf(s):s}
const norm=v=>String(v||'').normalize('NFKC').replace(/\s/g,'').replace(/^(新北市)?板橋區/,'').replace(/[一二三四五六七八九十]+(?=[段巷弄樓層])/g,digits).replaceAll('層','樓');
function floor(v){let m=norm(v).match(/^(\d+)(?:樓|F)?$/i);return m?+m[1]:0}
let promise;
async function read(path){let r=await fetch(path,{credentials:'omit'});if(!r.ok)throw Error('unavailable');return r.json()}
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
const near=(x,y)=>Math.abs(x-y)<=.050001;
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
 const exact=new Map,backup=new Map,other=new Map;
 for(const r of pool){
   if(q.lane&&!r.addr.startsWith(q.lane))continue;
   if(q.h&&r.h&&q.h!==r.h)continue;
   const different=q.f&&r.f&&q.f!==r.f;
   const gap=Math.abs(total-r.total),same=near(total,r.total);
   const main=q.main&&r.main>0,aux=q.aux&&(r.aux>0||r.balcony>0);
   if(main&&!near(q.main,r.main))continue;
   if(aux&&!near(q.aux,r.aux)&&!near(q.aux,r.aux+r.balcony))continue;
   const rp=r.parking>0&&r.parking<r.total?r.parking:0;
   const net=!same&&(q.parking||rp)&&(!park||q.parking)&&(!r.car||rp)&&near(total-(q.parking||0),r.total-rp);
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
document.addEventListener('click',async ev=>{
 const btn=ev.target.closest('button.bqDoor');if(!btn)return;
 const box=btn.nextElementSibling;
 if(!box.hidden){box.hidden=true;btn.setAttribute('aria-expanded','false');return}
 btn.setAttribute('aria-expanded','true');box.hidden=false;box.textContent='比對中…';
 try{
  const g=GAP.propertyGroups.find(x=>String(x.groupId||x.primaryId)===btn.dataset.group);
  if(!g)throw Error();
  const {hits=[],note}=compare(g,await(promise??=prepare()));
  box.textContent=note||(!hits.length?'無符合門牌':hits.length+' 個候選 · 可信程度依符合條件分級，非確認門牌');
  for(const h of hits){
    const line=document.createElement('div'),label=document.createElement('b'),why=document.createElement('div');
    label.textContent=h.addr+'　可信程度：'+h.rank;
    why.textContent=h.reasons.join(' · ');line.style.cssText='padding:8px 0;border-top:1px solid #d2dfda;margin-top:6px';why.style.cssText='font-size:13px;opacity:.84';
    line.append(label,why);box.append(line)
  }
 }catch{promise=null;box.textContent='暫時無法載入門牌資料，請稍後再試'}
});
})();