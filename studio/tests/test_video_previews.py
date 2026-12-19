import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from video_previews import scan, preview_path


class PreviewTest(unittest.TestCase):
    def test_registered_complete_video_only(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)/'runs'
            run = root/('1'*32)
            run.mkdir(parents=True)
            src = run/'camera-v00-c001-right_wrist-depth.mp4'
            subprocess.run(['ffmpeg','-loglevel','error','-f','lavfi','-i','color=c=red:s=64x48:r=10','-frames:v','8','-c:v','mpeg4',str(src)],check=True)
            original = src.read_bytes()
            record = {'session_id':run.name,'synthetic':False,'versions':[{'videos':{'right':{'file':src.name,'written':False,'frames':8}}}]}
            def store(): (run/'experiment.json').write_text(json.dumps(record))
            store(); self.assertEqual(scan(root),0); self.assertFalse(preview_path(src).exists())
            clip = record['versions'][0]['videos']['right']
            clip.update(written=True, frames=9)
            store(); self.assertEqual(scan(root),1); self.assertFalse(preview_path(src).exists())
            clip['frames']=8;store(); self.assertEqual(scan(root),0)
            dst=preview_path(src);stamp=dst.stat().st_mtime_ns
            self.assertEqual(scan(root),0);self.assertEqual(stamp,dst.stat().st_mtime_ns)
            self.assertEqual(src.read_bytes(),original)
            self.assertEqual(json.loads((run/'experiment.json').read_text()), record)
            self.assertEqual(list((root.parent/'.video-preview-tmp').iterdir()),[])
