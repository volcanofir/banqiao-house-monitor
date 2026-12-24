(()=>{'use strict';
const panel=document.getElementById('doorCenter');if(!panel)return;
const integrated=document.body.classList.contains('bp');
let mode=integrated ? document.body.dataset.page==='doors' : new URLSearchParams(location.search).get('view')==='doors';
const status=panel.querySelector('[data-door-status]'),list=panel.querySelector('[data-door-list]'),road=panel.querySelector('[data-door-road]'),filter=panel.querySelector('[data-door-filter]');
if(integrated||mode){
 filter.querySelector('option[value="unknown"]')?.remove();
 for(const [value,label] of [['possible','可能符合'],['insufficient','資料不足']]){
   if(filter.querySelector('option[value="'+value+'"]'))continue;
   const opt=document.createElement('option');opt.value=value;opt.textContent=label;
   filter.insertBefore(opt,filter.querySelector('option[value="none"]'));
 }
}
function category(s,c){
 if(s?.confirmed)return 'confirmed';
 if(!c)return 'pending';
 if(c.insufficient)return 'insufficient';
 const visible=(c.hits||[]).filter(h=>!s?.excluded?.includes(h.addr.split('（')[0]));
 if(!visible.length)return 'none';
 return visible.some(h=>['較高','高度符合'].includes(h.rank))?'high':'possible';
}
const states=new Map(), candidates=new Map();let groups=[],busy=false,ready=false;
const key=g=>String(g.groupId||g.primaryId);
const add=(p,t,v)=>{const e=document.createElement(t);e.textContent=v;p.append(e);return e};
const button=(p,t,fn)=>{const e=add(p,'button',t);e.type='button';e.style.cssText='padding:8px 12px;border:1px solid #87b8ac;border-radius:8px;background:#edf8f4;color:#135b50;cursor:pointer';e.onclick=fn;return e};
function markCards(){if(mode&&!integrated)return;for(const b of document.querySelectorAll('button.bqDoor[data-group]')){const v=states.get(b.dataset.group);const confirmed=!!v?.confirmed;const label=confirmed?('✓ 門牌已確認'+((v.confirmed_addresses?.length||1)>1?'（'+v.confirmed_addresses.length+'筆）':'')+'｜查看／修正'):'比對門牌';if(b.textContent!==label)b.textContent=label;b.style.background=confirmed?'#145440':'';b.style.color=confirmed?'#fff':'';b.style.borderColor=confirmed?'#145440':'';b.title=confirmed?'人工確認：'+(v.confirmed_addresses||[v.confirmed]).join('、'):'';}}
if(integrated||!mode){let queued=false;new MutationObserver(()=>{if(queued)return;queued=true;requestAnimationFrame(()=>{queued=false;markCards()})}).observe(document.getElementById('groups')||document.body,{childList:true,subtree:true});}
function stats(){const known=groups.filter(g=>states.has(key(g))),confirmed=known.filter(g=>states.get(key(g))?.confirmed).length;status.textContent='已確認 '+confirmed+' 戶｜待確認 '+(known.length-confirmed)+' 戶';}
function render(){stats();markCards();if(!mode)return;list.replaceChildren();const rows=groups.filter(g=>{const k=key(g),s=states.get(k),c=candidates.get(k);if(road.value!=='all'&&g.road!==road.value)return false;return states.has(k)&&(filter.value==='pending'?!s?.confirmed:category(s,c)===filter.value)});
for(const g of rows){const k=key(g),s=states.get(k),card=add(list,'article','');card.style.cssText='border:1px solid #c9ddd5;border-radius:10px;padding:12px;margin:8px 0';add(card,'strong',g.title||g.name||g.road||k);add(card,'div',[g.road,g.price,g.size,g.floor||g.sourceListings?.find(x=>x.floor)?.floor,(g.sources||[]).join('、')].filter(Boolean).join('｜'));if(s?.confirmed)add(card,'div','已人工確認：'+(s.confirmed_addresses||[s.confirmed]).join('、'));if(!s?.confirmed&&candidates.get(k)?.insufficient)add(card,'div',candidates.get(k).note).style.color='#915500';const b=button(card,'查看／校正門牌',async()=>{
 if(detail.dataset.seq){detail.hidden=!detail.hidden;b.textContent=detail.hidden?'查看／校正門牌':'收合門牌';b.setAttribute('aria-expanded',String(!detail.hidden));return}
 b.disabled=true;try{await window.bqmDoorCenter.open(detail,g);b.textContent='收合門牌';b.setAttribute('aria-expanded','true')}catch{detail.textContent='無法讀取，請重試'}finally{b.disabled=false}});const detail=add(card,'div','');}
if(!rows.length)add(list,'div',busy?'批次讀取中…':'目前沒有符合條件的案件');}
// Only compute candidates on demand. Reuse the same verified rows and shared edits.
let comparing=false, revision=0;
async function comparePending(){
 if(comparing||!mode||!ready||busy||!states.size)return;
 const pass=revision;
 comparing=true;
 try{
   for(const g of groups){
     if(!mode||pass!==revision)break;
     const k=key(g);
     if(candidates.has(k)||!states.has(k))continue;
     try{candidates.set(k,await window.bqmDoorCenter.compare(g))}
     catch{candidates.set(k,{insufficient:true,note:'資料不足｜門牌資料載入失敗，請重新整理'})}
     if(pass!==revision){candidates.delete(k);break}
   }
 }finally{
   comparing=false;
   if(pass!==revision){if(mode&&!busy)void comparePending()}
   else if(mode&&!list.querySelector('[data-seq],input')&&!list.querySelector('button:disabled'))render();
 }
}
if(integrated){
 panel.querySelector('[data-door-controls]').hidden=false;
 panel.querySelector('[data-door-link]').hidden=true;
 document.addEventListener('bqm-preview-view',e=>{
   mode=e.detail==='doors';
   if(!mode||!ready||busy||!states.size)return;
   if(!list.querySelector('[data-seq],input')&&!list.querySelector('button:disabled'))render();
   if(candidates.size<states.size)void comparePending();
 });
}
async function load(){if(busy)return;busy=true;render();try{const keys=[...new Set(groups.map(key))];const batches=[];for(let i=0;i<keys.length;i+=500)batches.push(keys.slice(i,i+500));const data=await Promise.all(batches.map(k=>window.bqmDoorCenter.batch(k)));for(const result of data)for(const [k,v] of Object.entries(result))if(!states.has(k))states.set(k,v);busy=false;render();if(mode)await comparePending();}catch(e){busy=false;if(mode)list.replaceChildren();stats();status.textContent+='｜'+(e.message==='login'?'登入已過期，請返回 P 版重新登入':'批次讀取失敗，請重新讀取');}}
document.addEventListener('bqm-door-saved',e=>{states.set(e.detail.key,e.detail.state);render();if(!mode&&integrated)list.replaceChildren()});
road.onchange=filter.onchange=render;
panel.querySelector('[data-door-refresh]').onclick=()=>{if(busy||!ready)return;revision++;states.clear();candidates.clear();load()};
if(mode&&!integrated){for(const el of document.querySelectorAll('main > section'))if(el!==panel)el.hidden=true;panel.querySelector('[data-door-controls]').hidden=false;panel.querySelector('[data-door-link]').textContent='返回 P 版';panel.querySelector('[data-door-link]').href='./';}
function init(){if(ready)return;if(typeof GAP==='undefined'||!window.bqmDoorCenter||!VERIFY)return;if(!verificationMatches(DATA,GAP,VERIFY)){status.textContent='監控資料同步中，暫不統計';return;}ready=true;groups=(GAP.propertyGroups||[]).filter(g=>!g.offMarket&&(g.groupId||g.primaryId)).sort((a,b)=>Number(isNew(b))-Number(isNew(a)));for(const r of [...new Set(groups.map(g=>g.road).filter(Boolean))]){const o=add(road,'option',r);o.value=r}load();}
const timer=setInterval(()=>{init();if(ready)clearInterval(timer)},500);setTimeout(()=>{clearInterval(timer);if(!ready)status.textContent='監控資料尚未就緒，請重新整理'},30000);
})();