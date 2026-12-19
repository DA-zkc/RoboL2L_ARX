"""Failure injection only. No real camera, controller or CAN connection."""
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch
import json
import multiprocessing
import os
import struct
import threading
import time
import unittest
import numpy as np

from robol2l_deploy.cameras import CameraOwner, Frame
from robol2l_deploy.camera_process import IsolatedCameraSource
from robol2l_deploy.reliability import IOBudgets, camera_error
from robol2l_deploy.health import station_health, ThermalHistory, HealthSampler
from robol2l_deploy.platforms.arx.arx_owner import OwnerState
from robol2l_deploy.runtime import StationRuntime, OutcomeUnknown
from robol2l_deploy.recovery import RecoveryCoordinator, recover_devices
from robol2l_deploy.common.errors import ApiError, ErrorCode
from robol2l_deploy.cap.program import ProgramExecutor
from robol2l_deploy.cap.physical_task import DualJointTask
from robol2l_deploy.cap.request_evidence import record_model_call
from test_arx_dual import fixture_station


def wedged_camera(connection, stop, serial, trace_directory, budgets):
    while True: time.sleep(.02)


def interrupted_camera(connection, stop, serial, trace_directory, budgets):
    os.write(connection.fileno(), struct.pack('!i', 1000) + b'incomplete')
    stop.wait(5)


def recovered_camera(connection, stop, serial, trace_directory, budgets):
    connection.send(('frame', 'new-worker-frame'))
    stop.wait(5)


class Source:
    serial = 'offline-camera'
    def __init__(self):
        self.opens = 0
        self.missing = False
        self.stop = threading.Event()
    def open(self): self.opens += 1; self.stop.clear()
    def read(self):
        self.stop.wait(.005)
        if self.missing or self.stop.is_set(): raise camera_error(self.serial, 'camera_disconnected')
        return Frame(np.zeros((2,2,3),np.uint8), np.ones((2,2)), {}, time.monotonic())
    def request_stop(self): self.stop.set()
    def close(self): self.stop.set()


