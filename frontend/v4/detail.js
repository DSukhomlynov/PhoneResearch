/* Each displayed price and characteristic belongs to a specific configuration. */
const tabs=['Обзор','Характеристики','Цены и магазины','Связь и совместимость','График цен','Обзоры и отзывы'];
const periods=[[7,'7 дней'],[30,'30 дней'],[90,'90 дней'],[180,'180 дней'],[365,'Год'],[0,'Всё время']];
const condition={new:'Новый',used:'Б/у',refurbished:'Восстановленный',like_new:'Как новый'};
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'})[c]);
const n=v=>Number(v).toLocaleString('ru-RU',{maximumFractionDigits:3});
const known=(v,u='')=>v==null||v===''?'Нет данных':(typeof v==='number'?n(v):esc(v))+u;
const yes=v=>v==null?'Нет данных':v?'Да':'Нет';
const cap=r=>!r.ram_gb&&!r.storage_gb?'Память не указана':esc((r.ram_gb||'?')+'/'+(r.storage_gb||'?')+' ГБ');
const colorKey=r=>r.color?.trim().toLowerCase()||'';
const clr=r=>r.color||'Не указан';
const sorted=rows=>[...rows].sort((a,b)=>(a.price??Infinity)-(b.price??Infinity));
const unique=(rows,key)=>{const seen=new Set();return rows.filter(r=>{const value=key(r);if(seen.has(value))return false;seen.add(value);return true})};
const by=(rows,key)=>unique(rows,key).map(x=>rows.filter(r=>key(r)===key(x)));
const btn=(cmd,html,cl='chip',on=null,desc='')=>`<button type="button" data-detail="${esc(cmd)}" class="${cl}${on?' active':''}"${on==null?'':' aria-pressed="'+!!on+'"'}${desc?' aria-label="'+esc(desc)+'"':''}>${html}</button>`;
const line=s=>`<div class="line">${s}</div>`;
const muted=s=>`<div class="muted">${s}</div>`;
const facts=arr=>`<div class="facts d-facts">${arr.map(([name,v])=>`<span class="line">${esc(name)}</span><strong>${v}</strong>`).join('')}</div>`;
const details=(title,html)=>`<details class="d-more"><summary>${title}</summary>${html}</details>`;
const fmt=new Intl.DateTimeFormat('ru-RU',{timeZone:'Europe/Kyiv',day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit'});
const date=s=>s&&Number.isFinite(Date.parse(s))?`<time datetime="${esc(s)}" title="${esc(s)}">${fmt.format(new Date(s))}</time>`:'Нет даты';
const textPrice=(ctx,r)=>r.price!=null?(r.price_estimated?'≈ ':'')+ctx.money(r.price):'Цена не подтверждена';
const risk=r=>[...new Set([r.issue,r.caution].filter(Boolean))].map(v=>`<div class="reason alert d-alert">${esc(v)}</div>`).join('');
function link(url,caption){
 try{
  const u=new URL(url);
  if(u.protocol==='https:'&&!u.username&&!u.password&&!u.port&&!/^(?:localhost|127\.|0\.|10\.|192\.168\.|172\.(?:1[6-9]|2\d|3[01])\.|\[)/i.test(u.hostname))
   return `<a class="link" href="${esc(u.href)}" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">${esc(caption||u.hostname)} ↗</a>`;
 }catch{}
 return '';
}
const swatches={rose:'de97a1',pink:'f4afc7',lilac:'bc9ace',lavender:'c4b8f1',graygreen:'8aaca3',green:'379772',navy:'27457b',blue:'699fea',white:'f8f8fa',black:'292d38',gray:'9098a4',grey:'9098a4',charcoal:'363945',violet:'8467b7',purple:'8962a2',silver:'d8dce0',titanium:'bfbab2',gold:'dec281',brown:'997461',orange:'f08d4b',yellow:'f8d457',red:'d95951',чёрн:'292d38',черн:'292d38',бел:'f8f8fa',зел:'379772',син:'27457b',голуб:'699fea',сер:'9098a4'};
function swatch(r){
 const key=Object.keys(swatches).find(v=>colorKey(r).includes(v));
 return `<span class="paint" style="background:${key?'#'+swatches[key]:'linear-gradient(135deg,transparent 45%,#aab4c3 50%,transparent 55%)'}" aria-hidden="true"></span>`;
}
function selected(ctx){
 const d=ctx.state.detail, rows=sorted(ctx.group.rows);
 const match=rows.find(r=>r.variantKey===d.variantKey)||rows[0];
 const versions=unique(rows,r=>r.versionKey);
 const choices=unique(rows.filter(r=>r.versionKey===match.versionKey),r=>r.variantKey)
   .sort((a,b)=>(a.ram_gb??Infinity)-(b.ram_gb??Infinity)||(a.storage_gb??Infinity)-(b.storage_gb??Infinity));
 const variant=rows.filter(r=>r.variantKey===match.variantKey);
 const colors=unique(variant,colorKey);
 const subset=variant.filter(r=>colorKey(r)===d.color);
 const active=subset.length?subset:variant;
 return {d,rows,versions,choices,colors,variant,active,r:active[0],color:subset.length?d.color:null};
}
function versionLabel(r,versions){
 const duplicate=versions.some(other=>other.versionKey!==r.versionKey&&other.version===r.version);
 const ordinal=versions.findIndex(x=>x.versionKey===r.versionKey)+1;
 const label=r.region==='UNKNOWN'&&duplicate?'Неизвестно':r.version;
 const hint=r.code||[r.sellerName,'№ '+ordinal].join(' ');
 return [label||'Неизвестно',duplicate&&hint].filter(Boolean).join(' · ');
}
function hero(ctx,s){
 const {r,versions,choices,colors,color,active}=s;
 const pick=(name,html)=>`<div class="pick" role="group" aria-label="${name}">${muted(name)}<div class="row">${html}</div></div>`;
 const region=versions.length>3?`<label class="dropdown"><select aria-label="Версия телефона" data-detail-version>${versions.map((v,i)=>`<option value="${i}"${v.versionKey===r.versionKey?' selected':''}>${esc(v.region==='UNKNOWN'&&!v.code?'Неизвестно · № '+(i+1):versionLabel(v,versions))}</option>`).join('')}</select>${ctx.icon('down')}</label>`:versions.map((v,i)=>btn('version:'+i,esc(versionLabel(v,versions)),'chip',r.versionKey===v.versionKey)).join('');
 const memory=choices.map((v,i)=>btn('memory:'+i,cap(v)+(/dubble/i.test(v.special_option||'')?' · Dubble':''),'chip',r.variantKey===v.variantKey)).join('');
 const palette=btn('any','Любой','chip',color===null)+colors.map((v,i)=>
  btn('color:'+i,swatch(v)+`<span>${esc(clr(v))}${muted(textPrice(ctx,v))}</span>`,'chip d-paint',color===colorKey(v),clr(v)+' · '+textPrice(ctx,v))).join('');
 const problem=risk(r)||(r.network_score==null?muted('Нет замеров связи в Украине'):'');
 const cost=r.price!=null?`<div class="price">${textPrice(ctx,r)}</div>${muted((r.foreign?(r.price_estimated?'Оценка с растаможкой':'С учётом растаможки'):'В Украине')+' · без доставки')}`:line('Цена не подтверждена')+lastPrice(ctx,r);
 return `<section class="panel detailhero">
  <div class="picture">${ctx.art(r)}</div>
  <div><div class="row"><h1>${esc(ctx.group.name)}</h1>${ctx.grade(r)}</div>
  ${problem}${pick('Версия телефона',region)}${versions.length>3&&r.region==='UNKNOWN'?muted(esc(r.sellerName)+' · '+esc(clr(r))):''}${pick('Память',memory)}${pick('Цвет',palette)}</div>
  <div class="pricebox"><div class="moneyline">${muted('Лучшая цена')}${cost}${promotion(ctx,r)}
   ${muted('Проверка · '+date(r.checked_at))}</div>
   ${btn('offers',ctx.num(active.length,['предложение','предложения','предложений'])+ctx.icon('arrow'),'cta')}
   ${ctx.actions(ctx.group)}<div class="row d-watch">${ctx.watchButton('variant',r)}</div>
  </div>
 </section>`;
}
function specs(r,full){
 const screen=[['Диагональ',known(r.screen,'″')],['Форма экрана',known(r.shapeLabel||r.shape)],['Ширина',known(r.width,' мм')],['Масса',known(r.weight,' г')],['Батарея',known(r.battery,' мА·ч')]];
 return facts(full?[['Версия',known(r.version)],['Код телефона',known(r.code)],['Процессор',known(r.processor||r.chipset)],['Матрица',known(r.display_type)],['Частота обновления',known(r.refresh_hz,' Гц')],['Камера',known(r.camera)],['Мощность зарядки',known(r.charging_w,' Вт')],['ОЗУ',known(r.ram_gb,' ГБ')],['Накопитель',known(r.storage_gb,' ГБ')],['Высота',known(r.height,' мм')],...screen,['Дата выпуска',known(r.release)],['Состояние',known(condition[r.condition])]]:screen)+
 (r.reference_specs?muted('Часть характеристик указана для модели. Совпадение с этой поставкой требует проверки.'):'');
}
function proofs(r,allow=()=>true){
 return (r.proofs||[]).filter(p=>!/^context_ims_/.test(p.key||'')&&allow(p)).map(p=>{
  const sources=(p.sources||[]).map(o=>link(o.url)||esc(o.path||'Локальный документ')).join(' · ');
  const value=p.value_text??(typeof p.value==='boolean'?yes(p.value):p.value);
  return details(esc(p.label||p.title||'Сведения')+(value!=null?' · '+known(value)+(p.unit?' '+esc(p.unit):''):''),
    muted([esc(p.scope_label),date(p.checked_at)].filter(Boolean).join(' · '))+line(esc(p.note))+muted(sources));
 }).join('');
}
function overview(ctx,r){
 const score=r.rank_score??r.score??r.overall;
 const notes=(r.warnings||[]).filter(v=>!/(водaфон|vodafone|киевстар|київстар|kyivstar|lifecell|оператор)/i.test(v));
 const groupNames={network:'Связь',runtime:'Автономность',efficiency:'Эффективность',charging:'Зарядка',display:'Экран',flicker:'Мерцание',performance:'Производительность',camera:'Камера',memory:'Память',ergonomics:'Удобство',software:'Система',price:'Цена'};
 const scores=Object.entries(r.group_scores||{}).filter(([k])=>groupNames[k]).map(([k,v])=>[groupNames[k],known(v?.score,' / 10')]);
 const missing=(r.gaps||[]).filter(g=>['03','04','06','07'].includes(g.code)).map(g=>line(esc(g.title)+' · '+esc(g.missing?.join(', ')))).join('');
 return `<div class="half"><div><h2>Главное о модели</h2>${ctx.adv({...r,highlights:r.highlights.filter(t=>t!==r.issue&&t!==r.caution&&!/^Нет замеров/.test(t))})}
 <div class="note d-gap"><strong>${r.network_score==null?'Связь требует проверки':'Связь · '+known(r.network_score,' / 10')}</strong>
 ${line(r.network_score==null?'Для этой версии нет сопоставимых измерений в Украине. Проверить приём по списку частот невозможно.':'Подробнее на вкладке «Связь и совместимость».')}</div>
 </div><div><h2>Характеристики</h2>${specs(r,false)}</div></div>
 ${details('Оценка и полнота данных',line(score==null?'Для общего балла недостаточно сведений.':'Общий балл · '+known(score,' / 10'))+(r.coverage!=null?line('Полнота оценки · '+n(100*r.coverage)+'%'):'')+facts(scores)+missing+notes.map(v=>line(esc(v))).join(''))}`;
}
function network(r){
 const m=r.detailed_measurements||{},series=m.recovery_by_origin||{};
 const phone=facts([['Версия',known(r.version)],['Код',known(r.code)],['Система',known(({changed:'Изменённая',stock:'Заводская'})[r.system])],['Сборка',known(r.firmware)],['Русский интерфейс',yes(r.full_ru)],['Google Wallet в Украине',yes(r.wallet_ua)],['Оплата на терминале',yes(r.ua_terminal)]]);
 const timing=facts(['2G','3G'].flatMap(k=>[['Из '+k+' в LTE',known(series[k]?.p90_s,' с')],['Из '+k+' в интернет',known(series[k]?.internet_p90_s,' с')]]));
 const rates=Object.entries({inbound:'Входящие звонки',outbound:'Исходящие звонки',data5:'Интернет',data180:'Передача данных 180 с'}).map(([key,label])=>{
  const stat=m.rates?.[key];
  return [label,stat?.n&&stat.rate!=null?n(stat.rate*100)+'% · '+n(stat.n)+' попыток':'Нет данных'];
 });
 return `<h2>Связь и совместимость</h2>${risk(r)}<div class="half"><div>${facts(rates)}
 <div class="minihead">Время восстановления · 90-й процентиль</div>${timing}
 ${muted('Время до регистрации в сети и до появления интернета измеряется отдельно.')}</div>
 <div class="note">${phone}${muted('Наличие NFC само по себе не подтверждает оплату.')}</div></div>
 ${proofs(r,p=>/^(lte|nr|wcdma|gsm_mhz|nfc|os_claim|stock_rom|context_(os|weak|voice|dual|nfc|play|cellular))/.test(p.key))}`;
}

function lastPrice(ctx,r){
 const value=r.price_uah>0?ctx.money(r.price_uah):r.amount>0?n(r.amount)+' '+esc(r.currency):null;
 return (value?muted((r.price_estimated?'Ориентир · ':'Последняя цена · ')+value):'')+muted(esc(r.priceNote));
}
function promotion(ctx,r){
 const active=r.price!=null&&r.regularPrice>r.price;
 const options=(r.discount_options||[]).map(opt=>line([esc(opt.label||opt.program),opt.price_uah>0?ctx.money(opt.price_uah):'',opt.applicable?'Подходит профилю':esc(opt.reason||'Не применяется'),opt.until?'до '+date(opt.until):''].filter(Boolean).join(' · '))).join('');
 const old=r.previous_uah>r.price&&r.price&&!r.foreign?muted('Ранее у продавца · <s>'+ctx.money(r.previous_uah)+'</s>'):'';
 const terms=options||esc(r.discount_terms||'');
 return (active?`<div class="d-deal"><s>${ctx.money(r.regularPrice)}</s> · ${esc(r.discountText||'Скидка')}</div>`:old)+
  (terms?details('Условия скидок',terms+link(r.discount_terms_url,'Условия у продавца')):'')+(r.cashback>0?muted('Кешбэк отдельно · '+ctx.money(r.cashback)):'');
}
function rating(r){
 const age=r.seller_since?muted('Работает с '+esc(r.seller_since)):'';
 const score=r.rating!=null?'★ '+n(r.rating)+' из 5':'Рейтинг неизвестен';
 const reviews=r.seller_reviews!=null?' · отзывов '+esc(r.seller_reviews):'';
 const negatives=Array.isArray(r.negative_reviews)?r.negative_reviews.map(v=>line(esc(typeof v==='string'?v:v.text))).join(''):line(known(r.negative_reviews));
 return muted(score+reviews)+age+(r.negative_reviews!=null?details('Негативные отзывы',negatives||'Нет'):muted('Нет данных о негативных отзывах'))+link(r.seller_rating_url,'Источник рейтинга');
}
function calculation(ctx,r){
 const raw=r.amount>0?n(r.amount)+' '+esc(r.currency):'Нет данных';
 const rows=[['Цена товара',raw]];
 if(r.foreign)rows.push(['Таможенные платежи',r.taxes_included?'Уже в цене':r.customs_uah!=null?ctx.money(r.customs_uah):'Не уточнены']);
 if(r.rate_used)rows.push(['Курс за 1 '+(r.currency||''),known(r.rate_used,' ₴')]);
 if(r.product_uah!=null)rows.push(['Товар в гривнах',ctx.money(r.product_uah)]);
 if(r.foreign&&!r.taxes_included&&r.duty_uah!=null&&r.vat_uah!=null)rows.push(['В том числе пошлина',ctx.money(r.duty_uah)],['В том числе НДС',ctx.money(r.vat_uah)]);
 if(r.rate_date)rows.push(['Дата курса',date(r.rate_date)]);
 if(r.regularPrice!=null)rows.push(['Обычная цена',ctx.money(r.regularPrice)]);
 if(r.discount_uah>0&&r.price!=null)rows.push(['Скидка',ctx.money(r.discount_uah)]);
 rows.push(['Доставка','Вне бюджета'],['Для сравнения',textPrice(ctx,r)]);
 const estimate=r.foreign&&r.price_estimated&&!r.taxes_included&&r.price!=null?
  muted('Оценка для одной личной посылки. Итог зависит от фактурной стоимости и курса на день оформления.'):'';
 return facts(rows)+estimate+(r.shipment_note?muted(esc(r.shipment_note)):'')+
  (r.price!=null?muted(esc(r.priceNote)):'')+muted(date(r.checked_at))+
  (r.last_success_note?muted(esc(r.last_success_note)+' '+date(r.last_success)):'');
}
function sellerRow(ctx,s,r){
 const index=s.rows.indexOf(r), stock=r.archived_copy?'Архивная копия':r.stale?'Нужна новая проверка':r.available===true?'В наличии':r.available===false?'Нет в наличии':'Наличие уточнить';
 const ref=link(r.url,'Открыть предложение');
 const configuration=[esc(versionLabel(r,s.versions)),cap(r),esc(r.special_option),esc(condition[r.condition]||'Состояние уточнить')].filter(Boolean).join(' · ');
 return `<article class="store d-store" data-offer="${esc(r.id)}">
 <div><strong>${esc(r.sellerName)}</strong>${muted(esc(r.platform)+' · '+stock)}${rating(r)}
 <div class="row d-seller-tools">${btn('favorite:'+index,r.favoriteSeller?'В избранном':'В избранное','link',r.favoriteSeller,r.sellerName+' · избранный продавец')}${btn('block:'+index,'Исключить','link',null,'Исключить продавца '+r.sellerName)}</div></div>
 <div>${line(configuration)}<div class="row">${swatch(r)}${esc(clr(r))}</div>${muted(r.foreign?'За рубежом':r.channel==='unknown'?'Страна продажи неизвестна':'В Украине')}${muted('Проверка · '+date(r.checked_at))}${ref}</div>
 <div class="moneyline"><strong>${textPrice(ctx,r)}</strong>${r.price==null?lastPrice(ctx,r):''}${promotion(ctx,r)}${details('Состав цены',calculation(ctx,r))}${ctx.watchButton('offer',r)}</div></article>`;
}
function shops(ctx,s){
 const {d,rows,active,variant,r,color}=s;
 const showAll=!d.narrow&&color===null;
 const visible=showAll?rows:active;
 const stores=arr=>arr.map(v=>sellerRow(ctx,s,v)).join('');
 const groups=by(visible,v=>v.variantKey).map(group=>{
  const market=v=>v.foreign?'За рубежом':v.channel==='unknown'?'Страна продажи неизвестна':'Украина';
  const head=[esc(versionLabel(group[0],s.versions)),cap(group[0]),esc(group[0].special_option)].filter(Boolean).join(' · ');
  const sections=['Украина','За рубежом','Страна продажи неизвестна'].map(label=>{
   const subset=group.filter(v=>market(v)===label);
   return subset.length?`<h3 class="minihead">${label}</h3>${stores(subset)}`:'';
  }).join('');
  return `<section class="d-gap"><h3 class="note">${head}</h3>${sections}</section>`;
 }).join('');
 return `<div class="split"><h2>Цены и магазины</h2>${btn('group',d.flat?'По версиям и странам':'Общий список по цене','link')}</div>
 <div class="split"><div class="row">${rows.length>variant.length?btn('all-configs','Все комплектации','chip',showAll)+btn('current',esc(r.version)+' · '+cap(r),'chip',!showAll):''}</div>
 ${ctx.btn('manage-profile','Банковские программы','link')}</div>
 ${muted('Цена для сравнения не включает доставку. Для импорта учитываем применимую растаможку.')}
 ${d.flat?stores(visible):groups}`;
}
function reviews(s){
 const list=s.r.model_reviews||s.r.reviews;
 const reviews=(Array.isArray(list)?list:[]).filter(v=>v?.text&&(v.url||s.r.review_url));
 const sources=proofs(s.r,p=>p.scope==='model'&&p.sources?.some(x=>['lab','review'].includes(x.kind)));
 return `<h2>Обзоры и отзывы</h2>${reviews.map(v=>`<article class="note">${line(esc(v.text))}${link(v.url||s.r.review_url,'Оригинал отзыва')}</article>`).join('')||line('Для выбранной комплектации нет проверенных отзывов о телефоне.')}
 ${sources}${link(s.r.review_url,'Обзоры и отзывы о модели')}${muted('Отзывы о продавцах собраны на вкладке «Цены и магазины».')}`;
}

const dayFmt=new Intl.DateTimeFormat('sv-SE',{timeZone:'Europe/Kyiv',year:'numeric',month:'2-digit',day:'2-digit'});
const day=s=>Number.isFinite(Date.parse(s))?dayFmt.format(new Date(s)):'';
const stamp=s=>s.split('-').reverse().join('.');
const inks=['var(--blue)','var(--good)','#b55017','#8248c7','#ab3877','#887000','#458597'];
// Aggregate observations only within the chosen configuration. Never substitute today's rate.
export function priceSeries(rows,keys=[],period=0,today=day(new Date().toISOString())){
 const limit=Date.parse(today)-(period-1)*86400000;
 const labels=['Украина','За рубежом',...keys.map(k=>rows.find(r=>r.sellerKey===k)?.sellerName||'')];
 const tracks=labels.map((label,i)=>({label,ink:inks[i%inks.length],values:new Map()}));
 const days=new Set();
 for(const row of rows){
  for(const h of row.history||[]){
   const t=day(h.time);
   if(!t||t>today||period&&Date.parse(t)<limit||h.available===false||h.archived_copy||h.stale||h.status&&h.status!=='ok')continue;
   if(['ram_gb','storage_gb','version_id','color','condition'].some(k=>h[k]!=null&&row[k]!=null&&h[k]!==row[k]))continue;
   const price=h.price;
   const foreign=h.channel?h.channel==='import':row.foreign;
   if(!Number.isFinite(price)||price<=0||(h.channel||row.channel)==='unknown')continue;
   days.add(t);
   const index=keys.indexOf(h.seller_key||row.sellerKey);
   for(const i of [foreign?1:0,...(index<0?[]:[2+index])]){
    const map=tracks[i].values;
    map.set(t,Math.min(price,map.get(t)??Infinity));
   }
  }
 }
 return {days:[...days].sort(),tracks};
}
function plot(ctx,days,tracks){
 if(!days.length)return `<div class="note d-gap">За выбранный период нет подтверждённых цен для этой комплектации.</div>`;
 const labels=days.map(Date.parse),first=labels[0],last=labels.at(-1);
 const prices=tracks.flatMap(t=>[...t.values.values()]);
 const top=Math.max(...prices),bot=Math.min(...prices),pad=Math.max((top-bot)*.15,top*.015,1);
 const min=Math.max(0,bot-pad),max=top+pad;
 const W=Math.max(156,Math.min(940,(globalThis.innerWidth||980)-157));
 const x=t=>last===first?W/2:(Date.parse(t)-first)/(last-first)*W,y=p=>16+146*(max-p)/(max-min);
 let content=[max,(max+min)/2,min].map(v=>`<path d="M0 ${y(v)}h${W}" stroke="var(--rule)"/><text x="-9" y="${y(v)+4}" text-anchor="end">${ctx.money(Math.round(v))}</text>`).join('');
 tracks.forEach(({values,label,ink},j)=>{
  const pts=days.filter(d=>values.has(d));
  const vertices=pts.map((p,i)=>(i&&Date.parse(p)-Date.parse(pts[i-1])===86400000?'L':'M')+x(p)+' '+y(values.get(p))).join(' ');
  if(!vertices)return;
  content+=`<g stroke="${ink}" fill="none"><path d="${vertices}" stroke-width="2.4" stroke-linejoin="round"${j>1?' stroke-dasharray="6 4"':''}/>`+
  pts.map(d=>`<circle cx="${x(d)}" cy="${y(values.get(d))}" r="${j>1?5:3}" fill="${j>1?'none':ink}" stroke-width="1.8"><title>${esc(label)} · ${stamp(d)} · ${ctx.money(values.get(d))}</title></circle>`).join('')+'</g>';
 });
 content+=days.length===1?`<text x="${W/2}" y="187" text-anchor="middle">${stamp(days[0])}</text>`:`<text y="187">${stamp(days[0])}</text><text x="${W}" y="187" text-anchor="end">${stamp(days.at(-1))}</text>`;
 return `<svg class="chart" role="img" aria-label="Дневные минимумы в гривнах" viewBox="-78 0 ${W+90} 201" font-size="11" fill="var(--sub)">${content}</svg>`;
}
function chart(ctx,s){
 const period=s.d.period??30;
 const shops=unique(s.active,r=>r.sellerKey), keys=shops.filter(r=>s.d.graph?.includes(r.sellerKey)).map(r=>r.sellerKey);
 const {days,tracks}=priceSeries(s.active,keys,period);
 const price=(track,t)=>track.values.has(t)?ctx.money(track.values.get(t)):'—';
 const table=days.length?details('Дневные минимумы в гривнах',`<div class="tablewrap"><table><thead><tr><th>Дата</th>${tracks.map(t=>'<th>'+esc(t.label)+'</th>').join('')}</tr></thead><tbody>${[...days].reverse().map(t=>`<tr><td>${stamp(t)}</td>${tracks.map(track=>'<td>'+price(track,t)+'</td>').join('')}</tr>`).join('')}</tbody></table></div>`):'';
 return `<div class="split"><h2>История цен</h2><label class="dropdown"><select aria-label="Период графика" data-detail-period>${periods.map(([p,label])=>`<option value="${p}"${period===p?' selected':''}>${label}</option>`).join('')}</select>${ctx.icon('down')}</label></div>
 ${muted('Минимальная цена за день по Киеву. Для импорта учтена растаможка. Доставка исключена.')}
 <div class="row d-gap">${tracks.map(t=>`<span class="line" style="color:${t.ink}">● ${esc(t.label)} · ${t.values.size?price(t,days.at(-1)):'Нет данных'}</span>`).join('')}</div>
 ${plot(ctx,days,tracks)}${days.length===1?muted('Есть данные только за один день. Для динамики нужны другие даты.') : ''}
 <h3 class="minihead">Добавить магазин</h3><div class="row">${shops.map((r,i)=>btn('graph:'+i,esc(r.sellerName),'chip',keys.includes(r.sellerKey))).join('')}</div>${table}`;
}
export function renderDetail(ctx){
 const back=ctx.btn('back',ctx.icon('back')+'К списку','prev');
 if(!ctx.group?.rows.length)return back+'<section class="panel empty"><h2>Нет подходящих предложений</h2>'+ctx.btn('reset','Сбросить фильтры','cta')+'</section>';
 const s=selected(ctx),tab=s.d.tab||0;
 const view=[()=>overview(ctx,s.r),()=>'<h2>Характеристики</h2>'+specs(s.r,true)+proofs(s.r),()=>shops(ctx,s),()=>network(s.r),()=>chart(ctx,s),()=>reviews(s)];
 return back+hero(ctx,s)+`<div class="tabs d-tabs">${tabs.map((label,i)=>btn('tab:'+i,label,i===tab?'selected':'',i===tab)).join('')}</div><section class="panel content d-content">${(view[tab]||view[0])()}</section>`;
}
export function detailEvent(ctx,event){
 const el=event.target.closest('[data-detail],[data-detail-period],[data-detail-version]');
 if(!el||!ctx.group?.rows.length)return false;
 const s=selected(ctx),d=s.d;
 if(event.type==='change'&&el.hasAttribute('data-detail-period')){
  d.period=Number(el.value);ctx.render();document.querySelector('[data-detail-period]')?.focus({preventScroll:true});return true;
 }
 const selectVersion=event.type==='change'&&el.hasAttribute('data-detail-version');
 if(!selectVersion&&(event.type!=='click'||!el.dataset.detail))return false;
 const [key,v]=selectVersion?['version',el.value]:el.dataset.detail.split(':'),i=Number(v);
 function choose(row){Object.assign(d,{variantKey:row.variantKey,color:null,narrow:true,graph:[]})}
 switch(key){
  case 'version':{
   const version=s.versions[i];
   choose(s.rows.find(r=>r.versionKey===version.versionKey&&r.ram_gb===s.r.ram_gb&&r.storage_gb===s.r.storage_gb)||version);
   break;
  }
  case 'memory':choose(s.choices[i]);break;
  case 'color':d.color=colorKey(s.colors[i]);d.variantKey=s.r.variantKey;d.narrow=true;break;
  case 'any':d.color=null;d.narrow=true;break;
  case 'all-configs':d.narrow=false;d.color=null;break;
  case 'current':d.narrow=true;break;
  case 'offers':d.narrow=true;d.tab=2;break;
  case 'tab':d.tab=i;break;
  case 'group':d.flat=!d.flat;break;
  case 'graph':{
   const k=unique(s.active,r=>r.sellerKey)[i].sellerKey;
   d.graph=d.graph?.includes(k)?d.graph.filter(x=>x!==k):[...(d.graph||[]),k];
   break;
  }
  case 'favorite':case 'block':ctx.sellerAction(s.rows[i],key);return true;
  default:return false;
 }
 ctx.render();
 const focus=key==='offers'?'tab:2':el.dataset.detail;
 const now=selectVersion?document.querySelector('[data-detail-version]'):document.querySelector('[data-detail="'+focus+'"]');
 now?.focus({preventScroll:true});
 if(key==='offers')now?.closest('.tabs').scrollIntoView({block:'start'});
 return true;
}
