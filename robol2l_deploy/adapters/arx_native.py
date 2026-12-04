"""Read the installed SDK planner/reference state; never infer physical arrival.

The resident owner executes these fixed read operations on its existing SDK.
No controller is constructed and no gains or native limits are changed.
"""
import time
import numpy as np


QUERIES = {'plan_duration', 'reference_status', 'joint_path', 'gripper_feedback'}


class ReferenceUpdateMonitor:
    """Retry only a continuous step-2 synchronization failure on the native cycle grid."""
    def __init__(self, engine):
        self.engine = engine
        self.error = None
        self.grid_target = None
        self.last_sync_recovery = None

    def __getattr__(self, name):
        return getattr(self.engine, name)

    def _record(self, input, **error):
        self.error = dict(source='installed_ruckig_update', observed_s=time.time(),
                          target_position=list(input.target_position),
                          native_input=str(input), **error)

    def update(self, input, output):
        target = input.target_position
        if self.last_sync_recovery and self.last_sync_recovery['target_position'] != target:
            self.last_sync_recovery = None
        if self.grid_target is not None and self.grid_target != target:
            self.grid_target = None
        try:
            if self.grid_target is not None:
                result = self._grid_update(input, output)
            else:
                try:
                    result = self.engine.update(input, output)
                except Exception as first:
                    if not str(first).lstrip().startswith('[ruckig] error in step 2 in dof:'):
                        raise
                    from ruckig import DurationDiscretization, RuckigError
                    if not isinstance(first, RuckigError) or input.duration_discretization != DurationDiscretization.Continuous:
                        raise
                    self.last_sync_recovery = dict(target_position=list(target), observed_s=time.time(),
                        original_error=str(first).strip().splitlines()[0], cycle_s=self.engine.delta_time, applied=False)
                    result = self._grid_update(input, output)
                    if int(result) >= 0:
                        self.grid_target = list(target)
                        self.last_sync_recovery.update(applied=True, duration_s=output.trajectory.duration)
            if int(result) == 1:  # Ruckig Finished
                self.grid_target = None
        except Exception as exc:
            self._record(input, type=type(exc).__name__, message=str(exc))
            raise
        if int(result) < 0:
            self._record(input, type='RuckigResult', code=int(result), message=str(result))
        else:
            self.error = None
        return result

    def _grid_update(self, input, output):
        from ruckig import DurationDiscretization
        original = input.duration_discretization
        try:
            input.duration_discretization = DurationDiscretization.Discrete
            return self.engine.update(input, output)
        finally:
            input.duration_discretization = original


def monitor_reference(controller):
    engine = controller.otg._otg
    if not isinstance(engine, ReferenceUpdateMonitor):
        engine = ReferenceUpdateMonitor(engine)
        controller.otg._otg = engine
    return engine


def query(arm, name, **arguments):
    if name not in QUERIES:
        raise ValueError('unknown_arx_native_query')
    remote = getattr(arm, 'native_query', None)
    if remote is not None:
        return remote(name, **arguments)
    controller = arm._ctrl
    if name == 'gripper_feedback':
        feedback = controller.gripper.feedback
        stamp = float(feedback.ts)
        status = arm.get_status()
        if (feedback.error or status.get('mode') != 'JOINT' or status.get('fault')
                or status.get('offline') or status.get('gripper_offline') or status.get('overlimit')):
            raise ValueError('arx_gripper_or_arm_not_ready')
        return dict(feedback_s=stamp, angle_rad=float(arm.get_gripper_pos()),
                    velocity_rad_s=float(arm.get_gripper_vel()))
    with controller._cmd_lock:
        monitor = monitor_reference(controller)
        if name == 'joint_path':
            otg = controller.otg
            duration = otg.predict(np.asarray(arguments['start'], dtype=float),
                                   np.asarray(arguments['target'], dtype=float),
                                   min_duration=float(arguments['minimum']))
            return [otg._ptraj.at_time(float(t))[0]
                    for t in np.r_[np.arange(0., duration, otg.dt), duration]]
        if name == 'plan_duration':
            return float(controller.plan_duration(
                np.asarray(arguments['start'], dtype=float),
                np.asarray(arguments['target'], dtype=float), float(arguments['minimum'])))
        error = monitor.error
        if error and not np.array_equal(error['target_position'], controller._q_target):
            error = None  # A receipt from a previous/replaced target is historical.
        return dict(joints_finished=bool(controller.otg.at_target(controller._q_target)),
                    gripper_finished=controller._grip_traj is None,
                    reference_error=error,
                    reference_error_monitor_version=2,
                    sync_recovery=monitor.last_sync_recovery if monitor.last_sync_recovery and
                    np.array_equal(monitor.last_sync_recovery['target_position'], controller._q_target) else None,
                    source='installed_arx_sdk_reference', physical_arrival_verified=False)
