/* Presentation for the preview. The canonical renderer owns filters, records and validation. */
(() => {
  'use strict';
  const $ = (sel, p=document) => p.querySelector(sel);
  const $$ = (sel, p=document) => Array.from(p.querySelectorAll(sel));
  const main=$('main'), groups=$('#groups'), listing=groups.closest('section');
  const sources=$('#sources').closest('section'), company=$('#companyPanel');
  const doors=$('#doorCenter'), prices=$('#realPriceRelease'), market=$('#marketSwitch');
  const hero=$('.hero'), state=$('#state'), stock=$('#companyState'), sort=$('#sort');
  const stamp=$('#updated'), tools=$('.tools'), heading=$('#listTitle');
  const icons={
    house:'M3 20V8l9-5 9 5v12H3Z M8 20V10h8v10 M12 10v10',
    cases:'M3 3h7v8H3z M14 3h7v5h-7z M3 15h7v6H3z M14 12h7v9h-7z',
    doors:'M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0Z M15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0',
    prices:'M4 3v18h17 M8 16v-4 M13 16V8 M18 16V4',
    sources:'M4 7h16v4H4z M4 15h16v4H4z M7 9h1 M7 17h1',
    roads:'M3 5l6-2 6 2 6-2v16l-6 2-6-2-6 2z M9 3v16 M15 5v16',
    arrow:'M6 9l6 6 6-6', up:'M5 12h14 M12 5l-7 7 7 7',
    link:'M7 17 17 7M7 7h10v10',
    sort:'M7 4v16m-4-4 4 4 4-4 M17 20V4m-4 4 4-4 4 4',
    clock:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0 M12 7v5l3 2'
  };
  const icon=k=>'<svg class="bp-icon" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><path d="'+icons[k]+'"/></svg>';
  function node(tag,cls,text){
    const el=document.createElement(tag);if(cls)el.className=cls;
    if(text!=null)el.textContent=text;return el;
  }
  const navTitles={cases:'案件',doors:'門牌',prices:'實價',sources:'來源'};
  const top=node('header','bp-header'), bar=node('div','bp-bar');
  bar.innerHTML='<a href="#bp-cases" class="bp-name" aria-label="板橋監控 Preview首頁"><span class="bp-logo">'+icon('house')+'</span>板橋監控<span class="bp-mark">Preview</span></a>';
  const nav=node('nav','bp-nav');
  nav.setAttribute('aria-label','監控功能');
  for(const [key,label] of Object.entries(navTitles)){
    const a=node('a');a.href='#bp-'+key;a.dataset.page=key;a.innerHTML=icon(key)+'<span>'+label+'</span>';nav.append(a);
  }
  bar.append(market,nav);top.append(bar);
  $('.preview-banner').replaceWith(top);$('.top').remove();
  document.title='板橋監控｜Preview';
  document.querySelector('meta[name="viewport"]').content='width=device-width, initial-scale=1, viewport-fit=cover';
  const overview=node('div','bp-overview');
  const quick=node('div','bp-quick'), sub=node('div','bp-sub');
  const down=node('strong','','—');down.id='bpDown';
  const stats=node('div','bp-origin');
  stats.append($('#mRoads').parentElement,$('#mMerged').parentElement);
  $('#sources').before(stats,stamp);
  const metrics=[
    ['all','刊登中',$('#mGroups')],['new','新進案件',$('#mNew')],['cut','本次降價',down],
    ['review','委託待確認',$('#cReview')],['company_match','庫存',$('#cStock')],
    ['missing','未接回',$('#cMissing')],['removed','已下架',$('#cUnavailable')]
  ];
  for(const [i,[id,title,old]] of metrics.entries()){
    const b=node('button','bp-stat');b.type='button';b.dataset.quick=id;
    // Keep the same metric IDs for the monitor. The complete button is the hit target.
    const count=node('strong','',old.textContent);count.id=old.id;
    b.append(node('span','',title),count);(i<4?quick:sub).append(b);
  }
  hero.replaceChildren(quick);company.replaceChildren(sub);
  overview.append(hero,company);main.prepend(overview);
  listing.classList.add('bp-listing');sources.classList.add('bp-sources');
  $('#sources').closest('.inside').querySelector('h2').textContent='資料來源';
  const head=node('div','bp-listhead');
  heading.before(head);
  const results=node('span','bp-result','載入中…');results.setAttribute('aria-live','polite');
  const modes=node('div','bp-modes');
  modes.innerHTML='<button type="button" data-mode="cards">'+icon('cases')+'卡片</button><button type="button" data-mode="roads">'+icon('roads')+'路段</button>';
  head.append(heading,results,modes);
  tools.after(head);
  const dropFlag=node('button','bp-dropflag','本次降價  ×');
  dropFlag.type='button';dropFlag.hidden=true;dropFlag.setAttribute('aria-label','清除降價篩選');
  dropFlag.addEventListener('click',()=>{cut=false;draw()});
  head.after(dropFlag);
  const notice=node('div','bp-notice');notice.hidden=true;notice.setAttribute('role','status');groups.before(notice);
  const fields=[state,stock,sort];
  for(const [i,el] of fields.entries()){
    const wrap=node('label','bp-picker');
    el.before(wrap);el.setAttribute('aria-label',['上架狀態','委託狀態','案件排序'][i]);
    wrap.innerHTML=(i===2?icon('sort'):'')+'<span></span>'+icon('arrow');
    wrap.append(el);
  }
  const abbrev={state:{all:'全部狀態',active:'已上架',changed:'本次異動',new:'新進案件',removed:'已下架'},
    companyState:{all:'全部委託',review:'待確認',missing:'未接回',company_match:'庫存',unavailable:'尚未比對'},
    sort:{timeDesc:'最新優先',timeAsc:'最早優先',priceAsc:'價格低到高',priceDesc:'價格高到低',default:'預設排序'}};
  let page='',mode='cards',cut=false,savedData=null,dropCount=0,scrollPos={},savedMarket='';
  let records=[],buckets=[],dealMap=new Map(),rentalMap=new Map(),soldMap=new Map();
  const doorBack=node('a','bp-back');doorBack.href='#bp-cases';doorBack.innerHTML=icon('up')+'回案件';
  $('[data-door-status]',doors).before(doorBack);
  const validSale=()=>Boolean(VERIFY&&verificationMatches(DATA,GAP,VERIFY));
  const updateSales=()=>{
    if(savedData===GAP)return;
    savedData=GAP;dealMap=new Map();soldMap=new Map();dropCount=0;
    if(!validSale())return;
    for(const g of GAP.propertyGroups||[]){
      dealMap.set(String(g.groupId||g.primaryId),g);
      if(groupChangeInfo(g).priceChange?.delta<0)dropCount++;
    }
    for(const g of GAP.recentOffMarketGroups||[])soldMap.set(g.url||'#',g);
  };
  const fmtDate=t=>{
    if(!(t>0))return '';
    const d=new Date(t+8*3600*1000);
    return d.getUTCFullYear()+'/'+String(d.getUTCMonth()+1).padStart(2,'0')+'/'+String(d.getUTCDate()).padStart(2,'0');
  };
  function card(el,road,rent){
    const title=$('.item-title',el),row=$('.row',el),door=$('.bqDoor',el);
    const url=title.getAttribute('href');
    // A single URL can be shared by 591 and 5168. Match within the source first.
    const source=rent?$('.pill',row)?.classList:null;
    const platform=source?.contains('houseprice')?'5168':source?.contains('sinyi')?'信義房屋':source?.contains('rakuya')?'樂屋網':'591';
    const obj=rent?rentalMap.get(platform+'|'+url):door?dealMap.get(door.dataset.group):soldMap.get(url);
    const primary=obj?.sourceListings?.find(x=>x.id===obj.primaryId)||obj?.sourceListings?.[0];
    const floor=obj?.floor||primary?.floor||primary?.structuredFloor;
    const time=obj?(rent?rentalFirstSeenMs(obj):groupFirstPublishedMs(obj)):0;
    const props=$$('span:not(.pill)',row);
    const [amount,size,address]=props;
    const price=obj?(rent?Number(obj.rent):priceValue(obj)):null;
    const meta=node('div','bp-meta');
    const label=node('span','bp-road',road.replace(/^(新北市)?板橋區/,''));
    meta.append(label);
    const last=props.at(-1);
    if(last&&last!==address){
      if(time){last.title=last.textContent;last.textContent=(rent?'首次抓到 ':'首次上架 ')+fmtDate(time)}
      last.classList.add('bp-time');meta.append(last);
    }
    const line=node('div','bp-cardtitle');
    title.appendChild(node('span','bp-ext','↗'));
    line.append(title);
    if(amount){
      amount.classList.add('bp-money');
      if(Number.isFinite(price)&&price>0){
        amount.replaceChildren(document.createTextNode(price.toLocaleString('zh-TW',{maximumFractionDigits:2})),node('small','',rent?'元/月':'萬'));
      }
      line.append(amount);
    }
    const spec=node('div','bp-spec');
    if(size)spec.append(size);
    if(floor&&floor!=='-')spec.append(node('span','',/^[0-9-]+$/.test(floor)?floor+'樓':floor));
    if(address&&address.textContent!=='-'&&address.textContent!==road&&address.textContent!==label.textContent)spec.append(address);
    else if(address)address.remove();
    row.before(meta,line,spec);
    const fresh=$$('.pill',row).some(p=>{
      if(!['新進案件','新案','今日新案'].includes(p.textContent))return false;
      p.classList.add('bp-fresh');return true;
    });
    row.classList.add('bp-tags');
    if(door)door.parentElement.classList.add('bp-lookup');
    const detail=$('details.merge-details',el);
    if(detail){
      const summary=$('summary',detail),n=summary.textContent.match(/[0-9]+/);
      summary.textContent='刊登來源'+(n?' · '+n[0]+' 筆':'');
    }
    return {el,time,price,fresh,drop:!!door&&!!$('.change-down',row)};
  }
  function updateControls(){
    const rent=MARKET_MODE==='rent';
    document.body.classList.toggle('bp-rent',rent);
    stock.parentNode.hidden=rent;
    for(const field of fields){
      const text=abbrev[field.id][field.value]||field.selectedOptions[0]?.textContent||'';
      $('span',field.parentNode).textContent=text;
      field.parentNode.classList.toggle('bp-set',field!==sort&&field.value!=='all');
    }
    dropFlag.hidden=!cut;
    heading.textContent=rent?'租屋案件':'售屋案件';
    const valid=validSale();
    const active=cut?'cut':state.value==='removed'?'removed':state.value==='all'?stock.value:state.value;
    for(const b of $$('.bp-stat')){
      const action=b.dataset.quick;
      b.hidden=rent&&!['new','all'].includes(action);
      b.disabled=!rent&&!valid;
      b.setAttribute('aria-pressed',String(SOURCE_FILTER==='all'&&active===action));
      if(action==='new')$('span',b).textContent='近 '+(rent?RENT.newListingWindowDays??3:GAP.newListingWindowDays??7)+' 日新案';
      if(action==='cut')$('strong',b).textContent=valid?dropCount+' 戶':'—';
    }
    for(const el of $$('.market-btn,.source-tab'))el.setAttribute('aria-pressed',String(el.classList.contains('active')));
    for(const b of $$('[data-mode]',modes))b.setAttribute('aria-pressed',String(mode===b.dataset.mode));
  }
  const itemsObserver=new MutationObserver(()=>rebuild());
  function draw(){
    itemsObserver.disconnect();
    try{
      updateControls();
      const chosen=cut?records.filter(r=>r.drop):records.slice();
      results.textContent=MARKET_MODE==='sale'&&!validSale()?(VERIFY?'同步中':'讀取中'):chosen.length+' 戶';
      if(!records.length)return;
      if(!chosen.length){groups.replaceChildren(node('div','empty','本次沒有符合條件的降價案件。'));return}
      if(mode==='roads'){
        const shown=[];
        for(const b of buckets){
          const items=b.rows.filter(r=>!cut||r.drop);
          if(!items.length)continue;
          const n=items.filter(r=>r.fresh).length;
          b.count.textContent=items.length+' 戶';
          b.hint.textContent=n?'新案 '+n:'';
          b.list.replaceChildren(...items.map(r=>r.el));shown.push(b.box);
        }
        groups.replaceChildren(...shown);
      }else{
        const order=sort.value,prop=order.startsWith('price')?'price':'time';
        if(order!=='default')chosen.sort((a,b)=>{
          const x=a[prop],y=b[prop];
          if(!Number.isFinite(x)||x<=0)return Number.isFinite(y)&&y>0?1:0;
          if(!Number.isFinite(y)||y<=0)return -1;
          return (x-y)*(order.endsWith('Desc')?-1:1);
        });
        const feed=node('div','road-group bp-feed');
        feed.append(...chosen.map(r=>r.el));groups.replaceChildren(feed);
      }
    }finally{itemsObserver.observe(groups,{childList:true})}
  }
  function rebuild(){
    const rent=MARKET_MODE==='rent';
    records=[];buckets=[];
    if(savedMarket!==MARKET_MODE){savedMarket=MARKET_MODE;cut=false}
    if(!rent)updateSales();
    else rentalMap=new Map((RENT.listings||[]).map(x=>[x.source+'|'+(x.url||'#'),x]));
    if(state.value!=='all')cut=false;
    if(!rent&&!validSale()){
      cut=false;
      if(VERIFY){
        for(const id of ['mGroups','mNew','mMerged','cStock','cReview','cMissing','cUnavailable'])document.getElementById(id).textContent='—';
        if(!$('.empty',groups)?.textContent.includes('暫停顯示')){
          groups.replaceChildren(node('div','empty','比對資料同步中，案件清單暫停顯示。'));
        }
      }
    }else{
      for(const box of $$('details.road-group',groups)){
        const summary=$('summary',box),list=$('.list',box),count=$('.count',box);
        const road=$('span',summary).textContent;
        const hint=node('span','bp-hint');count.before(hint);
        const rows=$$('.item',list).map(el=>card(el,road,rent));records.push(...rows);
        buckets.push({box,list,count,hint,rows});
      }
    }
    draw();checkStatus();
  }
  function checkStatus(){
    const badges=$$('.source-card .badge',sources);
    const problems=badges.filter(e=>!e.classList.contains('ok'));
    const link=$('[data-page="sources"]',nav);
    link.classList.toggle('bp-alarm',problems.length>0);
    link.setAttribute('aria-label',problems.length?'來源，'+problems.length+' 個狀態需留意':'來源');
    notice.hidden=!problems.length;
    if(problems.length){
      const txt=problems.map(b=>$('strong',b.parentElement).textContent+' '+b.textContent).join('、');
      const a=node('a','',txt+' ›');a.href='#bp-sources';notice.replaceChildren(a);
    }
  }
  new MutationObserver(checkStatus).observe($('#sources'),{subtree:true,childList:true,characterData:true});
  function quickFilter(id){
    cut=id==='cut';
    SOURCE_FILTER='all';
    for(const el of $$('.source-tab'))el.classList.toggle('active',el.dataset.source==='all');
    state.value=['new','removed'].includes(id)?id:'all';
    stock.value=['company_match','missing','review'].includes(id)?id:'all';
    renderGroups();
  }
  overview.addEventListener('click',e=>{
    const b=e.target.closest('[data-quick]');if(!b||b.disabled)return;
    quickFilter(b.getAttribute('aria-pressed')==='true'?'all':b.dataset.quick);
  });
  state.addEventListener('change',()=>{cut=false},true);
  modes.addEventListener('click',e=>{
    const b=e.target.closest('[data-mode]');if(!b||b.dataset.mode===mode)return;
    mode=b.dataset.mode;draw();
  });
  const pages={cases:[overview,listing],doors:[doors],prices:[prices],sources:[sources]};
  function navigate(){
    const hash=location.hash.slice(1).replace(/^bp-/,'');
    const dest=Object.hasOwn(pages,hash)?hash:(!hash&&new URLSearchParams(location.search).get('view')==='doors'?'doors':'cases');
    if(page===dest)return;
    if(page)scrollPos[page]=window.scrollY;
    page=dest;document.body.dataset.page=page;
    for(const [name,parts] of Object.entries(pages))for(const part of parts)part.hidden=page!==name;
    for(const a of $$('a',nav)){
      if(a.dataset.page===page)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');
    }
    if(page==='doors'||page==='prices')market.hidden=true;else market.hidden=false;
    document.dispatchEvent(new CustomEvent('bqm-preview-view',{detail:page}));
    window.scrollTo(0,scrollPos[page]||0);
  }
  nav.addEventListener('click',e=>{
    if(e.target.closest('a')?.dataset.page===page)window.scrollTo(0,0);
  });
  window.addEventListener('hashchange',navigate);
  document.body.classList.add('bp');
  if(!groups.children.length)groups.append(node('div','empty','正在讀取監控案件…'));
  rebuild();navigate();
})();
