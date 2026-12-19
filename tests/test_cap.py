import json
from pathlib import Path
import tempfile
import unittest
import time
from unittest.mock import patch,MagicMock
import numpy as np
from robol2l_deploy.common.geometry import pose_dict,pose_matrix,shifted,matrix
from robol2l_deploy.common.bounded_program import Program
from robol2l_deploy.common.pixel_geometry import localize_pixel

class GeometryTests(unittest.TestCase):
    def test_pose_contract(self):
        pose=pose_dict(np.eye(4));pose=shifted(pose,[.01,0,0]);self.assertAlmostEqual(pose_matrix(pose)[0,3],.01)
        for bad in [dict(pose,frame='world'),dict(pose,quaternion_wxyz=[0,0,0,0]),dict(pose,position=[True,0,0]),dict(pose,position=[float('nan'),0,0])]:
            with self.assertRaises(ValueError):pose_matrix(bad)
    def test_reflection_rejected(self):
        bad=np.eye(4);bad[0,0]=-1
        with self.assertRaises(ValueError):matrix(bad)

class ProgramTests(unittest.TestCase):
    def test_complete_validation_before_first_call(self):
        api=MagicMock()
        for source in ['def run(api):\n api.get_robot_state()\n import os',
                       'def run(api):\n api.get_robot_state()\n api.__dict__',
                       'def run(api):\n while True: pass',
                       'def run(api):\n return open("x")',
                       'def run(api):\n return {**api.describe()}',
                       'def run(api):\n def other(): pass']:
            with self.assertRaises(ValueError):Program(api).run(source)
        api.get_robot_state.assert_not_called()
    def test_program_branch_loop_return(self):
        api=MagicMock();api.get_robot_state.return_value={'q':[1,2,3]}
        result=Program(api).run('def run(api):\n s=api.get_robot_state()\n x=0\n for i in range(3):\n  x=x+1\n if x==3:\n  return s["q"][0]+x\n return 0')
        self.assertEqual(result['returned'],4);self.assertFalse(result['executed_motion'])
    def test_call_budget(self):
        with self.assertRaisesRegex(ValueError,'call budget'):
            Program(MagicMock(),max_calls=1).run('def run(api):\n for i in range(2):\n  api.get_robot_state()')
    def test_zero_statement_budget_bypass(self):
        with self.assertRaises(ValueError):Program(MagicMock()).run('def run(api):\n for i in range(100000000):\n  pass')

class PerceptionTests(unittest.TestCase):
    def test_depth_units_and_transform(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'d.npy';np.save(path,np.full((5,5),.5,np.float32));T=np.eye(4);T[0,3]=1
            cam={'depth_available':True,'width':5,'height':5,'depth_path':str(path),'model':'distortion.none',
                 'fx':100,'fy':100,'ppx':2,'ppy':2,'coeffs':[0]*5,'T_base_camera':T.tolist()}
            self.assertEqual(localize_pixel(cam,[2,2])['point_base_m'],[1,0,.5])
            inverse=dict(cam,model='distortion.inverse_brown_conrady')
            self.assertEqual(localize_pixel(inverse,[2,2])['point_base_m'],[1,0,.5])
            with self.assertRaises(ValueError):localize_pixel(dict(inverse,coeffs=[.1,0,0,0,0]),[2,2])
            with self.assertRaises(ValueError):localize_pixel(dict(cam,depth_available=False),[2,2])
            np.save(path,np.zeros((5,5),np.float32))
            with self.assertRaises(ValueError):localize_pixel(cam,[2,2])
    def test_gemini_brown_k6_deprojection(self):
        import cv2
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'d.npy';np.save(path,np.full((800,1280),.7,np.float32))
            cam={'depth_available':True,'width':1280,'height':800,'depth_path':str(path),
                 'model':'distortion.brown_conrady','fx':612.,'fy':612.,'ppx':638.,'ppy':406.,
                 'coeffs':[-.03,.036,0,0,-.012,0,0,0],'T_base_camera':np.eye(4).tolist()}
            pixel=[900,250];point=localize_pixel(cam,pixel)['point_camera_m']
            k=np.array([[612.,0,638.],[0,612.,406.],[0,0,1.]])
            projected,_=cv2.projectPoints(np.array([point]),np.zeros(3),np.zeros(3),k,np.array(cam['coeffs']))
            np.testing.assert_allclose(projected.reshape(2),pixel,atol=1e-4)



if __name__=='__main__':unittest.main()
