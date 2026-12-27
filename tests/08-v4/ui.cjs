'use strict';
const {chromium}=require('playwright'), assert=require('node:assert/strict'),fs=require('node:fs');
const url=process.argv[2],real=process.argv.includes('--research'),shots=process.argv.includes('--screens');
const file='tests/08-v4/ui-', failures=[],external=[],errors=[];
(async()=>{
 const systemChrome='C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe';
 const browser=await chromium.launch({headless:true,executablePath:process.env.CHROME_PATH||(fs.existsSync(systemChrome)?systemChrome:undefined),
   args:['--disable-background-networking','--disable-component-update','--disable-sync','--no-first-run']});
 try{
 if(process.argv.includes('--sync'))return await require('./ui-sync.cjs')(browser,url);
 const context=await browser.newContext({locale:'ru-RU',timezoneId:'Europe/Kyiv',serviceWorkers:'block',viewport:{width:1366,height:900}});
 await context.route('**/*',route=>{
  const dest=new URL(route.request().url());
  if(dest.origin===url)return route.continue();
  external.push(dest.origin);return route.abort()
 });
 const page=await context.newPage();page.setDefaultTimeout(6500);
 page.on('pageerror',e=>{console.error(e.message);errors.push(e.message)});
 page.on('response',r=>{if(r.status()>=400)failures.push([r.status(),new URL(r.url()).pathname])});
 const q=s=>page.locator(s).first(), click=s=>q(s).click(),wait=s=>q(s).waitFor(),
 act=k=>click('[data-do="'+k+'"]'), f=k=>'[data-filter="'+k+'"]',
 choose=(k,v)=>q('[data-pick="'+k+'"]').selectOption(v),
 shot=async k=>{if(shots)await page.screenshot({path:file+k+'.png',animations:'disabled'})};
 const saved=async action=>{
  const old=await page.evaluate(()=>window.phoneData.revision);
  const response=page.waitForResponse(r=>r.url().endsWith('/api/v4/settings'));
  await action();assert.equal((await response).status(),200);
  await page.waitForFunction(v=>window.phoneData.revision>v,old)
 };
 const width=async w=>{
  await page.setViewportSize({width:w,height:875});
  const overflow=await page.evaluate(()=>document.documentElement.scrollWidth-window.innerWidth);
  assert(overflow<=1,'page overflow '+w+' by '+overflow)
 };
 const filterPanel=async w=>{
  await width(w);
  const chevron=await q('[data-pick=profile]').evaluate(e=>e.getBoundingClientRect().right-e.nextElementSibling.getBoundingClientRect().right);
  assert(chevron>0&&chevron<=14,'chevron outside profile');
  if(w<=778)await act('filters');
  for(const el of await page.locator('#filters details').all())if(!await el.evaluate(e=>e.open))await el.locator('summary').click();
  const chips=await page.locator('[data-filter=ram]').evaluateAll(all=>all.map(b=>b.offsetTop));
  if(chips.length===5)assert.equal(new Set(chips).size,1);
  const breaks=await page.evaluate(()=>[...document.querySelectorAll('#filters .fieldgroup, #filters')].filter(el=>el.scrollWidth>el.clientWidth+1).map(el=>[el.id,el.clientWidth,el.scrollWidth]));
  assert.deepEqual(breaks,[]);
  assert.equal(await page.locator('#filters input[type=number]').count(),0);
  if(w===320)await shot('filters320');
  if(w<=778)await page.keyboard.press('Escape');
 };
 await page.goto(url);
 if(process.argv.includes('--empty')){
  await wait('.start-catalog');await width(320);await shot('empty');
  await act('import-price');await wait('#pw-import');
  const csv='platform,seller,sku,model,price,currency,available,condition,delivery_ua,import_offer,ram_gb,storage_gb\nshop.example,Test,A1,Example-1,21000,UAH,true,new,true,false,12,256';
  await q('#pw-import input[type=file]').setInputFiles({name:'catalog.csv',mimeType:'text/csv',buffer:Buffer.from(csv)});
  await click('#pw-import [type=submit]');
  await page.waitForFunction(()=>window.phoneData.items.length===1);
  await click('[data-pw=close]');await wait('.item');
  assert.match(await q('.item').innerText(),/Example-1/);
  assert.match(await q('.item').innerText(),/21\s000/);
  await page.reload();await wait('.item');
  assert.deepEqual(errors,[]);assert.deepEqual(external,[]);assert.deepEqual(failures,[]);
  console.log('Clean start, CSV from the empty state and reload passed');
  return;
 }
 await wait('.item');
 console.log('Bootstrap',await page.evaluate(()=>[window.phoneData.items.length,window.phoneData.history.length,window.phoneFilters]));
 if(real){
  await shot('catalog');
  for(const w of [1440,1240,1024,850,780,768,390,375,320])await filterPanel(w);
  await width(390);await page.evaluate(()=>window.scrollTo(0,0));await shot('mobile');
  await click('.itemname');await wait('.detailhero');await width(390);await shot('detail-mobile');
  for(let i=0;i<6;i++){await click('[data-detail="tab:'+i+'"]');await width(320)}
  await act('back');await wait('.item');await width(1240);
  await saved(()=>act('view:tiles'));await shot('grid');
  await saved(()=>act('view:table'));await wait('[data-pick=columnSet]');await shot('table');
  await saved(()=>act('view:list'));await wait('.item');
  await q('[data-search]').fill('OnePlus Turbo 7');
  await page.waitForFunction(()=>window.phoneFilters.q==='OnePlus Turbo 7');
  await wait('.item .alert:has-text("B7")');
  assert.equal(await page.locator('.item').count(),1);
  const text=await q('#main').innerText();
  assert.doesNotMatch(text,/Оператор|Пожелания|Допуск и актуальность|Обязательные функции/);
  console.log('Responsive checks passed')
 }else{
  await page.waitForFunction(()=>document.querySelector('img[data-photo=e]')?.naturalWidth>0);
  assert.equal(await q('img[data-photo=e]').getAttribute('src'),'/photos/E.png');
  assert.equal(await page.locator('[data-model=F]').count(),0);
  async function watch(selector,kind){
   await click(selector);await wait('#pw-editor');
   await saved(()=>click('#pw-editor [type=submit]'));
   await click('[data-pw=close]');
   assert.equal(await page.evaluate(()=>window.phoneData.settings.watches.at(-1).kind),kind);
  }
  await click('[data-model="Ж"] [data-do=model][data-prices]');
  await click('[data-detail="tab:4"]');
  const values=()=>page.locator('.chart circle title').allTextContents();
  assert.match((await values()).join(' '),/17\s700.*16\s000/);
  await click('[data-detail="graph:0"]');assert.equal((await values()).length,3);
  await act('back');await wait('.item');
  await filterPanel(1040);
  await click(f('ram')+'[value="8"]');await click(f('storage')+'[value="256"]');
  await q(f('condition')).selectOption('new');
  const ids=()=>page.locator('.item').evaluateAll(all=>all.map(r=>r.dataset.model));
  assert.deepEqual((await ids()).sort(),['A','Ж']);
  assert.deepEqual(await page.evaluate(()=>window.phoneFilters.ram),[8]);
  await watch('[data-watch=search]','search');
  await watch('[data-model=A] [data-watch=model]','model');
  await click('[data-model=A] [data-do=model][data-prices]');
  await watch('[data-watch=variant]','variant');
  await watch('[data-offer=a1] [data-watch=offer]','offer');
  await click('[data-detail^="version:"]:has-text("Европа")');
  assert.match(await q('.detailhero .price').innerText(),/16\s500/);
  await click('[data-detail^="color:"]:has-text("Чёрный")');
  assert.match(await q('.detailhero .price').innerText(),/18\s000/);
  assert.equal(await page.locator('[data-offer]').count(),1);
  await click('[data-detail=any]');assert.match(await q('.detailhero .price').innerText(),/16\s500/);
  await act('back');await wait('.item');
  await saved(()=>click('[data-model="A"] [data-do=add-compare]'));
  assert.equal(await page.evaluate(()=>window.phoneData.settings.ui.cmp.length),2);
  await act('cmp');await wait('.cm-matrix');
  await q('[data-cm=only]').check();assert.equal(await page.locator('[data-metric=memory]').count(),0);
  await wait('[data-metric=battery]');await act('back');await wait('.item');
  await saved(()=>act('heart'));await saved(()=>act('view:tiles'));
  await saved(()=>act('view:table'));await wait('[data-pick=columnSet]');
  await act('cm-edit');await q('[data-cm=name]').fill('Экран и ширина');await act('cm-add');
  await saved(()=>act('cm-save'));
  await act('cm-edit');await q('[data-cm=name]').fill('Мой вариант');
  await click('[data-do=cm-shift][data-step="-1"]:enabled');await saved(()=>act('cm-save'));
  await saved(()=>choose('columnSet','network'));
  await page.reload();await wait('[data-pick=columnSet]');
  const sets=await page.evaluate(()=>window.phoneData.settings.ui.table.custom);
  assert.equal(sets.length,2);assert.notDeepEqual(sets[0].keys,sets[1].keys);
  assert.equal(await q('[data-pick=columnSet]').inputValue(),'network');
  await saved(()=>act('view:list'));
  await saved(()=>choose('profile','default'));
  assert.equal(await page.evaluate(()=>window.phoneFilters.budget),20000);
  assert(!(await ids()).includes('C'));
  assert((await ids()).indexOf('E')<(await ids()).indexOf('B'));
  await act('manage-profile');
  await q('[name=profileName]').fill('Моя подборка');await q('[name=program]').check();
  await saved(()=>click('#profile-dialog [type=submit]'));
  await wait('[data-model=C]');assert.match(await q('[data-model=C]').innerText(),/19\s500/);
  const mine=await q('[data-pick=profile]').inputValue();
  await click(f('ram')+'[value="8"]');await saved(()=>choose('profile','all'));await saved(()=>choose('profile',mine));
  assert((await page.evaluate(()=>window.phoneFilters.ram)).includes(8));
  await saved(()=>choose('profile','all'));
  await click('[data-model=A] [data-do=model][data-prices]');await wait('.detailhero');
  const direct=page.url();await page.reload();await wait('.detailhero');
  assert.equal(page.url(),direct);await wait('[data-offer=a1]');
  await saved(()=>click('[data-offer=a1] [data-detail^="favorite:"]'));
  await saved(()=>click('[data-offer=a2] [data-detail^="block:"]'));
  assert.equal(await page.locator('[data-offer=a2]').count(),0);
  await act('manage-profile');await saved(()=>act('unblock'));await act('cancel-profile');await wait('[data-offer=a2]');
  await act('cat');await wait('.item');
  await context.setOffline(true);await wait('h1:has-text("Сервис недоступен")');
  await context.setOffline(false);await wait('.item');
  console.log('State, prices, seller, profiles, reload, offline passed')
 }
 assert.deepEqual(errors,[]);assert.deepEqual(external,[]);
 assert.deepEqual(failures,[]);
 }finally{await browser.close()}
})().catch(e=>{console.error(e.stack);process.exitCode=1});
