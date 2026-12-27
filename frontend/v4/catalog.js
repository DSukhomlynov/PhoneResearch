import {icon,wordmark,esc,money,num,btn,select,toggle,illustration} from './ui.js';
import {memory,secondary} from './models.js';

const versionOf=r=>r.version+' · '+memory(r);
const nf=x=>x.toLocaleString('ru-RU');
function dateTime(date){
 const d=new Date(date);
 return date&&Number.isFinite(+d)?d.toLocaleString('ru-RU',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit',timeZone:'Europe/Kyiv'}):'';
}
export function art(r){
 const url=r.photo_url||r.image_url||r.photos?.[0];
 if(typeof url==='string'&&/^\/photos\/[a-zA-Z0-9_-]+\.(?:png|webp|jpe?g)$/i.test(url))return '<img data-photo="'+esc(r.id)+'" src="'+esc(url)+'" alt="'+esc(r.model)+'" loading="lazy">';
 const index=[...r.modelKey].reduce((a,x)=>(a*31+x.charCodeAt(0))%6,0);
 return '<span class="diagram" title="Иллюстрация, внешний вид модели может отличаться">'+illustration({art:index})+'<small>Иллюстрация</small></span>';
}
export function grade(r){
 const score=r.rank_score??r.score??r.overall;
 return Number.isFinite(score)?'<span class="grade" title="Общий балл из 10">'+nf(Math.round(score*10)/10)+'</span>':'<span class="grade dim" title="Недостаточно данных для общего балла">Нет оценки</span>';
}
export function adv(r){
 const info=r.highlights.slice(0,3);
 return '<div class="reasons">'+info.map(x=>{
  const alert=x===r.issue||x===r.caution||/проблем|расхожден|не работает|неполный/i.test(x);
  const calm=/нет замеров|уточнить|код /i.test(x);
  return '<div class="reason '+(alert?'alert':calm?'unknown':'')+'">'+icon(alert?'warn':calm?'dot':'check')+'<span>'+esc(x)+'</span></div>';
 }).join('')+'</div>';
}
export function watchButton(kind,r){
 const names={model:'Отслеживать модель',offer:'Отслеживать предложение',variant:'Отслеживать комплектацию'};
 return '<button class="watch-entry link" type="button" data-watch="'+kind+'" data-id="'+esc(r.id)+'" title="'+names[kind]+'" aria-label="'+esc(names[kind]+' · '+r.model)+'">'+icon('bell')+'<span>'+names[kind]+'</span></button>';
}
export function groupActions(state,g){
 const liked=state.fav.includes(g.id),inCmp=g.variants.every(r=>state.cmp.some(c=>c.variant===r.variantKey));
 const extra='data-id="'+esc(g.id)+'" ';
 return '<div class="tools">'+
 btn('add-compare',icon('compare')+(inCmp?'В сравнении':'Сравнить'),inCmp?'on':'',(inCmp?'Убрать из сравнения ':'Сравнить ')+g.name,extra+'aria-pressed="'+inCmp+'"')+
 btn('heart',icon('heart',liked)+'<span class="hidetiny">'+(liked?'В избранном':'В избранное')+'</span>',liked?'on':'',(liked?'Убрать из избранного ':'В избранное ')+g.name,extra+'aria-pressed="'+liked+'"')+
 watchButton('model',g.best)+'</div>';
}
function item(ctx,g){
 const v=g.best, attr='data-id="'+esc(g.id)+'"';
 const serious=g.rows.find(x=>x.issue)||g.rows.find(x=>x.caution);
 const picks=[v,secondary(g)].filter(Boolean);
 const count=new Set(g.rows.filter(x=>x.seller).map(x=>x.sellerKey)).size;
 const facts=[v.screen?nf(v.screen)+'″':'',v.panel||v.display_type,v.refresh_hz?v.refresh_hz+' Гц':'',v.battery?nf(v.battery)+' мА·ч':'',v.weight?nf(v.weight)+' г':''].filter(Boolean);
 const specs=facts.length?((v.reference_specs?'По модели · ':'')+facts.join(' · ')):[v.code,memory(v),v.color].filter(Boolean).join(' · ');
 const price=r=>{
  const difference=[];
  if(r!==v&&r.battery&&v.battery!==r.battery)difference.push('Батарея '+nf(r.battery)+' мА·ч');
  if(r!==v&&r.network_score!=null&&r.network_score!==v.network_score)difference.push('Связь '+nf(r.network_score)+' из 10');
  const sale=r.discount_options?.find(d=>d.price_uah>0&&d.price_uah<r.price);
  const line=r.price?'<span class="price">'+(r.price_estimated?'≈ ':'')+money(r.price)+'</span>':'<span class="pending">Цена требует проверки</span>';
  const promo=r.price&&r.regularPrice>r.price?'<s>'+money(r.regularPrice)+'</s><span class="sale">'+esc(r.discountText||'Скидка по профилю')+'</span>':
    r.price&&sale?'<span class="sale">'+money(sale.price_uah)+' · '+esc(sale.label||sale.program)+' · вне расчёта</span>':
    r.price&&r.previous_uah>r.price&&!r.foreign?'<span class="variantnote">Ранее у продавца <s>'+money(r.previous_uah)+'</s></span>':'';
  const stamp=dateTime(r.checked_at);
  const desc=[...difference,r.price?(r.foreign?(r.price_estimated?'Ввоз · оценка':'С учётом ввоза'):''):'',stamp].filter(Boolean).join(' · ');
  return btn('model','<span class="muted">'+esc(r.version)+' <span class="capacity">· '+esc(memory(r))+'</span></span>'+line+promo+(desc?'<span class="variantnote">'+esc(desc)+'</span>':''),'moneyline',g.name+' · '+versionOf(r)+' · '+money(r.price),attr+' data-variant="'+esc(r.variantKey)+'"');
 };
 const warn=serious&&serious!==v&&(serious.issue||!v.issue&&!v.caution)?'<div class="reason alert">'+icon('warn')+'<span>'+esc(serious.version+' · '+(serious.issue||serious.caution))+'</span></div>':'';
 return '<article class="panel item" data-model="'+esc(g.id)+'">'+btn('model',art(v),'picture','Открыть '+g.name,attr)+'<div class="info"><div class="row"><h2>'+btn('model',esc(g.name),'itemname','',attr)+'</h2>'+grade(v)+'</div><div class="spec">'+esc(specs)+'</div>'+warn+adv(v)+ctx.actions(g)+'</div><div class="pricebox">'+picks.map(price).join('')+btn('model',(count?num(count,['магазин','магазина','магазинов']):'Предложения')+icon('arrow'),'cta','Цены и магазины · '+g.name,attr+' data-prices')+'</div></article>';
}
export function header(state,events){
 const nav=(key,i,text,n)=>btn(key,icon(i)+'<span class="word">'+text+'</span>'+(n?'<span class="cnt">'+n+'</span>':''),state.page===key?'current':'',text+(n?' · '+n:''));
 return '<header class="topbar">'+btn('cat',wordmark,'logo','Каталог PhoneResearch')+
 '<label class="find">'+icon('search')+'<input type="search" data-search aria-label="Поиск смартфона" value="'+esc(state.q)+'" placeholder="Модель, бренд или версия" autocomplete="off"></label>'+
 '<nav class="topnav" aria-label="Разделы">'+nav('cmp','compare','Сравнение',state.cmp.length)+nav('fav','heart','Избранное',state.fav.length)+
 '<button type="button" data-watch="home" aria-label="Отслеживание и уведомления" title="Отслеживание и уведомления">'+icon('bell')+(events?'<span class="cnt">'+events+'</span>':'')+'</button></nav></header>';
}
export function catalog(ctx){
 const {state,groups,renderFilters,renderChips,renderTable}=ctx;
 if(!ctx.rows.length)return '<section class="panel empty start-catalog">'+icon('list')+
  '<h1>Каталог пока пуст</h1><p>Загрузите прайс-лист поставщика в формате CSV, JSON или XML. После проверки файла здесь появятся модели, цены и продавцы.</p>'+
  btn('import-price','Загрузить прайс-лист '+icon('arrow'),'cta')+
  '<p class="line">Требования к файлу и перечень полей доступны в форме загрузки.</p></section>';
 const n=groups.length, name=state.page==='fav'?'Избранное':'Смартфоны';
 const profiles=[['all','Все телефоны'],...state.profiles.map(p=>[p.id,p.name])];
 const sort=[['fit','По соответствию'],['low','Сначала дешевле'],['name','По названию'],['recent','Сначала новинки'],['bat','По батарее'],['small','Сначала узкие'],['light','Сначала лёгкие'],['screen','По диагонали']];
 for(const [key,t,field] of [['speed','Производительность','performance'],['runtime','Автономность','runtime'],['score','Общий балл','rank_score']]){
  if(ctx.rows.some(x=>Number.isFinite(x[field]??x.group_scores?.[field]?.score)))sort.push([key,t]);
 }
 const modes=[['list','Список'],['tiles','Сетка'],['table','Таблица']];
 const profile=select('profile','Профиль',profiles,state.profile,'profile');
 const views=modes.map(([m,t])=>toggle('view:'+m,icon(m),state.view===m,'',t)).join('');
 const tools='<div class="row chooser"><div class="row profile-choice">'+profile+btn('manage-profile',icon('settings'),'chip'+(state.dirty?' dirty':''),'Настроить профиль и скидки','title="Профиль и скидки"')+'</div>'+select('sort','Сортировка',sort,state.sort,'sort')+
 btn('filters',icon('adjust')+'Фильтры'+(state.filters.budget?' · '+money(state.filters.budget):''),'onlymobile chip','Открыть фильтры','aria-controls="filters" aria-expanded="'+state.showFilters+'"')+'<div class="tabset">'+views+'</div></div>';
 const emptyFav=state.page==='fav'&&!state.fav.length;
 const results=!n?'<div class="panel empty"><h2>'+(emptyFav?'В избранном пока пусто':'Нет подходящих моделей')+'</h2>'+btn(emptyFav?'cat':'reset',emptyFav?'Открыть каталог':'Сбросить фильтры','cta')+'</div>':
  state.view==='table'?renderTable(ctx,groups):'<div class="list '+(state.view==='tiles'?'tiles':'')+'">'+groups.map(g=>item(ctx,g)).join('')+'</div>';
 return '<div class="split topline"><div class="row"><h1>'+name+'</h1><span class="line" aria-live="polite">'+num(n,['модель','модели','моделей'])+'</span></div>'+tools+'</div>'+
 '<div class="columns"><aside class="panel filters'+(state.showFilters?' show':'')+'" id="filters" aria-label="Фильтры">'+renderFilters(ctx)+'</aside>'+
 (state.showFilters?'<button class="screen-shade" data-do="closefilters" aria-label="Закрыть фильтры"></button>':'')+
 '<section aria-label="Результаты"><div class="tags">'+renderChips(ctx)+'</div>'+results+'</section></div>';
}
