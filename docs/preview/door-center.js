(()=>{'use strict';
const panel=document.getElementById('doorCenter');if(!panel)return;
const mode=new URLSearchParams(location.search).get('view')==='doors';
const status=panel.querySelector('[data-door-status]'),list=panel.querySelector('[data-door-list]'),road=panel.querySelector('[data-door-road]'),filter=panel.querySelector('[data-door-filter]');
const states=new Map(), candidates=new Map();let groups=[],busy=false,ready=false;
const key=g=>String(g.groupId||g.primaryId);
const add=(p,t,v)=>{const e=document.createElement(t);e.textContent=v;p.append(e);return e};
const button=(p,t,fn)=>{const e=add(p,'button',t);e.type='button';e.style.cssText='padding:8px 12px;border:1px solid #87b8ac;border-radius:8px;background:#edf8f4;color:#135b50;cursor:pointer';e.onclick=fn;return e};
function stats(){const known=groups.filter(g=>states.has(key(g))),confirmed=known.filter(g=>states.get(key(g))?.confirmed).length;status.textContent='已確認 '+confirmed+' 戶｜待確認 '+(known.length-confirmed)+' 戶｜未讀取 '+(groups.length-known.length)+' 戶'+(busy?'（讀取中）':'');}
function render(){stats();if(!mode)return;list.replaceChildren();const rows=groups.filter(g=>{const k=key(g),s=states.get(k),c=candidates.get(k);if(road.value!=='all'&&g.road!==road.value)return false;switch(filter.value){case 'confirmed':return !!s?.confirmed;case 'unknown':return !states.has(k);case 'high':return states.has(k)&&!s?.confirmed&&c?.hits?.some(h=>h.rank==='較高'&&!s.excluded?.includes(h.addr));case 'none':return states.has(k)&&!s?.confirmed&&c&&!c.hits?.some(h=>!s.excluded?.includes(h.addr));default:return states.has(k)&&!s?.confirmed}});
for(const g of rows){const k=key(g),s=states.get(k),card=add(list,'article','');card.style.cssText='border:1px solid #c9ddd5;border-radius:10px;padding:12px;margin:8px 0';add(card,'strong',g.title||g.name||g.road||k);add(card,'div',[g.road,g.price,g.size,g.floor,(g.sources||[]).join('、')].filter(Boolean).join('｜'));if(s?.confirmed)add(card,'div','已人工確認：'+s.confirmed);const b=button(card,'查看／校正門牌',async()=>{b.disabled=true;try{await window.bqmDoorCenter.open(detail,g)}catch{detail.textContent='無法讀取，請重試'}finally{b.disabled=false}});const detail=add(card,'div','');}
if(!rows.length)add(list,'div',busy?'讀取中…':'目前沒有符合條件的案件');}
async function load(){if(busy)return;busy=true;stats();for(const g of groups){const k=key(g);if(states.has(k))continue;try{const s=await window.bqmDoorCenter.read(k);states.set(k,s);if(mode&&!s.confirmed)candidates.set(k,await window.bqmDoorCenter.compare(g));}catch{}stats();await new Promise(r=>setTimeout(r,250));}busy=false;render();}
document.addEventListener('bqm-door-saved',e=>{states.set(e.detail.key,e.detail.state);render()});
road.onchange=filter.onchange=render;
panel.querySelector('[data-door-refresh]').onclick=()=>{if(busy)return;states.clear();candidates.clear();load()};
if(mode){for(const el of document.querySelectorAll('main > section'))if(el!==panel)el.hidden=true;panel.querySelector('[data-door-controls]').hidden=false;panel.querySelector('[data-door-link]').textContent='返回 P 版';panel.querySelector('[data-door-link]').href='./';}
function init(){if(ready)return;if(typeof GAP==='undefined'||!window.bqmDoorCenter||!VERIFY)return;if(!verificationMatches(DATA,GAP,VERIFY)){status.textContent='監控資料同步中，暫不統計';return;}ready=true;groups=(GAP.propertyGroups||[]).filter(g=>!g.offMarket&&(g.groupId||g.primaryId)).sort((a,b)=>Number(isNew(b))-Number(isNew(a)));for(const r of [...new Set(groups.map(g=>g.road).filter(Boolean))]){const o=add(road,'option',r);o.value=r}load();}
const timer=setInterval(()=>{init();if(ready)clearInterval(timer)},500);setTimeout(()=>{clearInterval(timer);if(!ready)status.textContent='監控資料尚未就緒，請重新整理'},30000);
})();