class ReliabilityTests(unittest.TestCase):
    def runtime(self):
        folder = TemporaryDirectory(); self.addCleanup(folder.cleanup)
        runtime = StationRuntime(fixture_station(), folder.name, allow_motion=True)
        self.addCleanup(runtime.close)
        return runtime

    def test_camera_error_is_immediate_and_reconnect_changes_generation(self):
        source = Source(); owner = CameraOwner(source, budgets=replace(IOBudgets(), camera_retry_s=.03))
        self.addCleanup(owner.close)
        original = owner.latest(timeout=.5); generation = owner.generation
        source.missing = True
        limit=time.monotonic()+1
        while owner.status()['available'] and time.monotonic()<limit: time.sleep(.005)
        started=time.monotonic()
        with self.assertRaisesRegex(ApiError,'camera_disconnected'): owner.latest()
        self.assertLess(time.monotonic()-started,.1)
        self.assertIsNone(owner.frame)
        source.missing = False
        limit=time.monotonic()+1
        while not owner.status()['available'] and time.monotonic()<limit: time.sleep(.005)
        self.assertGreater(owner.generation,generation)
        self.assertGreater(owner.latest().monotonic_s, original.monotonic_s)
        self.assertIsNotNone(owner.status()['last_error'])

    def test_frame_timeout_and_cancel_release_the_waiter(self):
        owner=CameraOwner(Source()); owner.start=lambda:None
        with self.assertRaisesRegex(ApiError,'camera_frame_timeout'): owner.latest(timeout=.02)
        with self.assertRaisesRegex(ApiError,'operation_cancelled'): owner.latest(cancel=lambda:True)
        owner.phase='ready'; owner.frame=Frame(None,None,{},time.monotonic()-100)
        self.assertFalse(owner.status()['available'])
        with self.assertRaisesRegex(ApiError,'camera_frame_timeout'): owner.latest(timeout=.02)

    def test_partial_camera_messages_expire_and_are_discarded(self):
        for partial, phase in [(b'\x00', 'header'), (struct.pack('!i', 100) + b'x', 'payload')]:
            with self.subTest(phase=phase), TemporaryDirectory() as folder:
                source = IsolatedCameraSource('fixture', budgets=replace(IOBudgets(), camera_frame_s=.08))
                rx, tx = multiprocessing.Pipe(duplex=False)
                with rx, tx:
                    os.set_blocking(rx.fileno(), False)
                    source.connection, source.stop = rx, threading.Event()
                    source.process = SimpleNamespace(pid=os.getpid())
                    source.first = False
                    source.timeout_snapshot.directory = Path(folder)
                    os.write(tx.fileno(), partial)
                    before = time.monotonic()
                    with self.assertRaisesRegex(ApiError, 'camera_frame_timeout') as caught:
                        source.read()
                    self.assertLess(time.monotonic()-before, .5)
                    self.assertEqual(caught.exception.details['phase'], phase)
                    tx.send(('frame', 'late'))
                    with self.assertRaisesRegex(ApiError, 'camera_closed'):
                        source.read()
                    source.timeout_snapshot.thread.join(2)
                    snap = json.loads((Path(folder)/'latest.json').read_text())
                    self.assertEqual(snap['phase'], phase)
                    self.assertTrue(snap['diskstats'])
                    self.assertIn(str(os.getpid()), snap['thread_wait_channels'])

    def test_large_camera_payload_and_cancel_mid_message(self):
        source = IsolatedCameraSource('fixture')
        rx, tx = multiprocessing.Pipe(duplex=False)
        with rx, tx:
            os.set_blocking(rx.fileno(), False)
            source.connection, source.stop = rx, threading.Event()
            rgb = np.arange(480*640*3, dtype=np.uint8).reshape(480,640,3)
            frame = Frame(rgb, np.ones((480,640),np.float32), {'serial':'fixture'}, time.monotonic())
            writer = threading.Thread(target=tx.send, args=(('frame', frame),))
            writer.start()
            got = source.read()
            writer.join(1)
            self.assertFalse(writer.is_alive())
            np.testing.assert_array_equal(got.rgb, rgb)
            np.testing.assert_array_equal(got.depth_m, frame.depth_m)
            self.assertEqual(got.metadata, frame.metadata)
            os.write(tx.fileno(), struct.pack('!i', 100) + b'x')
            timer = threading.Timer(.02, source.request_stop)
            timer.start()
            before = time.monotonic()
            try:
                with self.assertRaisesRegex(ApiError, 'operation_cancelled'):
                    source.read()
                self.assertLess(time.monotonic()-before, .5)
            finally:
                timer.join()

    def test_native_camera_hang_is_killed_without_robot_restart(self):
        source=IsolatedCameraSource('fake',worker=wedged_camera,
            budgets=replace(IOBudgets(),camera_start_s=.05,camera_close_s=.05))
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        source.timeout_snapshot.directory = Path(folder.name)
        source.open()
        with self.assertRaisesRegex(ApiError,'camera_frame_timeout'): source.read()
        source.timeout_snapshot.thread.join(2)
        started=time.monotonic(); source.close()
        self.assertLess(time.monotonic()-started,1.)
        self.assertIsNone(source.process)
        source.open(); source.close()  # Prior child is confirmed reaped.

    def test_partial_worker_reconnect_only_returns_new_generation(self):
        with TemporaryDirectory() as folder:
            source = IsolatedCameraSource('fixture', worker=interrupted_camera,
                budgets=replace(IOBudgets(), camera_start_s=2., camera_close_s=.2))
            source.timeout_snapshot.directory = Path(folder)
            source.open()
            try:
                with self.assertRaisesRegex(ApiError, 'camera_frame_timeout') as caught:
                    source.read()
                self.assertEqual(caught.exception.details['phase'], 'payload')
                source.timeout_snapshot.thread.join(2)
                with self.assertRaisesRegex(RuntimeError, 'camera_worker_not_reaped'):
                    source.open()
            finally:
                source.close()
            source.worker = recovered_camera
            source.open()
            try:
                self.assertEqual(source.read(), 'new-worker-frame')
                self.assertFalse(source.timeout_snapshot.reported)
            finally:
                source.close()

    def test_runtime_camera_failure_blocks_following_program_motion(self):
        runtime=self.runtime()
        runtime.adapter.get_observation=Mock(side_effect=camera_error('right-serial','camera_disconnected'))
        code='try:\n    get_observation()\nexcept Exception:\n    pass\nmove_to_joints([0.,0.,0.,0.,0.,.1], arm="left")'
        report=ProgramExecutor(runtime,DualJointTask('failure injection').context).execute(code, runtime.directory/'program')
        self.assertFalse(report['ok'])
        self.assertFalse(runtime.adapter.arms['left'].driver.arm.commands)
        self.assertFalse(runtime.describe()['busy'])
        self.assertTrue(runtime.connection['state_stale'])
        self.assertTrue(runtime.connection['failed_at_s'] > 0)
        self.assertFalse(runtime.faulted, 'camera errors are not fabricated motor faults')
        self.assertEqual(report['calls'][0]['error']['details']['serial'],'right-serial')

    def test_both_native_failures_are_reported_and_latched(self):
        runtime=self.runtime()
        for side,unit in runtime.adapter.arms.items(): unit.driver.arm.fault='native overheat '+side
        with self.assertRaises(ApiError) as caught: runtime.get_robot_state()
        self.assertEqual(set(caught.exception.details['per_arm']),{'left','right'})
        self.assertTrue(runtime.faulted)
        self.assertFalse(runtime.allow_motion)

    def test_health_does_not_construct_controller_or_hide_second_arm(self):
        def unit(mode='JOINT',fault=None):
            fb=SimpleNamespace(error=1 if fault else 0,temperature=79,temp_rotor=78,current=5,torque=7,ts=1)
            motor=SimpleNamespace(feedback=fb,motor_id=2,decode_error=lambda c:'overheat' if c else '')
            arm=SimpleNamespace(get_status=lambda:dict(mode=mode,fault=fault),fault=fault,offline_joints=[],
                _ctrl=SimpleNamespace(motors=[motor],gripper=None))
            return SimpleNamespace(driver=SimpleNamespace(_arm=arm))
        station=SimpleNamespace(arms={'left':unit(fault='overheat'),'right':unit('IDLE')})
        health=station_health(station)
        self.assertTrue(health['native_fault'])
        self.assertFalse(health['arms']['right']['holding'])
        self.assertEqual(health['arms']['right']['mode'],'IDLE')
        station.arms['left'].driver._arm=None
        self.assertEqual(station_health(station)['arms']['left']['state'],'not_connected')

    def test_cached_health_does_not_wait_for_dispatch_lock(self):
        station=fixture_station(); self.addCleanup(station.close)
        state=OwnerState(station)
        held=threading.Event(); release=threading.Event()
        def lock():
            with state.lock: held.set(); release.wait(1)
        worker=threading.Thread(target=lock); worker.start(); held.wait(1)
        started=time.monotonic()
        state.expire()
        self.assertIs(state.handle({'op':'health'}),state.health)
        self.assertLess(time.monotonic()-started,.1)
        release.set();worker.join()

    def test_temperature_history_reports_trend_without_made_up_limit(self):
        history=ThermalHistory()
        def row(t,v): return dict(checked_at_s=t,arms={'left':dict(motors={'joint2':dict(temperature=v)})})
        history.annotate(row(0,60))
        new=history.annotate(row(61,70))
        self.assertEqual(new['arms']['left']['motors']['joint2']['temperature_change_60s'],10)
        self.assertFalse(new['thermal_policy']['automatic_protection_configured'])

    def test_empirical_temperature_alerts_never_issue_a_motor_command(self):
        history=ThermalHistory(dict(warning_c=70,critical_c=75,field='temperature'))
        for value,level in ((69,'normal'),(70,'warning'),(75,'critical')):
            health=history.annotate(dict(checked_at_s=1,arms={'left':dict(motors={'joint2':dict(temperature=value)})}))
            self.assertEqual(health['arms']['left']['motors']['joint2']['thermal_level'],level)
        self.assertFalse(health['thermal_policy']['automatic_protection_configured'])
        self.assertTrue(health['thermal_policy']['early_warning_configured'])

    def test_stalled_arm_health_read_does_not_hide_other_arm(self):
        stop=threading.Event(); release=threading.Event()
        self.addCleanup(stop.set);self.addCleanup(release.set)
        station=SimpleNamespace(arms={'left':'blocked','right':'ok'})
        def read(unit):
            if unit=='blocked':release.wait(2)
            return dict(state='ready',available=True,holding=True,motors={})
        with patch('robol2l_deploy.health.arm_health',side_effect=read):
            sampler=HealthSampler(station,stop,.05)
            limit=time.monotonic()+.5
            while 'right' not in sampler.rows and time.monotonic()<limit:time.sleep(.005)
            value=sampler.snapshot()
            self.assertTrue(value['arms']['right']['available'])
            self.assertTrue(value['arms']['left']['stale'])
            stop.set();release.set()
            for thread in sampler.threads:thread.join(1)

    def test_expired_owner_request_never_reaches_motor(self):
        station=fixture_station();self.addCleanup(station.close)
        state=OwnerState(station)
        token=state.handle(dict(op='attach',identity=state.identity))['token']
        state.handle(dict(op='authorize',token=token,enabled=True))
        with self.assertRaisesRegex(ValueError,'expired_before_dispatch'):
            state.handle(dict(op='sdk',token=token,side='left',method='set_gripper_pos',
                              args=[0.],deadline_monotonic=0))
        self.assertFalse(station.arms['left'].driver.arm.commands)

    def test_supported_hold_preserves_both_measured_gripper_targets(self):
        station=fixture_station();self.addCleanup(station.close)
        state=OwnerState(station)
        token=state.handle(dict(op='attach',identity=state.identity))['token']
        for i,unit in enumerate(station.arms.values()):
            unit.driver.arm.q[:]=.1+i*.1
            unit.driver.arm.gripper=1.2+i
        state.emergency_stopped=True
        result=state.handle(dict(op='restore_hold',token=token,hardware_supported=True))
        self.assertTrue(result['accepted']);self.assertTrue(state.emergency_stopped)
        self.assertFalse(state.authorized)
        for i,unit in enumerate(station.arms.values()):
            np.testing.assert_array_equal(unit.driver.arm.q,np.full(6,.1+i*.1))
            self.assertEqual(unit.driver.arm.gripper,1.2+i)

    def test_cancel_after_recovery_submission_cannot_be_cleared_by_worker(self):
        runtime=self.runtime();generation=runtime._abort_generation
        runtime.request_execution_abort()
        with self.assertRaisesRegex(ApiError,'operation_cancelled'):
            recover_devices(runtime,expected_abort_generation=generation)
        self.assertTrue(runtime._execution_abort.is_set())

    def test_supported_hold_bounds_zero_boundary_feedback_without_new_tolerance(self):
        station=fixture_station();self.addCleanup(station.close)
        state=OwnerState(station)
        self.assertEqual(state.status()['current_hold_recovery_version'],3)
        token=state.handle(dict(op='attach',identity=state.identity))['token']
        originals={}
        for side,unit in station.arms.items():
            unit.kin.q_min=np.array([-2.,0.,0.,-2.,-2.,-2.])
            unit.driver.arm.q=np.array([0.,-.0001907378,-.0028610666,0.,0.,0.])
            originals[side]=unit.driver.arm.q.copy()
        state.emergency_stopped=True
        result=state.handle(dict(op='restore_hold',token=token,hardware_supported=True))
        self.assertTrue(result['accepted']);self.assertTrue(state.emergency_stopped)
        self.assertFalse(state.authorized)
        for side,row in result['per_arm'].items():
            np.testing.assert_array_equal(row['measured'],originals[side])
            np.testing.assert_array_equal(row['target'],np.zeros(6))
            self.assertTrue(row['native_limit_adjusted'])

    def test_supported_hold_preflights_both_arms_before_any_command(self):
        station=fixture_station();self.addCleanup(station.close)
        state=OwnerState(station)
        token=state.handle(dict(op='attach',identity=state.identity))['token']
        station.arms['right'].driver.arm.q[0]=np.nan
        with self.assertRaisesRegex(ValueError,'invalid_joint_feedback_right'):
            state.handle(dict(op='restore_hold',token=token,hardware_supported=True))
        self.assertFalse(any(unit.driver.arm.commands for unit in station.arms.values()))

    def test_supported_hold_uses_sdk_owned_nonreentrant_lock_and_gripper_first(self):
        station=fixture_station();self.addCleanup(station.close)
        state=OwnerState(station)
        token=state.handle(dict(op='attach',identity=state.identity))['token']
        calls=[]
        for side,unit in station.arms.items():
            arm=unit.driver.arm
            arm.protected=True
            arm._ctrl=SimpleNamespace(_cmd_lock=threading.Lock(),gripper_target=-99.)
            def gripper(target,duration,arm=arm,side=side):
                lock=arm._ctrl._cmd_lock
                self.assertTrue(lock.acquire(timeout=.1),'caller already owns SDK command lock')
                try:
                    self.assertTrue(arm.protected)
                    arm._ctrl.gripper_target=target
                    calls.append((side,'gripper'))
                    return True
                finally: lock.release()
            def joint(*,positions,joint_names,duration,arm=arm,side=side):
                lock=arm._ctrl._cmd_lock
                self.assertTrue(lock.acquire(timeout=.1),'caller already owns SDK command lock')
                try:
                    self.assertEqual(arm._ctrl.gripper_target,arm.gripper)
                    arm.protected=False
                    calls.append((side,'joint'))
                    return True
                finally: lock.release()
            arm.set_gripper_pos=gripper
            arm.set_joint_positions=joint
        state.emergency_stopped=True
        result=state.handle(dict(op='restore_hold',token=token,hardware_supported=True))
        self.assertTrue(result['accepted'])
        self.assertTrue(state.emergency_stopped)
        self.assertFalse(state.authorized)
        self.assertEqual(calls,[('left','gripper'),('left','joint'),('right','gripper'),('right','joint')])

    def test_supported_hold_does_not_enable_joint_mode_if_gripper_target_refused(self):
        station=fixture_station();self.addCleanup(station.close)
        state=OwnerState(station)
        token=state.handle(dict(op='attach',identity=state.identity))['token']
        for unit in station.arms.values():
            unit.driver.arm.protected=True
            unit.driver.arm.set_gripper_pos=Mock(return_value=False)
            unit.driver.arm.set_joint_positions=Mock(return_value=True)
        result=state.handle(dict(op='restore_hold',token=token,hardware_supported=True))
        self.assertFalse(result['accepted'])
        for unit in station.arms.values():
            unit.driver.arm.set_joint_positions.assert_not_called()
            self.assertTrue(unit.driver.arm.protected)

    def test_recovery_preflight_rejection_is_known_and_preserves_existing_fault(self):
        from robol2l_deploy.platforms.arx.arx_owner import OwnerRejected
        for was_faulted in (False, True):
            rt=self.runtime();rt.faulted=was_faulted;rt.recovery_requires_inspection=was_faulted
            rt.adapter.owner_client=SimpleNamespace(call=Mock(side_effect=OwnerRejected('invalid_joint_feedback_right')))
            self.addCleanup(setattr,rt.adapter,'owner_client',None)
            rt._local.job='recover';rt.jobs['recover']={'id':'recover','status':'failed','dispatch':'not_sent'}
            with self.assertRaises(ApiError) as caught:
                recover_devices(rt,restore_hold=True,hardware_supported=True,inspection_confirmed=True)
            self.assertEqual(caught.exception.message,'invalid_joint_feedback_right')
            self.assertEqual(caught.exception.details['dispatch'],'not_sent')
            self.assertEqual(rt.jobs['recover']['dispatch'],'not_sent')
            self.assertEqual(rt.faulted,was_faulted)
            self.assertEqual(rt.recovery_requires_inspection,was_faulted)
            rt._persist()
            reloaded=StationRuntime(fixture_station(),rt.directory,allow_motion=False)
            self.addCleanup(reloaded.close)
            self.assertFalse(reloaded.faulted,'known rejection must not become unknown on restart')

    def test_recovery_lost_reply_stays_unknown_and_retains_cause(self):
        rt=self.runtime()
        rt.adapter.owner_client=SimpleNamespace(call=Mock(side_effect=RuntimeError('arx_owner_reply_unknown_no_retry')))
        self.addCleanup(setattr,rt.adapter,'owner_client',None)
        with self.assertRaises(OutcomeUnknown) as caught:
            recover_devices(rt,restore_hold=True,hardware_supported=True)
        self.assertEqual(caught.exception.details['reason'],'arx_owner_reply_unknown_no_retry')
        self.assertTrue(rt.faulted);self.assertTrue(rt.recovery_requires_inspection)
        self.assertEqual(rt.adapter.owner_client.call.call_count,1)

    def test_recovery_partial_receipt_is_retained_and_requires_inspection(self):
        rt=self.runtime()
        receipt={'accepted':False,'per_arm':{'left':{'joint_accepted':True,'gripper_accepted':True},
                                          'right':{'joint_accepted':False,'gripper_accepted':False}}}
        rt.adapter.owner_client=SimpleNamespace(call=Mock(return_value=receipt))
        self.addCleanup(setattr,rt.adapter,'owner_client',None)
        with self.assertRaises(ApiError) as caught:
            recover_devices(rt,restore_hold=True,hardware_supported=True)
        self.assertEqual(caught.exception.message,'current_position_hold_not_accepted')
        self.assertEqual(dict(caught.exception.details),receipt)
        self.assertTrue(rt.faulted);self.assertTrue(rt.recovery_requires_inspection)

    def test_monitoring_configuration_keeps_calibration_and_reset_identity(self):
        runtime=self.runtime();station=runtime.adapter
        original=station.device_binding()
        station._cfg['service_io']={'observation_s':20}
        station._cfg['thermal_monitor']={'warning_c':70,'critical_c':75,'field':'temperature'}
        self.assertEqual(station.device_binding(),original)

    def test_cancelled_model_response_never_returns_to_experiment(self):
        runtime=self.runtime(); cancel=threading.Event(); entered=threading.Event(); release=threading.Event()
        def decide(messages): entered.set();release.wait(2);return {'kind':'program','source':'late'}
        errors=[]
        def call():
            try: record_model_call(runtime.directory,SimpleNamespace(decide=decide),[],phase='generate',attempts=0,retry=1,cancel=cancel.is_set)
            except Exception as e: errors.append(e)
        worker=threading.Thread(target=call);worker.start();self.assertTrue(entered.wait(1));cancel.set();worker.join(.5)
        self.assertFalse(worker.is_alive());self.assertIsInstance(errors[0],ApiError)
        release.set()
        record=json.loads(next((runtime.directory/'model-requests').glob('*.json')).read_text())
        self.assertEqual(record['status'],'cancelled_response_discarded')

    def test_camera_recovery_does_not_clear_unknown_motion(self):
        runtime=self.runtime();runtime.faulted=True;runtime.recovery_requires_inspection=True
        with self.assertRaisesRegex(ValueError,'inspect_interrupted_motion_result'): recover_devices(runtime)
        self.assertTrue(runtime.faulted)
        self.assertFalse(runtime.adapter.arms['left'].driver.arm.commands)


