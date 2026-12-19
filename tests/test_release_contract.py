"""Offline checks for both standalone releases. No device or service connections."""
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from cap_harness.registry import ToolRegistry
from cap_harness.runtime import ProgramExecutor
from robol2l_deploy.adapters.mock import MockAdapter
from robol2l_deploy.common.contracts import Pose
from robol2l_deploy.dispatch_checks import collision
from robol2l_deploy.physical import PhysicalSession
from robol2l_deploy.runtime import StationRuntime

ROOT = Path(__file__).resolve().parents[1]


class DispatchTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.arm = MockAdapter()
        self.rt = StationRuntime(self.arm, tmp.name, allow_motion=True)
        self.addCleanup(self.rt.close)
        self.goal = Pose([0,0,.4],[1,0,0,0],'base')
        self.t = self.rt.plan_motion(self.goal).trajectory

    def reject(self, t):
        result = self.rt.execute_trajectory(t)
        self.assertFalse(result.ok)
        self.assertEqual(result.error.code.value, 'stale_plan')
        self.assertEqual(self.arm.executions, 0)

    def test_pause_resume_invalidates(self):
        self.rt.pause()
        self.rt.pause(False)
        self.reject(self.t)

    def test_reset_invalidates_but_allows_new_plans(self):
        self.rt.invalidate_plans()
        self.reject(self.t)
        self.assertTrue(self.rt.execute_trajectory(self.rt.plan_motion(self.goal).trajectory).ok)

    def test_pause_during_planning(self):
        original = self.arm.plan_motion
        def pause(*args, **kwargs):
            self.rt.pause()
            self.rt.pause(False)
            return original(*args, **kwargs)
        with patch.object(self.arm, 'plan_motion', side_effect=pause):
            self.assertFalse(self.rt.plan_motion(self.goal).ok)
        self.assertEqual(self.arm.executions, 0)

    def test_age(self):
        next(iter(self.rt.plans.values()))['created'] -= 3600
        self.reject(self.t)

    def test_configuration(self):
        self.arm.generation += 1
        self.reject(self.t)

    def test_hand_before_first_command(self):
        self.arm.gripper = .3
        self.reject(replace(self.t, gripper_positions=np.ones(len(self.t.joint_positions))))

    def test_velocity(self):
        state = replace(self.arm.get_robot_state(),joint_velocities={'primary':np.full(7,.2)})
        with patch.object(self.arm,'get_robot_state',return_value=state):
            self.reject(self.t)

    def test_edited_reference(self):
        self.reject(replace(self.t, joint_positions=self.t.joint_positions+.05))

    def test_second_read(self):
        def changed(plan):
            self.arm.q[0] += .1
        with patch.object(self.arm,'check_execution',side_effect=changed):
            self.reject(self.t)

    def test_small_error_and_repeat(self):
        self.arm.q[0] += .0001
        res = self.rt.execute_trajectory(self.t)
        self.assertTrue(res.ok, res)
        self.assertEqual(res.diagnostics['collision_coverage']['status'],'unavailable')
        self.assertFalse(self.rt.execute_trajectory(self.t).ok)
        self.assertEqual(self.arm.executions,1)

    def test_required_collision_before_hand(self):
        self.arm._cfg = {'collision':{'required':True}}
        result = self.rt.execute_trajectory(replace(self.t,gripper_positions=np.zeros(len(self.t.joint_positions))))
        self.assertFalse(result.ok)
        self.assertEqual(self.arm.executions,0)

    def test_scope(self):
        self.arm.collision = SimpleNamespace(missing=[], required=False)
        self.assertEqual(collision(self.arm)['status'],'not_checked')
        status = collision(self.arm, {'collision_checked':True})
        self.assertEqual(status['scope'],'inter_arm_native_samples')
        self.assertIn('environment',status['excluded'])

    def test_session_budget(self):
        for bad in (True, -1, 1.2):
            with self.assertRaises(ValueError):
                PhysicalSession('test','offline',maximum_dispatches=bad)
        with self.assertRaises(ValueError):
            PhysicalSession('test','offline',require_probe=True)
        for count, allowed in [(0,False),(1,True),(None,True)]:
            session = PhysicalSession('test','offline',maximum_dispatches=count)
            self.assertEqual(session.permits('test'), allowed)
            session.dispatches = 1
            self.assertEqual(session.permits('test'), count is None)


class ExampleTests(TestCase):
    def test_output_limit(self):
        executor = ProgramExecutor(ToolRegistry())
        self.assertFalse(executor.execute_program("print('1234')", output_limit=4).ok)
        self.assertTrue(executor.execute_program("print('1234')", output_limit=5).ok)

    def test_examples(self):
        arm = 'left' if (ROOT/'config/dependencies/arx-sdk-lock.json').exists() else 'primary'
        pose = Pose([0,0,.3],[1,0,0,0], 'left_base' if arm=='left' else 'base')
        state = SimpleNamespace(arms=(arm,), base_frame=pose.frame, end_effector_poses={arm:pose})
        camera = SimpleNamespace(depth_m=np.ones((4,6)),intrinsics=np.array([[2,0,3],[0,2,2],[0,0,1]]),camera_pose=pose)
        obs = SimpleNamespace(cameras={'global':camera})
        registry = ToolRegistry()
        def plan(goal, **kwargs):
            self.assertEqual(kwargs['arm'], arm)
            self.assertEqual(goal.frame,pose.frame)
            np.testing.assert_allclose(goal.position,[0,0,.305])
            return SimpleNamespace(ok=True, diagnostics={})
        for name, fn in [('get_robot_state',lambda:state),('get_observation',lambda:obs),('plan_motion',plan)]:
            registry.add(name,fn,layer='fixture',capability='read',public=True)
        for name, calls, field in [('observe',['get_robot_state','get_observation'],'arms'),
                                   ('localize_pixel',['get_observation'],'point_m'),
                                   ('plan_5mm_up',['get_robot_state','plan_motion'],'planned')]:
            source = (ROOT/'examples/cap'/(name+'.py')).read_text()
            result = ProgramExecutor(registry).execute_program(source)
            self.assertTrue(result.ok,result.error)
            self.assertEqual([c.tool for c in result.calls],calls)
            self.assertIn(field,result.result)
            if field=='point_m':
                np.testing.assert_allclose(result.result[field],[0,0,1.3])
