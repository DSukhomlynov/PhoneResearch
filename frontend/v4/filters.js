// Values used by profiles and saved searches are plain JSON. A match always
// belongs to one offer, including its memory, seller, condition and price.
export function clean() {
  return {budget:0, ram:[], storage:[], brand:[], version:[], seller:[], condition:'', platform:[],
    screen_min:0, screen_max:0, width_max:0, weight_max:0, battery:0, shape:'', rating:0, only_favorite_sellers:false};
}

const facets = {
  ram: 'ram_gb', storage: 'storage_gb', brand: 'brand', version: 'version',
  platform: 'platform', seller: 'sellerKey'
};
const bounds = {
  budget:['price',-1], screen_min:['screen',1], screen_max:['screen',-1],
  width_max:['width',-1], weight_max:['weight',-1], battery:['battery',1], rating:['rating',1]
};
const facetKeys=Object.keys(facets), boundKeys=Object.keys(bounds);
const conditions={new:'Новый',used:'Б/у',refurbished:'Восстановленный'};
const shapes={flat:'Плоский',micro:'Микроизгиб',flat_micro:'Плоский или микроизгиб',curved:'Изогнутый'};
const valueOf=(r,k)=>String(r[facets[k]] || '');

export function matches(row, filters, exceptKey='') {
  const f=filters;
  if (exceptKey!=='condition' && f.condition && row.condition!==f.condition) return false;
  for (const k of facetKeys) {
    if (k!==exceptKey && f[k]?.length && !f[k].includes(valueOf(row,k))) return false;
  }
  for (const k of boundKeys) {
    if (k===exceptKey || !f[k]) continue;
    const [column, direction]=bounds[k], v=row[column];
    if (!Number.isFinite(v) || v<=0 || (v-f[k])*direction<0) return false;
  }
  if (exceptKey!=='shape' && f.shape &&
      !(row.shape===f.shape || (f.shape==='flat_micro' && ['flat','micro'].includes(row.shape)))) return false;
  if (exceptKey!=='only_favorite_sellers' && f.only_favorite_sellers && !row.favoriteSeller) return false;
  return true;
}

const formatNumber=new Intl.NumberFormat('ru-RU',{maximumFractionDigits:4});
const number=x=>formatNumber.format(x);
const numeric=(a,b)=>Number(a)-Number(b);
const collator=new Intl.Collator('ru',{numeric:true,sensitivity:'base'});
const levels=(first,last,step=1)=>Array.from({length:Math.floor((last-first)/step)+1},(_,i)=>first+i*step);
const limits={
  budget:[...levels(1000,30000,1000),...levels(35000,80000,5000),90000,100000,120000,150000,200000],
  screen_min:[...levels(40,85)].map(x=>x/10),
  width_max:[...levels(60,90),95,100],
  weight_max:[...levels(120,250,5),...levels(260,350,10),400,450,500,600,700,800],
  battery:[...levels(2000,9000,500),10000,12000,15000,18000,20000,25000,30000],
  rating:[3,3.5,4,4.5,4.7,4.8,4.9,5]
};
limits.screen_max=limits.screen_min;
const units={screen_min:'″',screen_max:'″',width_max:' мм',weight_max:' г',battery:' мА·ч',rating:' из 5'};
const captions={budget:'Бюджет',condition:'Состояние',screen_min:'Экран от',screen_max:'Экран до',width_max:'Ширина до',
  weight_max:'Масса до',battery:'Батарея от',rating:'Рейтинг продавца от',shape:'Форма экрана'};
const shapeName=x=>Object.hasOwn(shapes,x)?shapes[x]:x;

function options(ctx,key) {
  const f=ctx.state.filters;
  if (key==='shape') return [['','Любая'],...Object.entries({...shapes,flat_micro:'Плоский / микроизгиб'})];
  if (key==='condition') return [['','Любое'],...Object.entries(conditions)];
  const values=new Set(limits[key]);
  if (f[key]) values.add(Number(f[key]));
  if (key!=='budget' && key!=='rating') {
    const field=bounds[key][0];
    for (const r of ctx.rows) if (Number.isFinite(r[field]) && r[field]>0) values.add(r[field]);
  }
  if (key==='screen_min' || key==='screen_max') {
    // Include both bounds for exact ranges even after loading a saved profile.
    if (f.screen_min) values.add(Number(f.screen_min));
    if (f.screen_max) values.add(Number(f.screen_max));
  }
  const choices=[...values].sort(numeric)
    .filter(x=>!(key==='screen_min' && f.screen_max && x>f.screen_max) &&
               !(key==='screen_max' && f.screen_min && x<f.screen_min))
    .map(x=>[x,key==='budget'?'До '+ctx.money(x):number(x)+units[key]]);
  const any={budget:'Любой',rating:'Любой',screen_min:'Любая',screen_max:'Любая'};
  return [[0,any[key]||'Любая'],...choices];
}

