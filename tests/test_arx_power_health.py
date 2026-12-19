import tempfile, time, threading, unittest
from pathlib import Path
from unittest.mock import Mock, patch
from robol2l_deploy.platforms.arx.arx_power_health import PowerFeedback, MOTORS
from robol2l_deploy.runtime import StationRuntime
from test_arx_dual import fixture_station

REASON='电机故障: 关节 joint1 (CAN ID 1) 故障码 0x4 (电压过低)'
def sample(t, protection=True):
    h=dict(owner_instance='owner',checked_at_s=t,native_fault=protection,arms={},can={})
    for side in ('left','right'):
        h['can'][side]=dict(up=True)
        h['arms'][side]=dict(checked_at_s=t,mode='PROTECT' if protection else 'JOINT',fault=REASON if protection else None,
            offline=[],stale=False,available=not protection,holding=not protection,
            motors={name:dict(feedback_s=t,error=0,error_name='无故障') for name in MOTORS})
    return h

class PowerEvidenceTests(unittest.TestCase):
    def test_all_fourteen_must_advance(self):
        q=PowerFeedback();h=sample(10)
        self.assertEqual(q.observe(h,10,5),'verifying')
        h=sample(11); h['arms']['right']['motors']['gripper']['feedback_s']=10
        self.assertEqual(q.observe(h,11,5),'verifying')
        self.assertEqual(q.observe(sample(12),12,5),'retained_protection')
        self.assertEqual(q.observe(sample(12),18,5),'unverified_voltage_feedback')

    def test_active_mixed_and_missing_feedback(self):
        q=PowerFeedback();h=sample(10);m=h['arms']['left']['motors']['joint1']
        m.update(error=4,error_name='电压过低')
        self.assertEqual(q.observe(h,10,5),'active_undervoltage')
        for change in (lambda h:h['arms']['right'].update(fault=REASON+'; thermal trip'),
                lambda h:h['arms']['left'].update(overlimit=True),lambda h:h['can']['right'].update(up=False),
                lambda h:h['arms']['left']['motors'].pop('gripper'),
                lambda h:h['arms']['left']['motors']['joint1'].update(error=None)):
            h=sample(10);change(h);self.assertNotIn(q.observe(h,10,5),('clear','retained_protection','verifying'))

    def runtime(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        rt=StationRuntime(fixture_station(),Path(tmp.name));self.addCleanup(rt.close);return rt

    def update(self,r,t,protected):
        with patch('robol2l_deploy.runtime.time.time',return_value=t):
            r._process_native_health(sample(t,protected))

    def test_reconciles_only_idle_latch_by_reading_once(self):
        r=self.runtime();r.get_robot_state=Mock(wraps=r.get_robot_state)
        for t in [1,2]:self.update(r,t,True)
        self.assertTrue(r.faulted);self.assertFalse(r.cancelled())
        self.update(r,3,False);self.assertTrue(r.faulted)
        self.update(r,4,False);self.assertFalse(r.faulted);r.get_robot_state.assert_called_once()
        self.assertFalse(r.allow_motion)
        self.assertIn('idle_power_feedback_reconciled',(r.directory/'events.jsonl').read_text())

    def test_never_drops_stop_authorization_inspection_or_other_fault(self):
        for reason in ['stop','motion','inspection','other','owner','pause','abort']:
            with self.subTest(reason=reason):
                r=self.runtime()
                if reason=='motion':r.allow_motion=True
                self.update(r,1,True)
                if reason=='stop':r._emergency_stopped=True
                if reason=='inspection':r.recovery_requires_inspection=True
                if reason=='other':r.faulted=True
                if reason=='owner':r._idle_power_owner='different'
                if reason=='pause':r.paused=True
                if reason=='abort':r.request_execution_abort()
                self.update(r,2,False);self.update(r,3,False)
                self.assertTrue(r.faulted);self.assertFalse(r.allow_motion)
                if reason=='stop':self.assertTrue(r.emergency_stopped)
                if reason=='abort':self.assertTrue(r.cancelled())
