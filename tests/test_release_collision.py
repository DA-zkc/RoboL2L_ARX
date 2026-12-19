"""Simulate the collision backend. No SDK import, no hardware calls."""
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch
import sys
import tempfile
import numpy as np
from robol2l_deploy.platforms.arx.adapters.arx_collision import PairCollision


class CollisionTests(TestCase):
    def test_missing_geometry(self):
        with tempfile.TemporaryDirectory() as root:
            model = PairCollision({'urdf':'absent.urdf'},root)
            self.assertFalse(model.check({},{}))
            with self.assertRaisesRegex(ValueError,'unavailable'):
                model.check({}, {}, required=True)

    def test_sample_intersection_and_bad_paths(self):
        model = PairCollision.__new__(PairCollision)
        model.missing = []
        model.model = object()
        model.geom = NS(geometryObjects=[NS(geometry=object(),name='link')])
        sides = ('left','right')
        model.base = dict.fromkeys(sides,np.eye(4))
        model.placements = {side:(object(),NS(oMg=[NS(rotation=np.eye(3),translation=np.zeros(3))])) for side in sides}
        class Base:
            def __mul__(self, pose):
                return pose
        pin = NS(SE3=lambda m:Base(),updateGeometryPlacements=lambda *args:None)
        coal = NS(Transform3s=lambda *args:None, CollisionRequest=object, CollisionResult=object,
                  collide=lambda *args:True)
        q = dict.fromkeys(sides,np.zeros(6))
        paths = {side:[q[side],q[side]] for side in sides}
        with patch.dict(sys.modules,coal=coal,pinocchio=pin):
            with self.assertRaisesRegex(ValueError,'inter_arm_collision'):
                model.check(q,q,paths=paths)
            coal.collide=lambda *args:False
            self.assertTrue(model.check(q,q,paths=paths))
            for bad in ([],[np.full(6,np.nan)],[np.ones(6)]):
                with self.assertRaises(ValueError):
                    model.check(q,q,paths=dict(paths,left=bad))