function picker(ctx,key,caption=captions[key]) {
  const {esc,icon}=ctx, val=ctx.state.filters[key] || (key==='shape'||key==='condition'?'':0);
  const items=options(ctx,key).map(([x,title])=>
    `<option value="${esc(x)}"${String(x)===String(val)?' selected':''}>${esc(title)}</option>`).join('');
  return `<label class="filter-input"><span class="${key==='budget'?'budget-label':'mini'}"${caption?'':' hidden'}>${caption}</span>
    <span class="dropdown"><select data-filter="${key}" aria-label="${captions[key]}">${items}</select>${icon('down')}</span></label>`;
}

function sellerLabels(rows) {
  const sellers=new Map(), occurrences=new Map();
  for (const r of rows) {
    if (!r.sellerKey || sellers.has(r.sellerKey)) continue;
    sellers.set(r.sellerKey,r);
    occurrences.set(r.sellerName,(occurrences.get(r.sellerName)||0)+1);
  }
  const labels=new Map();
  for (const [id,r] of sellers) {
    const includePlatform=r.platform && (!r.seller || occurrences.get(r.sellerName)>1);
    labels.set(id,r.sellerName+(includePlatform?' · '+r.platform:''));
  }
  return labels;
}

function facetLabel(ctx,k,x,sellers) {
  if (k==='condition') return Object.hasOwn(conditions,x)?conditions[x]:x;
  if (k==='seller') return (sellers||sellerLabels(ctx.rows)).get(x) || 'Продавец из профиля';
  return x;
}

function choices(ctx,k) {
  const f=ctx.state.filters, values=new Set(f[k] || []), ids=new Map();
  for (const r of ctx.rows) {
    const value=valueOf(r,k);
    if (value) values.add(value);
  }
  for (const r of ctx.filterRows||ctx.rows) {
    const value=valueOf(r,k);
    if (!value || !matches(r,f,k)) continue;
    if (!ids.has(value)) ids.set(value,new Set());
    ids.get(value).add(r.modelKey);
  }
  const sellers=k==='seller'?sellerLabels(ctx.rows):null;
  const result=[...values].map(value=>({
    value,label:facetLabel(ctx,k,value,sellers),n:ids.get(value)?.size||0,on:f[k]?.includes(value)
  }));
  return result.sort((a,b)=>k==='ram'||k==='storage'?numeric(a.value,b.value):
    collator.compare(a.label,b.label));
}

const modelCount=(ctx,n)=>ctx.num(n,['модель','модели','моделей']);
function memory(ctx,key,caption) {
  const {esc}=ctx;
  const chips=choices(ctx,key).map(({value,n,on})=>
    `<button type="button" data-filter="${key}" value="${esc(value)}" class="chip${on?' active':''}" aria-pressed="${!!on}"
      aria-label="${caption} ${esc(value)} ГБ" title="${caption} ${esc(value)} ГБ · ${modelCount(ctx,n)}">${esc(value)}</button>`);
  return `<div><span class="mini">${caption}, ГБ</span><div class="choices">${chips.join('')||'<span class="muted">Нет данных</span>'}</div></div>`;
}

function checks(ctx,key,caption) {
  const {esc}=ctx, entries=choices(ctx,key);
  if (!entries.length) return '<span class="muted">Нет данных</span>';
  const find=entries.length>6?
    `<input class="field" type="search" autocomplete="off" data-filter-find="${key}" aria-label="${caption}" placeholder="${caption}">`:'';
  const labels=entries.map(({value,label,n,on})=>
    `<label class="check"><input type="checkbox" data-filter="${key}" value="${esc(value)}"${on?' checked':''}${!n&&!on?' disabled':''}><b>${esc(label)}</b><span aria-label="${modelCount(ctx,n)}">${n}</span></label>`);
  return `<div class="facet">${find}<div class="facet-options">${labels.join('')}</div>
    <div class="muted no-matches" role="status" hidden>Совпадений нет</div></div>`;
}

