"""Read-only Studio assets and evidence from the managed runtime."""
import http.client
import json
import mimetypes
from pathlib import Path
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlsplit
from studio import live
from studio.error_guide import next_step

ROOT=Path(__file__).resolve().parent
def handler_class(port, source):
    reader=live.Live(source)
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def send(self,status,data,mime='application/json'):
            if status >= 400 and mime == 'application/json':
                if isinstance(data, bytes):
                    try: data = json.loads(data)
                    except (UnicodeError, ValueError): data = {'error': 'Studio read service unavailable.'}
                if not isinstance(data, dict): data = {'error': 'Studio read service unavailable.'}
                data.setdefault('next_step', next_step(data.get('error'), urlsplit(self.path).path, self.command))
            if not isinstance(data,bytes): data=json.dumps(data).encode()
            self.send_response(status);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(data)))
            self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Content-Security-Policy',"default-src 'self'; img-src 'self' blob:; style-src 'self'; script-src 'self'; connect-src 'self'; font-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
            self.send_header('Referrer-Policy','no-referrer')
            self.end_headers()
            try:self.wfile.write(data)
            except (BrokenPipeError,ConnectionResetError):pass
        def handle_request(self):
            hosts=(f'127.0.0.1:{port}',f'localhost:{port}');host=self.headers.get('Host')
            if host not in hosts:return self.send(403,{'error':'Loopback Studio requests only.'})
            parsed=urlsplit(self.path);route=parsed.path
            if self.command!='GET':return self.send(405,{'error':'Method not allowed.'})
            if route.startswith('/api/live/'):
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
            if self.command=='GET':
                asset=ROOT/'static';f=(asset/route.lstrip('/')).resolve()
                if f.is_relative_to(asset) and f.is_file():
                    kind = 'text/javascript' if f.suffix in {'.js', '.mjs'} else mimetypes.guess_type(str(f))[0]
                    return self.send(200, f.read_bytes(), kind or 'application/octet-stream')
            self.send(404,{'error':'Not found.'})
        def do_GET(self):self.handle_request()
        def do_POST(self):self.handle_request()
        do_PUT=do_PATCH=do_DELETE=do_OPTIONS=do_POST
    return Handler
