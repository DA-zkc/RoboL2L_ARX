"""Explicit, recorded recovery; device readiness never resumes an old program."""
import copy
import threading
import time
from uuid import uuid4
from robol2l_deploy.cap.storage import write_json


class RecoveryCoordinator:
    """Lives in the launcher so progress survives a console maintenance reload."""
    def __init__(self, launcher):
        self.launcher = launcher
        self.path = launcher.directory/'recovery.json'
        self.lock = threading.RLock()
        self.thread = None
        self.state = None
        if self.path.exists():
            import json
            self.state = json.loads(self.path.read_text())
            if self.state.get('status') == 'running':
                self.state.update(status='interrupted', error='recovery_process_restarted_no_replay')
                write_json(self.path, self.state)

    def snapshot(self):
        with self.lock: return copy.deepcopy(self.state or dict(status='idle'))

    def update(self, step, **values):
        with self.lock:
            self.state.update(step=step, updated_s=time.time(), **values)
            self.state.setdefault('events', []).append(dict(step=step,time_s=time.time(),**values))
            write_json(self.path, self.state)

    def start(self, request_id, hardware_supported=False, inspection_confirmed=False):
        if (not isinstance(request_id,str) or not request_id or
                type(hardware_supported) is not bool or type(inspection_confirmed) is not bool):
            raise ValueError('invalid_recovery_request')
        with self.lock:
            if self.state and self.state.get('request_id') == request_id:
                return self.snapshot()
            if self.thread and self.thread.is_alive(): raise ValueError('recovery_already_running')
            self.state = dict(id=uuid4().hex,request_id=request_id,status='running',
                              hardware_supported=hardware_supported, inspection_confirmed=inspection_confirmed,
                              started_s=time.time(),events=[])
            self.update('checking')
            self.thread = threading.Thread(target=self.run,daemon=True,name='device-recovery')
            self.thread.start()
            return self.snapshot()

    def request(self, method, path, body=None):
        manager = self.launcher
        headers={'X-Console-Request':'1','X-Session-Id':manager.record.get('session_id','')}
        response=manager.client.request(method,manager.record['url']+path,json=body,headers=headers,timeout=5)
        data=response.json()
        if not response.ok: raise RuntimeError(data.get('error','recovery_request_failed'))
        return data

    def run(self):
        try:
            state=self.request('GET','/api/hardware/state')
            if state['capabilities']['busy']: raise ValueError('cancel_active_operation_before_recovery')
            health=state.get('health',{}).get('robot',{})
            if health.get('stale') or not health.get('arms'):
                raise ValueError('native_health_unavailable_inspect_owner_before_recovery')
            can_down=[v['interface'] for v in health.get('can',{}).values() if not v.get('up')]
            native=bool(health.get('native_fault') or can_down)
            if not native and any(not a.get('available') for a in health['arms'].values()):
                raise ValueError('native_health_unavailable_inspect_owner_before_recovery')
            needs_hold=native or any(not a.get('holding') for a in health['arms'].values())
            inspection = state['health'].get('recovery_requires_inspection', False)
            if ((inspection and not self.state['inspection_confirmed']) or
                    (needs_hold and not self.state['hardware_supported'])):
                self.update('support_required' if needs_hold else 'inspection_required',
                            status='needs_support' if needs_hold else 'needs_inspection',
                            requires_support=needs_hold, requires_inspection=inspection,
                            native_health=health)
                return
            if can_down:
                from robol2l_deploy.platforms.arx.can_health import require_installed
                from robol2l_deploy.platforms.arx.workcell import RECOVERY, bindings, read, digest
                current = read(self.launcher.station)
                if (digest(current) != self.launcher.record.get('station_digest')
                        or bindings(current) != read(RECOVERY)):
                    raise ValueError('CAN recovery map or station changed; inspect installed bindings')
                require_installed(can_down)  # Fail before stopping a supported controller.
            self.update('preserving_interruption')
            self.request('POST','/api/hardware/recovery/prepare',{})
            if native or health.get('client_lost'):
                self.update('restarting_controllers')
                if native:
                    if can_down:
                        self.update('stopping_supported_controllers')
                        self.launcher.maintenance()
                        self.update('restoring_can')
                        from robol2l_deploy.platforms.arx.can_health import recover
                        links=recover(can_down)
                        self.update('can_restored',can=links)
                        self.launcher.start(self.launcher.record['backend'],history_directory=self.launcher.record['directory'])
                    else:
                        self.launcher.maintenance(reload=True)
                else:
                    self.update('reconnecting_console')
                    self.launcher.restart()
                # Startup observation may still be waiting on a missing camera.
                self.update('waiting_for_startup')
                deadline=time.monotonic()+25.
                while True:
                    try:
                        current=self.request('GET','/api/hardware/state')
                        if not current['capabilities']['busy']: break
                    except (OSError, RuntimeError): pass
                    if time.monotonic() >= deadline: raise TimeoutError('startup_read_did_not_finish')
                    time.sleep(.2)
            self.update('restoring_devices')
            job=self.request('POST','/api/hardware/recovery/devices',
                             dict(request_id=self.state['id'],restore_hold=bool(needs_hold),
                                  hardware_supported=self.state['hardware_supported'],
                                  inspection_confirmed=self.state['inspection_confirmed']))
            deadline=time.monotonic()+90.
            while job['status'] in ('accepted','running'):
                if time.monotonic() >= deadline:
                    self.request('POST','/api/hardware/cancel',{})
                    raise TimeoutError('device_recovery_cancel_requested_after_io_timeout')
                time.sleep(.2)
                current=self.request('GET','/api/hardware/state')
                job=current['jobs'][self.state['id']]
            if job['status'] != 'completed': raise RuntimeError(job.get('error','device_recovery_failed'))
            self.update('ready',status='completed',result=job.get('result'),finished_s=time.time())
        except Exception as error:
            self.update('failed',status='failed',error=str(error),finished_s=time.time())


