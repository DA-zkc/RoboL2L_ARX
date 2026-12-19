"""Resident hardware portion of the ARX Runtime. Fixed SDK RPC; no generated code.

The console owns planning/experiments; this process alone owns both SDK loops.
Console loss revokes dispatch and requests healthy JOINT controllers to hold.
Only explicit supported-hardware maintenance may close the SDK handles.
"""
import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import signal
import select
import socket
import socketserver
import struct
import subprocess
import sys
import threading
import time
from uuid import uuid4

import numpy as np

from robol2l_deploy.runtime import public

READS = {'get_status', 'get_joint_positions', 'get_joint_velocities', 'get_gripper_pos', 'get_gripper_vel'}
WRITES = {'set_joint_positions', 'set_gripper_pos', 'gravity_compensation'}
PROPERTIES = {'fault', 'offline_joints'}


class OwnerRejected(RuntimeError):
    pass


def socket_path():
    folder = Path('/tmp') / f'robol2l-arx-{os.getuid()}'
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.is_symlink() or folder.stat().st_uid != os.getuid() or folder.stat().st_mode & 0o077:
        raise RuntimeError('insecure_arx_owner_directory')
    return folder / 'owner.sock'


def rpc(path, request, timeout=10.):
    # Fence queued requests whose callers have stopped waiting. Already-started
    # native writes retain unknown-outcome semantics and are never retried.
    request = dict(request, deadline_monotonic=time.monotonic()+timeout)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        sock.connect(str(path))
        sock.sendall(json.dumps(public(request), allow_nan=False).encode() + b'\n')
        with sock.makefile('rb') as stream:
            line = stream.readline()
        if not line:
            raise RuntimeError('arx_owner_response_unknown')
        result = json.loads(line)
        if not result.get('ok'):
            raise OwnerRejected(result.get('error', 'arx_owner_request_failed'))
        return result['result']


