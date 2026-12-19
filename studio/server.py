"""Two loopback services. The UI forwards only the two hard-coded preview API paths."""
import argparse
import contextlib
import http.client
import json
import mimetypes
import os
from pathlib import Path
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
if __package__:
    from studio import live, model
    from studio.error_guide import next_step
else:
    import live, model
    from error_guide import next_step

ROOT=Path(__file__).resolve().parent
class Store:
    def __init__(self,path):
        path.parent.mkdir(parents=True,exist_ok=True);self.path=path;self.lock=threading.Lock()
        with self.db() as c:
            c.execute('CREATE TABLE IF NOT EXISTS preview (key INTEGER PRIMARY KEY, state TEXT NOT NULL)')
            s=self.read(c)
            if s['run'] and s['run']['status']=='running':
                model.interrupt(s,'Preview service restarted. No automatic resume.');s['rev']+=1
            self.write(c,s)
    @contextlib.contextmanager
    def db(self):
        with self.lock, contextlib.closing(sqlite3.connect(self.path)) as c, c:yield c
    def read(self,c):
        row=c.execute('SELECT state FROM preview WHERE key=1').fetchone()
        return json.loads(row[0]) if row else model.initial()
    def write(self,c,s):c.execute('INSERT OR REPLACE INTO preview VALUES (1,?)',(json.dumps(s),))
    def state(self,body=None):
        with self.db() as c:
            s=self.read(c)
            if body is not None:
                if body.get('rev')!=s['rev']:raise model.Invalid('The preview changed. Review the latest state and try again.')
                model.apply(s,body['action'],body['args']);s['rev']+=1;self.write(c,s)
            elif model.tick(s):s['rev']+=1;self.write(c,s)
            return s
