"""Local catalog server. No network refresh or public binding at startup."""
import argparse
import contextlib
import gzip
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from .state import ROOT, Storage, dump, restore, workspace

PUBLIC = ROOT/'frontend/v4'
CONTROL = Path(__file__).parent/'web'
TYPES = {'.html':'text/html; charset=UTF-8','.js':'text/javascript; charset=UTF-8',
         '.css':'text/css; charset=UTF-8','.svg':'image/svg+xml','.png':'image/png',
         '.webmanifest':'application/manifest+json','.webp':'image/webp','.jpg':'image/jpeg'}
MAX_REQUEST = 5*1024*1024


def reject(value):
    raise ValueError('Недопустимое число')


class Handler(BaseHTTPRequestHandler):
    server_version = 'PhoneResearch'
    sys_version = ''
    def log_message(self,*args):
        pass

    def _reply(self,code,payload,mime='application/json; charset=UTF-8'):
        raw=payload if isinstance(payload,bytes) else dump(payload).encode()
        zip_it=len(raw)>1024 and 'gzip' in self.headers.get('Accept-Encoding','')
        if zip_it:
            raw=gzip.compress(raw,compresslevel=2)
        self.send_response(code)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(len(raw)))
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Cache-Control','no-store')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        if zip_it:
            self.send_header('Content-Encoding','gzip')
        self.end_headers()
        if self.command!='HEAD':
            self.wfile.write(raw)

    def _allowed(self):
        host=self.headers.get('Host','').lower()
        origin=self.headers.get('Origin')
        server=self.server
        if host==f'127.0.0.1:{server.server_port}':
            expected='http://'+host
        elif server.proxy_origin and host==server.proxy_origin[8:] and secrets.compare_digest(
                self.headers.get('X-Phones-Proxy','').encode(),server.proxy_token.encode()):
            expected=server.proxy_origin
        else:
            return False
        if self.headers.get('Sec-Fetch-Site')=='cross-site' and self.path!='/':
            return False
        return origin in (None,expected) and len(self.headers.get_all('Host',[]))==1

    def _data(self,extra=None):
        data=self.server.store.snapshot()
        data.update(csrf=self.server.token)
        if extra:
            data['result']=extra
        return self._reply(200,data)

    def do_GET(self):
        if not self._allowed():
            return self._reply(403,{'error':'Неверный адрес сервиса'})
        path=self.path.partition('?')[0]
        if path=='/api/v4/bootstrap':
            return self._data()
        if path=='/api/v4/revision':
            return self._reply(200,{'revision':self.server.store.data['revision']})
        if path=='/':
            path='/index.html'
        if re.fullmatch(r'/photos/[a-zA-Z0-9_-]{1,150}[.](?:webp|png|jpg)',path):
            folder=self.server.store.photos
            image=folder/path[8:]
            if (not folder.is_symlink() and not image.is_symlink() and image.is_file()
                    and image.resolve().parent==folder.resolve() and image.stat().st_size <= MAX_REQUEST):
                return self._reply(200,image.read_bytes(),TYPES[image.suffix])
        if re.fullmatch('/[A-Za-z0-9_-]+[.][a-z]+',path):
            name=path[1:]
            static=CONTROL/name
            if not static.is_file():
                static=PUBLIC/name
            if static.suffix in TYPES and static.is_file() and not static.is_symlink():
                return self._reply(200,static.read_bytes(),TYPES[static.suffix])
        self._reply(404,{'error':'Страница не найдена'})

    do_HEAD=do_GET

    def do_POST(self):
        if not self._allowed() or not secrets.compare_digest(
                self.headers.get('X-CSRF-Token','').encode(),self.server.token.encode()):
            return self._reply(403,{'error':'Обновите страницу и повторите действие'})
        try:
            if self.headers.get_content_type()!='application/json':
                raise ValueError('Нужен JSON')
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<=MAX_REQUEST:
                raise ValueError('Допустимый размер запроса до 5 МБ')
            payload=json.loads(self.rfile.read(size).decode('utf8'),parse_constant=reject)
            if not isinstance(payload,dict):
                raise ValueError('Ожидается объект')
            store=self.server.store
            if self.path=='/api/v4/settings':
                base=payload.pop('base_revision',None)
                if base is not None and (type(base) is not int or base<0):
                    raise ValueError('Неверный номер версии настроек')
                if not store.settings(payload,base):
                    return self._reply(409,dict(code='stale_revision',
                        error='Данные изменились на другом устройстве. Обновите страницу и повторите изменение.'))
                return self._data()
            if self.path=='/api/v4/import':
                return self._data(store.ingest(payload.get('source','supplier'),payload['content'],payload['format']))
            if self.path=='/api/v4/refresh':
                return self._data(store.refresh(payload['source']))
            return self._reply(404,{'error':'Нет такого действия'})
        except (KeyError,TypeError,OverflowError,RecursionError,AttributeError,UnicodeError,json.JSONDecodeError):
            self._reply(400,{'error':'Проверьте поля документа и кодировку UTF-8'})
        except ValueError as e:
            self._reply(400,{'error':str(e)[:260]})
        except (OSError,sqlite3.Error):
            self._reply(503,{'error':'Действие не завершено, проверьте хранилище или доступность источника'})


