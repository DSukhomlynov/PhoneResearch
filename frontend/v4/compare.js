import {secondary} from './models.js';
// Общие характеристики каталога и сравнения. Значение null не равно нулю.
const presets = {
  main: ['Основное', ['score','memory','screen','battery']],
  performance: ['Производительность', ['soc','memory','ramType','storageType','performance','bench']],
  display: ['Экран', ['screen','panel','resolution','hz','shape','brightness']],
  battery: ['Автономность', ['battery','wired','wireless','runtime','charging']],
  network: ['Связь', ['region','code','quality','network','lte','recovery','internet']]
};
const present = value => value!==null && value!==undefined && value!=='';
const formatN = new Intl.NumberFormat('ru-RU',{maximumFractionDigits:3});
const readable = v => typeof v==='number' ? formatN.format(v) :
  typeof v==='boolean' ? (v?'Да':'Нет') : Array.isArray(v) ? v.join(', ') : String(v);
const memory = r => !present(r.ram_gb)&&!present(r.storage_gb) ? null :
  `${r.ram_gb??'?'}/${r.storage_gb??'?'} ГБ`;
const score = r => r.rank_score ?? r.score ?? r.overall;
function issue(r){
  // Предупреждение относится к версии телефона. Разбивка по сетям в сравнении не нужна.
  const text = r.issue || r.caution;
  if(!text) return '';
  const clean = String(text).replace(/(?:у\s+|для\s+|в\s+сети\s+)?(?:vodafone(?:\s+ua)?|водафон|kyivstar|киевстар|київстар|lifecell|лайфселл?|оператор(?:а|е|ы|ов)?)/giu,'')
    .replace(/\s+/g,' ').replace(/^[ ·,:–—-]+|[ ·,:–—-]+$/g,'').trim();
  return clean || (r.issue?'Подтверждены проблемы со связью':'Уточните совместимость в Украине');
}
const fields = (group, rows) => rows.map(([id,name,get,unit='',dir=0,win='',proof])=>
  ({group,id,name,get:typeof get==='string'?r=>r[get]:get,unit,dir,win,proof}));

