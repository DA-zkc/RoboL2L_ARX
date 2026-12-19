"""Operator-requested position hold, using only existing native SDK targets.

This is a software stop, not a safety-rated emergency stop or mechanical brake.
Native trajectory limits still apply; accepted targets do not prove standstill.
"""
import numpy as np


def hold_current(unit, *, include_gripper=True):
    from robol2l_deploy.platforms.arx.adapters.arx import JOINT_NAMES
    row = dict(hold_verified=False, physical_arrival_verified=False,
               joint_request_accepted=False, gripper_request_accepted=False)
    try:
        arm = unit.driver.arm
        status = arm.get_status()
        row['initial_mode'] = status.get('mode')
        if (arm.fault or arm.offline_joints or status.get('fault') or status.get('offline')
                or status.get('gripper_offline') or status.get('overlimit')
                or status.get('mode') not in ('JOINT', 'GRAVITY')):
            row.update(reason='native_protection_retained', native_status=status)
            return row
        q = np.asarray(status['q'], dtype=float)
        if q.shape != (6,) or not np.isfinite(q).all():
            raise ValueError('invalid_joint_feedback')
        # Preserve the existing SDK joint limits; never invent a stopping threshold.
        target = np.clip(q, unit.kin.q_min, unit.kin.q_max)
        row.update(measured_joints=q, target_joints=target)
        try:
            row['joint_request_accepted'] = bool(arm.set_joint_positions(
                positions=target, joint_names=JOINT_NAMES, duration=0.))
        except Exception as error:
            row['joint_error'] = str(error)
        if not include_gripper:
            return row
        # Independently cancel an outstanding gripper target. Do not open it.
        try:
            measured = float(arm.get_gripper_pos())
            if not np.isfinite(measured):
                raise ValueError('invalid_gripper_feedback')
            row['gripper_target_rad'] = measured
            row['gripper_request_accepted'] = bool(arm.set_gripper_pos(measured, duration=None))
        except Exception as error:
            row['gripper_error'] = str(error)
    except Exception as error:
        row['reason'] = str(error)
    return row