export function renderFilters(ctx) {
  const {icon,state,groups}=ctx, f=state.filters;
  const section=(key,title,body,open=false)=>`<details class="fieldgroup" data-section="${key}" id="filter-${key}"${open?' open':''}>
    <summary class="expand">${title}${icon('down')}</summary><div class="filterbody">${body}</div></details>`;
  const fav=`<label class="check favorite-only"><input type="checkbox" data-filter="only_favorite_sellers"${f.only_favorite_sellers?' checked':''}>Только избранные продавцы</label>`;
  return `<div class="split filterhead"><h2>Фильтры</h2><button type="button" data-do="reset" class="link">Сбросить</button>
    <button type="button" class="onlymobile close-filters" data-do="closefilters" aria-label="Закрыть фильтры">${icon('close')}</button></div>
    <div class="fieldgroup budget">${picker(ctx,'budget')}</div>
    ${section('memory','Память',memory(ctx,'ram','ОЗУ')+memory(ctx,'storage','Накопитель'),true)}
    ${section('brand','Бренд',checks(ctx,'brand','Найти бренд'),true)}
    ${section('version','Версия телефона',checks(ctx,'version','Найти версию'))}
    ${section('condition','Состояние',picker(ctx,'condition',''))}
    ${section('body','Экран и корпус',
      '<div class="spread">'+picker(ctx,'screen_min','Экран от')+picker(ctx,'screen_max','До')+'</div>'+
      ['shape','width_max','weight_max','battery'].map(k=>picker(ctx,k)).join(''))}
    ${section('platform','Площадка',checks(ctx,'platform','Найти площадку'))}
    ${section('seller','Продавец',fav+picker(ctx,'rating')+checks(ctx,'seller','Найти продавца'))}
    <div class="wide fieldgroup profile-action">
      <button type="button" data-do="save-profile" class="link">Сохранить профиль</button>
      <button type="button" data-watch="search" class="link">${icon('bell')}Отслеживать поиск</button>
    </div>
    <button type="button" data-do="closefilters" class="cta onlymobile wide show-results">Показать ${modelCount(ctx,groups.length)}</button>`;
}

export function renderChips(ctx) {
  const {esc,icon}=ctx, f=ctx.state.filters, chips=[];
  const chip=(key,value,title)=>chips.push(`<button type="button" class="tag" data-filter-clear="${key}"
    value="${esc(value)}" aria-label="Снять фильтр ${esc(title)}">${esc(title)}${icon('close')}</button>`);
  for (const key of facetKeys) {
    const sellers=key==='seller' && f[key]?.length?sellerLabels(ctx.rows):null;
    for (const v of f[key]||[]) {
      const title=key==='ram'?'ОЗУ '+v+' ГБ':key==='storage'?'Накопитель '+v+' ГБ':facetLabel(ctx,key,v,sellers);
      chip(key,v,title);
    }
  }
  // The budget is always visible in its own selector or on the mobile filter button.
  for (const k of boundKeys) if (k!=='budget' && f[k]) chip(k,f[k],captions[k]+' '+number(f[k])+units[k]);
  if (f.shape) chip('shape',f.shape,shapeName(f.shape));
  if (f.condition) chip('condition',f.condition,facetLabel(ctx,'condition',f.condition));
  if (f.only_favorite_sellers) chip('only_favorite_sellers',1,'Избранные продавцы');
  return chips.length?'<div class="row tagline">'+chips.join('')+'</div>':'';
}

export function filterEvent(ctx,event) {
  const el=event.target.closest('[data-filter],[data-filter-clear],[data-filter-find]');
  if (!el) return false;
  const key=el.dataset.filter, clear=el.dataset.filterClear, f=ctx.state.filters;
  if (el.hasAttribute('data-filter-find')) {
    if (event.type==='input') {
      const query=el.value.trim().toLocaleLowerCase('ru');
      const box=el.closest('.facet');
      let shown=0;
      for (const label of box.querySelectorAll('.check')) {
        label.hidden=!label.querySelector('b').textContent.toLocaleLowerCase('ru').includes(query);
        if (!label.hidden) shown++;
      }
      box.querySelector('.no-matches').hidden=shown!==0;
      box.querySelector('.facet-options').scrollTop=0;
    }
    return true;
  }
  if (event.type!==(el.tagName==='BUTTON'?'click':'change')) return true;
  const x=el.value;
  if (clear) {
    ctx.applyFilters({[clear]:Array.isArray(f[clear])?f[clear].filter(v=>v!==x):clean()[clear]});
  } else if (facetKeys.includes(key)) {
    const values=new Set(f[key]);
    const add=el.type==='checkbox'?el.checked:!values.has(x);
    if (add) values.add(x);
    else values.delete(x);
    ctx.applyFilters({[key]:[...values]});
  } else if (key==='shape' || key==='condition' || key==='only_favorite_sellers') {
    ctx.applyFilters({[key]:key==='only_favorite_sellers'?el.checked:x});
  } else if (boundKeys.includes(key)) {
    ctx.applyFilters({[key]:Number(x)});
  }
  return true;
}
