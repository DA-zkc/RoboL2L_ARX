from http.client import HTTPConnection
from pathlib import Path
import signal,socket,subprocess,sys,tempfile,time,unittest

ROOT=Path(__file__).resolve().parents[1]
class HTTPPolicy(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        with socket.socket() as s:s.bind(('127.0.0.1',0));self.port=s.getsockname()[1]
        p=subprocess.Popen([sys.executable,'-B',str(ROOT/'server.py'),'engine','--port',str(self.port),'--state-dir',temp.name])
        self.addCleanup(lambda:(p.terminate(),p.wait(timeout=4)))
        for _ in range(100):
            try:
                with socket.create_connection(('127.0.0.1',self.port),timeout=.1):break
            except OSError:time.sleep(.02)
    def call(self,m,path,body=None,headers=None):
        c=HTTPConnection('127.0.0.1',self.port,timeout=3)
        try:
            c.request(m,path,body,headers or {});r=c.getresponse();r.read();return r.status
        finally:c.close()
    def test_forbidden_host(self):self.assertEqual(self.call('GET','/api/sim/state',headers={'Host':'other.example'}),403)
    def test_cross_origin_write(self):self.assertEqual(self.call('POST','/api/sim/action','{}',{'Origin':'http://other.example','X-Studio-Preview':'1','Content-Type':'application/json'}),403)
    def test_physical_routes_are_absent(self):self.assertEqual(self.call('GET','/api/hardware/session'),404)
    def test_guarded_mutations(self):self.assertEqual(self.call('POST','/api/sim/action','{}'),403)
    def test_preview_available(self):self.assertEqual(self.call('GET','/api/sim/state'),200)

class LiveHTTP(HTTPPolicy):
    def setUp(self):
        with socket.socket() as s:s.bind(('127.0.0.1',0));self.port=s.getsockname()[1]
        # Any accidental socket made by the preview, including an upstream command,
        # kills this stub immediately and makes the HTTP assertion fail.
        code="""import sys,server,os,http.client
http.client.HTTPConnection.connect=lambda *a:os._exit(97)
server.serve('web',int(sys.argv[1]),8783,None)
"""
        p=subprocess.Popen([sys.executable,'-B','-c',code,str(self.port)],cwd=ROOT)
        self.addCleanup(lambda:(p.terminate(),p.wait(timeout=4)))
        for _ in range(100):
            try:
                with socket.create_connection(('127.0.0.1',self.port),timeout=.1):break
            except OSError:time.sleep(.02)
    def test_preview_available(self):
        self.assertEqual(self.call('GET','/api/live/permissions'),200)
        self.assertEqual(self.call('GET','/api/state'),404)
    def test_errors_preserve_code_and_provide_a_resolution(self):
        import json
        for method, path, code, hint in (
            ('POST', '/api/hardware/cancel', 403, 'authorized ARX console'),
            ('GET', '/api/live/state?unexpected=1', 400, 'local entry point'),
            ('GET', '/missing', 404, '/panel'),
        ):
            with self.subTest(path=path):
                conn=HTTPConnection('127.0.0.1',self.port)
                try:
                    conn.request(method,path); response=conn.getresponse()
                    self.assertEqual(response.status,code)
                    data=json.load(response)
                    self.assertIn(hint,data['next_step'])
                    if code==403:
                        self.assertEqual(data['error'],'live_control_disabled')
                        self.assertIs(data['can_control'],False)
                finally: conn.close()

    def test_denied_even_with_headers(self):
        import json
        conn=HTTPConnection('127.0.0.1',self.port);conn.request('GET','/api/live/permissions')
        commands=json.load(conn.getresponse())['commands'];conn.close()
        headers={'Content-Type':'application/json','X-Studio-Preview':'1','X-Console-Request':'1','Authorization':'Bearer test'}
        for c in commands:self.assertEqual(self.call('POST',c['path'],'{}',headers),403,c)
        for m in ('PUT','PATCH','DELETE'):
            self.assertEqual(self.call(m,commands[0]['path'],'{}',headers),403)
        self.assertEqual(self.call('POST','/api/hardware/cancel','{}',headers),403)
        self.assertEqual(self.call('GET','/api/live/frame/global/rgb?source=other'),400)
