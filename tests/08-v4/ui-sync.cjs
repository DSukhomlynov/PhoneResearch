'use strict';
// Two browsers and one real disposable server. Simulate intervening writes
// before the next regular revision poll, without mocking the settings API.
const assert=require('node:assert/strict');
module.exports=async function concurrent(browser,url){
 const errors=[],requests=[],responses=[];
 const pc=await client(1250);
 async function client(width){
  const context=await browser.newContext({viewport:{width,height:820},serviceWorkers:'block',locale:'ru-RU'});
  const page=await context.newPage();
  await context.route('**/*',route=>{
   if(new URL(route.request().url()).origin!==url){errors.push('external');return route.abort()}
   return route.continue();
  });
  page.setDefaultTimeout(5000);
  page.on('pageerror',e=>errors.push(e.message));
  page.on('request',r=>{if(r.url().endsWith('/settings'))requests.push(r.postDataJSON())});
  page.on('response',r=>{if(r.url().endsWith('/settings'))responses.push(r.status())});
  await page.goto(url);await page.locator('.item').first().waitFor();
  return page;
 }
 const click=(p,key)=>p.locator('[data-do="'+key+'"]').first().click();
 const read=p=>p.evaluate(()=>({ui:window.phoneData.settings.ui,filters:window.phoneFilters,revision:window.phoneData.revision}));
 const sync=p=>p.evaluate(async()=>{
  const d=await (await fetch('/api/v4/bootstrap',{cache:'no-store'})).json();
  document.dispatchEvent(new CustomEvent('phones-refresh',{detail:d}));
 });
 const wait=(p,n)=>p.waitForFunction(rev=>window.phoneData.revision>=rev,n);
 const v=(await read(pc)).revision;
 await click(pc,'heart');await wait(pc,v+1);
 assert.deepEqual(Object.keys(requests[0].ui),['fav']);assert.equal(requests[0].base_revision,v);
 const phone=await client(375);
 await click(phone,'filters');await phone.locator('[data-filter="ram"][value="8"]').click();
 await phone.keyboard.press('Escape');
 await click(pc,'heart');await wait(pc,v+2);
 assert.equal((await read(phone)).ui.fav.length,1);
 await click(phone,'view:tiles');await wait(phone,v+3);
 const after=await read(phone);
 assert.deepEqual(after.ui.fav,[]);assert.equal(after.ui.view,'tiles');
 assert.deepEqual(after.filters.ram,[8]);
 assert.deepEqual(requests.slice(-2),[v+1,v+2].map(base_revision=>({ui:{view:'tiles'},base_revision})));
 assert.deepEqual(responses.slice(-2),[409,200]);
 await click(pc,'view:table');await wait(pc,v+3);
 await pc.locator('#pr-notice:has-text("на другом устройстве")').waitFor();
 assert.equal((await read(pc)).ui.view,'tiles');
 assert.equal(responses.at(-1),409);
 assert.equal(await pc.locator('[data-do="view:tiles"][aria-pressed=true]').count(),1);

 let release,started;
 const hold=new Promise(resolve=>{release=resolve});
 const sent=new Promise(resolve=>{started=resolve});
 await phone.route('**/api/v4/settings',async route=>{started();await hold;await route.continue()},{times:1});
 await click(phone,'view:list');await sent;
 await click(phone,'add-compare');
 await click(pc,'heart');await wait(pc,v+4);
 await sync(phone);
 assert.equal(await phone.locator('[data-do="view:list"][aria-pressed=true]').count(),1);
 assert.equal(await phone.locator('[data-do="add-compare"][aria-pressed=true]').count(),1);
 assert.equal((await read(phone)).ui.fav.length,1);
 assert.deepEqual((await read(phone)).filters.ram,[8]);
 release();
 await wait(phone,v+6);
 const done=await read(phone);
 assert.equal(done.ui.fav.length,1);assert.equal(done.ui.view,'list');assert(done.ui.cmp.length>=1);
 assert.deepEqual(done.filters.ram,[8]);
 assert.deepEqual(requests.slice(-2).map(r=>Object.keys(r.ui)),[['view'],['cmp']]);
 assert.deepEqual(requests.slice(-2).map(r=>r.base_revision),[v+4,v+5]);
 await sync(pc);
 assert.deepEqual((await read(pc)).ui,done.ui);
 assert.deepEqual(errors,[]);
 console.log('Two contexts, 409 rebase, same field conflict, delayed POST and incoming refresh, local filters and queued edits OK',responses);
};
