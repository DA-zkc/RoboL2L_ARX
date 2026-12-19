"""Software station only. Exercises the same command, planner and job path as the UI."""
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock

from test_arx_dual import fixture_station
from robol2l_deploy.platforms.arx.arx_teach import TeachKey
from robol2l_deploy.cap.session import CapController
from robol2l_deploy.manual_control import ManualControl
from robol2l_deploy.operator import OperatorConsole
from robol2l_deploy.runtime import StationRuntime


class ManualWorkspaceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.station = fixture_station()
        self.rt = StationRuntime(self.station, Path(tmp.name))
        self.addCleanup(self.rt.close)
        self.cap = CapController(self.rt)
        self.exp = Mock(state={}, thread=None, lock=threading.RLock(), stop=threading.Event())
        self.exp.busy.return_value = self.exp.active.return_value = False
        self.exp.fixed_initial_pose.load.return_value = None
        self.ctrl = ManualControl(self.rt, self.exp, self.cap, TeachKey(self.rt),
                                  OperatorConsole(self.rt, self.cap), enabled=True)
        self.rt._device_health = dict(checked_at_s=time.time(), available=True,
            arms={s:dict(available=True, stale=False) for s in ['left','right']})
        self.owner = self.call('take', replace=False)['token']

    def message(self, action, args):
        return dict(action=action, args=args, epoch=self.ctrl.station_epoch(),
                    run=self.ctrl.scope(), version=self.ctrl.version)

    def call(self, action, **args):
        return self.ctrl.command(self.message(action,args), getattr(self,'owner',None))

    def wait_job(self):
        until = time.monotonic()+5
        while self.rt.health_snapshot()['busy'] and time.monotonic()<until:
            time.sleep(.01)
        job = self.ctrl.job_summary()
        self.assertEqual(job['status'], 'completed', job)
        self.assertTrue(job['ok'], job)

    def test_plan_is_read_only_and_execute_is_one_shot(self):
        plan = self.call('plan_joint', side='right', joint=6, delta_deg=1)
        self.assertFalse(any(a.driver.arm.commands for a in self.station.arms.values()))
        msg = self.message('execute',dict(side='right',plan=plan['plan']))
        self.ctrl.command(msg,self.owner)
        self.wait_job()
        self.assertTrue(self.station.arms['right'].driver.arm.commands)
        self.assertFalse(self.station.arms['left'].driver.arm.commands)
        with self.assertRaisesRegex(ValueError,'control_changed'):
            self.ctrl.command(msg,self.owner)
        with self.assertRaisesRegex(ValueError,'new_plan_required'):
            self.call('execute',side='right',plan=plan['plan'])

    def test_pose_frame_and_invalidated_plan(self):
        p = self.rt.get_robot_state().end_effector_poses['left']
        args = dict(side='left',xyz=p.position.tolist(),wxyz=p.quaternion_wxyz.tolist(),frame=p.frame)
        with self.assertRaisesRegex(ValueError,'frame_changed'):
            self.call('plan_pose',**dict(args,frame='wrong'))
        plan=self.call('plan_pose',**args)
        with self.assertRaisesRegex(ValueError,'new_plan_required'):
            self.call('execute',side='right',plan=plan['plan'])
        plan=self.call('plan_joint',side='left',joint=6,delta_deg=1)
        self.rt._signal_abort()
        with self.assertRaisesRegex(ValueError,'interlock'):
            self.call('execute',side='left',plan=plan['plan'])
        self.call('restore')
        with self.assertRaisesRegex(ValueError,'new_plan_required'):
            self.call('execute',side='left',plan=plan['plan'])
        self.assertFalse(any(a.driver.arm.commands for a in self.station.arms.values()))

    def test_gripper_range_feedback_and_single_side(self):
        self.station.arms['left'].gripper = (0.,1.)
        with self.assertRaisesRegex(ValueError,'out_of_range'):
            self.call('gripper',side='left',percent=101)
        self.call('gripper',side='left',percent=37)
        self.wait_job()
        self.assertAlmostEqual(self.station.arms['left'].driver.arm.get_gripper_pos(),.37)
        self.assertFalse(self.station.arms['right'].driver.arm.commands)

    def test_takeover_waits_and_release_never_resumes(self):
        self.exp.active.return_value = self.exp.busy.return_value = True
        self.exp.state = {'session_id':'test-run','initial':{'recorded':True}}
        old=self.owner
        self.owner=self.call('take',replace=True)['token']
        self.exp.pause.assert_called_once_with('test-run')
        with self.assertRaises(PermissionError):
            self.ctrl.command(self.message('release',{}),old)
        with self.assertRaisesRegex(ValueError,'wait_for_active'):
            self.call('gripper',side='left',percent=10)
        self.exp.busy.return_value=False
        self.call('reset',target='experiment')
        self.exp.return_to_initial.assert_called_once_with('test-run',True)
        self.call('release')
        self.exp.save.assert_called_once_with('paused',pending=None,reason='manual_control_released_fresh_observation_required')
        self.assertTrue(self.exp.stop.is_set())
        self.assertIsNone(self.ctrl.owner)
        self.assertFalse(self.rt.allow_motion)
        self.exp.authorize_reset.assert_not_called()

    def test_reset_speed_receipts_and_frozen_experiment(self):
        fixed=self.exp.fixed_initial_pose
        fixed.load.return_value={'id':'saved'}
        fixed.submit_return.return_value={'id':'job'}
        self.call('reset',target='saved',speed_multiplier=0.7)
        self.assertEqual(fixed.submit_return.call_args.args[1:],('saved',0.7))
        self.rt.jobs['job']={'operation':'fixed_initial_pose_return','status':'completed',
                             'result':{'result':{'ok':False,'error':{'message':'fixture feedback missing'}}}}
        self.assertIs(self.ctrl.job_summary()['ok'],False)
        self.exp.active.return_value=True
        self.exp.state={'session_id':'run','initial':{'x':1},'interventions':[{'kind':'arm_return_result','command_completed':True}]}
        with self.assertRaisesRegex(ValueError,'invalid_manual_arguments'):
            self.call('reset',target='experiment',speed_multiplier=.5)
        self.call('reset',target='experiment')
        self.assertIn('not confirmed', self.ctrl.status(self.owner)['receipt'])
        self.exp.state['interventions'].append({'kind':'arm_return_result','command_completed':True})
        self.assertIn('completed',self.ctrl.status(self.owner)['receipt'])
        self.exp.authorize_reset.assert_not_called()

    def test_restore_is_explicit_and_never_releases_an_emergency_stop(self):
        self.rt.request_execution_abort()
        self.rt.paused = True
        with self.assertRaisesRegex(ValueError,'interlock'):
            self.call('plan_joint',side='left',joint=6,delta_deg=2)
        self.rt._emergency_stopped = True
        with self.assertRaisesRegex(ValueError,'interlock'):
            self.call('restore')
        self.assertTrue(self.rt._execution_abort.is_set())
        self.rt._emergency_stopped = False
        self.call('restore')
        self.assertFalse(self.rt._execution_abort.is_set())
        self.assertFalse(self.rt.paused)
        self.assertFalse(any(a.driver.arm.commands for a in self.station.arms.values()))
        self.exp.authorize_reset.assert_not_called()

    def test_disabled_stale_and_stop_fail_closed(self):
        self.ctrl.enabled=False
        with self.assertRaises(PermissionError):self.call('take',replace=True)
        self.ctrl.enabled=True
        self.rt._device_health['arms']['right']['stale']=True
        with self.assertRaisesRegex(ValueError,'feedback_unavailable'):self.call('guide',side='left')
        self.rt._emergency_stopped=True
        with self.assertRaisesRegex(ValueError,'interlock'):self.call('gripper',side='left',percent=100)
        self.assertFalse(any(a.driver.arm.commands for a in self.station.arms.values()))