class Server(ThreadingHTTPServer):
    daemon_threads=False
    def __init__(self,store,port=8794):
        self.store=store
        self.token=secrets.token_urlsafe(32)
        self.proxy_origin=os.environ.get('PHONES_PROXY_ORIGIN','').lower().rstrip('/')
        self.proxy_token=os.environ.get('PHONES_PROXY_TOKEN','')
        if self.proxy_origin and (not re.fullmatch(r'https://[a-z0-9.-]+(?::[0-9]{1,5})?',self.proxy_origin)
                                  or len(self.proxy_token)<32):
            raise ValueError('Для частного HTTPS-прокси задайте точный адрес и отдельный ключ от 32 знаков')
        super().__init__(('127.0.0.1',port),Handler)

    def get_request(self):
        conn,addr=super().get_request()
        conn.settimeout(18)
        return conn,addr


def main(argv=None):
    parser=argparse.ArgumentParser(prog='python -m backend.v4.server')
    parser.add_argument('--data',type=Path,default=ROOT/'private/08-v4')
    parser.add_argument('--port',type=int,default=8794)
    parser.add_argument('--allow-schedule',action='store_true')
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--restore',type=Path)
    group.add_argument('--workspace',action='store_true')
    group.add_argument('--backup',type=Path)
    group.add_argument('--handoff',type=Path)
    args=parser.parse_args(argv)
    if args.workspace and (args.data/'catalog.sqlite3').is_file():
        args.workspace=False
    seed=workspace if args.workspace else (lambda:restore(args.restore)) if args.restore else None
    if (args.backup or args.handoff) and not (args.data/'catalog.sqlite3').is_file():
        parser.error('Не найдена база для переноса')
    with contextlib.closing(Storage(args.data,seed,args.allow_schedule)) as store:
        if args.backup or args.handoff:
            store.backup(args.backup or args.handoff,move=bool(args.handoff))
            print('Архив создан. Храните его как личные данные.')
            return
        with Server(store,args.port) as http:
            stop=threading.Event()
            scheduler=threading.Thread(target=store.cycle,args=(stop,),daemon=True)
            if args.allow_schedule:
                scheduler.start()
            print(f'PhoneResearch  http://127.0.0.1:{http.server_port}/',flush=True)
            try:
                http.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                stop.set()
                if scheduler.is_alive():
                    scheduler.join()


if __name__=='__main__':
    try:
        main()
    except (ValueError,OSError,KeyError,sqlite3.Error) as e:
        sys.exit(str(e))
