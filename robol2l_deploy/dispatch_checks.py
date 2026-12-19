"""Dispatch preconditions. Values below are software defaults, not certified device limits."""
from collections.abc import Mapping
import math
import time
import numpy as np


def station_config(adapter):
    cfg = getattr(adapter, '_cfg', None) or getattr(getattr(adapter, 'sdk', None), 'cfg', {})
    return cfg if isinstance(cfg, Mapping) else {}


def limits(adapter):
    bounds = dict(joint_rad=0.01, speed_rad_s=0.03, hand_fraction=0.03, plan_age_s=120.)
    overrides = station_config(adapter).get('start_check', {})
    if not isinstance(overrides, dict) or overrides.keys() - bounds.keys():
        raise ValueError('invalid_start_check_keys')
    for key, value in overrides.items():
        if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
            raise ValueError('invalid_start_check_' + key)
        bounds[key] = value
    return bounds


def collision(adapter, payload=None):
    pair = getattr(adapter, 'collision', None)
    cfg = station_config(adapter).get('collision', {})
    required = cfg.get('required', False)
    if type(required) is not bool:
        raise ValueError('collision.required must be boolean')
    missing = list(pair.missing) if pair is not None else ['no_runtime_collision_model']
    checked = (not missing and isinstance(payload, dict)
               and payload.get('collision_checked') is True)
    return dict(status='checked' if checked else 'unavailable' if missing else 'not_checked',
                scope='inter_arm_native_samples' if checked else 'none',
                required=required or bool(getattr(pair, 'required', False)), missing=missing,
                excluded=['environment', 'self_collision', 'held_object', 'between_samples',
                          'additional_camera_and_tool_geometry'])


def check_vector(actual, expected, bound):
    a, b = np.asarray(actual, dtype=float), np.asarray(expected, dtype=float)
    return a.shape == b.shape and a.size and np.all(np.isfinite(a-b)) and np.max(np.abs(a-b)) < bound


def check_start(adapter, trajectory, state, *, segment=False):
    bounds = limits(adapter)
    start = trajectory.expected_start
    rows = trajectory.joint_positions
    if not isinstance(rows, Mapping):
        rows = {trajectory.arm: rows}
    if start.embodiment != state.embodiment or start.joint_names != state.joint_names:
        return 'robot_identity_changed'
    for side in state.arms:
        q = state.joint_positions[side]
        dq = state.joint_velocities[side]
        if not check_vector(dq, np.zeros_like(q), bounds['speed_rad_s']):
            return side + ': arm_not_stationary'
        if not segment:
            if not check_vector(q, start.joint_positions[side], bounds['joint_rad']):
                return side + ': measured_start_changed'
            if not check_vector(state.gripper_positions[side], start.gripper_positions[side], bounds['hand_fraction']):
                return side + ': gripper_start_changed'
        if side not in rows:
            continue
        names = trajectory.joint_names
        if tuple(names[side] if isinstance(names, Mapping) else names) != tuple(state.joint_names[side]):
            return side + ': joint_order_changed'
        # X5 single-row pair commands are targets.
        if len(rows[side]) == 1 and hasattr(adapter, 'plan_pair'):
            continue
        first = rows[side][0]
        if not check_vector(q, first, bounds['joint_rad']):
            return side + ': first_reference_discontinuous'
    return None


def plan_error(runtime, plan):
    if plan is None:
        return None
    if plan['binding'] != runtime.adapter.binding():
        return 'workcell_binding_changed'
    if plan['epoch'] != runtime.plan_epoch:
        return 'control_epoch_changed'
    age = time.monotonic() - plan['created']
    if not 0 <= age <= limits(runtime.adapter)['plan_age_s']:
        return 'plan_expired'
    return None
