"""Explicit human operations inside a latched stop, on the existing owner only.

No trajectory/target supplied by the caller is accepted. Normal SDK writes stay
latched. The owner lock serializes these native submissions with a new Stop.
"""
import copy
import json
import math
import time

import numpy as np


class ManualOverride:
    def __init__(self, owner):
        self.owner = owner
        self.generation = 0
        self.arms = {side: dict(phase='idle') for side in owner.station.arms}
        self.requests = {}

    def snapshot(self):
        arms = copy.deepcopy(self.arms)
        for row in arms.values():
            deadline = row.pop('deadline', None)
            row.pop('client_token', None)
            if row['phase'] == 'countdown':
                row['countdown_s'] = max(0., deadline-self.owner.clock())
        return dict(version=1, generation=self.generation, arms=arms)

    def journal(self, event, **fields):
        try:
            self.owner.journal(dict(event=event, **fields, instance=self.owner.instance))
        except Exception as error:
            return str(error)

    def cancel(self, reason):
        for row in self.arms.values():
            if row['phase'] in ('countdown', 'drag'):
                row.update(phase='interrupted', reason=reason)
        self.generation += 1
        self.requests.clear()

    def active(self):
        return any(row['phase'] in ('countdown', 'drag') for row in self.arms.values())

    def checked_arm(self, side):
        unit = self.owner.station.arms[side]
        # Never construct/reconnect a device as a side effect of human takeover.
        arm = getattr(unit.driver, '_arm', None)
        if arm is None:
            raise ValueError('manual_device_not_connected_'+side)
        status = arm.get_status()
        if (arm.fault or arm.offline_joints or status.get('fault') or status.get('offline')
                or status.get('gripper_offline') or status.get('overlimit')):
            raise ValueError('manual_native_fault_retained_'+side)
        q = np.asarray(status.get('q'), dtype=float)
        if q.shape != (6,) or not np.isfinite(q).all():
            raise ValueError('manual_invalid_joint_feedback_'+side)
        return unit, arm, status

    def open_target(self, side, unit):
        path = self.owner.station.commissioning_path
        if path:
            # Calibration is saved by the console without restarting the
            # owner. Use that same persisted endpoint, never an old cached one.
            saved = json.loads(path.read_text())
            if saved.get('ports') != self.owner.station.ports:
                raise ValueError('commissioning_can_binding_changed')
            target = saved.get('grippers', {}).get(side, {}).get('open_rad')
        else:
            target = unit.gripper[1] if unit.gripper else None
        from robol2l_deploy.platforms.arx.adapters.arx import GRIPPER_RANGE
        if (isinstance(target, bool) or not isinstance(target, (float, int)) or not math.isfinite(target)
                or not GRIPPER_RANGE[0] <= target <= GRIPPER_RANGE[1]):
            raise ValueError('arx_gripper_calibration_required')
        return float(target)

    def handle(self, body):
        allowed = {'op', 'token', '_peer_pid', 'deadline_monotonic', 'action', 'side',
                   'expected_stop_id', 'request_id', 'confirmed', 'delay_s'}
        if set(body)-allowed or body.get('confirmed') is not True:
            raise ValueError('manual_operator_confirmation_required')
        action, side = body.get('action'), body.get('side')
        if action not in ('guide', 'hold', 'open_gripper') or side not in self.arms:
            raise ValueError('invalid_manual_override_action')
        receipt = self.owner.stop_receipt or {}
        if not self.owner.emergency_stopped or body.get('expected_stop_id') != receipt.get('request_id'):
            raise ValueError('manual_stop_changed_refresh_required')
        key = body.get('request_id')
        if not isinstance(key, str) or not key or len(key) > 160:
            raise ValueError('invalid_manual_request_id')
        delay = body.get('delay_s', 0.)
        if isinstance(delay, bool) or not isinstance(delay, (int, float)) or not math.isfinite(delay) or delay < 0:
            raise ValueError('invalid_manual_countdown')
        if action != 'guide' and delay != 0:
            raise ValueError('countdown_only_for_manual_guide')
        identity = (action, side, delay)
        if key in self.requests:
            previous, result = self.requests[key]
            if previous != identity:
                raise ValueError('manual_request_id_reused')
            return copy.deepcopy(result)
        cancelling = action == 'hold' and self.arms[side]['phase'] == 'countdown'
        if not cancelling:
            unit, arm, status = self.checked_arm(side)
        if action == 'guide' and self.arms[side]['phase'] in ('countdown', 'drag'):
            raise ValueError('manual_arm_already_active_'+side)
        if action == 'open_gripper':
            target = self.open_target(side, unit)
        row = dict(action=action, side=side, request_id=key, accepted=False,
                   physical_arrival_verified=False, hold_verified=False)
        # Reserve before the native call. Repeated requests never repeat an
        # uncertain submission, including one which raised after accepting it.
        self.requests[key] = (identity, row)
        row['journal_error'] = self.journal('operator_manual_requested', action=action, side=side,
                                           request_id=key, stop_id=receipt['request_id'])
        try:
            if action == 'guide':
                self.arms[side] = dict(phase='countdown', deadline=self.owner.clock()+delay,
                    delay_s=delay, stop_id=receipt['request_id'], client_token=self.owner.token,
                    request_id=key, requested_s=time.time())
                row.update(accepted=True, phase='countdown', delay_s=delay)
            elif action == 'hold':
                if self.arms[side]['phase'] == 'countdown':
                    self.arms[side].update(phase='cancelled', reason='operator_cancelled_countdown')
                    row.update(accepted=True, phase='cancelled')
                else:
                    from robol2l_deploy.platforms.arx.adapters.arx_stop import hold_current
                    held = hold_current(unit, include_gripper=False)
                    row.update(receipt=held, accepted=held['joint_request_accepted'])
                    row['native_mode'] = arm.get_status().get('mode')
                    if row['native_mode'] != 'JOINT':
                        row.update(accepted=False, error='manual_position_control_not_confirmed')
                    row['phase'] = 'held' if row['accepted'] else 'error'
                    self.arms[side] = dict(phase=row['phase'], receipt=held)
                    if row['accepted']: self.owner.teaching.discard(side)
            else:
                initial_mode = status.get('mode')
                row.update(target_rad=target, initial_mode=initial_mode)
                row['accepted'] = bool(arm.set_gripper_pos(target, duration=None))
                row.update(measured_rad=float(arm.get_gripper_pos()), native_mode=arm.get_status().get('mode'),
                           target_reached=None, completion='native_direct_target_submitted')
                if row['native_mode'] != initial_mode:
                    row.update(accepted=False, error='manual_gripper_changed_arm_mode')
                # Opening the hand never ends the arm's guidance/countdown.
                self.arms[side]['gripper_receipt'] = copy.deepcopy(row)
        except Exception as error:
            row.update(native_accepted=row['accepted'], accepted=False,
                       error=str(error), outcome='submission_not_confirmed')
        self.generation += 1
        self.journal('operator_manual_receipt', receipt=copy.deepcopy(row))
        return copy.deepcopy(row)

    def tick(self):
        """Called by the existing owner loop with its native dispatch lock held."""
        for side, row in self.arms.items():
            if row['phase'] != 'countdown' or self.owner.clock() < row['deadline']:
                continue
            receipt = self.owner.stop_receipt or {}
            if (not self.owner.emergency_stopped or row['stop_id'] != receipt.get('request_id')
                    or row['client_token'] != self.owner.token or not self.owner.token):
                row.update(phase='cancelled', reason='manual_stop_or_client_changed')
            else:
                try:
                    _, arm, _ = self.checked_arm(side)
                    # Track before submitting so disconnect cleanup sees even
                    # an accepted command whose native return was lost.
                    self.owner.teaching.add(side)
                    if not arm.gravity_compensation():
                        raise RuntimeError('manual_gravity_not_accepted')
                    mode = arm.get_status().get('mode')
                    if mode != 'GRAVITY': raise RuntimeError('manual_gravity_mode_not_confirmed')
                    row.update(phase='drag', native_mode=mode)
                except Exception as error:
                    row.update(phase='error', error=str(error), outcome='guidance_not_confirmed')
            self.generation += 1
            self.journal('operator_manual_guidance_state', side=side, state=self.snapshot()['arms'][side])
