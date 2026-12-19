"""Operator takeover tests. All arms/transport are software fixtures."""
import json
import threading
import time
from uuid import uuid4
from unittest.mock import patch

from test_emergency_stop import StopFixture, RuntimeStopTests


class ManualOverrideTests(StopFixture):
    def setUp(self):
        super().setUp()
        self.now = [100.]
        self.owner.clock = lambda: self.now[0]
        for unit in self.station.arms.values():
            unit.gripper = (.02, 4.8)
            arm = unit.driver.arm
            arm.mode = 'JOINT'
            original_status, original_set = arm.get_status, arm.set_joint_positions
            arm.get_status = lambda a=arm, fn=original_status: dict(fn(), mode=a.mode)
            def gravity(a=arm):
                a.commands.append(('gravity',)); a.mode = 'GRAVITY'; return True
            def positions(a=arm, fn=original_set, **kwargs):
                a.mode = 'JOINT'; return fn(**kwargs)
            arm.gravity_compensation, arm.set_joint_positions = gravity, positions
        self.stop()

    def manual(self, action='guide', side='left', **extra):
        return self.call('operator_manual', action=action, side=side, confirmed=True,
                         request_id=extra.pop('request_id', uuid4().hex),
                         expected_stop_id=extra.pop('expected_stop_id', self.owner.stop_receipt['request_id']), **extra)

    def test_guidance_and_independent_open_preserve_latch_and_other_arm(self):
        left, right = [self.station.arms[s].driver.arm for s in ['left','right']]
        self.manual(delay_s=5.)
        baseline = len(left.commands)
        self.now[0] += 4.99; self.owner.expire()
        self.assertEqual(len(left.commands), baseline)
        self.now[0] += .01; self.owner.expire()
        self.assertEqual(left.mode, 'GRAVITY')
        self.assertEqual(right.mode, 'JOINT')
        for side in ['left','right']:
            result = self.manual('open_gripper', side)
            self.assertTrue(result['receipt']['accepted'])
            self.assertEqual(self.station.arms[side].driver.arm.gripper, self.station.arms[side].gripper[1])
        self.assertEqual(left.mode, 'GRAVITY')
        self.assertTrue(self.owner.emergency_stopped)
        self.assertFalse(self.owner.authorized)
        for op, args in [('authorize',dict(enabled=True)), ('sdk',dict(side='left',method='gravity_compensation'))]:
            with self.assertRaisesRegex(ValueError, 'software_stop_latched'): self.call(op, **args)
        gripper_count = sum(x[0]=='gripper' for x in left.commands)
        self.assertTrue(self.manual('hold')['receipt']['accepted'])
        self.assertEqual(left.mode, 'JOINT')
        self.assertEqual(sum(x[0]=='gripper' for x in left.commands),gripper_count)

    def test_two_arms_can_be_guided_independently(self):
        for side in ['left','right']: self.manual(side=side,delay_s=0)
        self.owner.expire()
        self.assertTrue(all(a['phase']=='drag' for a in self.owner.manual_override.arms.values()))
        self.manual('hold','left')
        self.assertEqual(self.owner.manual_override.arms['right']['phase'],'drag')
        with self.assertRaisesRegex(ValueError,'hold_manual_arms'):
            self.call('release_emergency_stop',confirmed=True,expected_stop_id=self.owner.stop_receipt['request_id'])

    def test_new_stop_cancels_countdown_and_fences_old_requests(self):
        old_id = self.owner.stop_receipt['request_id']
        self.manual(delay_s=5)
        self.stop(); self.now[0] += 30; self.owner.expire()
        arm = self.station.arms['left'].driver.arm
        self.assertNotIn(('gravity',),arm.commands)
        with self.assertRaisesRegex(ValueError,'stop_changed'):
            self.manual('open_gripper',expected_stop_id=old_id)

    def test_stop_ends_active_manual_guidance(self):
        self.manual(delay_s=0);self.owner.expire()
        self.stop()
        self.assertEqual(self.station.arms['left'].driver.arm.mode,'JOINT')
        self.assertFalse(self.owner.manual_override.active())

    def test_explicit_device_recovery_cancels_pending_guidance(self):
        self.manual(delay_s=5)
        self.call('restore_hold', hardware_supported=True)
        self.now[0] += 10; self.owner.expire()
        self.assertNotIn(('gravity',), self.station.arms['left'].driver.arm.commands)
        self.assertTrue(self.owner.emergency_stopped)

    def test_cancel_countdown_does_not_submit_native_command(self):
        self.manual(delay_s=5)
        arm = self.station.arms['left'].driver.arm; count = len(arm.commands)
        self.assertEqual(self.manual('hold')['receipt']['phase'],'cancelled')
        self.now[0] += 10; self.owner.expire()
        self.assertEqual(len(arm.commands),count)

    def test_selected_native_fault_retained_but_other_arm_available(self):
        self.station.arms['left'].driver.arm.fault = 'overheat'
        self.owner.health['native_fault'] = True
        with self.assertRaisesRegex(ValueError,'native_fault_retained_left'):self.manual('open_gripper')
        self.assertTrue(self.manual('open_gripper','right')['receipt']['accepted'])

    def test_countdown_rechecks_native_health_before_gravity(self):
        self.manual(delay_s=5)
        arm=self.station.arms['left'].driver.arm;arm.fault='overheat'
        self.now[0] += 5;self.owner.expire()
        self.assertNotIn(('gravity',),arm.commands)
        self.assertEqual(self.owner.manual_override.arms['left']['phase'],'error')

    def test_duplicate_request_is_not_replayed_even_after_unknown_native_return(self):
        arm=self.station.arms['left'].driver.arm
        original=arm.set_gripper_pos
        def uncertain(*args,**kwargs):original(*args,**kwargs);raise RuntimeError('reply_lost')
        arm.set_gripper_pos=uncertain
        first=self.manual('open_gripper',request_id='one')['receipt']
        count=len(arm.commands)
        second=self.manual('open_gripper',request_id='one')['receipt']
        self.assertEqual(first,second);self.assertEqual(count,len(arm.commands))
        self.assertFalse(first['accepted'])
        with self.assertRaisesRegex(ValueError,'request_id_reused'):self.manual('hold',request_id='one')

    def test_unlatched_unconfirmed_and_arbitrary_targets_are_rejected(self):
        with self.assertRaisesRegex(ValueError,'confirmation'):
            self.call('operator_manual',action='guide',side='left',confirmed=False)
        with self.assertRaisesRegex(ValueError,'confirmation'):self.manual(target=[0]*6)
        with self.assertRaisesRegex(ValueError,'invalid_manual'):self.manual('move')
        self.call('release_emergency_stop',confirmed=True,expected_stop_id=self.owner.stop_receipt['request_id'])
        with self.assertRaisesRegex(ValueError,'stop_changed'):self.manual()

    def test_bad_delay_expired_requests_and_missing_device_do_not_dispatch(self):
        for value in [-1,True,float('nan'),float('inf'),'5']:
            with self.assertRaisesRegex(ValueError,'countdown'):self.manual(delay_s=value)
        with self.assertRaisesRegex(ValueError,'expired'):self.manual(deadline_monotonic=time.monotonic()-1)
        self.station.arms['left'].driver._arm = None
        with self.assertRaisesRegex(ValueError,'not_connected'):self.manual()

    def test_detach_cancels_delayed_guidance(self):
        self.manual(delay_s=5)
        self.call('detach');self.now[0]+=10;self.owner.expire()
        self.assertNotIn(('gravity',),self.station.arms['left'].driver.arm.commands)

    def test_latest_persisted_open_endpoint_is_used(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'commissioning.json'
            path.write_text(json.dumps({'ports':self.station.ports,'grippers':{'left':{'open_rad':4.2}}}))
            self.station.commissioning_path = path
            self.assertEqual(self.manual('open_gripper')['receipt']['target_rad'],4.2)
            self.assertEqual(self.station.arms['left'].driver.arm.gripper,4.2)
            path.write_text(json.dumps({'ports':{},'grippers':{'left':{'open_rad':4.4}}}))
            with self.assertRaisesRegex(ValueError,'binding_changed'): self.manual('open_gripper')

    def test_detach_holds_guided_arm(self):
        self.manual(delay_s=0);self.owner.expire()
        self.call('detach')
        self.assertEqual(self.station.arms['left'].driver.arm.mode,'JOINT')


class ManualOverrideHttpTests(RuntimeStopTests):
    def test_manual_endpoint_bypasses_busy_control_and_program_locks(self):
        for unit in self.station.arms.values(): unit.gripper = (.02, 4.8)
        import requests
        from pathlib import Path
        from experiment_player.core import Console
        from experiment_player.server import Server, handler
        from robol2l_deploy.web import hardware_handler
        from robol2l_deploy.platforms.arx.arx_teach import TeachKey
        console=Console(Path(self.tmp.name)/'manual-console')
        server=Server(('127.0.0.1',0),hardware_handler(handler(console),self.runtime))
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        client=requests.Session();client.trust_env=False
        url=f'http://127.0.0.1:{server.server_port}/api/hardware/'
        headers={'X-Console-Request':'1'}
        entered,unblock=threading.Event(),threading.Event()
        def hold(_):entered.set();unblock.wait(3);return {}
        try:
            with patch.object(TeachKey,'hold',hold):
                blocked=threading.Thread(target=lambda:client.post(url+'manual-positioning/hold',json={},headers=headers,timeout=4))
                blocked.start();self.assertTrue(entered.wait(2))
                self.runtime._gate.acquire()
                try:
                    stop=client.post(url+'emergency-stop',json={},headers=headers,timeout=2).json()
                    body=dict(action='open_gripper',side='left',expected_stop_id=stop['receipt']['request_id'],
                              request_id='manual-http',confirmed=True)
                    result=client.post(url+'emergency-stop/manual',json=body,headers=headers,timeout=2)
                    self.assertEqual(result.status_code,200,result.text)
                    self.assertTrue(result.json()['manual_receipt']['accepted'])
                    self.assertTrue(self.runtime.paused and self.runtime.emergency_stopped)
                    self.assertFalse(self.runtime.allow_motion or self.owner.authorized)
                    rejected=client.post(url+'emergency-stop/manual',json=body,timeout=2)
                    self.assertEqual(rejected.status_code,403)
                finally:self.runtime._gate.release();unblock.set();blocked.join(2)
        finally:
            unblock.set();server.shutdown();server.server_close();thread.join(2);client.close();console.shutdown()
