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
    def test_forbidden_host(self):self.assertEqual(self.call('GET','/api/state',headers={'Host':'other.example'}),403)
    def test_cross_origin_write(self):self.assertEqual(self.call('POST','/api/action','{}',{'Origin':'http://other.example','X-Studio-Preview':'1','Content-Type':'application/json'}),403)
    def test_physical_routes_are_absent(self):self.assertEqual(self.call('GET','/api/hardware/session'),404)
    def test_guarded_mutations(self):self.assertEqual(self.call('POST','/api/action','{}'),403)
    def test_preview_available(self):self.assertEqual(self.call('GET','/api/state'),200)
