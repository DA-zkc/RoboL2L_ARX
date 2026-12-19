"""A persistent arm-return target, separate from each experiment's real scene."""
import copy
import json
import math
import time
from pathlib import Path
from uuid import uuid4

import numpy as np

from robol2l_deploy.cap.program import compact
from robol2l_deploy.cap.storage import write_json


def saved_gripper_targets(state):
    """Use the public normalized opening contract, including calibrated endpoints."""
    targets = state.get('gripper_positions')
    if not isinstance(targets, dict) or set(targets) != set(state['joint_positions']):
        raise ValueError('saved_gripper_positions_missing')
    if any(isinstance(p, bool) or not isinstance(p, (int, float))
           or not math.isfinite(p) or not 0 <= p <= 1 for p in targets.values()):
        raise ValueError('invalid_saved_gripper_positions')
    return dict(targets)


class FixedInitialPose:
    def __init__(self, runtime, path):
        self.runtime = runtime
        self.path = Path(path)

    def load(self):
        if not self.path.exists():
            return None
        value = json.loads(self.path.read_text())
        self.validate(value)
        return copy.deepcopy(value)

    def validate(self, value):
        if value['device_binding'] != self.runtime.adapter.device_binding():
            raise ValueError('fixed_initial_pose_device_changed')
        state = value['robot_state']
        if value.get('schema') != 1 or not state['joint_positions']:
            raise ValueError('invalid_fixed_initial_pose')
        for arm, joints in state['joint_positions'].items():
            q = np.asarray(joints, dtype=float)
            p = np.asarray(state['end_effector_poses'][arm]['position'], dtype=float)
            if (q.ndim != 1 or not len(q) or not np.isfinite(q).all()
                    or len(q) != len(state['joint_names'][arm]) or p.shape != (3,)
                    or not np.isfinite(p).all()):
                raise ValueError('invalid_fixed_initial_pose')

    def capture(self):
        # The Runtime owns the device read; no controller or motion is created.
        with self.runtime.lease():
            state = compact(self.runtime.get_robot_state())
            value = dict(schema=1, id=uuid4().hex, saved_at=time.time(),
                         source='operator_current_pose', robot_state=state,
                         device_binding=self.runtime.adapter.device_binding())
            # Preserve native readings for diagnostics, without bypassing the
            # commissioned public gripper endpoints when returning.
            arms = getattr(self.runtime.adapter, 'arms', {})
            native = {name: unit.raw['gripper_rad'] for name, unit in arms.items()
                      if isinstance(getattr(unit, 'raw', None), dict) and 'gripper_rad' in unit.raw}
            if native:
                value['gripper_native_readings_rad'] = native
            self.validate(value)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            write_json(self.path, value)
            self.runtime.event('fixed_initial_pose_saved', profile=value)
            return value

    def submit_return(self, request_id, profile_id, speed_multiplier):
        abort_generation = self.runtime._abort_generation
        profile = self.load()
        if profile is None or profile['id'] != profile_id:
            raise ValueError('fixed_initial_pose_changed_refresh_panel')
        if (isinstance(speed_multiplier, bool) or not isinstance(speed_multiplier, (int, float))
                or not math.isfinite(speed_multiplier) or speed_multiplier <= 0):
            raise ValueError('positive_finite_return_speed_required')
        default = self.runtime.adapter.describe().get('motion_speed', {}).get('default_speed_factor', 1.)
        factor = speed_multiplier * default
        if not math.isfinite(factor) or factor <= 0:
            raise ValueError('positive_finite_return_speed_required')
        if not hasattr(self.runtime.adapter, 'plan_recorded_return'):
            raise ValueError('recorded_arm_return_unavailable')
        grippers = (saved_gripper_targets(profile['robot_state'])
                    if profile['robot_state'].get('embodiment', '').startswith('arx_') else None)
        def move(_):
            from robol2l_deploy.physical import authorize, revoke
            try:
                self.validate(profile)
                self.runtime.begin_fixed_return(abort_generation)
                if self.runtime.adapter.synthetic:
                    self.runtime.allow_motion = True
                else:
                    authorize(self.runtime, 'fixed-initial-return',
                              'Operator requested return to the saved fixed initial arm pose')
                result = self.runtime.return_recorded_joints(
                    profile['robot_state']['joint_positions'], speed_factor=factor)
                arm_result = result
                gripper_result = None
                if grippers is not None and result.ok:
                    # Runtime dispatch retains pause, stop and native-fault checks.
                    gripper_result = self.runtime.set_grippers(grippers)
                    if not gripper_result.ok:
                        result = gripper_result
                self.runtime.event('fixed_initial_pose_return', profile_id=profile_id,
                                   speed_factor=factor, result=compact(result),
                                   arm_result=compact(arm_result), gripper_result=compact(gripper_result))
                return dict(profile_id=profile_id, speed_factor=factor, result=compact(result),
                            arm_result=compact(arm_result), gripper_result=compact(gripper_result))
            finally:
                if self.runtime.adapter.synthetic:
                    self.runtime.allow_motion = False
                else:
                    revoke(self.runtime)
        return self.runtime._submit(request_id, 'fixed_initial_pose_return',
                                    dict(profile_id=profile_id, speed_multiplier=speed_multiplier), invoke=move)
