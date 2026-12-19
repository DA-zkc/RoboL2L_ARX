"""Measured completion of ARX direct-target gripper commands."""
import math
import time

from robol2l_deploy.common.contracts import ExecutionResult
from robol2l_deploy.common.errors import ApiError, ErrorCode
from robol2l_deploy.platforms.arx.adapters.arx_native import query

# Motor-side encoder units. The tolerance includes the commissioned empty-close error.
POSITION_TOL_RAD = .08
STABLE_RANGE_RAD = .02
STABLE_SPEED_RAD_S = .10
STABLE_S = .20
FEEDBACK_TIMEOUT_S = 5.
MAX_SAMPLE_GAP_S = .10

ARX_GRIPPER_TIMING = (
    'ARX direct-target commands (duration=None), including trajectory waypoints, '
    'wait for fresh encoder feedback and a stable opening. Completion is '
    'encoder_target_reached or closing_settled_short. Missing movement, stale '
    'feedback and incomplete opening fail; subsequent waypoints then stop.'
)
ARX_GRASP_SEMANTICS = (
    ARX_GRIPPER_TIMING + ' A close that travels toward its target and settles '
    'short reports target_reached=False. An object or obstruction can both stop '
    'the fingers. grasp_verified=False and contact_detected=None: verify object '
    'possession with subsequent observations before relying on the grasp.'
)


def _sample(unit, now):
    sample = query(unit.driver.arm, 'gripper_feedback')
    for field in ('angle_rad', 'velocity_rad_s', 'feedback_s'):
        if not math.isfinite(sample[field]):
            raise ValueError('invalid_arx_gripper_' + field)
    if not 0 <= now() - sample['feedback_s'] <= .5:
        raise ValueError('arx_gripper_feedback_stale')
    return sample


def move_grippers(units, targets, close_sides, permitted, *, clock=time):
    """Issue each command once and validate both hands before advancing."""
    rows = {side: dict(dispatch='not_sent', target_rad=target, target_reached=None,
                       physical_arrival_verified=False, grasp_verified=False, contact_detected=None)
            for side, target in targets.items()}
    windows = {}
    phase = 'preflight'
    side = None
    try:
        for side, row in rows.items():
            sample = _sample(units[side], clock.time)
            row.update(initial_rad=sample['angle_rad'], feedback_s=sample['feedback_s'])
        phase = 'submission'
        for side, target in targets.items():
            if not permitted():
                raise ApiError(ErrorCode.CANCELLED, 'gripper_dispatch_cancelled')
            row = rows[side]
            row.update(dispatch='unknown', completion='pending', submitted_s=clock.time())
            if not units[side].driver.arm.set_gripper_pos(target, duration=None):
                row['dispatch'] = 'rejected'
                raise RuntimeError('gripper_target_rejected')
            row['dispatch'] = 'accepted'
        phase = 'feedback'
        deadline = clock.monotonic() + FEEDBACK_TIMEOUT_S
        while True:
            for side, row in rows.items():
                if not permitted():
                    raise ApiError(ErrorCode.CANCELLED, 'gripper_wait_cancelled')
                if clock.monotonic() >= deadline:
                    raise ApiError(ErrorCode.TIMEOUT, 'gripper_motion_not_verified', recoverable=False)
                sample = _sample(units[side], clock.time)
                stamp, pos, vel = sample['feedback_s'], sample['angle_rad'], sample['velocity_rad_s']
                if clock.monotonic() >= deadline:
                    raise ApiError(ErrorCode.TIMEOUT, 'gripper_motion_not_verified', recoverable=False)
                previous = row['feedback_s']
                if stamp <= max(previous, row['submitted_s']):
                    continue
                row.update(completion='pending', target_reached=None, physical_arrival_verified=False)
                target, initial = row['target_rad'], row['initial_rad']
                error = abs(pos - target)
                row.update(feedback_s=stamp, measured_rad=pos, measured_velocity_rad_s=vel,
                           error_rad=error, stable_s=0.)
                reached = error <= POSITION_TOL_RAD
                if side in close_sides:
                    travel = math.copysign(1., target - initial) * (pos - initial)
                    row.update(closing_travel_rad=travel, empty_closed_verified=False)
                settled_close = side in close_sides and travel > POSITION_TOL_RAD and error < abs(initial-target)
                if not (reached or settled_close) or abs(vel) > STABLE_SPEED_RAD_S:
                    windows.pop(side, None)
                    continue
                start, low, high, was_reached = windows.get(side, (stamp, pos, pos, reached))
                low, high = min(low, pos), max(high, pos)
                if high-low > STABLE_RANGE_RAD or stamp-previous > MAX_SAMPLE_GAP_S or was_reached != reached:
                    start, low, high = stamp, pos, pos
                windows[side] = (start, low, high, reached)
                row['stable_s'] = stamp-start
                if row['stable_s'] >= STABLE_S:
                    row.update(completion='encoder_target_reached' if reached else 'closing_settled_short',
                               target_reached=reached, physical_arrival_verified=reached)
                    if side in close_sides:
                        row['empty_closed_verified'] = reached and 0 <= pos <= .1
            if not permitted():
                raise ApiError(ErrorCode.CANCELLED, 'gripper_wait_cancelled')
            if all(row['completion'] != 'pending' and clock.time()-row['feedback_s'] <= MAX_SAMPLE_GAP_S
                   for row in rows.values()):
                return ExecutionResult(True, 1, diagnostics=dict(grippers=rows))
            clock.sleep(.01)
    except Exception as exc:
        from robol2l_deploy.platforms.arx.adapters.arx_support import preserve_support
        for name, row in rows.items():
            if row['dispatch'] in ('accepted', 'unknown'):
                row['support'] = preserve_support(units[name], cancel_motion=False)
        error = exc if isinstance(exc, ApiError) else ApiError(ErrorCode.CONTROLLER_FAILED, str(exc) or type(exc).__name__, recoverable=False)
        return ExecutionResult(False, 0, error=error, diagnostics=dict(
            grippers=rows, phase=phase, failed_arms=[side], outcome='unverified', steps_count_known=False))
