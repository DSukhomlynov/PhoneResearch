// Цены, ввозные платежи, срок действия и применимость скидок определяет сервис.
const regions={UA:'Украина',EU:'Европа',CN:'Китай',GLOBAL:'Global',US:'США',IN:'Индия',JP:'Япония',KR:'Корея',UK:'Великобритания',TW:'Тайвань',HK:'Гонконг',UNKNOWN:'Версия неизвестна'};
const shapes={flat:'Плоский',micro:'Микроизгиб',curved:'Изогнутый'};
const norm=x=>String(x??'').toLowerCase().trim().replace(/\s+/g,' ');
const positive=n=>Number.isFinite(n)&&n>0?n:null;
const publicRisk=x=>String(x||'').replace(/(?:для\s+|в\s+сети\s+)?(?:vodafone(?: ua)?|водафон|ки[еї]встар|kyivstar|lifecell|лайфселл?|оператор(?:а|е|ы|ов)?)\s*[·:–—-]?\s*/gi,'').trim();
export const asPrice=row=>row.price??Infinity;
export const memory=r=>[r.ram_gb||'?',r.storage_gb||'?'].join('/')+' ГБ';
export const textSearch=(row,q)=>norm(q).split(/\s+/).every(word=>row.words.includes(word));
export const regionLabel=k=>regions[k]||k;
function shapeKey(x){
 const s=norm(x);
 if(!s)return '';
 if(/микро|micro/.test(s))return 'micro';
 if(/изогн|curved|с изгиб/.test(s))return 'curved';
 if(/плоск|flat/.test(s))return 'flat';
 return '';
}
function normalize(raw,history,settings,modelIds){
 const r={...raw};
 r.model=String(r.model||r.title||'Модель не указана');
 r.modelKey=String(r.model_id||modelIds.get(norm(r.model))||norm(r.model)||r.id);
 r.brand=String(r.brand||r.model.split(' ')[0]);
 r.region=String((Object.hasOwn(r,'region')?r.region:r.market)||'UNKNOWN').toUpperCase();
 r.version=regionLabel(r.region);
 const code=r.version_id||r.code||(r.region==='UNKNOWN'?r.part_number||r.id:'');
 r.versionKey=JSON.stringify([r.modelKey,r.region,code]);
 const option=norm(r.special_option).replace(/^\d+\s*gb\s*\+\s*\d+\s*(gb|tb)\s*/,'');
 r.variantKey=JSON.stringify([r.versionKey,r.ram_gb??null,r.storage_gb??null,option||null]);
 r.sellerKey=r.seller_key||norm([r.platform,r.seller].join('::'));
 r.sellerName=r.seller||'Продавец не указан';
 r.favoriteSeller=!!r.seller_favorite||settings.favorite_sellers?.includes(r.sellerKey)||false;
 r.blocked=!!r.seller_blocked||settings.blocked_sellers?.includes(r.sellerKey)||false;
 r.rating=Number.isFinite(r.seller_rating)?r.seller_rating:null;
 r.foreign=r.channel==='import'||r.import_offer===true;
 r.price=r.eligible===true&&!r.blocked&&r.available!==false&&r.orderable!==false&&!r.stale?positive(r.price_uah):null;
 r.regularPrice=positive(r.regular_total_uah??r.regular_uah);
 r.discountText=r.discount_label||r.discount_options?.find(d=>d.applicable)?.label||'';
 r.cashback=r.cashback_uah??r.cashback??null;
 r.priceNote=r.price_reason||(!r.price?(r.stale?'Нужно обновить цену':r.available===false?'Нет в наличии':r.orderable===false?'Нет доставки в Украину':'Нужно проверить условия'):'');
 r.shape=shapeKey(r.shape);
 r.shapeLabel=shapes[r.shape]||'';
 r.issue=r.signal_issue?(typeof r.signal_issue==='string'?r.signal_issue:'Подтверждены проблемы со связью'):'';
 r.issue=publicRisk(r.issue)||(r.signal_issue?'Подтверждены проблемы со связью':'');
 r.caution=publicRisk(r.band_advisory||r.warnings?.find(x=>typeof x==='string'&&/\bB\d+|LTE|4G/.test(x)));
 r.highlights=[];
 if(r.issue)r.highlights.push(r.issue);
 if(r.caution)r.highlights.push(r.caution);
 if(r.network_score==null&&!r.issue&&!r.caution)r.highlights.push('Нет замеров связи');
 if(r.conflict)r.highlights.push('Расхождение в характеристиках');
 else if(r.full_ru===false)r.highlights.push('Неполный русский интерфейс');
 else if(r.wallet_ua===false)r.highlights.push('Оплата в Украине не работает');
 else if(r.exact||r.version_id)r.highlights.push('Версия подтверждена');
 else if(!r.market&&!r.version_id&&r.region==='UNKNOWN')r.highlights.push('Нужно уточнить версию');
 else if(r.code)r.highlights.push('Код '+r.code);
 if(r.battery>=6000&&!r.reference_specs)r.highlights.push('Ёмкая батарея');
 if(r.width&&r.width<=72&&!r.reference_specs)r.highlights.push('Узкий корпус до 72 мм');
 r.history=(history.get(r.id)||raw.history||[]).map(p=>({...p,price:p.available===false||p.stale?null:positive(p.price_uah)})).sort((a,b)=>Date.parse(a.time)-Date.parse(b.time));
 r.words=norm([r.brand,r.model,r.version,r.region,r.code,r.part_number,r.external_id,r.sellerName,r.platform,r.title,r.color,memory(r),r.public_codes].join(' '));
 return r;
}
export function prepare(data){
 const history=new Map(), ids=new Map();
 for(const h of data.history||[]){
  if(!history.has(h.id))history.set(h.id,[]);
  history.get(h.id).push(h);
 }
 for(const r of data.items)if(r.model_id&&r.model){
  const name=norm(r.model);
  if(!ids.has(name))ids.set(name,r.model_id);
  else if(ids.get(name)!==r.model_id)ids.set(name,null);
 }
 return data.items.map(x=>normalize(x,history,data.settings||{},ids));
}
export function secondary(g){
 const a=g.best;
 const choices=g.variants.filter(r=>r.versionKey!==a.versionKey&&
   (r.region!=='UNKNOWN'||r.region!==a.region||r.code&&r.code!==a.code));
 return choices.find(r=>r.battery&&a.battery&&r.battery!==a.battery||
   r.issue!==a.issue||r.caution!==a.caution||
   r.network_score!=null&&a.network_score!=null&&r.network_score!==a.network_score)||
   choices.find(r=>r.price!=null);
}
export function groupRows(rows){
 const map=new Map();
 for(const r of rows){
  if(!map.has(r.modelKey))map.set(r.modelKey,[]);
  map.get(r.modelKey).push(r);
 }
 return [...map].map(([id,entries])=>{
  entries.sort((a,b)=>asPrice(a)-asPrice(b)||Number(!!a.stale)-Number(!!b.stale)||String(a.id).localeCompare(String(b.id)));
  const first=new Map();
  for(const r of entries)if(!first.has(r.variantKey))first.set(r.variantKey,r);
  const best=entries[0];
  return {id,name:best.model,rows:entries,best,variants:[...first.values()]};
 });
}
function compareNumbers(a,b,desc=false){
 if(a==null||b==null)return Number(a==null)-Number(b==null);
 return desc?b-a:a-b;
}
function confidence(r){
 if(r.conflict||r.conflict_fields?.length)return 0;
 if(r.region!=='UNKNOWN'&&(r.version_id||r.exact))return 3;
 if(r.region!=='UNKNOWN'&&r.code)return 2;
 return r.code||r.region!=='UNKNOWN'?1:0;
}
function preference(r,p){
 if(!p)return 0;
 const fits=pair=>Array.isArray(pair)&&r.ram_gb>=pair[0]&&r.storage_gb>=pair[1];
 const memory=fits(p.preferred_memory)?2:fits(p.alternate_memory)?1:0;
 const shape=p.preferred_shape?(r.shape==='flat'?2:r.shape==='micro'?1:0):0;
 return 10*memory+2*shape+Number(!!p.preferred_battery&&r.battery>=p.preferred_battery);
}
export function rank(groups,sort,priority,personal){
 const field={low:'price',bat:'battery',small:'width',light:'weight',screen:'screen',speed:'performance',runtime:'runtime',score:'rank_score'}[sort];
 const read=r=>r[field]??r.group_scores?.[field]?.score;
 return groups.sort((x,y)=>{
  const a=x.best,b=y.best;
  const byName=()=>x.name.localeCompare(y.name,'ru');
  if(sort==='name')return byName();
  if(sort==='recent')return String(b.release||'').localeCompare(String(a.release||''))||byName();
  if(field)return compareNumbers(read(a),read(b),!['low','small','light'].includes(sort))||asPrice(a)-asPrice(b)||byName();
  return Number(a.price==null)-Number(b.price==null)||
    Number(x.rows.some(r=>r.issue))-Number(y.rows.some(r=>r.issue))||
    compareNumbers(a.network_score,b.network_score,true)||
    Number(!!b.fully_verified)-Number(!!a.fully_verified)||
    confidence(b)-confidence(a)||
    Number(b.available===true&&b.orderable===true)-Number(a.available===true&&a.orderable===true)||
    Number(!!a.price_estimated)-Number(!!b.price_estimated)||
    preference(b,personal)-preference(a,personal)||
    (priority==='battery'?compareNumbers(a.battery,b.battery,true):priority==='compact'?compareNumbers(a.width,b.width):0)||
    compareNumbers(a.rank_score,b.rank_score,true)||asPrice(a)-asPrice(b)||byName();
 });
}
