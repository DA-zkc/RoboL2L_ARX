import json, sys, time, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import live
class Source:
    def __init__(self):
        self.session={'backend':live.ARX,'session_id':'runtime-private','closed':False}
        self.caps={'robot_backend':live.ARX,'synthetic':False}
        self.cam={'phase':'ready','serial':'TEST01','available':True,'last_frame_s':time.time()}
        self.calls=[];self.binding='serial/TEST01/04'
    def obj(self,k):
        self.calls.append(k)
        return {'session':self.session,'state':{'capabilities':self.caps,'session_id':'runtime-private','health':{'cameras':{'global':self.cam}},'secret':'PRIVATE'},'previews':{'roles':{'global':self.binding}},'experiment/records':{'records':[{'synthetic':True,'goal':'fixture'}]}}.get(k,{})
    def image(self,*args):self.calls.append(args);return b'jpeg'
class LivePolicy(unittest.TestCase):
    def setUp(self):self.src=Source();self.live=live.Live(self.src)
    def test_projection(self):
        s=self.live.snapshot();self.assertTrue(s['online']);self.assertTrue(s['cameras']['global']['available'])
        self.assertFalse(s['arms']['left']['available']);self.assertEqual(s['records'],[])
        self.assertNotIn('runtime-private',json.dumps(s));self.assertNotIn('PRIVATE',json.dumps(s))
    def test_identity(self):
        for key,val in [('synthetic',True),('synthetic',None),('robot_backend','franka')]:
            with patch.dict(self.src.caps,{key:val}):self.assertFalse(live.Live(self.src).snapshot()['online'])
    def test_switch(self):
        fn=self.src.obj
        def obj(k):
            if k=='session' and k in self.src.calls:return dict(self.src.session,session_id='changed')
            return fn(k)
        self.src.obj=obj;self.assertFalse(self.live.snapshot()['online'])
    def test_camera_gate(self):
        for attr,val in [('binding','serial/OTHER/04'),('cam',dict(self.src.cam,last_frame_s=0))]:
            with patch.object(self.src,attr,val),self.assertRaises(live.Unavailable):live.Live(self.src).frame('global','rgb')
        self.assertFalse(any(isinstance(x,tuple) for x in self.src.calls))
    def test_cached_state_never_falls_back_to_mock(self):
        self.assertTrue(self.live.snapshot()['online']);self.live.until=0
        with patch.object(self.src,'obj',side_effect=OSError):self.assertFalse(self.live.snapshot()['online'])
    def test_command_manifest(self):
        cmds=live.permissions()['commands'];self.assertTrue(cmds);self.assertTrue(all(not c['allowed'] and c['method']=='POST' for c in cmds))
