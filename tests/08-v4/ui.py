"""Local UI checks with a temporary v4 server and no profile, cache, polling or external fetches."""
import sys,threading,subprocess,tempfile,shutil
from contextlib import closing
from datetime import datetime,timedelta,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from backend.v4 import state,pricing,server

def seed():
    bundle=state.blank()
    now=datetime.now(timezone.utc)-timedelta(minutes=10)
    stamp=now.isoformat()
    def row(key,model='A',amount=19990,**updates):
        entry=dict(id=key,model_id=model,model='Проверка '+model,brand='Проверка',version_id=model+'-eu',
          market='EU',ram_gb=8,storage_gb=256,condition='new',color='Чёрный',
          checked_at=stamp,stale=False,orderable=True,available=True,price_verified=True,
          amount=amount,currency='UAH',sales_market='UA',import_offer=False,
          seller='Первый',platform='example.test',url='https://example.test/'+key,
          screen=6.55,weight=190,width=72,battery=6100,shape='Плоский',score=8,network_score=8,
          seller_rating=4.7,seller_reviews=23,seller_since='2021',negative_reviews=2)
        entry.update(updates)
        bundle['items'].append(entry)
    row('a1',amount=18000)
    row('a2',amount=16500,color='Зелёный',seller='Второй',seller_rating=3.7)
    row('a3',amount=15500,market='CN',version_id='A-cn',battery=6800,seller='Второй')
    row('a4',amount=12000,market='US',version_id='A-us',storage_gb=128)
    row('a5',amount=10000,condition='used')
    row('a6',amount=9000,condition=None)
    row('b','B',amount=19990,delivery=150,ram_gb=12,storage_gb=512,signal_issue=True,warning='Проблема связи')
    row('c','C',amount=21000,ram_gb=12,storage_gb=512,discounts=[dict(label='Скидка банка',program='TEST',
          verified=True,price=19500,until=(now+timedelta(days=1)).isoformat())])
    row('d','D',amount=10000,storage_gb=128)
    row('d2','D',amount=9000,ram_gb=4)
    row('e','E',amount=19990,ram_gb=12,storage_gb=512)
    row('f','F',amount=5000,import_offer=True,orderable=False)
    for key,amount,seller,foreign in [('u1',18500,'Первый',False),('u2',17700,'Второй',False),
        ('f1',16700,'Первый',True),('f2',16000,'Второй',True)]:
        row(key,'Ж',amount,seller=seller,import_offer=foreign,taxes_included=foreign)
    bundle['defaults']=dict(budget=20000,ram_min=8,storage_min=256,preferred_memory=[12,512],
                            alternate_memory=[12,256],preferred_battery=6000,preferred_shape='flat_micro')
    for r in pricing.enrich(bundle['items'],bundle['settings'],bundle['rates']):
        bundle['history'].append(state.hist(r))
    return bundle

def run():
    with tempfile.TemporaryDirectory() as temp:
        tmp=Path(temp)
        source=state.blank if '--empty' in sys.argv else seed
        if '--research' in sys.argv:
            for path in ['exports/08-v3/offers.json','data/verified/07-v3/history.json',
                         'data/verified/07-v4/offers.json','research/07-v4/baseline-terms.json']:
                if (ROOT/path).is_file():
                    (tmp/path).parent.mkdir(parents=True,exist_ok=True)
                    shutil.copyfile(ROOT/path,tmp/path)
            source=lambda:state.workspace(tmp)
        with closing(state.Storage(tmp/'db',source,scheduler=False)) as db:
            if source is seed:
                db.photos.mkdir(exist_ok=True)
                # Static test asset exercises the local image route in the disposable DB.
                shutil.copyfile(ROOT/'backend/v4/web/app192.png',db.photos/'E.png')
            with server.Server(db,port=0) as srv:
                thread=threading.Thread(target=srv.serve_forever,kwargs={'poll_interval':0.05})
                thread.start()
                try:
                    url='http://127.0.0.1:'+str(srv.server_port)
                    assert srv.server_port not in (8787,8794)
                    subprocess.run(['node','--preserve-symlinks',str(Path(__file__).with_suffix('.cjs')),
                                    url,*sys.argv[1:]],cwd=ROOT,check=True,timeout=160)
                    assert not db.scheduler and not db.data['settings']['schedule_enabled']
                finally:
                    srv.shutdown()
                    thread.join()
if __name__=='__main__':
    run()
