"""Loopback-only synthetic source for the read-only browser contract. No device access."""
import sys, time, os
from pathlib import Path
import cv2
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_live import Source
import live, server

class BrowserSource(Source):
    def obj(self, key, query=None):
        if key == 'previews':
            return {'roles': {role:f'serial/QA_{role}/04' for role in live.ROLES}}
        data = super().obj(key)
        if key == 'state':
            data['health']['cameras'] = {
                role:dict(self.cam,serial='QA_'+role,last_frame_s=time.time()) for role in live.ROLES}
        return data

    def image(self, role, source, depth):
        image = np.full((480,640,3), 50 if depth else 80, dtype=np.uint8)
        cv2.putText(image, 'SYNTHETIC TEST ONLY / '+role+(' depth' if depth else ' rgb'),
                    (20,50), cv2.FONT_HERSHEY_SIMPLEX, .7, (255,255,255), 2)
        return cv2.imencode('.jpg',image)[1].tobytes()

if __name__ == '__main__':
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument('role',choices=['web'])
    p.add_argument('--port',type=int,required=True)
    p.add_argument('--peer',type=int,required=True)
    p.add_argument('--state-dir',type=Path,required=True)
    a=p.parse_args()
    if os.getuid()==0 or set(os.listdir('/sys/class/net')) != {'lo'}:
        raise SystemExit('Requires an isolated non-root loopback-only process')
    print('SYNTHETIC BROWSER FIXTURE. No hardware evidence.',flush=True)
    handler=server.handler_class('web',a.port,a.peer,a.state_dir/'preview.sqlite3',source=BrowserSource())
    server.ThreadingHTTPServer(('127.0.0.1',a.port),handler).serve_forever()