def recover_devices(runtime, *, restore_hold=False, hardware_supported=False, inspection_confirmed=False,
                    expected_abort_generation=None):
    from robol2l_deploy.reliability import cancelled
    if expected_abort_generation is not None and runtime._abort_generation != expected_abort_generation:
        raise cancelled('recovery')
    if restore_hold and not hardware_supported:
        raise ValueError('confirm_both_arms_physically_supported')
    if runtime.recovery_requires_inspection and not inspection_confirmed:
        raise ValueError('inspect_interrupted_motion_result')
    with runtime._cancel_lock:
        if expected_abort_generation is not None and runtime._abort_generation != expected_abort_generation:
            raise cancelled('recovery')
        runtime._execution_abort.clear()  # Explicit recovery, with the runtime lease held.
    start_stop_id = ((runtime.emergency_status().get("receipt") or {}).get("request_id")
                     if runtime.emergency_stopped else None)
    runtime.allow_motion = False
    cameras={}
    for name,owner in runtime.adapter.cameras.items():
        runtime.operation_progress(component='camera',device=name,phase='recovering')
        status=owner.status()
        if not status['available']: status=owner.recover(cancel=runtime.cancelled)
        cameras[name]=status
    runtime.get_robot_state()  # Never acknowledge a still-latched native fault.
    if runtime.cancelled(): raise cancelled('recovery')
    hold=None
    if restore_hold:
        from robol2l_deploy.platforms.arx.arx_owner import OwnerRejected
        from robol2l_deploy.common.errors import ApiError, ErrorCode
        from robol2l_deploy.common.contracts import ExecutionResult
        from robol2l_deploy.runtime import OutcomeUnknown
        runtime.operation_progress(component='robot',phase='restoring_current_hold')
        job_id=getattr(runtime._local,'job',None)
        runtime.event('dispatch',operation='restore_current_hold',job_id=job_id,dispatch='sent')
        if job_id:
            runtime.jobs[job_id]['dispatch']='sent'
            runtime._persist()
        try:
            hold=runtime.adapter.owner_client.call('restore_hold',hardware_supported=True)
        except Exception as error:
            cause = dict(error_type=type(error).__name__, reason=str(error), stage='restore_current_hold')
            # These owner checks run for BOTH arms before the first SDK write.
            # A received preflight rejection is not a lost motion response.
            if isinstance(error, OwnerRejected) and str(error).startswith((
                    'native_fault_retained_', 'invalid_joint_feedback_', 'invalid_gripper_feedback_',
                    'current_pose_outside_native_limits_', 'confirm_both_arms_physically_supported',
                    'owner_request_expired_before_dispatch', 'arx_owner_lease_lost_new_session_required')):
                cause['dispatch']='not_sent'
                if job_id: runtime.jobs[job_id]['dispatch']='not_sent'
                failure=ApiError(ErrorCode.SAFETY_INTERLOCK,str(error),details=cause)
                runtime.event('recovery_rejected_before_dispatch',operation='restore_current_hold',
                              job_id=job_id, error=str(error), diagnostics=cause)
                raise failure from error
            runtime.faulted=runtime.recovery_requires_inspection=True
            runtime.event('outcome_unknown',operation='restore_current_hold',diagnostics=cause)
            unknown=OutcomeUnknown('restore_current_hold_outcome_unknown_no_retry')
            unknown.details=cause
            raise unknown from error
        if not hold.get('accepted'):
            # A complete rejection/partial receipt is known. Keep any required
            # inspection lock, but preserve the per-arm reason instead of
            # replacing it with a generic unknown-outcome message.
            if any(row.get('joint_accepted') or row.get('gripper_accepted') for row in hold.get('per_arm',{}).values()):
                runtime.faulted=runtime.recovery_requires_inspection=True
            failure=ApiError(ErrorCode.CONTROLLER_FAILED,'current_position_hold_not_accepted',details=hold)
            runtime.event('execution',operation='restore_current_hold',
                          result=ExecutionResult(False,0,error=failure))
            raise failure
        runtime.event('execution',operation='restore_current_hold',
                      result=ExecutionResult(True,0,diagnostics=dict(hold=hold)))
        # Explicit measured-position targets only; no Home or previous target.
        status=runtime.adapter.owner_client.read_health()
        runtime.event('current_hold_requested',receipt=hold,previous_health=status)
    observation=runtime.get_observation()
    runtime.acknowledge_fault('operator_explicit_device_recovery_after_inspection')
    runtime.data_fault=None
    runtime.paused=runtime.emergency_stopped
    runtime.recovery_prepared=False
    runtime.event('devices_recovered',restore_hold=restore_hold,hold=hold)
    return dict(cameras=cameras,hold=hold,observation_s=observation.timestamp_s,
                motion_enabled=False,resumed=False,physical_hold_verified=False,
                software_stop_latched=runtime.emergency_stopped,
                stop_request_id=start_stop_id)