def handler_class(role,port,peer,path, source=None):
    store=Store(path) if role=='engine' else None
    reader=live.Live(source) if role=='web' else None
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def send(self,status,data,mime='application/json'):
            if status >= 400 and mime == 'application/json':
                if isinstance(data, bytes):
                    try: data = json.loads(data)
                    except (UnicodeError, ValueError): data = {'error': 'Preview service unavailable.'}
                if not isinstance(data, dict): data = {'error': 'Preview service unavailable.'}
                data.setdefault('next_step', next_step(data.get('error'), urlsplit(self.path).path, self.command))
            if not isinstance(data,bytes): data=json.dumps(data).encode()
            self.send_response(status);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(data)))
            self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Content-Security-Policy',"default-src 'self'; img-src 'self' blob:; style-src 'self'; script-src 'self'; connect-src 'self'; font-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.send_header('Referrer-Policy','no-referrer')
            self.end_headers()
            try:self.wfile.write(data)
            except (BrokenPipeError,ConnectionResetError):pass
        def handle_request(self,post=False):
            hosts=(f'127.0.0.1:{port}',f'localhost:{port}');host=self.headers.get('Host')
            if host not in hosts:return self.send(403,{'error':'Local preview requests only.'})
            parsed=urlsplit(self.path);route=parsed.path
            if self.command!='GET' and (route.startswith('/api/live/') or route.startswith('/api/hardware/') or route=='/api/action'):
                return self.send(403,{'error':'live_control_disabled','can_control':False,'message':'This preview has no physical control authority.'})
            if self.command not in ('GET','POST'):return self.send(405,{'error':'Method not allowed.'})
            if post and (self.headers.get('Origin','http://'+host)!='http://'+host or self.headers.get('X-Studio-Preview')!='1' or self.headers.get_content_type()!='application/json'):
                return self.send(403,{'error':'Local preview requests only.'})
            if role=='web' and not post and route.startswith('/api/live/'):
                if parsed.query:return self.send(400,{'error':'Unexpected query.'})
                if route=='/api/live/permissions':return self.send(200,live.permissions())
                if route=='/api/live/state':return self.send(200,reader.snapshot())
                parts=route.split('/')
                try:
                    if len(parts)==7 and parts[3]=='observation':return self.send(200,reader.observed_image(*parts[4:]),'image/jpeg')
                    if len(parts)==5 and parts[3]=='workspace' and parts[4] in live.wd.RES:return self.send(200,reader.group(parts[4]))
                    if len(parts) in (5,6) and parts[3]=='requests':return self.send(200,reader.requests(*parts[4:]))
                    if len(parts)==5 and parts[3] in ('record','record-full'):return self.send(200,reader.record(parts[4],full=parts[3]=='record-full'))
                    if len(parts)==5 and parts[3]=='artifact':
                        with reader.artifact(parts[4]) as (r,mime,name):
                            self.send_response(200);self.send_header('Content-Type',mime);self.send_header('X-Content-Type-Options','nosniff');self.send_header('Cache-Control','no-store');self.send_header('Content-Disposition','attachment; filename="'+name+'"');self.end_headers()
                            try:
                                while block:=r.read(65536):self.wfile.write(block)
                            except (OSError,http.client.HTTPException):pass
                            return
                    if len(parts)==6 and parts[3]=='turn':return self.send(200,reader.capturn(*parts[4:]))
                    if len(parts) in (6,7) and parts[3]=='evidence' and ((len(parts)==6 and parts[5]=='export') or (len(parts)==7 and parts[5] in ('image','video'))):
                        with reader.download(*parts[4:]) as (r,mime):
                            self.send_response(200);self.send_header('Content-Type',mime);self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff')
                            if mime=='application/zip':self.send_header('Content-Disposition','attachment; filename="arx-'+parts[4]+'.zip"')
                            size=r.getheader('Content-Length')
                            if size and size.isdecimal():self.send_header('Content-Length',size)
                            self.end_headers()
                            try:
                                while block:=r.read(65536):self.wfile.write(block)
                            except (OSError,http.client.HTTPException):pass
                            return
                except live.FAILURES:return self.send(503,{'error':'Physical evidence unavailable.'})
                if len(parts)==6 and parts[:4]==['','api','live','frame'] and parts[4] in live.ROLES and parts[5] in ('rgb','depth'):
                    try:return self.send(200,reader.frame(parts[4],parts[5]),'image/jpeg')
                    except live.FAILURES:return self.send(503,{'error':'Physical camera frame unavailable.'})
                return self.send(404,{'error':'Not found.'})
            if route=='/api/sim/state' and not post or route=='/api/sim/action' and post:
                try:
                    body=None
                    if post:
                        size=int(self.headers.get('Content-Length','0'))
                        if not 0<size<=8192:raise ValueError()
                        body=json.loads(self.rfile.read(size))
                        if not isinstance(body,dict) or not isinstance(body.get('args'),dict):raise ValueError()
                    if role=='engine':return self.send(200,store.state(body))
                    with contextlib.closing(http.client.HTTPConnection('127.0.0.1',peer,timeout=4)) as conn:
                        conn.request(self.command,route,json.dumps(body) if post else None,{'Content-Type':'application/json','X-Studio-Preview':'1'})
                        res=conn.getresponse();return self.send(res.status,res.read())
                except model.Invalid as e:return self.send(409,{'error':str(e)})
                except (KeyError,ValueError,TypeError):return self.send(400,{'error':'Invalid preview request.'})
                except OSError:return self.send(503,{'error':'Preview service unavailable.'})
            if role=='web' and not post:
                asset=ROOT/'static';f=(asset/('index.html' if route in ('/','/panel') else 'simulation.html' if route=='/simulation' else route.lstrip('/'))).resolve()
                if f.is_relative_to(asset) and f.is_file():
                    kind = 'text/javascript' if f.suffix in {'.js', '.mjs'} else mimetypes.guess_type(str(f))[0]
                    return self.send(200, f.read_bytes(), kind or 'application/octet-stream')
            self.send(404,{'error':'Not found.'})
        def do_GET(self):self.handle_request()
        def do_POST(self):self.handle_request(True)
        do_PUT=do_PATCH=do_DELETE=do_OPTIONS=do_POST
    return Handler

def serve(role,port,peer,path):
    ThreadingHTTPServer(('127.0.0.1',port),handler_class(role,port,peer,path)).serve_forever()
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('role',choices=['web','engine']);p.add_argument('--port',type=int);p.add_argument('--peer',type=int,default=8783);p.add_argument('--state-dir',type=Path,default=Path.home()/'.local/state/arx-studio-preview')
    a=p.parse_args();os.umask(0o077);serve(a.role,a.port or (8782 if a.role=='web' else 8783),a.peer,a.state_dir/'preview.sqlite3')