class RecoveryTests(unittest.TestCase):
    def coordinator(self):
        directory=TemporaryDirectory();self.addCleanup(directory.cleanup)
        launcher=SimpleNamespace(directory=Path(directory.name),maintenance=Mock())
        coordinator=RecoveryCoordinator(launcher)
        coordinator.state=dict(id='recovery1',status='running',hardware_supported=False,inspection_confirmed=False)
        return coordinator

    def state(self,fault=False,held=True,inspection=False):
        return dict(capabilities=dict(busy=False),health=dict(recovery_requires_inspection=inspection,
            robot=dict(stale=False,native_fault=fault,arms={s:dict(available=not fault,holding=held) for s in ('left','right')})))

    def test_camera_only_path_keeps_owner_and_requires_fresh_observation(self):
        c=self.coordinator();c.request=Mock(side_effect=[self.state(),{},dict(status='completed',result={'resumed':False})])
        c.run();self.assertEqual(c.state['status'],'completed');c.launcher.maintenance.assert_not_called()
        body=c.request.call_args_list[-1].args[2]
        self.assertFalse(body['restore_hold'])
        self.assertFalse(body['hardware_supported'])

    def test_fault_and_unknown_outcome_collect_one_support_confirmation(self):
        c=self.coordinator();c.request=Mock(return_value=self.state(True,False,True))
        c.run();self.assertEqual(c.state['status'],'needs_support')
        self.assertTrue(c.state['requires_inspection']);self.assertTrue(c.state['requires_support'])
        c.launcher.maintenance.assert_not_called();self.assertEqual(c.request.call_count,1)

    def test_idle_mode_restores_current_hold_without_controller_restart(self):
        c=self.coordinator();c.state['hardware_supported']=True
        c.request=Mock(side_effect=[self.state(False,False),{},dict(status='completed')])
        c.run();self.assertEqual(c.state['status'],'completed');c.launcher.maintenance.assert_not_called()
        self.assertTrue(c.request.call_args_list[-1].args[2]['restore_hold'])

    def test_coordinator_restart_never_resumes_recovery(self):
        c=self.coordinator();c.update('restarting_controllers')
        loaded=RecoveryCoordinator(c.launcher)
        self.assertEqual(loaded.state['status'],'interrupted');self.assertIsNone(loaded.thread)

    def test_can_failure_is_not_restarted_without_support(self):
        c=self.coordinator();state=self.state()
        state['health']['robot']['can']={'left':dict(interface='can1',up=False)}
        c.request=Mock(return_value=state);c.run()
        self.assertEqual(c.state['status'],'needs_support');c.launcher.maintenance.assert_not_called()

    def test_recovery_request_id_is_not_replayed(self):
        c=self.coordinator();c.state.update(request_id='same',status='completed')
        with patch('threading.Thread') as thread:
            self.assertEqual(c.start('same')['status'],'completed')
            thread.assert_not_called()


