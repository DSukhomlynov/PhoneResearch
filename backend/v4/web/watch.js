/* Monitoring UI v4. No provider credentials, third-party scripts or remote calls. */
(() => {
 'use strict';
 const host=document.getElementById('watch-root') || document.body;
 const panel=document.createElement('dialog');
 panel.id='pr-watch';
 panel.lang='ru';
 panel.setAttribute('aria-labelledby','pw-title');
 host.append(panel);
 const sections={list:'Отслеживания',log:'Уведомления',channels:'Каналы',sources:'Источники',import:'Импорт'};
 const types={offer:'Предложение',model:'Модель',variant:'Комплектация',search:'Поиск'};
 const modes={link:'Ссылка',direct:'Карточки',rate:'Курс валют',partner:'Партнёрский доступ',file:'Файл'};
 const reasons={target:'Цена не выше',drop:'Снижение цены от',new:'Новое подходящее предложение',return:'Возвращение в продажу'};
 const channelNames={site:'История на сайте',browser:'Уведомления Windows и браузера',telegram:'Telegram',email:'Электронная почта'};
 const regions={EU:'Европа',UA:'Украина',CN:'Китай',IN:'Индия',US:'США',GLOBAL:'Global',unknown:'Версия неизвестна'};
 const locationKey='phones4.notices.';
 const data=()=>window.phoneData||{};
 const prefs=()=>data().settings||{};
 const watches=()=>prefs().watches||[];
 const items=()=>data().items||[];
 const sources=()=>data().sources||[];
 const events=()=>data().events||[];
 const esc=s=>String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;');
 const when=x=>Number.isFinite(Date.parse(x))?new Date(x).toLocaleString('ru-RU',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'}):'Нет проверки';
 const cash=x=>Number(x).toLocaleString('ru-RU')+' ₴';
 const period=n=>n%1440===0?n/1440+' сут.':n%60===0?n/60+' ч':n+' мин';
 const btn=(key,label,cls='',disabled=false)=>'<button type="button" class="'+cls+'" data-pw="'+esc(key)+'"'+(disabled?' disabled':'')+'>'+esc(label)+'</button>';
 const check=(id,label,v,disabled=false)=>'<label class="pw-check"><input name="'+id+'" type="checkbox" '+(v?'checked ':'')+(disabled?'disabled ':'')+'><span>'+esc(label)+'</span></label>';
 const field=(id,label,n,max=100000000,step=1)=>'<label class="pw-n">'+esc(label)+'<input type="number" name="'+id+'" min="'+step+'" max="'+max+'" step="'+step+'" value="'+esc(n)+'"></label>';
 const note=s=>'<p class="pw-note">'+esc(s)+'</p>';
 const empty=s=>'<div class="pw-empty">'+esc(s)+'</div>';
 const go=(url,name)=>{try{const u=new URL(url);return u.protocol==='https:'&&!u.username&&!u.password?'<a href="'+esc(u.href)+'" rel="noopener noreferrer" target="_blank">'+esc(name)+' ↗</a>':''}catch{return ''}};
 const modelName=r=>r?.model||r?.title||'Модель не указана';
 const readable=(k,v)=>k==='region'?(regions[v]||v):k==='condition'?({new:'Новый',used:'Б/у',refurbished:'Восстановленный'}[v]||v):k==='seller'?(items().find(r=>r.seller_key===v)?.seller||v):k==='shape'?({flat:'Плоский',micro:'Микроизгиб',flat_micro:'Плоский или микроизгиб',curved:'Изогнутый'}[v]||v):v;
 const savedSummary=f=>{
   const names={q:'Поиск',region:'Версия',seller:'Продавец',brand:'Бренд',platform:'Площадка',ram:'ОЗУ, ГБ',storage:'Память, ГБ',battery_min:'Батарея от',screen_min:'Экран от',screen_max:'Экран до',width_max:'Ширина до',weight_max:'Масса до',seller_rating_min:'Рейтинг от',budget:'До',condition:'Состояние',shape:'Форма',only_favorite_sellers:'Избранные продавцы'};
   const parts=[];
   for(const [k,v] of Object.entries(f||{})){
     if(!v||Array.isArray(v)&&!v.length)continue;
     if(k==='only_favorite_sellers'){parts.push(names[k]);continue}
     parts.push((names[k]||k)+' '+(k==='budget'?cash(v):[v].flat().map(x=>readable(k,x)).join(', ')));
   }
   return parts.join(' · ')||'Все предложения каталога';
 };
 function caption(w){
   if(w.kind==='search')return savedSummary(w.filters);
   const r=items().find(x=>w.kind==='offer'?x.id===w.offer_id:w.kind==='model'?x.model_id===w.model_id:x.version_id===w.version_id&&x.ram_gb===w.ram_gb&&x.storage_gb===w.storage_gb);
   if(!r)return 'Предложение временно недоступно';
   const parts=[modelName(r)];
   if(w.kind!=='model')parts.push(regions[r.region]||r.region,r.ram_gb&&r.storage_gb?r.ram_gb+'/'+r.storage_gb+' ГБ':'');
   if(w.kind==='offer')parts.push(r.color,r.seller,r.external_id);
   return parts.filter(Boolean).join(' · ');
 }
 const reasonSummary=w=>w.triggers.map(k=>k==='target'?'до '+cash(w.target):k==='drop'?'снижение от '+w.drop+'%':reasons[k]).join(' · ');
 let page='list',draft=null,busy=false,trigger=null,lastMessage='',activeStatus='',sourceFilter='',deleting='',pending=false;
 let shown=null,unavailable=false;
 const mem=new Map();
 function read(name){
   try{
     const saved=JSON.parse(localStorage.getItem(locationKey+name)||'[]');
     return [...new Set([...(Array.isArray(saved)?saved:[]),...(mem.get(name)||[])])];
   }catch{return mem.get(name)||[]}
 }
 function remember(name,ids){
   const values=[...new Set(ids)].slice(-650);
   mem.set(name,values);
   try{localStorage.setItem(locationKey+name,JSON.stringify(values))}catch{}
 }
 const enabled=k=>(prefs().channels||{site:true})[k]===true;
 const permitted=()=>typeof Notification!=='undefined'&&Notification.permission==='granted';
 const siteEvents=()=>events().filter(e=>e.channels?.includes('site'));
 function unread(){
   const seen=new Set(read('read'));
   for(const e of events())e.read=!e.channels?.includes('site')||seen.has(e.id);
   const key=document.querySelector('[data-watch="home"]');
   if(!key)return;
   const n=siteEvents().filter(e=>!e.read).length;
   const counter=key.querySelector('.cnt');
   if(!n){counter?.remove();return}
   const label=counter||document.createElement('span');
   label.className='cnt';label.textContent=String(n);
   if(!counter)key.append(label);
 }
 async function browserAlerts(){
   const run=async()=>{
     const seen=new Set(read('browser'));
     const all=events().filter(e=>e.channels?.includes('browser')&&!seen.has(e.id));
     if(!all.length)return;
     const ready=enabled('browser')&&permitted();
     for(const e of all){
       if(ready&&enabled('browser')){
         const options={body:e.text,tag:'phones4-'+e.id,renotify:false};
         try{
           const registration=await navigator.serviceWorker?.getRegistration();
           if(registration?.active)await registration.showNotification(e.title,options);
           else new Notification(e.title,options);
         }catch{activeStatus='Браузер не смог показать уведомление. Проверьте его разрешения.'}
       }
       seen.add(e.id);
     }
     remember('browser',seen);
   };
   if(navigator.locks?.request)await navigator.locks.request('phones4-browser',run);
   else await run();
 }
 function sync(){
   if(!window.phoneData)return;
   unread();
   browserAlerts().catch(()=>{activeStatus='Уведомления браузера недоступны.'});
 }
 function initial(){
   unavailable=false;
   // Notifications delivered before the first visit to this browser stay in the journal.
   let visited=false;
   try{visited=!!localStorage.getItem(locationKey+'browser')}catch{visited=mem.has('browser')}
   if(!visited)remember('browser',events().map(e=>e.id));
   sync();
 }
 function publish(d){
   unavailable=false;
   window.phoneData=d;
   document.dispatchEvent(new CustomEvent('phones-refresh',{detail:d}));
   sync();
 }
 function disconnect(){
   if(panel.open)panel.close();
   unavailable=true;
   document.dispatchEvent(new Event('phones-unavailable'));
 }
 async function request(path,body){
   const options={cache:'no-store',credentials:'same-origin',signal:AbortSignal.timeout(path==='refresh'?120000:path==='revision'?8000:25000)};
   if(body)Object.assign(options,{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':data().csrf},body:JSON.stringify(body)});
   const res=await fetch('/api/v4/'+path,options);
   const answer=await res.json();
   if(!res.ok)throw Object.assign(Error(answer.error||'Сервис не выполнил запрос'),{status:res.status,code:answer.code});
   return answer;
 }
 const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
 // A dialog may stay open while the other device edits a different rule.
 // Keep unrelated changes. Never restore a deleted or concurrently edited rule.
 function rebase(base,patch,current){
   const merged={};
   const stale=()=>{throw Object.assign(Error('Эти настройки уже изменены на другом устройстве. Проверьте обновлённые значения и повторите изменение.'),{status:409})};
   for(const [key,value] of Object.entries(patch)){
     const prev=base[key],latest=current[key];
     if(same(prev,value)||same(latest,value))continue;
     if(key==='watches'){
       const byId=rows=>new Map(rows.map(r=>[r.id,r]));
       const old=byId(prev),next=byId(value),live=byId(latest);
       for(const id of new Set([...old.keys(),...next.keys()])){
         if(same(old.get(id),next.get(id))||same(live.get(id),next.get(id)))continue;
         if(!same(old.get(id),live.get(id)))stale();
         if(next.has(id))live.set(id,next.get(id));
         else live.delete(id);
       }
       merged.watches=[...live.values()];
     }else if(key==='allowed_sources'){
       const selected=new Set(latest);
       for(const id of prev)if(!value.includes(id))selected.delete(id);
       for(const id of value)if(!prev.includes(id))selected.add(id);
       merged.allowed_sources=[...selected];
     }else if(key==='channels'){
       merged.channels={...latest};
       for(const [channel,on] of Object.entries(value))if(prev[channel]!==on)merged.channels[channel]=on;
     }else if(same(prev,latest))merged[key]=value;
     else stale();
   }
   return merged;
 }
 async function saveSettings(patch){
   const base=shown;
   let current=data();
   for(let attempt=0;attempt<2;attempt++){
     try{
       const changes=base.revision===current.revision?patch:rebase(base.settings,patch,current.settings);
       if(!Object.keys(changes).length)return current;
       return await request('settings',{...changes,base_revision:current.revision});
     }catch(error){
       if(error.status!==409)throw error;
       current=await request('bootstrap');
       if(error.code!=='stale_revision'||attempt){
         publish(current);
         throw error;
       }
     }
   }
 }
 const resultText=j=>j?[(j.status==='ok'?'Готово':j.status==='error'?'Ошибка проверки':'Проверка завершена'), 'изменений '+(j.changed||0),'новых '+(j.added||0),...(j.errors||[]).map(x=>x.message||x).slice(0,3)].join(' · '):'';
 function say(text,bad=false){
   const status=panel.querySelector('[role=status]');
   if(status){status.textContent=text;status.className=bad?'pw-bad':'pw-positive';status.hidden=!text}
 }
 async function send(path,payload,after=page,msg='Сохранено'){
   if(busy)return;
   busy=true;
   const body=panel.querySelector('fieldset');
   if(body)body.disabled=true;
   say(path==='refresh'?'Проверяем источник…':'Сохраняем…');
   try{
     const d=await (path==='settings'?saveSettings(payload):request(path,payload));
     publish(d);draft=null;deleting='';page=after;
     lastMessage=d.result?resultText(d.result):msg;
     draw();
   }catch(e){
     if(!e.status){disconnect();return}
     if(e.status===409){
       draft=null;deleting='';draw();
       say('Данные изменились на другом устройстве. Проверьте обновлённые значения и повторите изменение.',true);
     }else say(e.status===403?'Обновите страницу и повторите действие.':e.message,true);
   }
   finally{busy=false;if(body)body.disabled=false}
 }
 function begin(kind,id){
   const r=items().find(x=>x.id===id);
   if(kind!=='search'&&!r){lastMessage='Предложение больше не доступно.';return}
   if(kind==='variant'&&(!r.version_id||!r.ram_gb||!r.storage_gb)){
     draft={unconfirmed:true,offer_id:id};
     return;
   }
   draft={id:crypto.randomUUID(),kind,enabled:true,strict:false,triggers:['new','return','drop'],
          interval:kind==='search'?60:30,drop:5,target:Number(window.phoneFilters?.budget)||20000,filters:{}};
   if(kind==='offer'){draft.offer_id=r.id;draft.triggers=['drop','return','target']}
   if(kind==='model')draft.model_id=r.model_id;
   if(kind==='variant')Object.assign(draft,{model_id:r.model_id,version_id:r.version_id,ram_gb:r.ram_gb,storage_gb:r.storage_gb});
   if(kind==='search')draft.filters=structuredClone(window.phoneFilters||{});
 }
 function editor(){
   const w=draft;
   if(w.unconfirmed)return '<h3>Версия или память не подтверждена</h3>'+note('Можно следить за конкретным предложением или за всеми версиями этой модели.')+'<div class="pw-inline">'+btn('fallback:offer','Это предложение','pw-main')+btn('fallback:model','Вся модель')+btn('cancel','Назад')+'</div>';
   const triggers=w.triggers;
   const triggerCheck=k=>check('trigger_'+k,reasons[k],triggers.includes(k));
   return '<form id="pw-editor"><h3>'+esc(types[w.kind])+'</h3><p class="pw-scope">'+esc(caption(w))+'</p>'+
     '<div class="pw-row">'+triggerCheck('target')+field('target','Сумма, ₴',w.target||20000,1e9,.01)+'</div>'+
     '<div class="pw-row">'+triggerCheck('drop')+field('drop','Процент, %',w.drop||5,100,.1)+'</div>'+
     '<div class="pw-set">'+triggerCheck('new')+triggerCheck('return')+'</div>'+
     '<div class="pw-row"><div>'+check('strict','Только полностью проверенные',w.strict)+note('По умолчанию сообщаем и о моделях без полной проверки, с предупреждениями.')+'</div>'+
     field('interval','Интервал, мин',w.interval||60,10080)+'</div>'+
     '<div class="pw-set">'+check('enabled','Отслеживание активно',w.enabled!==false)+note('Фактическая частота зависит от разрешений магазина. Расписание настраивается в разделе «Источники».')+'</div>'+
     '<div class="pw-inline"><button class="pw-main" type="submit">Сохранить</button>'+btn('cancel','Отмена')+'</div></form>';
 }
 function effective(w){
   if(w.enabled===false)return 'Приостановлено';
   const requested=w.interval||60;
   const line='Запрошено '+period(requested);
   if(!data().scheduler_enabled||!prefs().schedule_enabled)return line+' · Расписание выключено';
   if(w.kind==='search')return line+' · Лимиты в источниках';
   const keys=new Set(items().filter(r=>w.kind==='model'?r.model_id===w.model_id:
     w.kind==='variant'?r.version_id===w.version_id&&r.ram_gb===w.ram_gb&&r.storage_gb===w.storage_gb:
     r.id===w.offer_id).map(r=>r.platform));
   const allowed=sources().filter(r=>keys.has(r.id)&&r.allowed&&(prefs().allowed_sources||[]).includes(r.id));
   if(!allowed.length)return line+' · Автопроверка недоступна';
   const times=allowed.map(r=>Math.max(requested,r.min_interval_minutes||0));
   const first=Math.min(...times),last=Math.max(...times);
   return line+' · С учётом лимитов '+period(first)+(first===last?'':' – '+period(last));
 }
 function watchList(){
   return '<div class="pw-inline pw-between"><h3>Мои отслеживания</h3>'+btn('search','+ Текущий поиск','pw-main')+'</div>'+
     (!watches().length?empty('Выберите модель, комплектацию или продавца в каталоге. Можно также сохранить текущий поиск со всеми фильтрами.'):'')+
     watches().map((w,i)=>'<article class="pw-entry"><div class="pw-inline pw-between"><small>'+esc(types[w.kind])+' · '+esc(effective(w))+'</small>'+
       '<small>'+(w.strict?'Только проверенные':'С предупреждениями')+'</small></div><strong>'+esc(caption(w))+'</strong>'+note(reasonSummary(w))+
       '<div class="pw-inline">'+(deleting===w.id?'<span>Удалить отслеживание?</span>'+btn('yes:'+i,'Удалить','pw-danger')+btn('no','Отмена'):
       btn('edit:'+i,'Изменить')+btn('pause:'+i,w.enabled===false?'Возобновить':'Пауза')+btn('delete:'+i,'Удалить','pw-danger'))+'</div></article>').join('')+
     note('После обновления цен и наличия сервис проверит выбранные условия. Это работает и при импорте из файла.');
 }
 function log(){
   const list=siteEvents().reverse();
   remember('read',[...read('read'),...list.map(x=>x.id)]);unread();
   return '<h3>История уведомлений</h3>'+(!enabled('site')?note('Канал сайта выключен. Сохранена предыдущая история.'):'')+
     (!list.length?empty('Уведомлений пока нет. Выберите события в отслеживании.'):'')+
     list.map(e=>'<article class="pw-entry"><small>'+esc(when(e.at))+'</small><strong>'+esc(e.title)+'</strong><p>'+esc(e.text)+'</p>'+
       (e.delivery?note(Object.entries(e.delivery).map(([key,value])=>(channelNames[key]||key)+' — '+({recorded:'в журнале',queued:'передано браузеру',sent:'отправлено',failed:'ошибка',disabled:'выключено',missing:'не настроено'}[value]||'ошибка')).join(' · ')):'')+'</article>').join('');
 }
 function channels(){
   const labels={missing:'Для отправки настройте соединение на сервере.',disabled:'Внешняя отправка отключена на сервере.',ready:'Настройки заданы.'};
   const text=k=>k==='site'?'Колокольчик в каталоге и история в этом разделе.':k==='browser'?
     (typeof Notification==='undefined'?'Здесь недоступны системные уведомления.':permitted()?'Разрешение получено. Держите сервис открытым.':Notification.permission==='denied'?'Разрешите уведомления в настройках браузера.':'При включении потребуется разрешение браузера.'):
     labels[data().channels?.[k]]||'Проверьте настройки сервера';
   return '<form id="pw-channels"><h3>Каналы уведомлений</h3>'+Object.keys(channelNames).map(k=>
     '<div class="pw-entry">'+check(k,channelNames[k],enabled(k))+note(text(k))+'</div>').join('')+
     '<button type="submit" class="pw-main">Сохранить каналы</button>'+note('Токены и пароли задаются на сервере. Данные профиля и поисковые запросы в сообщения не включаются.')+
     (activeStatus?note(activeStatus):'')+'</form>';
 }
 function sourceCards(){
   const s=prefs(),selected=s.allowed_sources||[];
   return sources().map((r,i)=>{
     if(![r.name,r.id,r.region].join(' ').toLowerCase().includes(sourceFilter.toLowerCase().trim()))return '';
     const on=selected.includes(r.id),ready=r.mode==='rate'||on;
     const last=(data().jobs||[]).find(x=>x.source===r.id);
     const wait=Number(r.last?.next||0)*1000;
     return '<article class="pw-entry"><div class="pw-inline pw-between"><strong>'+esc(r.name)+'</strong><small>'+esc(modes[r.mode]||r.mode)+' · '+esc(r.count||0)+' предложений</small></div>'+
       note(r.terms||'')+'<div class="pw-inline">'+go(r.url,'Сайт')+go(r.terms_url,'Условия')+'</div>'+
       (r.allowed?'<div class="pw-inline">'+btn('access:'+i,on?'Отключить источник':r.mode==='rate'?'Добавить в расписание':'Подключить источник')+
       btn('refresh:'+i,'Обновить сейчас','pw-main',!ready||wait>Date.now())+'</div>'+
       note('Минимальный интервал '+period(r.min_interval_minutes)+(r.effective_minutes?' · Эффективный '+period(r.effective_minutes):' · Проверки отключены'))+
       (wait>Date.now()?note('Следующее обращение возможно с '+when(new Date(wait).toISOString())):''):'')+
       (last?note(when(last.at)+' · '+resultText(last)):'')+'</article>';
   }).join('')||empty('Источник не найден');
 }
 function sourceSettings(){
   return '<form id="pw-sources"><h3>Проверка источников</h3><div class="pw-row"><div>'+check('schedule','Обновлять по расписанию',prefs().schedule_enabled,!data().scheduler_enabled)+
     note(data().scheduler_enabled?'Только разрешённые источники.':'Фоновая проверка выключена при запуске сервера.')+'</div>'+
     field('interval','Каталог, мин',prefs().catalog_interval||720,10080)+'</div>'+
     '<div class="pw-inline"><button type="submit" class="pw-main">Сохранить</button>'+btn('switch:import','Импорт прайс-листа')+'</div></form>'+
     '<input type="search" data-source-search aria-label="Поиск по источникам" placeholder="Найти магазин или площадку" value="'+esc(sourceFilter)+'">'+
     '<div id="pw-cards">'+sourceCards()+'</div>';
 }
 function importForm(){
   const last=(data().jobs||[])[0];
   return '<form id="pw-import"><h3>Прайс-лист поставщика</h3>'+
     note('CSV с заголовками, JSON со списком товаров или XML в UTF-8. Одна строка — один продавец, артикул и комплектация.')+
     '<label>Источник<select name="source">'+sources().filter(s=>s.file).map(s=>'<option value="'+esc(s.id)+'">'+esc(s.name)+'</option>').join('')+'</select></label>'+
     '<label>Файл<input type="file" name="file" required accept=".csv,.json,.xml"></label>'+
     '<details><summary>Поля файла</summary>'+note('Укажите platform (домен), seller, external_id, amount, currency, available и checked_at с часовым поясом. Добавьте model, ram_gb, storage_gb, condition, color и url. Состояние — new, used или refurbished.')+
     note('import_offer — заказ из-за рубежа. delivery_ua — подтверждение доставки в Украину. taxes_included — наличие растаможки в цене. Значения true или false.')+'</details>'+
     note('Загрузка обновляет каталог и может активировать ранее включённые уведомления.')+
     '<button type="submit" class="pw-main">Загрузить и проверить</button></form>'+
     (last?'<div class="pw-entry"><strong>Последняя проверка</strong>'+note(when(last.at)+' · '+last.source+' · '+resultText(last))+'</div>':'');
 }
 function draw(){
   if(!draft||!shown)shown={revision:data().revision,settings:prefs()};
   const body=draft?editor():({list:watchList,channels,log,sources:sourceSettings,import:importForm})[page]();
   panel.innerHTML='<div class="pw-head"><h2 id="pw-title">Отслеживание</h2>'+btn('close','Закрыть')+'</div>'+
     '<fieldset><nav aria-label="Разделы отслеживания">'+Object.entries(sections).map(([k,label])=>btn('switch:'+k,label,page===k?'pw-active':'')).join('')+
     '</nav><p role="status" hidden></p><div class="pw-content">'+body+'</div></fieldset>';
   say(lastMessage);lastMessage='';
   panel.scrollTop=0;
   syncNumbers();
 }
 function syncNumbers(){
   const form=panel.querySelector('#pw-editor');
   if(!form)return;
   for(const name of ['drop','target']){
     // Paused thresholds must not prevent an unrelated form change.
     const input=form.querySelector('input[type=number][name="'+name+'"]');
     const active=form.elements.namedItem('trigger_'+name).checked;
     input.disabled=!active;
     input.required=active;
   }
 }
 function open(kind,id,button){
   if(!data().settings||busy)return;
   shown=null;
   trigger=button;draft=null;deleting='';lastMessage='';
   page=kind==='home'&&siteEvents().some(e=>e.read===false)?'log':'list';
   if(Object.hasOwn(types,kind))begin(kind,id);
   draw();
   if(!panel.open)panel.showModal();
 }
 document.addEventListener('click',e=>{
   const button=e.target.closest('[data-watch]');
   if(!button||button.disabled)return;
   e.preventDefault();
   open(button.dataset.watch,button.dataset.id,button);
 });
 panel.addEventListener('cancel',e=>{if(busy)e.preventDefault()});
 panel.addEventListener('close',()=>{
   draft=null;
   if(trigger?.isConnected)trigger.focus({preventScroll:true});
   else document.querySelector('[data-watch="home"]')?.focus({preventScroll:true});
 });
 panel.addEventListener('input',e=>{
   if(!e.target.hasAttribute('data-source-search'))return;
   sourceFilter=e.target.value;
   panel.querySelector('#pw-cards').innerHTML=sourceCards();
 });
 panel.addEventListener('change',e=>{
   if(e.target.type==='checkbox'&&e.target.closest('#pw-editor'))syncNumbers();
 });
 panel.addEventListener('click',async e=>{
   const b=e.target.closest('button[data-pw]');
   if(!b||busy)return;
   const [action,key]=b.dataset.pw.split(':');
   const rows=shown.settings.watches;
   const pos=Number(key), w=rows[pos],src=sources()[pos];
   if(action==='close'){panel.close();return}
   if(action==='switch'){page=key;draft=null;deleting='';sourceFilter=''}
   if(action==='cancel')draft=null;
   if(action==='fallback')begin(key,draft.offer_id);
   if(action==='search')begin('search');
   if(action==='edit'&&w)draft=structuredClone(w);
   if(action==='delete'&&w)deleting=w.id;
   if(action==='no')deleting='';
   if(action==='yes'&&w&&w.id===deleting){
     await send('settings',{watches:rows.filter(r=>r.id!==w.id)},'list','Отслеживание удалено');
     return;
   }
   if(action==='pause'&&w){
     await send('settings',{watches:rows.map(r=>r.id===w.id?{...r,enabled:r.enabled===false}:r)},'list',
       w.enabled===false?'Отслеживание возобновлено':'Отслеживание приостановлено');
     return;
   }
   if(action==='access'&&src?.allowed){
     const selected=new Set(shown.settings.allowed_sources||[]);
     if(selected.has(src.id))selected.delete(src.id);
     else{
       if(src.mode!=='rate'&&!confirm('Подключить '+src.name+'? Подтвердите, что условия магазина разрешают автоматическое чтение выбранных страниц. Если расписание включено, проверки начнутся автоматически.'))return;
       selected.add(src.id);
     }
     const offset=panel.scrollTop;
     await send('settings',{allowed_sources:[...selected]},'sources');
     panel.scrollTop=offset;
     return;
   }
   if(action==='refresh'&&src?.allowed){
     await send('refresh',{source:src.id},'sources');return;
   }
   draw();
 });
 panel.addEventListener('submit',async e=>{
   e.preventDefault();
   if(busy)return;
   const form=e.target,fields=new FormData(form);
   const num=k=>Number(form.elements.namedItem(k)?.value);
   if(form.id==='pw-editor'){
     const triggers=Object.keys(reasons).filter(key=>fields.has('trigger_'+key));
     if(!triggers.length){say('Выберите хотя бы одно событие.',true);return}
     const next={...draft,triggers,enabled:fields.has('enabled'),strict:fields.has('strict'),
       target:num('target'),drop:num('drop'),interval:num('interval')};
     if(!next.interval){say('Задайте интервал в минутах.',true);return}
     const list=shown.settings.watches.slice(),idx=list.findIndex(x=>x.id===next.id);
     if(idx>=0)list[idx]=next;
     else list.push(next);
     await send('settings',{watches:list},'list','Отслеживание сохранено');
   }else if(form.id==='pw-channels'){
     const state=Object.fromEntries(Object.keys(channelNames).map(k=>[k,fields.has(k)]));
     if(state.browser&&!permitted()){
       let consent=false;
       try{consent=(await Notification.requestPermission())==='granted'}catch{}
       if(!consent){
         state.browser=false;
         activeStatus='Браузер не дал разрешения. Остальные каналы сохранятся независимо.';
       }
     }
     if(state.browser)activeStatus='';
     if(state.browser&&!enabled('browser'))remember('browser',events().map(x=>x.id));
     const external=['telegram','email'].filter(k=>state[k]&&!enabled(k)&&data().channels?.[k]==='ready');
     if(external.length&&!confirm('Включить отправку через '+external.map(k=>channelNames[k]).join(', ')+'? Сообщения будут содержать модель, версию, продавца, цену и предупреждения.'))return;
     await send('settings',{channels:state},'channels','Каналы сохранены');
   }else if(form.id==='pw-sources'){
     await send('settings',{catalog_interval:num('interval'),
       schedule_enabled:!!data().scheduler_enabled&&fields.has('schedule')},'sources');
   }else if(form.id==='pw-import'){
     const file=fields.get('file');
     if(!file?.size||file.size>=5000000){say('Выберите непустой файл меньше 5 МБ.',true);return}
     const format=file.name.toLowerCase().split('.').pop();
     if(!['csv','json','xml'].includes(format)){say('Нужен файл CSV, JSON или XML.',true);return}
     let content;
     try{content=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer())}
     catch{say('Не удалось прочитать файл в кодировке UTF-8.',true);return}
     await send('import',{source:fields.get('source'),format,content},'import');
   }
 });
 async function refresh(){
   if(pending||busy||!data().settings)return;
   pending=true;
   try{
     const info=await request('revision');
     if((unavailable||info.revision!==data().revision)&&!busy){
       const d=await request('bootstrap');
       if(!busy&&(unavailable||d.revision>=data().revision)){
         publish(d);
         if(panel.open&&!draft&&['log','list'].includes(page)){
           const top=panel.scrollTop;draw();panel.scrollTop=top;
         }
       }
     }
   }catch{if(!busy)disconnect()}
   finally{pending=false}
 }
 document.addEventListener('phones-ready',initial);
 const main=document.getElementById('pr-body');
 if(main)new MutationObserver(unread).observe(main,{childList:true});
 window.addEventListener('storage',e=>{if(e.key===locationKey+'read')unread()});
 window.addEventListener('focus',refresh);
 window.addEventListener('offline',disconnect);
 window.addEventListener('online',refresh);
 if(data().settings)initial();
 setInterval(refresh,30000);
})();
