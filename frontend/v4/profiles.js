import {btn,icon,esc,select} from './ui.js';
import {clean} from './filters.js';

const dialog=document.getElementById('profile-dialog');
const list=x=>Array.isArray(x)?x:[];
export function preset(raw){
 const f=raw.filters||{},defaults=clean();
 for(const [key,value] of Object.entries(defaults)){
  if(Array.isArray(value))defaults[key]=list(f[key]).map(String);
  else if(typeof f[key]===typeof value)defaults[key]=f[key];
 }
 return {id:raw.id,name:raw.name,filters:defaults,priority:raw.priority||'balanced',programs:list(raw.programs)};
}
export function choose(ctx,id){
 const {state}=ctx;
 const p=state.profiles.find(x=>x.id===id);
 state.profile=p?.id||'all';
 state.filters=p?structuredClone(p.filters):clean();
 state.programs=p?[...p.programs]:[];
 state.priority=p?.priority||'balanced';
 state.dirty=false;
 state.sort='fit';
 state.q='';
}
export function profileDialog(ctx){
 const {state,rows,data}=ctx;
 const p=state.profiles.find(x=>x.id===state.profile);
 const choices=new Map(state.programs.map(name=>[name,name]));
 for(const x of rows)for(const d of [...list(x.discounts),...list(x.discount_options)]){
  if(d.program)choices.set(d.program,d.label||d.program);
 }
 const programs=[...choices].map(([k,x])=>'<label class="check"><input type="checkbox" name="program" value="'+esc(k)+'" '+(state.programs.includes(k)?'checked':'')+'>'+esc(x)+(x!==k?' · '+esc(k):'')+'</label>').join('');
 const blocked=(data.settings.blocked_sellers||[]).map(key=>{
  const r=rows.find(x=>x.sellerKey===key);
  return '<div class="split"><span>'+esc(r?r.sellerName+' · '+r.platform:key)+'</span>'+btn('unblock','Вернуть','link','','data-id="'+esc(key)+'"')+'</div>';
 }).join('');
 dialog.innerHTML='<form class="profile-form"><div class="split"><h2 id="profile-title">Профиль и скидки</h2>'+btn('cancel-profile',icon('close'),'chip','Закрыть')+'</div>'+
 '<p class="line">Сохраняются выбранные в каталоге фильтры. Чтобы создать отдельный профиль, укажите новое имя.</p>'+
 '<label>Название профиля<input class="field" name="profileName" required maxlength="50" value="'+esc(p?.name||'')+'" placeholder="Мой профиль" autocomplete="off"></label>'+
 '<label>После качества связи'+select('priority','Приоритет после связи',[['balanced','Цена и общая оценка'],['battery','Ёмкость батареи'],['compact','Узкий корпус']],state.priority)+'</label>'+
 '<section><h3>Доступные программы скидок</h3><p class="line">Применяются только подтверждённые действующие скидки. Кешбэк не уменьшает цену покупки.</p>'+
 (programs||'<p class="line">У магазинов пока нет подтверждённых программ.</p>')+
 '<label>Добавить программу<input name="programName" maxlength="80" class="field" placeholder="Название из условий акции" autocomplete="off"></label></section>'+
 (blocked?'<section><h3>Исключённые продавцы</h3>'+blocked+'</section>':'')+
 '<p class="no" role="alert"></p><div class="row"><button type="submit" class="cta">Сохранить профиль</button>'+btn('cancel-profile','Отмена','chip')+'</div></form>';
 dialog.showModal();
 dialog.querySelector('[name=profileName]').focus();
 dialog.querySelector('form').onsubmit=async e=>{
  e.preventDefault();
  const form=e.target,fd=new FormData(form),name=fd.get('profileName').trim();
  const error=form.querySelector('[role=alert]');
  if(!name){error.textContent='Введите название профиля.';return}
  const conflict=state.profiles.find(x=>x.name.toLowerCase()===name.toLowerCase()&&x.id!==state.profile);
  if(conflict||name.toLowerCase()==='все телефоны'){error.textContent='Такое название уже есть. Выберите другое.';return}
  const programs=[...new Set([...fd.getAll('program'),fd.get('programName').trim()].filter(Boolean))];
  const priority=form.querySelector('[data-pick=priority]').value;
  const id=p?.name===name?p.id:'p-'+crypto.randomUUID();
  const entry=preset({id,name,filters:state.filters,programs,priority});
  state.profiles=state.profiles.filter(x=>x.id!==id).concat(entry);
  Object.assign(state,{profile:id,programs,priority,dirty:false,sort:'fit'});
  form.querySelector('[type=submit]').disabled=true;
  if(await ctx.save(true)){
   dialog.close();ctx.notice('Профиль «'+name+'» сохранён');
  }else{
   error.textContent=state.ui.saveError||'Профиль не сохранён. Проверьте соединение.';
   form.querySelector('[type=submit]').disabled=false;
  }
 };
}
