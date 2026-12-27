import {esc,money,num,btn,toggle,select,icon} from './ui.js';
import {groupRows,prepare,rank,textSearch} from './models.js';
import {header,catalog,grade,adv,art,groupActions,watchButton} from './catalog.js';
import {renderFilters,renderChips,filterEvent,clean,matches} from './filters.js';
import {renderCompare,renderTable,compareEvent} from './compare.js';
import {renderDetail,detailEvent} from './detail.js';
import {profileDialog,preset,choose} from './profiles.js';

const out=document.getElementById('pr-body'),dialog=document.getElementById('profile-dialog');
const narrow=matchMedia('(max-width:778px)');
const state={page:'cat',q:'',profile:'all',profiles:[],priority:'balanced',programs:[],filters:clean(),
 sort:'fit',view:'list',fav:[],cmp:[],table:{},ui:{},detail:{},showFilters:false,dirty:false};
let data,rows=[],ctx,timer,searchTimer,connected=false,pending=Promise.resolve(),seq=0;
// Keep confirmed data immutable. Each queued edit records only the keys the
// user changed, and the values of those keys at the time of the edit.
let checkpoint;
const edits=[];
const list=x=>Array.isArray(x)?x:[];
function equal(a,b){
 if(Object.is(a,b))return true;
 if(!a||!b||typeof a!=='object'||typeof b!=='object'||Array.isArray(a)!==Array.isArray(b))return false;
 const keys=Object.keys(a);
 return keys.length===Object.keys(b).length&&keys.every(k=>Object.hasOwn(b,k)&&equal(a[k],b[k]));
}
function projected(){
 const settings={...data.settings,ui:{...data.settings.ui}};
 for(const {patch} of edits){
  const {ui,...fields}=patch;
  Object.assign(settings,fields);
  Object.assign(settings.ui,ui);
 }
 return settings;
}
const toggleValue=(arr,x)=>arr.includes(x)?arr.filter(y=>y!==x):[...arr,x];
function notice(message){
 const element=document.getElementById('pr-notice');
 element.textContent=message;
 clearTimeout(timer);timer=setTimeout(()=>element.textContent='',4000);
}
function preferences(){
 return {view:state.view,profiles:state.profiles.filter(p=>!p.builtin),profile:state.profile,fav:state.fav,cmp:state.cmp,table:state.table};
}
function restore(settings,initial=false){
 const previous=state.profiles.find(p=>p.id===state.profile);
 const ui=structuredClone(settings.ui||{}),defaults=data.defaults||settings.defaults;
 state.profiles=list(ui.profiles).filter(p=>p?.id&&p?.name).map(preset);
 if(defaults&&Object.keys(defaults).length&&!state.profiles.some(x=>x.id==='default')){
  const values=(key,min)=>min?[...new Set([min,...rows.map(r=>r[key]).filter(x=>x>=min)])].sort((a,b)=>a-b).map(String):[];
  const filters=defaults.filters||{budget:defaults.budget||0,ram:values('ram_gb',defaults.ram_min),storage:values('storage_gb',defaults.storage_min)};
  state.profiles.unshift({...preset({...defaults,filters,id:'default',name:defaults.name||'Основной профиль'}),builtin:true});
 }
 state.view=['list','table','tiles'].includes(ui.view)?ui.view:'list';
 state.table=ui.table||{};
 state.cmp=list(ui.cmp).filter(c=>c?.variant);
 state.fav=list(ui.fav);
 const selected=state.profiles.find(p=>p.id===ui.profile);
 if(initial||!equal(previous,selected)){
  const {q,sort,filters,dirty}=state;
  choose({state},ui.profile||'all');
  if(state.profile==='all'&&!ui.profile){
   state.programs=list(settings.programs);
   state.filters.budget=Number(settings.budget)||0;
  }
  if(!initial){
   Object.assign(state,{q,sort});
   if(dirty||dialog.open)Object.assign(state,{filters,dirty:true});
  }
 }
 checkpoint=structuredClone(preferences());
}
function setData(d,mode){
 if(!d||!Array.isArray(d.items)||!d.settings)throw Error('Сервис вернул неполный каталог.');
 if(mode!=='first'&&data&&d.csrf===data.csrf&&d.revision<data.revision)d=data;
 data=d;window.phoneData=d;
 rows=prepare(data);
 restore(projected(),mode==='first');
 connected=true;
 render();
 if(mode==='first')document.dispatchEvent(new CustomEvent('phones-ready',{detail:data}));
}
async function request(path,payload){
 const options={cache:'no-store',credentials:'same-origin',signal:AbortSignal.timeout(20000)};
 if(payload)Object.assign(options,{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':data.csrf},body:JSON.stringify(payload)});
 const resp=await fetch('/api/v4/'+path,options);
 const d=await resp.json().catch(()=>({}));
 if(!resp.ok)throw Object.assign(Error(d.error||'Не удалось получить ответ от сервиса.'),{server:true,status:resp.status,code:d.code});
 return d;
}
function disconnected(e){
 connected=false;
 dialog.close();
 document.body.classList.remove('filter-open');
 out.innerHTML='<main class="empty panel"><h1>Сервис недоступен</h1><p>'+esc(e?.server?e.message:'Проверьте соединение с сервером PhoneResearch.')+'</p>'+btn('retry','Повторить','cta')+'</main>';
}
async function load(){
 const current=++seq;
 try{
  const d=await request('bootstrap');
  if(current!==seq)return;
  restoreRoute();
  setData(d,'first');
 }catch(e){console.error(e);disconnected(e)}
}
function conflict(edit){
 const {ui,...fields}=edit.patch;
 const changed=(before,current,desired)=>Object.keys(desired).some(k=>
   !equal(before[k],current[k])&&!equal(current[k],desired[k]));
 return changed(edit.base.ui,data.settings.ui||{},ui||{})||changed(edit.base,data.settings,fields);
}
async function commit(edit){
 const failed='Эта настройка уже изменена на другом устройстве. Показаны данные сервера. Проверьте их перед повторным сохранением.';
 let error,reply;
 try{
  for(let retry=0;retry<3&&connected;retry++){
   if(conflict(edit))throw Object.assign(Error(failed),{server:true});
   try{
    reply=await request('settings',{base_revision:data.revision,...edit.patch});
    break;
   }catch(e){
    if(e.status!==409||e.code!=='stale_revision')throw e;
    const fresh=await request('bootstrap');
    if(!connected)break;
    setData(fresh,'update');
   }
  }
  if(!reply&&connected)throw Object.assign(Error(failed),{server:true});
 }catch(e){error=e}
 edits.shift();
 if(!connected)return false;
 if(error&&!error.server){disconnected(error);return false}
 setData(reply||data,'save');
 if(error){
  state.ui.saveError=error.message;
  notice(error.message);
  return false;
 }
 return true;
}
function save(settingsChanged=false,extra={}){
 if(!connected)return Promise.resolve(false);
 const now=structuredClone(preferences());
 const ui=Object.fromEntries(Object.entries(now).filter(([k,v])=>!equal(checkpoint[k],v)));
 const base=projected(),patch=structuredClone(extra);
 if(Object.keys(ui).length)patch.ui=ui;
 if(settingsChanged){
  patch.programs=[...state.programs];
  patch.budget=state.filters.budget||0;
 }
 if(!Object.keys(patch).length)return Promise.resolve(true);
 checkpoint=now;
 const edit={base,patch};
 edits.push(edit);
 state.ui.saveError='';
 pending=pending.then(()=>commit(edit));
 return pending;
}
function applyFilters(patch){
 state.filters=patch?{...state.filters,...patch}:clean();
 if(!patch){
  state.q='';
  out.querySelectorAll('[data-filter-find]').forEach(el=>el.value='');
 }
 state.dirty=true;
 render();
}
function sellerAction(row,action){
 if(!row?.sellerKey)return;
 const key=action==='favorite'?'favorite_sellers':'blocked_sellers';
 const values=toggleValue(list(projected()[key]),row.sellerKey);
 return save(false,{[key]:values}).then(ok=>{
  if(ok)notice(key==='favorite_sellers'?(values.includes(row.sellerKey)?'Продавец в избранном':'Продавец удалён из избранного'):
    (values.includes(row.sellerKey)?'Продавец исключён. Вернуть его можно в настройках профиля.':'Продавец снова виден'));
  return ok;
 });
}
function searchFilters(){
 const f=state.filters;
 const region=[...new Set(rows.filter(x=>f.version.includes(x.version)).map(x=>x.region==='UNKNOWN'?'unknown':x.region))];
 const filters={budget:f.budget,q:state.q,ram:f.ram.map(Number),storage:f.storage.map(Number),
  region,brand:f.brand,condition:f.condition,seller:f.seller,screen_min:f.screen_min,screen_max:f.screen_max,
  width_max:f.width_max,weight_max:f.weight_max,battery_min:f.battery,shape:f.shape};
 if(f.rating)filters.seller_rating_min=f.rating;
 if(f.platform.length)filters.platform=f.platform;
 if(f.only_favorite_sellers)filters.only_favorite_sellers=true;
 return structuredClone(filters);
}
function context(){
 const visible=rows.filter(r=>!r.blocked&&r.orderable!==false);
 const candidates=visible.filter(r=>textSearch(r,state.q)&&(state.page!=='fav'||state.fav.includes(r.modelKey)));
 const groups=rank(groupRows(candidates.filter(r=>matches(r,state.filters))),state.sort,state.priority,
   state.profile==='default'?data.defaults:null);
 const variants=new Map();
 for(const r of visible){
  if(!variants.has(r.variantKey))variants.set(r.variantKey,[]);
  variants.get(r.variantKey).push(r);
 }
 const compared=state.cmp.map(c=>{
  const all=variants.get(c.variant)||[];
  const options=c.filters?all.filter(r=>matches(r,c.filters,'budget')&&textSearch(r,c.q)):all;
  return options.sort((a,b)=>(a.price??Infinity)-(b.price??Infinity)||Number(b.id===c.id)-Number(a.id===c.id))[0];
 }).filter(Boolean);
 const group=groups.find(g=>g.id===state.model);
 return {state,data,rows,filterRows:candidates,groups,group,compared,esc,money,num,icon,btn,toggle,select,
  renderFilters,renderChips,renderTable,render,notice,save,applyFilters,watchButton,grade,adv,art,
  sellerAction,actions:g=>groupActions(state,g)};
}
function filterSnapshot(){
 const panels=[...out.querySelectorAll('#filters details')].map(el=>[el.id,el.open]);
 const queries=[...out.querySelectorAll('[data-filter-find]')].map(el=>[el.dataset.filterFind,el.value]);
 const positions=[...out.querySelectorAll('.facet-options')].map(el=>el.scrollTop);
 return {panels,queries,positions,top:out.querySelector('#filters')?.scrollTop||0};
}
function restoreFilters(snap){
 for(const [id,open] of snap.panels){const el=document.getElementById(id);if(el)el.open=open}
 for(const [k,value] of snap.queries){
  const f=out.querySelector('[data-filter-find="'+CSS.escape(k)+'"]');
  if(f&&value){f.value=value;filterEvent(ctx,{type:'input',target:f})}
 }
 out.querySelectorAll('.facet-options').forEach((el,i)=>el.scrollTop=snap.positions[i]||0);
 const panel=document.getElementById('filters');
 if(panel)panel.scrollTop=snap.top;
}
function render(top=false){
 if(!connected)return;
 const active=document.activeElement,keep=out.contains(active)&&!top;
 const start=keep&&active.selectionStart,end=keep&&active.selectionEnd;
 const key=keep?JSON.stringify(active.dataset):null;
 const snap=filterSnapshot();
 ctx=context();
 window.phoneFilters=searchFilters();
 const cat=state.page==='cat'||state.page==='fav';
 const title=state.page==='detail'?ctx.group?.name||'Смартфон':state.page==='cmp'?'Сравнение':state.page==='fav'?'Избранное':'Смартфоны';
 document.title=title+' · PhoneResearch';
 const content=cat?catalog(ctx):state.page==='cmp'?renderCompare(ctx):renderDetail(ctx);
 const events=list(data.events).filter(e=>e.read===false).length;
 out.innerHTML=header(state,events)+'<main id="main" tabindex="-1">'+content+'</main>';
 if(cat)restoreFilters(snap);
 const open=cat&&state.showFilters&&narrow.matches;
 document.body.classList.toggle('filter-open',open);
 if(open){
  out.querySelector('header').inert=true;
  out.querySelector('.topline').inert=true;
  out.querySelector('.columns>section').inert=true;
 }
 if(top)window.scrollTo(0,0);
 else if(keep&&key!=='{}'){
  const el=[...out.querySelectorAll('input,select,button')].find(e=>e.tagName===active.tagName&&JSON.stringify(e.dataset)===key&&
    (e.tagName!=='INPUT'||!['checkbox','radio'].includes(e.type)||e.value===active.value)&&
    (e.tagName!=='BUTTON'||!e.hasAttribute('value')||e.value===active.value));
  if(el){
   el.focus({preventScroll:true});
   if(typeof start==='number')el.setSelectionRange(start,end);
  }
 }
}
function restoreRoute(){
 const [fragment,query]=location.hash.slice(1).split('?');
 const params=new URLSearchParams(query);
 const model=fragment.startsWith('model/')?fragment.slice(6):'';
 try{state.model=decodeURIComponent(model)}catch{state.model=''}
 state.page=state.model?'detail':['cmp','fav'].includes(fragment)?fragment:'cat';
 state.detail={tab:params.get('prices')==='1'?2:0,variantKey:params.get('v')||null};
 state.showFilters=false;
}
function go(page,id,variant,prices){
 const params=new URLSearchParams();
 if(variant)params.set('v',variant);
 if(prices)params.set('prices','1');
 const dest=page==='model'?'model/'+encodeURIComponent(id)+(params.size?'?'+params:''):page;
 history.replaceState({...history.state,scroll:scrollY},'');
 history.pushState({app:true},'','#'+dest);
 restoreRoute();render(true);
}
history.scrollRestoration='manual';
window.addEventListener('popstate',e=>{
 restoreRoute();render(true);window.scrollTo(0,e.state?.scroll||0);
});
function openFilters(value){
 state.showFilters=value;
 render();
 const el=out.querySelector(value?'#filters [data-do=reset]':'[data-do=filters]');
 el?.focus({preventScroll:true});
}
function handle(event){
 const target=event.target;
 if(target.closest('[data-watch]'))return;
 if(!connected){
  if(event.type==='click'&&target.closest('[data-do=retry]'))load();
  return;
 }
 if(filterEvent(ctx,event)||compareEvent(ctx,event)||detailEvent(ctx,event))return;
 const {pick,search}=target.dataset;
 if(event.type==='input'&&search!==undefined){
  state.q=target.value;
  clearTimeout(searchTimer);
  searchTimer=setTimeout(()=>state.page==='cat'||state.page==='fav'?render():go('cat'),130);
  return;
 }
 if(event.type==='change'){
  if(pick==='profile'){choose(ctx,target.value);save(true)}
  if(pick==='sort'){state.sort=target.value;render()}
 }
 if(event.type!=='click')return;
 const el=target.closest('[data-do]');
 if(!el)return;
 const {do:action,id,variant}=el.dataset;
 if(action.startsWith('view:')){
  state.view=action.slice(5);render();save();return;
 }
 switch(action){
  case 'import-price':{
   out.querySelector('[data-watch=home]').click();
   const tab=document.querySelector('dialog[open] [data-pw="switch:import"]');
   if(tab)tab.click();
   else if(!document.querySelector('#pw-import'))notice('Форма загрузки недоступна. Проверьте подключение к сервису.');
   break;
  }
  case 'cat':case 'cmp':case 'fav':go(action);break;
  case 'back':history.state?.app?history.back():go('cat');break;
  case 'model':go('model',id,variant,el.hasAttribute('data-prices'));break;
  case 'heart':state.fav=toggleValue(state.fav,id);render();save();break;
  case 'add-compare':{
   const group=ctx.groups.find(g=>g.id===id)||ctx.group;
   if(!group)break;
   const keys=new Set(group.variants.map(r=>r.variantKey));
   const all=[...keys].every(k=>state.cmp.some(c=>c.variant===k));
   state.cmp=state.cmp.filter(c=>!keys.has(c.variant));
   if(!all)state.cmp.push(...group.variants.map(r=>({id:r.id,variant:r.variantKey,filters:state.filters,q:state.q})));
   render();save();break;
  }
  case 'uncompare':state.cmp=state.cmp.filter(x=>x.variant!==id);render();save();break;
  case 'reset':applyFilters(null);break;
  case 'filters':openFilters(true);break;
  case 'closefilters':openFilters(false);break;
  case 'save-profile':case 'manage-profile':profileDialog(ctx);break;
 }
}
for(const type of ['change','input','click'])out.addEventListener(type,handle);
out.addEventListener('error',event=>{
 const image=event.target;
 if(!image.matches?.('img[data-photo]'))return;
 const r=rows.find(row=>String(row.id)===image.dataset.photo);
 if(r)image.outerHTML=art({...r,photo_url:null,image_url:null,photos:[]});
},true);
dialog.addEventListener('click',e=>{
 const el=e.target.closest('button[data-do]');
 if(el?.dataset.do==='cancel-profile')dialog.close();
 if(el?.dataset.do==='unblock')sellerAction({sellerKey:el.dataset.id},'block').then(ok=>{if(ok)el.parentElement.remove()});
});
document.addEventListener('keydown',e=>{
 if(dialog.open||document.querySelector('dialog[open]'))return;
 if(e.key==='Escape'&&state.showFilters)openFilters(false);
 if(e.key==='/'&&!e.target.matches('input,select,textarea')){
  e.preventDefault();out.querySelector('[data-search]')?.focus();
 }
});
document.addEventListener('phones-refresh',e=>{
 if(e.detail?.items){
  setData(e.detail,'update');
 }else if(connected)request('bootstrap').then(d=>setData(d,'update')).catch(disconnected);
 else load();
});
window.addEventListener('offline',()=>disconnected());
document.addEventListener('phones-unavailable',()=>disconnected());
window.addEventListener('online',()=>{if(!connected)load()});
narrow.addEventListener('change',()=>{state.showFilters=false;render()});
for(const limit of [680,950,1240])matchMedia('(max-width:'+limit+'px)').addEventListener('change',()=>{if(state.page==='cmp')render()});
load();
