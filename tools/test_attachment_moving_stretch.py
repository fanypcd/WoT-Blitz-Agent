"""Full-window stretching billboards may follow only one verified moving joint."""
from types import SimpleNamespace
import unittest

import numpy as np

from test_attachment_particle_visibility import node, switch
from attachment_particle_visibility import moving_stretch_rate, fixed_stretch_rate
from export_attachment_particles import _inherited_socket_rate


class MovingStretchTest(unittest.TestCase):
    def setUp(self):
        self.pe = {"pe.inheritScale": False, "pe.clearOnRestart": True, "pe.stopWhenEmpty": False,
                   "pe.repeatsCount": 0xffffffff, "pe.startFromTime": 0.}
        ray = node("ray", ParticleEffectComponent=self.pe)
        self.effect = ray["components"]["ParticleEffectComponent"]
        self.owner = node("moving", node("mount", ray), MotionComponent={},
                          SkeletonJointBindingComponent={"map": {"0": {"entityUid": "mount", "jointUid": "arm"}}})
        self.scene = node("scene", switch(self.owner))
        self.schedule = {id(self.owner): [{"at": 0., "repeats": 1}]}
        self.layer = dict(layerType="particles", isLooped=False, isSingle=False,
                          inheritPosition=True, inheritChangesRotation=True, inheritChangesScale=False,
                          particleOrientation=0, isLong=True, startTime=0., endTime=10000., velocity=.0001)
        self.entry = dict(shape="rect", stretchVelocity=[1., 0.], duration=10000., offset=0.,
                          speed=.0001, count=2., life=2.5, lifeVariation=.6)
        local = np.diag([100., -100., -100., 1.])
        local[:3, 3] = [10., 20., 30.]
        self.binding = (1, local)
        self.joints = {id(self.owner): {"arm": 1}}
        self.clip = {"extras": {"wotbMotionBinding": {"schema": 2, "owners": 1, "skins": [0], "unboundOwners": 0}},
                     "channels": [{"target": {"node": 1, "path": "scale"}, "sampler": 0},
                                  {"target": {"node": 1, "path": "rotation"}, "sampler": 1}],
                     "samplers": [{"interpolation": "LINEAR", "output": 0}]}
        self.glb = SimpleNamespace(nodes=[{"scale": [.01] * 3, "children": [1]}, {}],
                                   skins=[{"joints": [0, 1]}], animations=[self.clip],
                                   accessors=[{"componentType": 5126, "type": "VEC3", "count": 2, "bufferView": 0}],
                                   views=[{"buffer": 0, "byteLength": 24}], buf=np.ones(6, "<f4").tobytes())

    def args(self):
        return (self.scene, self.layer, self.effect, self.entry, np.eye(4), lambda t: np.eye(4),
                self.binding, self.joints, self.schedule)

    def test_preserves_motion_units_and_uses_an_explicit_clearing_clock(self):
        self.assertTrue(moving_stretch_rate(self.glb, *self.args()))
        self.assertFalse(fixed_stretch_rate(*self.args()))
        params = (self.entry, self.layer, self.effect, self.binding, None, np.zeros(3), 1.)
        self.assertIsNone(_inherited_socket_rate(*params))
        joint, row = _inherited_socket_rate(*params, stretch=True)
        self.assertEqual(joint, 1)
        self.assertEqual(row["position"], [10., 20., 30.])
        self.assertEqual(row["basis"], [1., 0., 0., 0.])
        self.assertTrue(row["socketStretch"] and row["ignoreWorldScale"] and row["clearOnRestart"])
        self.assertEqual((row["birthWindow"], row["speed"]), ([0., 10000.], .0001))
        self.assertNotIn("birthWindow", self.entry)

    def test_first_velocity_sample_is_not_a_proof_for_later_births(self):
        for field, first, last in (("velocity", .0001, 4.), ("velocityVariation", 0., 2.)):
            with self.subTest(field=field):
                self.layer[field] = first
                self.assertTrue(moving_stretch_rate(self.glb, *self.args()))
                for value in ([2, [[1, first, 0.], [1, last, 1.]]], False, float("nan")):
                    self.layer[field] = value
                    self.assertFalse(moving_stretch_rate(self.glb, *self.args()))
                    self.schedule[id(self.owner)] = []
                    self.assertFalse(fixed_stretch_rate(*self.args()))
                    self.schedule[id(self.owner)] = [{"at": 0., "repeats": 1}]
                self.layer[field] = first

    def test_incomplete_or_nonuniform_chain_cannot_claim_a_live_billboard(self):
        for scale in ([1., 2., 1.], [-1.] * 3, [0.] * 3):
            self.glb.buf = np.array([1.] * 3 + scale, "<f4").tobytes()
            self.assertFalse(moving_stretch_rate(self.glb, *self.args()))
        self.glb.buf = np.ones(6, "<f4").tobytes()
        self.glb.nodes[0]["scale"][0] = .1
        self.assertFalse(moving_stretch_rate(self.glb, *self.args()))
        self.glb.nodes[0]["scale"][0] = .01
        for clips in ([], [self.clip, self.clip]):
            self.glb.animations = clips
            self.assertFalse(moving_stretch_rate(self.glb, *self.args()))

    def test_excludes_competing_clocks_forces_and_incomplete_inheritance(self):
        for mapping, changes in (
                (self.effect, {"pe.stopWhenEmpty": True, "pe.clearOnRestart": False,
                               "pe.startFromTime": .1, "pe.repeatsCount": 2, "pe.inheritScale": True}),
                (self.entry, {"count": 7, "speed": 0., "velocityOverLife": [[0., 2.]], "offset": .1,
                              "stretchVelocity": [0., -1.],
                              "speedVariation": .01, "lifeVariation": 10000., "spawnWindow": [0., 1.]}),
                (self.layer, {"isLong": False, "inheritChangesRotation": False, "inheritChangesScale": True,
                              "inheritPosition": False, "forces": [{}], "isLooped": True, "startTime": 1.}),
                (self.schedule, {id(self.owner): []})):
            for key, value in changes.items():
                with self.subTest(key=key):
                    previous = mapping.copy()
                    mapping[key] = value
                    self.assertFalse(moving_stretch_rate(self.glb, *self.args()))
                    mapping.clear()
                    mapping.update(previous)


if __name__ == "__main__":
    unittest.main()
