import time
import unittest
from unittest.mock import patch,Mock
from types import SimpleNamespace
import numpy as np
from robol2l_deploy.physical import PhysicalSession
from robol2l_deploy.common.manipulation import Scene,Box,Manipulation
from robol2l_deploy.common.contracts import Pose


class PhysicalSessionTests(unittest.TestCase):
    def setUp(self):
        self.policy=PhysicalSession('task','Explicit test authorization; fixtures only')
        self.scene=Scene((),(0,0,0),(0,0,1),'observation','binding',time.time())
        self.adapter=SimpleNamespace(manipulation=Manipulation(self.scene),raw={'T_base_ee':np.eye(4)})
        self.start=np.eye(4);self.start[2,3]=.25

    def plan(self,delta,angle=0):
        return {'start_robot_state':{'T_base_ee':self.start},'target_pose':{'position':self.start[:3,3]+delta},'rotation_rad':angle}

    def test_explicit_task_scoped_nonresumable_authorization(self):
        with self.assertRaises(ValueError):PhysicalSession('task','')
        self.assertTrue(self.policy.permits('task'));self.assertFalse(self.policy.permits('different'))
        self.policy.active=False;self.assertFalse(self.policy.permits('task'))


    def test_unsupported_mandatory_probe_fails_before_authorization(self):
        with self.assertRaisesRegex(ValueError, 'automatic_probe_not_supported'):
            PhysicalSession('task', 'fixture', require_probe=True)

    def test_arm_and_hand_share_the_session_budget(self):
        session = PhysicalSession('task','fixture',maximum_dispatches=1)
        self.assertIsNone(session.check_motion(self.adapter,self.plan(np.array([0,0,.004]))))
        session.dispatches = 1
        self.assertEqual(session.check_motion(self.adapter,{}),'physical_session_inactive')
        self.assertEqual(session.check_gripper(self.adapter,1.),'physical_session_inactive')

    def test_untrusted_or_stale_scenes_cannot_be_authorized(self):
        evidence={'source':'full_rgbd','manual_regions':False,'support_inliers':1000}
        self.assertTrue(self.policy.validate_scene(self.scene,evidence).reviewed)
        self.assertFalse(self.scene.reviewed)
        with self.assertRaises(ValueError):self.policy.validate_scene(self.scene,dict(evidence,manual_regions=True))
        from dataclasses import replace
        with self.assertRaises(ValueError):self.policy.validate_scene(replace(self.scene,captured_s=time.time()-31),evidence)

    def test_revocation_blocks_release_even_after_probe(self):
        self.policy.arm_probe=True
        self.policy.active=False
        self.assertEqual(self.policy.check_gripper(self.adapter,1.),'physical_session_inactive')

if __name__=='__main__':unittest.main()
