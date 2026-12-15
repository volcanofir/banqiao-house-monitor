(()=>{'use strict';
const roads=['中山路2段','三民路1段','三民路2段','光復街','翠華街','林森街','萬安街'];
const label=s=>s.replace('1段','一段').replace('2段','二段');
const date=s=>/^\d{8}$/.test(s)?(Number(s.slice(0,4))-1911)+'/'+s.slice(4,6)+'/'+s.slice(6):/^\d{7}$/.test(s)?s.slice(0,3)+'/'+s.slice(3,5)+'/'+s.slice(5):s;
const n=(v,d=2)=>v==null?'—':Number(v).toLocaleString('zh-TW',{maximumFractionDigits:d});
const panel=document.getElementById('realPriceRelease');if(!panel)return;
const add=(p,t,s)=>{const e=document.createElement(t);e.textContent=s;p.append(e);return e};
const status=panel.querySelector('[data-status]'),select=panel.querySelector('select'),counts=panel.querySelector('[data-counts]'),list=panel.querySelector('[data-list]');
fetch('preview/real-price-releases.json?ts='+Date.now(),{cache:'no-store'}).then(r=>{if(!r.ok)throw Error();return r.json()}).then(history=>{
 const periods=Object.keys(history).filter(k=>/^\d{8}$/.test(k)&&Array.isArray(history[k])).sort().reverse();if(!periods.length)throw Error();
 for(const k of periods){const o=add(select,'option',date(k));o.value=k}
 function render(){const rows=history[select.value];status.textContent='公布日期：'+date(select.value)+'｜本期 '+rows.length+' 筆';counts.replaceChildren();list.replaceChildren();
 for(const road of roads){const matches=rows.filter(r=>r.road===road);const line=add(counts,'div',label(road)+'　'+matches.length+' 筆');line.style.padding='4px 0';if(matches.length)line.style.color='#13735d'}
 for(const r of rows){const item=add(list,'div','');item.style.cssText='border-top:1px solid #d2dfda;padding:10px 0';add(item,'strong',label(r.address));add(item,'div',n(r.price==null?null:r.price/10000)+' 萬｜'+n(r.unit==null?null:r.unit/10000)+' 萬/坪');add(item,'div',[r.type||r.target,n(r.ping)+' 坪',r.floor||'樓層未提供',r.height?'總樓層 '+r.height:'','交易 '+date(r.date)].filter(Boolean).join('｜'))}
 if(!rows.length)add(list,'div','本期七路段無新增公布資料');
 }select.onchange=render;render();
}).catch(()=>{status.textContent='本期明細尚未同步，請稍後重新整理';select.disabled=true});
})();