class OwnerState:
    """Serialized lease and dispatch state, injectable clock/station for offline tests."""
    def __init__(self, station, *, clock=time.monotonic, journal=lambda event: None):
        self.station, self.clock, self.journal = station, clock, journal
        self.lock = threading.RLock()
        self.identity = station.device_binding()
        self.instance = uuid4().hex
        self.token = None
        self.client_process = None
        self.authorized = False
        self.stopped = False
        self.closing = False
        self.last_hold = {}
        self.teaching = set()
        self.emergency_stopped = False
        self.stop_receipt = None
        self.stop_generation = 0
        from robol2l_deploy.platforms.arx.arx_manual_override import ManualOverride
        self.manual_override = ManualOverride(self)
        self.health = dict(version=1, checked_at_s=None, arms={}, available=False, native_fault=False)
        self.health_stop = threading.Event()
        self.health_thread = None

    def monitor_health(self):
        from robol2l_deploy.health import HealthSampler, ThermalHistory
        from robol2l_deploy.reliability import IOBudgets
        previous = None
        last_sample = 0.
        thermal = ThermalHistory(getattr(self.station,'_cfg',{}).get('thermal_monitor'))
        sampler = HealthSampler(self.station,self.health_stop,
                                getattr(self.station,'io_budgets',IOBudgets()).health_stale_s)
        while not self.health_stop.is_set():
            try:
                health = dict(thermal.annotate(sampler.snapshot()), owner_instance=self.instance)
                from robol2l_deploy.platforms.arx.can_health import snapshot
                health['can'] = snapshot(getattr(self.station,'ports',{}))
                self.health = health
                signature = tuple((s,a['state'],a.get('fault'),tuple(a.get('offline',[])))
                                  for s,a in health['arms'].items()) + tuple(
                                      (v['arm'],v['motor'],v['level']) for v in health['thermal_alerts'])
                try:
                    if signature != previous:
                        self.journal(dict(event='native_health_changed', health=health, instance=self.instance))
                        previous = signature
                    # Retain idle heating evidence as well as the eventual native trip.
                    if time.monotonic() - last_sample >= 5.:
                        self.journal(dict(event='native_telemetry', health=health, instance=self.instance))
                        last_sample = time.monotonic()
                except OSError as error:
                    health['journal_error'] = str(error)
            except Exception as error:
                self.health = dict(version=1,checked_at_s=time.time(),arms={},available=False,
                                   native_fault=False,error=str(error),owner_instance=self.instance)
            self.health_stop.wait(.5)

    def status(self):
        return dict(instance=self.instance, identity=self.identity, attached=self.token is not None,
                    authorized=self.authorized, stopped=self.stopped, closing=self.closing, last_hold=self.last_hold,
                    pid=os.getpid(), lifecycle='resident_arx_owner_v1', manual_positioning_version=1,
                    native_query_version=3, client_liveness='kernel_process_exit',
                    software_stop_version=1, emergency_stopped=self.emergency_stopped,
                    stop_receipt=self.stop_receipt, stop_generation=self.stop_generation,
                    health_version=1, current_hold_recovery_version=3,
                    manual_override=self.manual_override.snapshot())

    def emergency_stop(self):
        """Called under the same lock as native submissions: no later target can pass."""
        from robol2l_deploy.platforms.arx.adapters.arx_stop import hold_current
        self.emergency_stopped = True
        self.stop_generation += 1
        self.authorized = False
        self.manual_override.cancel('new_software_stop')
        started = time.time()
        # Keep the latch even if journaling or a device request fails.
        journal_error = None
        try:
            self.journal(dict(event='software_stop_latched', instance=self.instance))
        except Exception as error:
            journal_error = str(error)
        rows = {}
        for side, unit in self.station.arms.items():
            if getattr(unit.driver, '_arm', None) is None:
                rows[side] = dict(joint_request_accepted=False, gripper_request_accepted=False,
                                  hold_verified=False, reason='device_not_connected')
            else:
                rows[side] = hold_current(unit)
                if rows[side]['joint_request_accepted']:
                    self.teaching.discard(side)
        self.stop_receipt = dict(request_id=uuid4().hex, requested_s=started, finished_s=time.time(), per_arm=rows,
                                 targets_accepted=all(r['joint_request_accepted'] and
                                                     r['gripper_request_accepted'] for r in rows.values()),
                                 hold_verified=False, journal_error=journal_error)
        self.last_hold = rows
        try:
            self.journal(dict(event='software_stop_receipt', receipt=public(self.stop_receipt)))
        except Exception as error:
            self.stop_receipt['journal_error'] = str(error)
        return self.status()

    def release_emergency_stop(self, confirmed, expected_stop_id):
        if confirmed is not True:
            raise ValueError('operator_stop_release_confirmation_required')
        if not self.emergency_stopped:
            return self.status()
        if not self.stop_receipt or expected_stop_id != self.stop_receipt['request_id']:
            raise ValueError('software_stop_changed_request_hold_again')
        if self.manual_override.active():
            raise ValueError('hold_manual_arms_before_releasing_stop')
        from robol2l_deploy.platforms.arx.adapters.arx_native import query
        for unit in self.station.arms.values():
            status = unit.driver.arm.get_status()
            if (unit.driver.arm.fault or unit.driver.arm.offline_joints
                    or status.get('mode') != 'JOINT' or status.get('fault') or status.get('offline')
                    or status.get('gripper_offline') or status.get('overlimit')):
                raise ValueError('stop_release_requires_healthy_position_control')
            reference = query(unit.driver.arm, 'reference_status')
            if (not reference['joints_finished'] or not reference['gripper_finished']
                    or reference.get('reference_error')):
                raise ValueError('stop_release_requires_native_reference_finished')
        self.journal(dict(event='software_stop_released', instance=self.instance))
        self.emergency_stopped = False
        self.stop_generation += 1
        self.authorized = False  # Acknowledgement never authorizes a motion.
        return self.status()

    def lose_client(self, reason):
        from robol2l_deploy.platforms.arx.adapters.arx_support import preserve_support
        self.authorized = False
        self.manual_override.cancel(reason)
        self.token = None
        if self.client_process is not None:
            os.close(self.client_process)
            self.client_process = None
        self.last_hold = {}
        for side, unit in self.station.arms.items():
            # Do not create a device handle merely to detach an unused client.
            if unit.driver._arm is not None:
                if side in self.teaching:
                    try:
                        unit.driver.allow_motion = True
                        self.last_hold[side] = dict(strategy='exit_manual_positioning', hold_verified=False,
                                                   receipt=self.station.teach_hold(side))
                    except Exception as error:
                        self.last_hold[side] = dict(strategy='exit_manual_positioning', hold_verified=False,
                                                   reason=str(error), details=getattr(error, 'details', {}))
                    finally:
                        unit.driver.allow_motion = False
                else:
                    self.last_hold[side] = preserve_support(unit, cancel_motion=True)
        self.teaching.clear()
        self.journal(dict(event=reason, hold=public(self.last_hold), instance=self.instance))

    def expire(self, *, manual_tick=True):
        # The accept loop must keep serving the independent cached health route
        # while a native SDK call owns the dispatch lock.
        if not self.lock.acquire(blocking=False): return
        try:
            if self.token and self.client_process is not None and select.select([self.client_process], [], [], 0)[0]:
                self.lose_client('client_process_exited')
            if manual_tick:
                self.manual_override.tick()
        finally:
            self.lock.release()

    def shutdown(self, event):
        self.authorized = False
        self.manual_override.cancel(event)
        self.closing = True
        self.token = None
        if self.client_process is not None:
            os.close(self.client_process)
            self.client_process = None
        self.journal(dict(event=event, instance=self.instance))
        self.health_stop.set()
        if self.health_thread: self.health_thread.join(2.)
        self.station.close(hardware_supported=True)
        self.stopped = True
        return self.status()

    def handle(self, body):
        if body.get('op') == 'health':
            # Cached immutable snapshot: no dispatch lock, SDK call or device creation.
            return self.health
        with self.lock:
            self.expire(manual_tick=False)
            op = body.get('op')
            if time.monotonic() >= body.get('deadline_monotonic', float('inf')):
                raise ValueError('owner_request_expired_before_dispatch')
            if op == 'status':
                return self.status()
            if self.stopped:
                raise ValueError('arx_owner_stopped')
            if self.closing:
                raise ValueError('arx_owner_shutdown_unconfirmed_no_new_controller')
            if op == 'maintenance_shutdown':
                if (self.token or body.get('instance') != self.instance
                        or body.get('hardware_supported') is not True):
                    raise ValueError('idle_owner_and_support_confirmation_required')
                return self.shutdown('operator_confirmed_supported_unattached_shutdown')
            if op == 'attach':
                if body.get('identity') != self.identity:
                    raise ValueError('arx_owner_model_changed_requires_supported_maintenance')
                if self.token:
                    raise ValueError('arx_owner_already_attached')
                if body.get('_peer_pid') is not None:
                    self.client_process = os.pidfd_open(body['_peer_pid'])
                self.token = uuid4().hex
                self.authorized = False
                self.journal(dict(event='client_attached', instance=self.instance))
                return dict(token=self.token, **self.status())
            if not self.token or body.get('token') != self.token:
                raise ValueError('arx_owner_lease_lost_new_session_required')
            if op == 'heartbeat':
                return self.status()
            if op == 'operator_manual':
                result = self.manual_override.handle(body)
                return dict(receipt=result, **self.status())
            if op == 'restore_hold':
                if body.get('hardware_supported') is not True:
                    raise ValueError('confirm_both_arms_physically_supported')
                self.manual_override.cancel('operator_device_recovery')
                # Explicit supported recovery can re-establish current-position
                # control while retaining the separate software-stop latch.
                targets = {}
                measured = {}
                grippers = {}
                for side, unit in self.station.arms.items():
                    arm = unit.driver.arm
                    status = arm.get_status()
                    if (arm.fault or arm.offline_joints or status.get('fault') or
                            status.get('offline') or status.get('overlimit') or status.get('gripper_offline')):
                        raise ValueError('native_fault_retained_'+side)
                    q = np.asarray(status['q'],dtype=float)
                    if q.shape != (6,) or not np.isfinite(q).all():
                        raise ValueError('invalid_joint_feedback_'+side)
                    measured[side] = q.copy()
                    # Match Stop/teach hold: encoder readings near a native
                    # boundary may lie outside it. Bound the requested target
                    # to the SDK limits; do not invent a tolerance or reject a
                    # healthy controller solely because of that reading.
                    targets[side] = np.clip(q, unit.kin.q_min, unit.kin.q_max)
                    grippers[side] = float(arm.get_gripper_pos())
                    if not np.isfinite(grippers[side]): raise ValueError('invalid_gripper_feedback_'+side)
                from robol2l_deploy.platforms.arx.adapters.arx import JOINT_NAMES
                rows = {}
                for side, q in targets.items():
                    arm = self.station.arms[side].driver.arm
                    # SDK public setters acquire their own non-reentrant command
                    # lock. Never hold it around a setter. The gripper setter
                    # preserves mode: replace the old target BEFORE the joint
                    # setter can enable JOINT mode, and do not enable on refusal.
                    gripper = bool(arm.set_gripper_pos(grippers[side],duration=None))
                    joint = bool(arm.set_joint_positions(positions=q,joint_names=JOINT_NAMES,duration=0.)) if gripper else False
                    final_mode=arm.get_status().get('mode')
                    healthy=not (arm.fault or arm.offline_joints)
                    rows[side] = dict(accepted=joint and gripper and healthy and final_mode=='JOINT', joint_accepted=joint,
                                      native_mode=final_mode,
                                      gripper_accepted=gripper, measured=measured[side].tolist(), target=q.tolist(),
                                      native_limit_adjusted=bool(np.any(q != measured[side])),
                                      gripper_target=grippers[side])
                result = dict(accepted=all(v['accepted'] for v in rows.values()),per_arm=rows,hold_verified=False)
                if result['accepted']:
                    self.teaching.clear()
                self.journal(dict(event='operator_restored_current_hold',result=result,instance=self.instance))
                return result
            if op == 'emergency_stop':
                return self.emergency_stop()
            if op == 'release_emergency_stop':
                return self.release_emergency_stop(body.get('confirmed'), body.get('expected_stop_id'))
            if op == 'authorize':
                if type(body.get('enabled')) is not bool:
                    raise ValueError('invalid_motion_permission')
                if body['enabled'] and self.emergency_stopped:
                    raise ValueError('software_stop_latched')
                if body['enabled'] and self.health.get('native_fault'):
                    raise ValueError('native_fault_latched')
                self.authorized = body['enabled']
                return self.status()
            if op == 'detach':
                self.lose_client('client_detached')
                return self.status()
            if op == 'shutdown':
                if body.get('hardware_supported') is not True:
                    raise ValueError('hardware_support_confirmation_required')
                return self.shutdown('operator_confirmed_supported_hardware_shutdown')
            if op != 'sdk' or body.get('side') not in self.station.arms:
                raise ValueError('invalid_arx_owner_operation')
            name = body.get('method')
            if name == 'native_query':
                from robol2l_deploy.platforms.arx.adapters.arx_native import query
                return query(self.station.arms[body['side']].driver.arm, **body.get('kwargs', {}))
            if name not in READS | WRITES | PROPERTIES:
                raise ValueError('arx_owner_method_not_allowed')
            if name in WRITES and self.emergency_stopped:
                raise ValueError('software_stop_latched')
            if name in WRITES and self.health.get('native_fault'):
                raise ValueError('native_fault_latched')
            if name in WRITES and not self.authorized:
                raise ValueError('arx_owner_motion_disabled')
            arm = self.station.arms[body['side']].driver.arm
            if name in PROPERTIES:
                return getattr(arm, name)
            args, kwargs = body.get('args', []), body.get('kwargs', {})
            if name == 'set_joint_positions' and 'positions' in kwargs:
                kwargs['positions'] = np.asarray(kwargs['positions'], dtype=float)
                if hasattr(arm, '_ctrl'):
                    from robol2l_deploy.platforms.arx.adapters.arx_native import monitor_reference
                    with arm._ctrl._cmd_lock:
                        monitor_reference(arm._ctrl)
            # Mark before dispatch, so even an exception/lost reply cannot leave
            # an accepted gravity transition invisible to owner lease expiry.
            if name == 'gravity_compensation':
                self.teaching.add(body['side'])
            result = getattr(arm, name)(*args, **kwargs)
            if name == 'set_joint_positions' and result:
                self.teaching.discard(body['side'])
            return result