class ManualHTTPTests(unittest.TestCase):
    def test_native_routes_and_dispatch_exclusion(self):
        import os
        import requests
        from unittest.mock import patch
        from experiment_player.core import Console
        from experiment_player.server import Server, handler
        from robol2l_deploy.web import hardware_handler
        for enabled in (False,True):
            with self.subTest(enabled=enabled), tempfile.TemporaryDirectory() as td, patch.dict(
                    os.environ, ROBOL2L_MANAGED_SESSION='software-station',
                    ROBOL2L_MANUAL_CONSOLE='1' if enabled else ''):
                rt=StationRuntime(fixture_station(),Path(td)/'station')
                console=Console(Path(td)/'console')
                server=Server(('127.0.0.1',0),hardware_handler(handler(console),rt))
                thread=threading.Thread(target=server.serve_forever,daemon=True)
                thread.start()
                try:
                    with requests.Session() as client:
                        client.trust_env=False
                        base=f'http://127.0.0.1:{server.server_port}'
                        ep=base+'/api/hardware/manual-control'
                        headers={'X-Console-Request':'1','X-Session-Id':'software-station'}
                        def post(action,**args):
                            state=client.get(ep,headers=headers,timeout=2).json()
                            return client.post(ep,headers=headers,timeout=2,json={
                                k:state[k] for k in ('epoch','version','run')}|dict(action=action,args=args))
                        for asset in ('manual-control','manual.mjs','manual-host.mjs','manual.css'):
                            self.assertEqual(client.get(base+'/hardware/'+asset,timeout=2).status_code,200)
                        result=post('take',replace=False)
                        if not enabled:
                            self.assertEqual(result.status_code,403);continue
                        self.assertEqual(result.status_code,200,result.text)
                        headers['X-Manual-Control']=result.json()['token']
                        status=client.get(ep,headers=headers,timeout=2).json()
                        self.assertTrue(status['mine']);self.assertNotIn('token',status)
                        self.assertFalse(client.get(ep,timeout=2).json()['mine'])
                        blocked=client.post(base+'/api/hardware/manual-positioning/start',headers=headers,json={'side':'left'},timeout=2)
                        self.assertEqual(blocked.status_code,409)
                        self.assertIn('manual_control_active',blocked.text)
                        self.assertEqual(post('release').status_code,200)
                        self.assertFalse(client.get(ep,timeout=2).json()['owned'])
                finally:
                    server.shutdown();server.server_close();thread.join(2)
                    rt.close();console.shutdown()
