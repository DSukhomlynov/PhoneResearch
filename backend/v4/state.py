"""Isolated SQLite state. Workspace observations are explicitly imported, never packaged."""
from __future__ import annotations

import copy
import datetime as dt
import hashlib
import json
from pathlib import Path
import sqlite3
import threading
import time

from . import VERSION, pricing, watch, channels, feeds
from .history import fill_rates

ROOT = Path(__file__).resolve().parents[2]
UTC = dt.timezone.utc
MAX_BYTES = 40 * 1024 * 1024
ITEM_KEYS = set("""id model_id model brand version_id title part_number external_id code market ram_gb storage_gb
color condition available seller platform url source_url amount currency checked_at stale expired release fact_scope
firmware system sales_market listing_active conflict technical transaction purchase network_score wallet_ua full_ru
screen width weight height battery shape warning overall exact approved route_id last_success routes_historical
price_verified conflict_fields score score_approved reference_specs import_offer archived_copy explicit_removed
seller_rating seller_rating_scale seller_rating_url seller_since seller_reviews negative_reviews region_source
signal_issue signal_source delivery_ua orderable taxes_included discounts seller_market_claim verification_note
source_date evidence_date source_market note fresh_hours warranty rating_source seller_review_count price_source
taxes_verified customs_value fiscal_amount photo_url risk band_advisory proof_count availability_url shape_source
processor chipset display_type refresh_hz camera charging_w reviews review_url
scope_match warning_type context_warning score_cap signal_severity catalog_status replaced_by check_failed
refresh_error last_error seller_id invoice_amount invoice_currency personal_shipment combined_shipment
conditional_price_uah discount_terms discount_terms_url stale_reason previous_uah
terms_checked_at terms_url shipment_note shipping_basis spec_warning spec_scope""".split())


def stamp():
    return dt.datetime.now(UTC).isoformat(timespec='seconds')


