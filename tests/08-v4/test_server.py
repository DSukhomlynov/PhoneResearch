"""Local integration checks for the public v4 bundle; never use owner profiles."""
import contextlib
import http.client
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from backend.v4.server import Server
from backend.v4.state import Storage, workspace


class AppTest(unittest.TestCase):
    def setUp(self):
        self.ctx=contextlib.ExitStack()
        self.addCleanup(self.ctx.close)
        self.ctx.enter_context(patch.dict(os.environ,{'PHONES_PROXY_ORIGIN':'','PHONES_ALLOW_EXTERNAL':'0'}))
        self.path=Path(self.ctx.enter_context(tempfile.TemporaryDirectory()))
        self.store=self.ctx.enter_context(contextlib.closing(Storage(self.path)))
        self.http=self.ctx.enter_context(Server(self.store,0))
        thread=threading.Thread(target=self.http.serve_forever,kwargs={'poll_interval':.01},daemon=True)
        thread.start()
        self.ctx.callback(self.http.shutdown)
        self.host='127.0.0.1:'+str(self.http.server_port)

    def req(self,path,body=None,headers=None,status=200):
        with contextlib.closing(http.client.HTTPConnection(self.host,timeout=6)) as c:
            hs={'Content-Type':'application/json','X-CSRF-Token':self.http.token,**(headers or {})}
            c.request('GET' if body is None else 'POST',path,
                      None if body is None else json.dumps(body).encode(),headers=hs)
            r=c.getresponse()
            value=r.read()
            self.assertEqual(r.status,status,value[:140])
            self.assertEqual(r.headers.get('Cache-Control'),'no-store')
            self.assertIn("frame-ancestors 'none'",r.headers.get('Content-Security-Policy',''))
            return json.loads(value) if r.headers.get_content_type()=='application/json' else value

    def test_installable_app_assets_and_no_offline_cache(self):
        page=self.req('/').decode()
        self.assertIn('app.webmanifest',page)
        manifest=json.loads(self.req('/app.webmanifest'))
        self.assertEqual(manifest['display'],'standalone')
        icons={p['sizes']:self.req(p['src']) for p in manifest['icons']}
        for n in (192,512):
            png=icons[f'{n}x{n}']
            self.assertEqual(png[:4],b'\x89PNG')
            self.assertEqual(int.from_bytes(png[16:20],'big'),n)
            self.assertEqual(int.from_bytes(png[20:24],'big'),n)
        for file in ('style.css','app.js','pwa.js','watch.css','watch.js'):
            self.assertTrue(self.req('/'+file))
        worker=self.req('/sw.js').decode()
        self.assertNotIn('caches.open',worker)
        self.assertIn('503',worker)

    def test_local_origin_and_session_protection(self):
        self.req('/api/v4/bootstrap',headers={'Host':'example.invalid'},status=403)
        self.req('/api/v4/bootstrap',headers={'Origin':'https://example.invalid'},status=403)
        self.req('/api/v4/settings',{'budget':9000},headers={'X-CSRF-Token':''},status=403)
        self.req('/api/v4/settings',{'budget':9000},headers={'Origin':'https://invalid.example'},status=403)
        for f in ('/private/preferences.json','/state.py','/catalog.sqlite3','/sources.json'):
            self.req(f,status=404)
        self.assertEqual(self.req('/api/v4/bootstrap')['settings']['budget'],0)

    def test_private_proxy_requires_opt_in_and_separate_secret(self):
        proxy={'Host':'catalog.example','Origin':'https://catalog.example'}
        self.req('/',headers=proxy,status=403)
        self.http.proxy_origin=proxy['Origin']
        self.http.proxy_token='test-value-'*4
        self.req('/',headers=proxy,status=403)
        self.req('/',headers={**proxy,'X-Phones-Proxy':self.http.proxy_token})

    def test_snapshot_and_settings_do_not_change_on_bad_input(self):
        state=self.req('/api/v4/bootstrap')
        self.assertFalse(state['scheduler_enabled'])
        self.assertFalse(state['settings']['schedule_enabled'])
        self.assertEqual(state['items'],[])
        self.assertFalse(state['defaults'])
        self.req('/api/v4/settings',{'budget':-7},status=400)
        self.req('/api/v4/settings',{'unknown':1},status=400)
        self.req('/api/v4/settings',{'watches':[None]},status=400)
        self.req('/api/v4/refresh',{'source':'hotline.ua'},status=400)
        self.assertEqual(self.req('/api/v4/revision')['revision'],state['revision'])
        data=self.req('/api/v4/settings',{'ui':{'view':'tiles'},'programs':['club']})
        again=self.req('/api/v4/bootstrap')
        self.assertEqual(data['revision'],again['revision'])
        self.assertEqual(again['settings']['ui']['view'],'tiles')
        self.assertTrue(again['revision']>state['revision'])

    def test_settings_do_not_overwrite_the_other_device(self):
        endpoint='/api/v4/settings'
        first=self.req(endpoint,{'ui':{'fav':['one'],'view':'list','profile':'all'}})
        second=self.req(endpoint,{'ui':{'fav':[]},'base_revision':first['revision']})
        conflict=self.req(endpoint,{'ui':{'fav':['one'],'view':'tiles'},
                                     'base_revision':first['revision']},status=409)
        self.assertEqual(conflict['code'],'stale_revision')
        self.assertEqual(self.req('/api/v4/revision')['revision'],second['revision'])
        latest=self.req(endpoint,{'ui':{'view':'tiles'},'base_revision':second['revision']})
        self.assertEqual(latest['settings']['ui'],{'view':'tiles','fav':[],'profile':'all'})
        self.req(endpoint,{'base_revision':True},status=400)
        self.req(endpoint,{'base_revision':-1},status=400)

    def test_shipping_terms_belong_to_one_exact_observation(self):
        def save(path, value):
            target=self.path/path
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_text(json.dumps(value),encoding='utf-8')
        row=dict(id='a',model='Example',seller='A',url='https://shop.example/a',
                 import_offer=True,platform='shop.example',currency='UAH',amount=9500,
                 price_verified=True,available=True,checked_at='2025-08-08T15:00:00+03:00')
        proof=dict(id='a',expected_checked_at=row['checked_at'],url=row['url'],
                   orderable=True,taxes_included=True,amount=1,available=False)
        save('exports/08-v3/offers.json',dict(items=[row]))
        save('data/verified/07-v3/history.json',[])
        filename='research/07-v4/baseline-terms.json'
        save(filename,[proof])
        merged=workspace(self.path)['items'][0]
        self.assertTrue(merged['taxes_included'])
        self.assertEqual(merged['amount'],9500)
        self.assertTrue(merged['available'])
        for invalid in (dict(id='b'),dict(url='https://shop.example/b'),
                        dict(expected_checked_at='2025-08-09T15:00:00+03:00')):
            save(filename,[proof|invalid])
            with self.assertRaises(ValueError):
                workspace(self.path)

    def test_new_catalog_price_drop_and_restored_ui(self):
        csv='platform,seller,sku,model,price,currency,available,condition,delivery_ua,import_offer,ram_gb,storage_gb\nshop.example,Test,A1,Example-1,21000,UAH,true,new,true,false,12,256'
        post=lambda text:self.req('/api/v4/import',{'format':'csv','content':text})
        data=post(csv)
        self.assertEqual(len(data['items']),1,data.get('result'))
        row=data['items'][0]
        self.assertEqual(row['price_uah'],21000)
        self.assertFalse(row['fully_verified'])
        self.req('/api/v4/settings',{'watches':[dict(id='a',kind='model',model_id=row['model_id'],
            strict=False,triggers=['target','drop'],target=20000,drop=5,interval=30)]})
        data=post(csv.replace('21000','19000'))
        self.assertEqual(len(data['events']),1,data.get('result'))
        self.assertEqual(set(data['events'][0]['reasons']),{'target','drop'})
        self.assertEqual(data['events'][0]['channels'],['site'])
        self.assertEqual(len(data['history']),2)
        self.assertEqual(len(post(csv.replace('21000','19000'))['events']),1)

    def test_local_photo_without_exporting_personal_files(self):
        self.store.photos.mkdir()
        (self.store.photos/'test.jpg').write_bytes(b'photo')
        self.assertEqual(self.req('/photos/test.jpg'),b'photo')
        self.req('/photos/secret.json',status=404)


if __name__=='__main__':
    unittest.main()
