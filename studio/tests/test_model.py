import sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import model,server

class PreviewTests(unittest.TestCase):
    def setUp(self):self.s=model.initial()
    def act(self,k,**kw):model.apply(self.s,k,kw)
    def start(self):self.act('start',**self.s['draft'],confirmed=True)
    def advance(self):
        self.s['run']['changed']-=4
        self.assertTrue(model.tick(self.s))
    def batch(self,limits=[2,3,1]):self.act('cal_begin',board=self.s['boards'][0],profile='General',limits=limits)
    def sample(self):
        for k in ('left','right'):
            for _ in range(4):self.act('cal_sample',side=k)
        self.act('cal_solve')
    def test_requires_start_consent(self):
        with self.assertRaises(model.Invalid):self.act('start',**self.s['draft'])
    def test_no_start_with_missing_camera(self):
        self.act('device',device='cam_right',available=False)
        with self.assertRaises(model.Invalid):self.start()
    def test_rejects_unknown_device(self):
        with self.assertRaises(model.Invalid):self.act('device',device='can1',available=True)
    def test_wait_requires_fresh_reset(self):
        self.start()
        for _ in range(5):self.advance()
        self.assertEqual(self.s['run']['status'],'waiting')
        self.assertFalse(model.tick(self.s))
        with self.assertRaises(model.Invalid):self.act('continue')
        self.act('continue',confirmed=True)
        for _ in range(5):self.advance()
        self.assertIsNone(self.s['run']);self.assertEqual(self.s['history'][0]['calibration'],'CAL-001')
    def test_stop_never_resumes(self):
        self.start(); self.act('stop');self.act('clear_stop',confirmed=True)
        self.assertEqual(self.s['run']['status'],'interrupted')
        with self.assertRaises(model.Invalid):self.act('continue',confirmed=True)
    def test_failure_preserves_calibration(self):
        self.batch([.1,.1,.1]);self.sample();cid=self.s['batch']['id'];self.act('cal_save')
        with self.assertRaises(model.Invalid):self.act('cal_activate',id=cid,confirmed=True)
        self.assertEqual(self.s['active_cal'],'CAL-001')
    def test_explicit_activation_and_histories(self):
        self.batch();self.sample();cid=self.s['batch']['id'];self.act('cal_save')
        self.assertEqual(self.s['active_cal'],'CAL-001')
        self.act('cal_activate',id=cid,confirmed=True);self.start()
        with self.assertRaises(model.Invalid):self.act('cal_activate',id='CAL-001',confirmed=True)
        self.act('end',confirmed=True);self.act('cal_activate',id='CAL-001',confirmed=True)
        self.assertEqual(self.s['history'][0]['calibration'],cid)
    def test_insufficient_samples(self):
        self.batch()
        with self.assertRaises(model.Invalid):self.act('cal_solve')
    def test_pending_batch_and_run_mutually_exclusive(self):
        self.batch()
        with self.assertRaises(model.Invalid):self.start()
        self.act('cal_discard',confirmed=True);self.start()
        with self.assertRaises(model.Invalid):self.batch()
    def test_revision_and_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'state';a=server.Store(p)
            a.state(dict(rev=0,action='start',args=dict(self.s['draft'],confirmed=True)))
            with self.assertRaises(model.Invalid):a.state(dict(rev=0,action='end',args={'confirmed':True}))
            self.assertEqual(server.Store(p).state()['run']['status'],'interrupted')
    def test_board_validation(self):
        with self.assertRaises(model.Invalid):self.act('cal_begin',board=dict(self.s['boards'][0],square=1),profile='Fine',limits=[1,1,1])
    def test_cal_requires_feedback(self):
        self.batch();self.act('device',device='left',available=False)
        with self.assertRaises(model.Invalid):self.act('cal_sample',side='left')
if __name__=='__main__':unittest.main()