class OwnerClient:
    def __init__(self, path, identity, budgets=None):
        from robol2l_deploy.reliability import IOBudgets
        self.budgets = budgets or IOBudgets()
        self.path, self.identity = str(path), identity
        self.token = None
        self.instance = None
        self.manual_positioning_version = 0
        self.native_query_version = 0
        self.software_stop_version = 0
        self.manual_override = dict(version=0)
        self.emergency_stopped = False
        self.stop_receipt = None
        self._stop_generation = -1
        self.lost = False
        self.lock = threading.RLock()
        self.done = threading.Event()
        self.thread = None

    def read_health(self):
        return rpc(self.path, dict(op='health'), timeout=self.budgets.health_rpc_s)

    def attach(self):
        with self.lock:
            if self.lost or self.done.is_set():
                raise RuntimeError('arx_owner_connection_lost_new_session_required')
            if self.token is None:
                result = rpc(self.path, dict(op='attach', identity=self.identity),timeout=self.budgets.owner_rpc_s)
                self.token, self.instance = result['token'], result['instance']
                self.manual_positioning_version = result.get('manual_positioning_version', 0)
                self.native_query_version = result.get('native_query_version', 0)
                self._stop_status(result)
                self.thread = threading.Thread(target=self._heartbeat, daemon=True)
                self.thread.start()

    def call(self, op, **args):
        self.attach()
        try:
            result = rpc(self.path, dict(op=op, token=self.token, **args),timeout=self.budgets.owner_rpc_s)
            if op in ('heartbeat', 'authorize', 'emergency_stop', 'release_emergency_stop', 'operator_manual'):
                self._stop_status(result)
            return result
        except OwnerRejected:
            raise  # A received rejection is known; do not retry it either.
        except (OSError, TimeoutError, ValueError, RuntimeError):
            self.lost = True
            self.done.set()
            # Never retry an operation whose reply may have been lost.
            raise RuntimeError('arx_owner_reply_unknown_no_retry') from None

    def _stop_status(self, result):
        generation = result.get('stop_generation', 0)
        if generation < self._stop_generation:
            return  # A heartbeat sent before a stop may arrive after its reply.
        self._stop_generation = generation
        self.software_stop_version = result.get('software_stop_version', 0)
        self.emergency_stopped = result.get('emergency_stopped', False)
        self.stop_receipt = result.get('stop_receipt')
        manual = result.get('manual_override', {'version': 0})
        if manual.get('generation', 0) >= self.manual_override.get('generation', -1):
            self.manual_override = manual

    def _heartbeat(self):
        while not self.done.wait(.5):
            try:
                self.call('heartbeat')
            except Exception:
                self.lost = True
                self.done.set()

    def arm(self, side):
        self.attach()
        return RemoteArm(self, side)

    def close(self, *, hardware_supported=False):
        if self.token and not self.lost:
            try:
                self.call('shutdown' if hardware_supported else 'detach',
                          **({'hardware_supported': True} if hardware_supported else {}))
            except Exception:
                # Do not report a maintenance disconnect as completed on a lost reply.
                self.done.set()
                self.lost = True
                raise
            self.done.set()
            self.token = None
        else:
            self.done.set()
            if hardware_supported:
                # Changed-model clients cannot attach. Maintenance can still stop
                # an unattached owner after explicit physical support confirmation.
                status = rpc(self.path, dict(op='status'))
                if not status['stopped']:
                    rpc(self.path, dict(op='maintenance_shutdown', hardware_supported=True,
                                        instance=status['instance']))


