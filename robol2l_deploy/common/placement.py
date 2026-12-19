"""Geometric placement candidates. Never dispatch or certify a motion."""
import numpy as np
from scipy.spatial.transform import Rotation
from robol2l_deploy.common.contracts import Pose

def candidate_operations(scene,measurements,current):
    cube=scene.boxes[0];cube_yaw=Rotation.from_matrix(cube.pose.as_matrix()[:3,:3]).as_euler('xyz')[2]
    down=[Rotation.from_euler('z',cube_yaw+a)*Rotation.from_euler('x',np.pi) for a in np.arange(4)*np.pi/2]
    rotation=min(down,key=lambda r:Rotation.from_matrix(current.as_matrix()[:3,:3].T@r.as_matrix()).magnitude())
    quat=rotation.as_quat()[[3,0,1,2]]
    def pose(xyz):return Pose(xyz,quat,'base')
    center=cube.pose.position;plate=np.array(measurements['plate_center_m']);hover=max(.18,center[2]+.12)
    grasp_offset=min(.012,cube.size_m[2]/4)
    # Carry the observed object-to-TCP offset through the placement calculation.
    release=plate+np.array([0,0,cube.size_m[2]/2+.004+grasp_offset])
    # This is an inspectable candidate, not Runtime task logic or a claimed model output.
    operations=[dict(name='approach_above_cube',kind='motion',pose=Pose([*center[:2],hover],current.quaternion_wxyz,'base')),
                dict(name='align_above_cube',kind='motion',pose=pose([*center[:2],hover])),
                dict(name='descend_to_grasp',kind='motion',pose=pose(center+np.array([0,0,grasp_offset]))),
                dict(name='contact_grasp',kind='grasp'),
                dict(name='lift',kind='motion',pose=pose([*center[:2],hover])),
                dict(name='transfer_above_plate',kind='motion',pose=pose([*plate[:2],hover])),
                dict(name='lower_inside_plate',kind='motion',pose=pose(release)),
                dict(name='release',kind='release'),
                dict(name='retract',kind='motion',pose=pose([*plate[:2],hover]))]
    return operations