class CanHelperTests(unittest.TestCase):
    def test_only_exact_bound_slcand_processes_match(self):
        import runpy
        helper=runpy.run_path(str(Path(__file__).resolve().parents[1]/'scripts/arx_can_recover.py'))
        device='/dev/serial/by-id/usb-ARX_USB2CAN_FAKE001-if00';matches=helper['matches']
        self.assertTrue(matches(['/usr/bin/slcand','-o','-f','-s8',device,'can1'],device,'can1'))
        self.assertFalse(matches(['/usr/bin/slcand','-o','-f','-s8',device,'can3'],device,'can1'))
        self.assertFalse(matches(['/usr/bin/slcand','--unknown',device,'can1'],device,'can1'))


class HealthHttpTests(unittest.TestCase):
    def test_health_and_cancel_remain_available_while_runtime_gate_is_held(self):
        import requests
        from experiment_player.core import Console
        from experiment_player.server import Server, handler
        from robol2l_deploy.adapters.mock import MockAdapter
        from robol2l_deploy.web import hardware_handler
        with TemporaryDirectory() as folder:
            console=Console(Path(folder)/'console')
            runtime=StationRuntime(MockAdapter(),Path(folder)/'runtime')
            server=Server(('127.0.0.1',0),hardware_handler(handler(console),runtime))
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            client=requests.Session();client.trust_env=False
            url='http://127.0.0.1:'+str(server.server_port)
            runtime._gate.acquire()
            try:
                health=client.get(url+'/api/hardware/health',timeout=2)
                self.assertEqual(health.status_code,200);self.assertTrue(health.json()['busy'])
                cancel=client.post(url+'/api/hardware/cancel',json={},headers={'X-Console-Request':'1'},timeout=2)
                self.assertEqual(cancel.status_code,202);self.assertTrue(runtime._execution_abort.is_set())
                self.assertEqual(runtime.adapter.executions,0)
            finally:
                runtime._gate.release();server.shutdown();server.server_close();thread.join(2)
                runtime.close();console.shutdown();client.close()


if __name__=='__main__':unittest.main()