class RemoteArm:
    def __init__(self, client, side):
        self.client, self.side = client, side

    def native_query(self, name, **arguments):
        return self.client.call('sdk', side=self.side, method='native_query',
                                kwargs=dict(name=name, **arguments))

    def __getattr__(self, name):
        if name in PROPERTIES:
            return self.client.call('sdk', side=self.side, method=name)
        if name in READS | WRITES:
            def invoke(*args, **kwargs):
                value = self.client.call('sdk', side=self.side, method=name, args=args, kwargs=kwargs)
                return np.asarray(value) if name in {'get_joint_positions', 'get_joint_velocities'} else value
            return invoke
        raise AttributeError(name)


@contextmanager
def owner_lock(path):
    with Path(str(path) + '.lock').open('a') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def ensure_owner(station_path, directory):
    """Start a singleton fixed-command service; never replace an existing owner."""
    path = socket_path()
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    # Serialize simultaneous launcher/server starts, separately from the lifetime lock.
    with Path(str(path) + '.startup').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        while True:
            try:
                status = rpc(path, dict(op='status'))
                if not status['stopped']:
                    return str(path)
                time.sleep(.05)
            except OSError:
                break
        try:
            with owner_lock(path):
                pass
        except BlockingIOError:
            raise RuntimeError('arx_owner_unresponsive_do_not_start_another_controller') from None
        env = dict(os.environ)
        root = Path(__file__).resolve().parents[3]
        env['PYTHONPATH'] = os.pathsep.join(filter(None, (env.get('ARX5_SDK_DIR') or str(root.parent/'ARX5_beta'), env.get('PYTHONPATH'))))
        with (directory/'owner.log').open('ab') as log:
            process = subprocess.Popen([sys.executable, '-m', 'robol2l_deploy.platforms.arx.arx_owner',
                '--station', str(Path(station_path).resolve()), '--socket', str(path),
                '--directory', str(directory.resolve())], cwd=root, env=env,
                stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        while True:
            if process.poll() is not None:
                raise RuntimeError('arx_owner_start_failed_inspect_owner_log')
            try:
                rpc(path, dict(op='status'))
                return str(path)
            except OSError:
                time.sleep(.05)


def serve(state, path):
    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            self.connection.settimeout(10.)
            try:
                line = self.rfile.readline()
                body = json.loads(line)
                # Kernel credentials, never a PID supplied by a remote caller.
                body['_peer_pid'] = struct.unpack('3i', self.connection.getsockopt(
                    socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize('3i')))[0]
                result = dict(ok=True, result=public(state.handle(body)))
            except Exception as error:
                result = dict(ok=False, error=str(error))
            try:
                self.wfile.write(json.dumps(result, allow_nan=False).encode() + b'\n')
            except OSError:
                pass  # Lost replies are never retried; lease expiry retains support.
    class Server(socketserver.ThreadingUnixStreamServer):
        daemon_threads = True
    with Server(str(path), Handler) as server:
        if state.health_thread is None or not state.health_thread.is_alive():
            state.health_thread = threading.Thread(target=state.monitor_health, daemon=True, name='arx-health')
            state.health_thread.start()
        os.chmod(path, 0o600)
        server.timeout = .1
        while not state.stopped:
            server.handle_request()
            state.expire()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--station', required=True)
    parser.add_argument('--socket', required=True)
    parser.add_argument('--directory', required=True)
    args = parser.parse_args()
    directory = Path(args.directory)
    def journal(event):
        path=directory/('owner-telemetry.jsonl' if event.get('event')=='native_telemetry' else 'owner-events.jsonl')
        if event.get('event')=='native_telemetry' and path.exists() and path.stat().st_size >= 5*1024*1024:
            # Only rotate the newly introduced periodic telemetry, never the
            # historical event log or experiment/diagnostic archives.
            for index in range(3,0,-1):
                older=path.with_name(path.name+'.'+str(index))
                source=path if index==1 else path.with_name(path.name+'.'+str(index-1))
                if source.exists(): source.replace(older)
        with path.open('a') as stream:
            stream.write(json.dumps(dict(time=time.time(), **event)) + '\n')
    with owner_lock(args.socket):
        # A signal must not silently destroy support. Maintenance RPC is the orderly exit.
        def signal_received(signum, frame):
            journal(dict(event='signal_ignored_requires_supported_maintenance', signal=signum))
        signal.signal(signal.SIGINT, signal_received)
        signal.signal(signal.SIGTERM, signal_received)
        from robol2l_deploy.platforms.arx.adapters.arx_dual import DualARXStation
        station = DualARXStation.from_file(args.station, allow_connection=True)
        state = OwnerState(station, journal=journal)
        events = directory / 'owner-events.jsonl'
        if events.exists():
            for line in events.read_text().splitlines():
                try:
                    row = json.loads(line)
                    event = row.get('event')
                except ValueError:
                    state.emergency_stopped = True
                    continue
                if event in ('software_stop_latched', 'software_stop_released'):
                    state.emergency_stopped = event == 'software_stop_latched'
                if event == 'software_stop_receipt':
                    state.stop_receipt = row.get('receipt')
        Path(args.socket).unlink(missing_ok=True)
        while not state.stopped:
            try:
                serve(state, args.socket)
            except Exception as error:
                # Keep SDK threads alive even if the local RPC listener fails.
                with state.lock:
                    try:
                        state.lose_client('owner_listener_failed')
                        journal(dict(event='listener_error', error=str(error)))
                    except Exception:
                        pass
                time.sleep(.5)
                Path(args.socket).unlink(missing_ok=True)
        Path(args.socket).unlink(missing_ok=True)


def stop_unattached_owner():
    """Only called after an explicit supported-hardware maintenance confirmation."""
    path = socket_path()
    try:
        status = rpc(path, dict(op='status'))
    except (FileNotFoundError, ConnectionRefusedError):
        return
    if not status['stopped']:
        rpc(path, dict(op='maintenance_shutdown', hardware_supported=True, instance=status['instance']))


if __name__ == '__main__':
    main()