const metrics = [
 ...fields('Версия и цена',[
   ['region','Версия',r=>r.version],['code','Код версии','code'],
   ['memory','Память',memory],['color','Цвет','color'],
   ['condition','Состояние',r=>({new:'Новый',used:'Б/у',refurbished:'Восстановлен',like_new:'Как новый'})[r.condition]],
   ['release','Дата выпуска','release'],['price','Цена','price','₴',-1,'Дешевле'],
   ['shop','Продавец','sellerName'],['date','Цена проверена',r=>r.checked_at&&Number.isFinite(Date.parse(r.checked_at)) ?
       new Date(r.checked_at).toLocaleString('ru-RU',{day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit',timeZone:'Europe/Kyiv'}):null],
   ['score','Оценка',score,'',1,'Выше общая оценка']
 ]),
 ...fields('Связь в Украине',[
   ['quality','О связи',r=>issue(r)||(!present(r.network_score)?'Нет замеров':null)],
   ['network','Оценка связи','network_score','из 10',1,'Выше оценка связи'],
   ['lte','Диапазоны LTE',r=>r.lte_bands??r.bands],
   ['recovery','Возврат в LTE','recovery_p90_s','с',-1,'Быстрее возврат в LTE'],
   ['internet','Возврат интернета','internet_p90_s','с',-1,'Быстрее возврат интернета']
 ]),
 ...fields('Экран и корпус',[
   ['screen','Диагональ','screen','″',0,'','ergonomics.diagonal_in'],
   ['panel','Матрица',r=>r.panel??r.display_type,'',0,'','panel'],
   ['resolution','Разрешение',r=>r.resolution??r.display_resolution,'',0,'','display_resolution'],
   ['hz','Частота',r=>r.hz??r.refresh_hz,'Гц',1,'Выше частота экрана','display.hz'],
   ['shape','Форма экрана',r=>r.shapeLabel||r.shape],
   ['brightness','Яркость','brightness_nits','нит',1,'Ярче экран'],
   ['width','Ширина','width','мм',-1,'Уже корпус','ergonomics.width_mm'],
   ['height','Высота','height','мм',0,'','ergonomics.height_mm'],
   ['thickness','Толщина',r=>r.thickness_mm??r.thickness,'мм',-1,'Тоньше корпус','ergonomics.thickness_mm'],
   ['weight','Масса','weight','г',-1,'Легче','ergonomics.mass_g']
 ]),
 ...fields('Автономность',[
   ['battery','Батарея','battery','мА·ч',1,'Больше ёмкость батареи','battery_mah'],
   ['rated','Номинальная ёмкость','rated_capacity_mah','мА·ч',0,'','rated_capacity_mah'],
   ['wired','Зарядка по кабелю','wired_w','Вт',1,'Мощнее зарядка','wired_w'],
   ['wireless','Беспроводная зарядка','wireless_w','Вт',0,'','wireless_w'],
   ['runtime','Автономность',r=>r.runtime??r.group_scores?.runtime?.score,'из 10',1,'Выше оценка автономности'],
   ['charging','Полная зарядка','to100_min','мин',-1,'Быстрее заряжается']
 ]),
 ...fields('Производительность',[
   ['soc','Процессор',r=>r.soc??r.chipset,'',0,'','soc'],
   ['ramType','Тип ОЗУ','ram_type','',0,'','ram_type'],
   ['storageType','Тип накопителя','storage_type','',0,'','storage_type'],
   ['performance','Быстродействие',r=>r.performance??r.group_scores?.performance?.score,'из 10',1,'Выше оценка быстродействия'],
   ['bench','AnTuTu','antutu'],['ram','ОЗУ','ram_gb','ГБ',1,'Больше ОЗУ'],
   ['storage','Накопитель','storage_gb','ГБ',1,'Больше памяти']
 ]),
 ...fields('Камеры и система',[
   ['mainCamera','Основная камера','main_mp','Мп',0,'','main_mp'],
   ['frontCamera','Фронтальная камера','front_mp','Мп',0,'','front_mp'],
   ['ois','Оптическая стабилизация','ois','',0,'','camera.ois'],
   ['system','Система',r=>({stock:'Заводская',changed:'Изменённая'})[r.system]],
   ['firmware','Прошивка','firmware'],['rus','Полный русский интерфейс','full_ru'],
   ['wallet','Google Wallet в Украине','wallet_ua']
 ])
];
const byId = new Map(metrics.map(m=>[m.id,m]));
const editable = metrics.filter(m=>m.id!=='price');
const sections = [...new Set(metrics.map(m=>m.group))];

function measure(row,m){
  const proof = m.proof && row.proofs?.find(p=>p.scope==='version' && p.key===m.proof && present(p.value));
  const val = m.get(row) ?? proof?.value;
  if(!present(val) || (typeof val==='object' && (!Array.isArray(val)||!val.length))) return {text:''};
  const ref = !proof && (row.reference_specs||row.fact_scope==='candidate'||row.exact===false) &&
    (m.proof||m.id==='shape'||m.id==='lte');
  const unit = !m.unit ? '' : m.unit==='″' ? '″' : ' '+m.unit;
  return {text:readable(val)+unit,ref,num:!ref&&typeof val==='number'?val:null};
}
function valueHtml(ctx,row,m,v){
  if(m.id==='score') return ctx.grade(row);
  if(!v.text) return '<span class="cm-unknown" aria-label="Нет данных">—</span>';
  const text=ctx.esc(v.text);
  return (m.id==='quality'&&issue(row)?`<span class="no">${text}</span>`:text)+
    (v.ref?'<div class="cm-ref">Справочно</div>':'');
}

function modelLink(ctx,r,html,css='link',title=''){
  return ctx.btn('model',html,css,title,
    `data-id="${ctx.esc(r.modelKey)}" data-variant="${ctx.esc(r.variantKey)}"`);
}
function warning(ctx,r){
  const message = issue(r);
  return message?`<div class="cm-note no">${ctx.esc(message)}</div>`:'';
}
function promotion(ctx,r){
  if(!present(r.price)) return '';
  const option=r.discount_options?.find(d=>d.price_uah>0&&d.price_uah<r.price);
  if(r.regularPrice>r.price) return `<div class="cm-note"><s>${ctx.esc(ctx.money(r.regularPrice))}</s> · ${ctx.esc(r.discountText||'Скидка по профилю')}</div>`;
  if(option) return `<div class="cm-note">${ctx.esc(ctx.money(option.price_uah))} · ${ctx.esc(option.label||option.program||'При выполнении условий')}</div>`;
  return '';
}
function tablePrices(ctx,g){
  const r=g.best;
  const other=secondary(g);
  const price=x=>{
    const label=other?[x.version,memory(x)].filter(Boolean).join(' · '):'';
    const diff=other && x!==r && x.battery && x.battery!==r.battery?readable(x.battery)+' мА·ч':'';
    return `<div class="cm-price-row">${label?`<div class="muted">${ctx.esc(label)}</div>`:''}
       ${present(x.price)?modelLink(ctx,x,(x.price_estimated?'≈ ':'')+ctx.esc(ctx.money(x.price))):'<span class="muted">Нет цены</span>'}
       ${diff?`<div class="muted">${ctx.esc(diff)}</div>`:''}${promotion(ctx,x)}</div>`;
  };
  return price(r)+(other?price(other):'');
}

function columnSets(ctx){
  const table = ctx.state.table??={};
  const custom = Array.isArray(table.custom)?table.custom.filter(c=>
    typeof c?.name==='string'&&Array.isArray(c.keys)).map(c=>({
      name:c.name,keys:[...new Set(c.keys.filter(id=>byId.has(id)&&id!=='price'))]
    })): [];
  const sets = [...Object.entries(presets).map(([id,[name,keys]])=>({id,name,keys})),
    ...custom.map((s,i)=>({...s,id:'user'+i,index:i}))];
  return {custom,sets,current:sets.find(s=>s.id===table.active)||sets[0]};
}

function editor(ctx,edit){
  const {esc,btn}=ctx;
  const item = (id,i)=>{
    const {name}=byId.get(id);
    const shift=(step,label,sym)=>btn('cm-shift',sym,'',name+' · '+label,
      `data-key="${id}" data-step="${step}" ${i+step<0||i+step>=edit.keys.length?'disabled':''}`);
    return `<li><label class="check"><input data-cm="column" type="checkbox" checked value="${id}">${name}</label>
      ${shift(-1,'влево','←')}${shift(1,'вправо','→')}</li>`;
  };
  return `<div class="cm-edit">
    <p class="cm-group">Порядок столбцов</p>
    <p class="muted">Модель и цена видны всегда. Снимите отметку, чтобы скрыть столбец.</p>
    <ol class="cm-order">${edit.keys.map(item).join('')}</ol>
    <p class="cm-group">Добавить столбец</p>
    <div class="choices">${editable.filter(m=>!edit.keys.includes(m.id)).map(m=>
      btn('cm-add',m.name,'chip','Добавить · '+m.name,`data-key="${m.id}"`)).join('')||'<span class="muted">Все столбцы выбраны</span>'}</div>
    <div class="row"><input type="text" data-cm="name" maxlength="48" placeholder="Название набора" aria-label="Название набора" value="${esc(edit.name)}">
      ${btn('cm-save','Сохранить набор','cta')}${btn('cm-edit','Отмена','link')}</div>
    <div role="status" class="cm-error">${esc(edit.error||'')}</div>
  </div>`;
}

export function renderTable(ctx,groups){
  const {sets,current}=columnSets(ctx);
  const {ui}=ctx.state;
  const edit=ui.cmEdit;
  const keys=edit?.keys||current.keys;
  const {esc,btn,select}=ctx;
  const renderRow=g=>{
    const r=g.best;
    const name=esc(g.name);
    const serious=g.rows.find(row=>row.issue)||g.rows.find(row=>row.caution);
    const risk=serious&&serious!==r?`<div class="cm-note no">${esc(serious.version+' · '+issue(serious))}</div>`:warning(ctx,r);
    const val=tablePrices(ctx,g);
    const label=`<div class="cm-name">${modelLink(ctx,r,ctx.art(r),'picture','Открыть '+g.name)}
      <div>${modelLink(ctx,r,name)}<div class="muted">${esc(r.version||'Версия не определена')}</div></div>
      </div><div class="cm-phone-price">${val}</div>${risk}${ctx.actions(g)}`;
    return `<tr><th scope="row" class="cm-label">${label}</th>${keys.map(key=>{
      const m=byId.get(key);
      return `<td class="cm-cell">${valueHtml(ctx,r,m,measure(r,m))}</td>`;
    }).join('')}<td class="cm-fixed-price">${val}</td></tr>`;
  };
  return `<div class="panel cm-panel">
    <div class="extra cm-head">${select('columnSet','Набор столбцов',sets.map(s=>[s.id,s.name]),current.id)}
      ${btn('cm-edit',edit?'Закрыть':'Выбрать столбцы','link','','aria-expanded="'+!!edit+'"')}
      ${current.index!=null&&!edit?btn('cm-delete','Удалить набор','link'):''}</div>
    ${edit?editor(ctx,edit):''}
    <div class="tablewrap" tabindex="0" role="region" aria-label="Таблица моделей">
      <table class="cm-catalog"><thead><tr><th class="cm-label" scope="col">Модель</th>
      ${keys.map(k=>`<th class="cm-cell" scope="col">${byId.get(k).name}</th>`).join('')}
      <th class="cm-fixed-price" scope="col">Цена</th></tr></thead>
      <tbody>${groups.map(renderRow).join('')}</tbody></table>
    </div></div>`;
}

const pageSize=()=>window.innerWidth<=680?2:window.innerWidth<=950?3:window.innerWidth<=1240?4:5;
function compareMetric(m,rows) {
  const values=rows.map(r=>measure(r,m));
  const diff=new Set(values.map(v=>v.text)).size>1;
  const allNumeric=m.dir && diff && values.every(v=>Number.isFinite(v.num));
  const best=allNumeric?Math.max(...values.map(v=>v.num*m.dir)):null;
  return {m,values,diff,best,winning:i=>best!==null&&values[i].num*m.dir===best};
}

export function renderCompare(ctx){
  const {btn,icon,compared:rows,esc}=ctx;
  const {ui}=ctx.state;
  const total=rows.length;
  const only=ui.cmOnly&&total>1;
  const title=btn('back',icon('back')+'К каталогу','prev');
  if(!total) return title+'<h1 class="topline">Сравнение</h1><div class="panel empty"><h2>Добавьте телефоны из каталога</h2>'+
    btn('back','Выбрать телефоны','cta')+'</div>';
  const count=pageSize();
  const start=Math.max(0,Math.min(ui.cmStart||0,total-count));
  const visible=rows.slice(start,start+count);
  const controls=total>count?`<div class="cm-navigator">
    ${btn('cm-prev',icon('back'),'chip','Предыдущие версии',start===0?'disabled':'')}
    <span class="muted">${start+1}–${start+visible.length} из ${total}</span>
    ${btn('cm-next',icon('arrow'),'chip','Следующие версии',start+visible.length===total?'disabled':'')}
  </div>`:'';
  const menu=`<div class="split topline"><h1>Сравнение</h1>${controls}
    ${total>1?`<label class="check"><input type="checkbox" data-cm="only" ${only?'checked':''}>Только отличия</label>`:''}</div>`;
  const metricRows=metrics.map(m=>compareMetric(m,rows));
  const header=r=>`<th scope="col" class="cm-product">
    <div class="split">${ctx.grade(r)}
      ${btn('uncompare',icon('close'),'cm-remove','Убрать '+r.model+' · '+r.version+' · '+(memory(r)||''),`data-id="${esc(r.variantKey)}"`)}
    </div>
    ${modelLink(ctx,r,ctx.art(r),'picture','Открыть '+r.model)}
    ${modelLink(ctx,r,esc(r.model))}
    <div class="muted">${esc([r.version,memory(r)].filter(Boolean).join(' · '))}</div>
    <div class="price">${present(r.price)?(r.price_estimated?'≈ ':'')+esc(ctx.money(r.price)):'Нет цены'}</div>
    ${promotion(ctx,r)}${warning(ctx,r)}
  </th>`;
  const summary=(r,i)=>{
    const advantages=metricRows.filter(row=>row.m.win && row.winning(i+start))
      .sort((a,b)=>Number(b.m.id==='network')-Number(a.m.id==='network')).slice(0,3);
    let html=advantages.map(row=>`<div class="cm-win">${esc(row.m.win)}</div>`).join('');
    if(!html) html=total===1?'Добавьте ещё модель':!metricRows.some(row=>row.best!==null)?
      'Мало данных для вывода':'Нет явных преимуществ';
    return `<td class="cm-summary">${html}</td>`;
  };
  const cols=visible.length+1;
  const content=sections.map((name,index)=>{
    const section=metricRows.filter(row=>row.m.group===name&&(!only||row.diff));
    if(!section.length) return '';
    const open=!ui.cmClosed?.includes(index);
    const head=`<tr><th colspan="${cols}" scope="rowgroup" class="cm-section">
      ${btn('cm-section',name+icon('down'),'','',`data-group="${index}" aria-expanded="${open}"`)}
      </th></tr>`;
    const body=section.map(({m,values,diff,winning})=>`<tr data-metric="${m.id}">
      <th scope="row" class="cm-label">${m.name}</th>${visible.map((r,i)=>{
          const v=values[start+i];
          const cl=winning(start+i)?'best':v.text&&diff?'cm-changed':'';
          return `<td class="${cl}">${valueHtml(ctx,r,m,v)}</td>`;
      }).join('')}</tr>`).join('');
    return `<tbody>${head}${open?body:''}</tbody>`;
  }).join('');
  return title+menu+`<div class="panel cm-panel">
    <table class="cm-matrix" aria-label="Сравнение характеристик">
      <thead><tr><th class="cm-label" scope="col">Модель</th>${visible.map(header).join('')}</tr></thead>
      <tbody><tr><th scope="row" class="cm-label">Плюсы</th>${visible.map(summary).join('')}</tr></tbody>
      ${content||`<tbody><tr><td colspan="${cols}" class="cm-blank">Нет различий по доступным данным</td></tr></tbody>`}
    </table>
    <p class="cm-tip">${total>count?'Сравнение учитывает все выбранные версии. ':''}Прочерк означает, что данных нет. Справочные сведения о модели требуют сверки с конкретной версией. Цена указана без доставки.</p>
  </div>`;
}

export function compareEvent(ctx,event){
  const {state}=ctx;
  const {ui}=state;
  const el=event.target.closest('button,select,input');
  if(!el) return false;
  const {cm,pick,key,do:action}=el.dataset;
  const edit=ui.cmEdit;
  if(cm==='name' && edit && (event.type==='input'||event.type==='change')){
    edit.name=el.value;
    return true;
  }
  if(event.type==='change'&&cm==='only'){
    ui.cmOnly=el.checked;
    ctx.render();
    document.querySelector('[data-cm="only"]')?.focus({preventScroll:true});
    return true;
  }
  if(event.type==='change'&&pick==='columnSet'){
    if(columnSets(ctx).sets.some(s=>s.id===el.value)){
      state.table.active=el.value;
      ui.cmEdit=null;
      ctx.render();
      ctx.save();
    }
    return true;
  }
  const removeColumn=event.type==='change'&&cm==='column';
  if(!removeColumn && (event.type!=='click'||!action?.startsWith('cm-'))) return false;
  const {current,custom,sets}=columnSets(ctx);
  const rerender=()=>ctx.render();
  const store=()=>{
    state.table.custom=custom;
    ui.cmEdit=null;
    rerender();
    ctx.save();
  };
  const list=el.closest('.cm-edit')?.querySelector('.cm-order');
  const oldScroll=list?.scrollTop||0;
  if(removeColumn&&edit){
    edit.keys=edit.keys.filter(k=>k!==el.value);
  }else if(action==='cm-edit'){
    ui.cmEdit=edit?null:{keys:[...current.keys],name:current.index==null?'':current.name};
  }else if(action==='cm-add'&&edit){
    if(byId.has(key)&&!edit.keys.includes(key)) edit.keys.push(key);
  }else if(action==='cm-shift'&&edit){
    const from=edit.keys.indexOf(key),to=from+Number(el.dataset.step);
    if(from>=0 && to>=0 && to<edit.keys.length){
      [edit.keys[from],edit.keys[to]]=[edit.keys[to],edit.keys[from]];
    }
  }else if(action==='cm-save'&&edit){
    const name=edit.name.trim();
    const hit=sets.find(c=>c.name.toLocaleLowerCase('ru')===name.toLocaleLowerCase('ru'));
    if(!name) edit.error='Введите название набора.';
    else if(hit && (hit.index==null || hit.index!==current.index)) edit.error='Это название уже занято. Укажите другое.';
    else{
      const index=hit?.index??custom.length;
      custom[index]={name,keys:[...edit.keys]};
      state.table.active='user'+index;
      store();
      return true;
    }
  }else if(action==='cm-delete' && current.index!=null){
    if(window.confirm('Удалить набор «'+current.name+'»?')){
      custom.splice(current.index,1);
      state.table.active='main';
      store();
    }
    return true;
  }else if(action==='cm-section'){
    const index=Number(el.dataset.group);
    const closed=ui.cmClosed||[];
    ui.cmClosed=closed.includes(index)?closed.filter(i=>i!==index):[...closed,index];
  }else if(action==='cm-prev'||action==='cm-next'){
    const count=pageSize();
    const end=Math.max(0,ctx.compared.length-count);
    ui.cmStart=Math.min(end,Math.max(0,Math.min(end,ui.cmStart||0)+(action==='cm-next'?1:-1)));
  }else return false;
  rerender();
  const nextList=document.querySelector('.cm-order');
  if(nextList) nextList.scrollTop=action==='cm-add'?nextList.scrollHeight:oldScroll;
  if(action==='cm-shift'){
    const target=[...document.querySelectorAll('.cm-order button')].find(b=>b.dataset.key===key&&b.dataset.step===el.dataset.step);
    if(target){
      (target.disabled?target.parentElement.querySelector('input'):target).focus({preventScroll:true});
      target.scrollIntoView({block:'nearest'});
    }
  }else if(action==='cm-save') document.querySelector('[data-cm="name"]')?.focus();
  else if(action==='cm-section') document.querySelector('[data-group="'+Number(el.dataset.group)+'"]')?.focus({preventScroll:true});
  return true;
}