def dump(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def default_settings():
    return dict(ui={}, watches=[], blocked_sellers=[], favorite_sellers=[], programs=[],
                budget=0, catalog_interval=720, schedule_enabled=False, allowed_sources=[],
                channels=dict(site=True, browser=False, telegram=False, email=False))


def blank():
    return dict(schema=4, revision=0, settings=default_settings(), items=[], history=[],
                events=[], seen=[], last={}, rates={'UAH': 1}, defaults={}, jobs=[])


def identity(row):
    if not row.get('model_id'):
        name = ' '.join(str(row.get('model') or row.get('title') or row['id']).strip().lower().split())
        row['model_id'] = 'local-' + hashlib.sha256(name.encode()).hexdigest()[:20]
    if not row.get('brand') and row.get('model'):
        row['brand'] = row['model'].split(' ')[0]
    return row


def clean_item(row):
    item=identity({k:v for k,v in row.items() if k in ITEM_KEYS})
    item.pop('photo_url',None)
    return item


def check_settings(s):
    if not isinstance(s, dict) or set(s) - set(default_settings()):
        raise ValueError('Неизвестная настройка')
    if type(s.get('schedule_enabled')) is not bool or not isinstance(s.get('ui'), dict):
        raise ValueError('Неверный формат настроек')
    if type(s.get('budget')) not in (float, int) or not 0 <= s['budget'] <= 10**9:
        raise ValueError('Некорректный бюджет')
    if len(dump(s).encode()) > 1800000:
        raise ValueError('Настройки слишком велики')
    for key in ('favorite_sellers', 'blocked_sellers', 'programs', 'allowed_sources'):
        if not isinstance(s.get(key), list) or not all(isinstance(v, str) and len(v) <= 512 for v in s[key]):
            raise ValueError('Некорректный список')
    if set(s['allowed_sources']) - {r['id'] for r in feeds.registry() if r.get('allowed')}:
        raise ValueError('Для площадки нет разрешённого способа чтения')
    watch.validate(s)


def hist(row, date=None):
    return {**{k:row.get(k) for k in ('id','seller_key','platform','seller','currency','available',
            'amount','channel','price_uah','ram_gb','storage_gb','color','version_id','condition')},
            'time':date or row.get('checked_at'), 'stale':bool(row.get('stale'))}


def point_key(p):
    try:
        date=dt.datetime.fromisoformat(p['time'].replace('Z','+00:00')).astimezone(UTC)
    except (KeyError,TypeError,AttributeError,ValueError):
        date=p.get('time')
    return (p['id'],date,p.get('available'),p.get('amount'),p.get('currency'))


def workspace(base=ROOT):
    state = blank()
    items = read(base/'exports/08-v3/offers.json')['items']
    state['items'] = [clean_item(r) for r in items]
    old = {r['id']:r for r in state['items']}
    terms = base/'research/07-v4/baseline-terms.json'
    applied = set()
    if terms.is_file():
        for proof in read(terms):
            row=old.get(proof['id'])
            if (not row or not row.get('import_offer') or proof['id'] in applied
                    or not row.get('url') or row['url']!=proof['url']
                    or not row.get('checked_at') or row['checked_at']!=proof['expected_checked_at']):
                raise ValueError('Условия ввоза не совпадают с исходным предложением')
            applied.add(proof['id'])
            fields=('taxes_included','orderable','personal_shipment','terms_checked_at',
                    'shipment_note','shipping_basis')
            row.update({key:proof[key] for key in fields if key in proof})
            if proof.get('refs'):
                row['terms_url']=proof['refs'][0]
    seen = set()
    for h in read(base/'data/verified/07-v3/history.json'):
        r = old.get(h['id'])
        if not r or not h.get('time'):
            continue
        ua = not r.get('import_offer') and r.get('sales_market')=='UA'
        priced = (ua and r.get('route_id') and not r.get('conflict') and not r.get('routes_historical')
                  and h.get('available') is True and h.get('currency')=='UAH' and not h.get('archive'))
        price = h.get('amount') if priced else None
        point = hist(dict(r, amount=h.get('amount'), currency=h.get('currency'), available=h.get('available'),
                          price_uah=price, stale=bool(h.get('archive')), channel='ua' if ua else 'import',
                          seller_key=(str(r['platform'])+'::'+str(r['seller'])).casefold()), h['time'])
        state['history'].append(point)
        seen.add(h['id'])
    extra = base/'data/verified/07-v4/offers.json'
    if extra.is_file():
        rows = read(extra)
        if isinstance(rows, dict):
            rows = rows['items']
        for row in rows:
            rec = clean_item(row)
            if rec['id'] in old:
                raise ValueError('Повтор кода предложения в дополнении')
            old[rec['id']] = rec
            state['items'].append(rec)
    settings = state['settings']
    enriched = pricing.enrich(state['items'],settings,state['rates'])
    totals = {point_key(hist(r)):r['total'] for r in enriched if r['id'] in applied
              and r.get('taxes_included') is True and r['eligible'] and not r['price_estimated']}
    for p in state['history']:
        if p['id'] in applied and not p.get('stale') and p.get('price_uah') is None:
            p['price_uah']=totals.get(point_key(p))
    for r in enriched:
        if r['id'] not in seen:
            state['history'].append(hist(r))
    pref = base/'private/preferences.json'
    if pref.exists():
        d = read(pref).get('profiles',{}).get('mother',{})
        if d:
            state['defaults'] = dict(budget=d.get('target_delivered_uah',0),
                ram_min=d.get('minimum_ram_gb',0),storage_min=d.get('minimum_storage_gb',0),
                preferred_shape=d.get('preferred_screen'), preferred_battery=d.get('battery_target_min_mah'),
                preferred_memory=d.get('ideal_ram_storage_gb'), alternate_memory=d.get('also_preferred_ram_storage_gb'))
            defaults=state['defaults']
            defaults.update(name=d.get('name') or 'Основной профиль',priority='balanced',programs=[],
                            filters=dict(budget=defaults['budget'], condition='new',
                                ram=[str(i) for i in (1,2,3,4,6,8,12,16,18,24,32) if i>=defaults['ram_min']],
                                storage=[str(i) for i in (32,64,128,256,512,1024,2048) if i>=defaults['storage_min']]))
    return state


def validate_state(s):
    if not isinstance(s,dict) or s.get('schema')!=4 or set(s)!=set(blank()):
        raise ValueError('Ожидается архив PhoneResearch 4')
    check_settings(s['settings'])
    for key in ('items','history','jobs','events'):
        if not isinstance(s[key], list) or any(not isinstance(r,dict) for r in s[key]):
            raise ValueError('Повреждены записи базы')
    if not isinstance(s['last'],dict) or not isinstance(s['rates'],dict) or not isinstance(s['seen'],list):
        raise ValueError('Неверная структура архива')
    if len({r['id'] for r in s['items']})!=len(s['items']):
        raise ValueError('Идентификаторы предложений должны быть уникальны')
    pricing.enrich(s['items'], s['settings'], s['rates'])


class Storage:
    def __init__(self, directory, seed=None, scheduler=False):
        directory = Path(directory)
        directory.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.photos=directory/'photos'
        self.guard = sqlite3.connect(directory/'instance.sqlite3',timeout=.5,check_same_thread=False)
        try:
            self.guard.execute('BEGIN EXCLUSIVE')
        except sqlite3.OperationalError as exc:
            self.guard.close()
            raise ValueError('У этой базы уже есть активный экземпляр') from exc
        self.lock = threading.RLock()
        self.busy = threading.Lock()
        self.scheduler = scheduler
        self.db = sqlite3.connect(directory/'catalog.sqlite3',check_same_thread=False)
        self.db.execute('CREATE TABLE IF NOT EXISTS snapshots (id INTEGER PRIMARY KEY CHECK(id=1),body TEXT NOT NULL)')
        row = self.db.execute('SELECT body FROM snapshots WHERE id=1').fetchone()
        try:
            if row and seed:
                raise ValueError('Для загрузки архива или исходных данных нужна пустая папка')
            self.data=json.loads(row[0]) if row else seed() if seed else blank()
            validate_state(self.data)
            if not row:
                self._commit(self.data)
        except Exception:
            self.close()
            raise

    def close(self):
        self.db.close()
        self.guard.close()

    def _commit(self,data):
        data['revision']+=1
        raw=dump(data)
        if len(raw.encode())>MAX_BYTES:
            raise ValueError('Достигнут предел локального хранилища')
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO snapshots VALUES (1,?)',(raw,))
        self.data=data

    def backup(self,path,move=False):
        with self.lock:
            snap=copy.deepcopy(self.data)
            suspend=move and snap['settings']['schedule_enabled']
            if suspend:
                snap['settings']['schedule_enabled']=False
            encoded=dump(snap)
            with Path(path).open('x',encoding='utf-8') as f:
                f.write(dump(dict(schema='pr4-backup',sha256=hashlib.sha256(encoded.encode()).hexdigest(),payload=snap)))
            if suspend:
                self._commit(snap)

    def settings(self,patch,base_revision=None):
        with self.lock:
            if base_revision is not None and base_revision!=self.data['revision']:
                return False
            if not isinstance(patch,dict):
                raise ValueError('Ожидается словарь')
            s=self.data['settings'] | patch
            if isinstance(patch.get('ui'),dict):
                s['ui']=self.data['settings']['ui'] | patch['ui']
            check_settings(s)
            self._commit(dict(self.data,settings=s))
            return True

    def snapshot(self):
        with self.lock:
            d=self.data
            items=pricing.enrich(d['items'],d['settings'],d['rates'])
            if self.photos.is_dir() and not self.photos.is_symlink():
                by_key={f.stem:'/photos/'+f.name for f in self.photos.iterdir()
                        if f.suffix in ('.jpg','.png','.webp') and f.is_file() and not f.is_symlink()}
                for item in items:
                    key=next((k for k in (item.get('id'),item.get('version_id'),item.get('model_id')) if k in by_key),None)
                    if key:
                        item['photo_url']=by_key[key]
            sources=[]
            for src in feeds.registry():
                relevant=[x for x in items if x.get('platform')==src['id']]
                periods=[watch.interval_minutes(x,d['settings'],src) for x in (relevant or [{}])]
                allowed=[x for x in periods if x]
                sources.append(dict(src,count=len(relevant),effective_minutes=min(allowed,default=None),
                                    last=d['last'].get(src['id'])))
            return dict(version=VERSION,**{k:d[k] for k in ('revision','settings','rates','history','defaults','jobs')},
                        items=items,channels=channels.status(),sources=sources,events=d['events'][-300:],
                        scheduler_enabled=self.scheduler,server_time=stamp())

    def apply(self,result,source='supplier',rates=None):
        send=[]
        with self.lock:
            d=self.data
            s=d['settings']
            inputs=[identity(dict(r)) for r in result['items']]
            if len({r['id'] for r in inputs})!=len(inputs):
                raise ValueError('Повтор предложения')
            old=pricing.enrich(d['items'],s,d['rates'])
            fx=rates or d['rates']
            new=pricing.enrich(inputs,s,fx)
            changed={r['id'] for key in ('candidates','changes') for r in result.get(key,[])}
            known={point_key(p) for p in d['history'] if p.get('id') in changed}
            points=[p for p in (hist(r) for r in new if r['id'] in changed and r.get('checked_at'))
                    if point_key(p) not in known]
            send=watch.evaluate(old,new,s,d['seen'],history=d['history']) if not rates else []
            log=dict(source=source,at=stamp(),status=result['status'],changed=len(points),
                     added=len(result.get('candidates',[])),errors=result.get('errors',[])[:15])
            history=fill_rates(d['history'],new,fx) if rates else d['history']
            self._commit(dict(d,items=inputs,rates=fx,history=history+points,
                events=d['events']+send,seen=d['seen']+[e['id'] for e in send],jobs=([log]+d['jobs'])[:60]))
        if send:
            statuses={}
            for event in send:
                try:
                    statuses[event['id']]=channels.deliver(event,s)
                except Exception:
                    statuses[event['id']]={'status':'error'}
            with self.lock:
                logs=[dict(e,delivery=statuses[e['id']]) if e['id'] in statuses else e for e in self.data['events']]
                self._commit(dict(self.data,events=logs))
        return log

    def ingest(self,source,content,fmt):
        if not isinstance(content,str) or not isinstance(source,str) or fmt not in ('json','xml','csv'):
            raise ValueError('Ожидается XML, JSON или CSV в UTF-8')
        with self.busy:
            result=feeds.import_feed(copy.deepcopy(self.data['items']),source,content,fmt)
            return self.apply(result,source)

    def refresh(self,key,automatic=False):
        with self.busy:
            with self.lock:
                d=self.data
                src=next((s for s in feeds.registry() if s['id']==key),None)
                if not src or not src.get('allowed'):
                    raise ValueError('Источник допускает только ссылку или файл')
                prefs=d['settings']
                if automatic and not (self.scheduler and prefs['schedule_enabled']):
                    return
                now=time.time()
                rec=d['last'].get(key,{})
                if rec.get('next',0)>now:
                    if automatic:
                        return
                    raise ValueError('Срок повторного обращения ещё не наступил')
                rows=pricing.enrich(d['items'],prefs,d['rates'])
                rate=src['mode']=='rate'
                target=[{}] if rate else [r for r in rows if r.get('platform')==key and r.get('url')]
                previous=rec.get('due',{})
                due=previous.copy()
                ids=[]
                for row in target:
                    mins=watch.interval_minutes(row,prefs,src)
                    if not mins:
                        continue
                    code=row.get('id','rate')
                    if automatic and due.get(code,0)>now:
                        continue
                    due[code]=now+mins*60
                    ids.append(code)
                if not ids:
                    if automatic:
                        return
                    raise ValueError('Нет разрешённых карточек для обновления')
                rec=dict(at=stamp(),next=now+src['min_interval_minutes']*60,due=due)
                self._commit(dict(d,last={**d['last'],key:rec}))
            try:
                if rate:
                    fx=feeds.nbu_rates()
                    return self.apply(dict(items=d['items'],status='ok'),key,{**fx['rates'],'date':fx['date']})
                result=feeds.refresh(copy.deepcopy(d['items']),key,allowed=True,ids=ids)
            except (ValueError,TimeoutError,OSError):
                failed=set() if rate else set(ids)
                raw=[dict(r,stale=True,last_attempt_at=stamp(),refresh_error='Источник недоступен')
                     if r.get('id') in failed else r for r in d['items']]
                result=dict(items=raw,status='error',errors=[dict(message='Источник недоступен')])
            if result.get('deferred') or result.get('retry_after'):
                with self.lock:
                    deferred=set(result.get('deferred',[]))
                    amended={k:previous.get(k,0) if k in deferred else v for k,v in due.items()}
                    rec=dict(rec,due=amended,next=max(rec['next'],time.time()+(result.get('retry_after') or 0)))
                    self._commit(dict(self.data,last={**self.data['last'],key:rec}))
            return self.apply(result,key)

    def cycle(self,stop):
        while not stop.wait(30):
            s=self.data['settings']
            if not s.get('schedule_enabled') or not self.scheduler:
                continue
            for key in s['allowed_sources']:
                if stop.is_set():
                    return
                try:
                    self.refresh(key,automatic=True)
                except (ValueError,TimeoutError,OSError):
                    continue


def restore(path):
    path=Path(path)
    if path.stat().st_size>MAX_BYTES+4096:
        raise ValueError('Превышен размер архива')
    archive=read(path)
    if not isinstance(archive,dict) or archive.get('schema')!='pr4-backup':
        raise ValueError('Неизвестный архив')
    data=archive['payload']
    if hashlib.sha256(dump(data).encode()).hexdigest()!=archive['sha256']:
        raise ValueError('Архив повреждён')
    validate_state(data)
    data['settings']['schedule_enabled']=False
    return data
