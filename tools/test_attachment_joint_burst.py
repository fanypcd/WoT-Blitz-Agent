"""Regression of one-shot joint emission independent of any particular asset name."""
from pathlib import Path
import math
import unittest
from unittest.mock import patch
import numpy as np

from export_tank_glb import Glb
from export_attachment_particles import EffectStart, export_attachment_particles


def emit(changes=None, *, effect=None, emitter=None, live=True, matrix=None, count=1,
         start=EffectStart(0., True, 1), frames=None):
    row = dict(layerType="particles", isLong=True, isSingle=False, isLooped=False, blending=3,
               spriteSampler=0x201155, spritePath="glow", particleOrientation=0, activeLODS=[True]*4,
               softParticles=True, depthDifferenceSlope=50., colorRandom=0xffffffff,
               inheritPosition=True, inheritChangesRotation=True, inheritChangesScale=False,
               startTime=float(np.float32(.65)), endTime=2.25, number=50., life=.1, lifeVariation=.5,
               scaleVelocityBase=1., scaleVelocityFactor=.1, velocity=.01, size3d=[.5, 3., 0.],
               sizeVariation3d=[1., 2., 0.], pivotPoint3d=[0., -1., 0.], spin3d=[0., 10., 10.],
               spinVariation3d=[0., -20., -20.], alphaOverLife=[2, [[2, 0., 0., -.1, .2], [1, 1., 1.]]])
    row.update(changes or {})
    point = {"type": 0, "shockwaveMode": 0, "emissionVector": [0., 1., 0.], "emissionRange": 90.,
             "generateOnSurface": False, "shortEffect": False, "layers": [row]*count, **(emitter or {})}
    source = {"emitter.position": [0.]*3, "emitter.scale": [1.]*3, "emitter.rotation": [0., 0., 0., 1.]}
    component = {"comp.typename": "ParticleEffectComponent", "pe.effectDuration": 100.,
                 "pe.repeatsCount": 0xffffffff, "pe.clearOnRestart": True, "pe.stopWhenEmpty": False,
                 "pe.inheritScale": False, "pe.startFromTime": 0., "pe.emitters": [source], **(effect or {})}
    lod = {"comp.typename": "LodComponent", "lc.loddist": {f"distance{i}": d for i, d in enumerate([2, 25, 70, 150])}}
    owner = {"name": "fx", "components": {"0": component, "1": lod}}
    glb = Glb()
    bone = glb.node("joint")

    def poses(*args, live, **kwargs):
        live[id(owner)] = (bone, np.eye(4) if matrix is None else matrix)
        return {id(owner): lambda _: np.eye(4)}

    atlas = frames or [[.8, 0., .0625, .5, 0., 0., 1., 1.]]
    with (patch("export_attachment_particles._emitter", return_value=point),
          patch("export_attachment_particles.particle_socket_poses", side_effect=poses),
          patch("export_attachment_particles._atlas", return_value=(b"pixels", atlas))):
        rates, sprites, stats = export_attachment_particles(
            {"#hierarchy": [owner]}, Path("test.sc2.dvpl"), glb, Path("."), effect_starts={id(owner): start},
            sparse_mesh_joints={bone: "joint"} if live else None, live_socket_rates=True)
    assert not rates and not sprites
    return glb.nodes[bone].get("extras", {}).get("wotbJointBursts"), stats, glb


class JointBurstTest(unittest.TestCase):
    def test_live_axes_and_translation(self):
        matrix = np.diag([100., 100., 100., 1.])
        matrix[:3, 3] = [1., 2., 3.]
        plan, stats, glb = emit(matrix=matrix)
        self.assertEqual(stats, {"requires_joint_burst_inputs": 1})
        self.assertEqual((plan["schema"], plan["jointUid"]), (1, "joint"))
        row, = plan["layers"]
        self.assertEqual(row["position"], [1., 2., 3.])
        self.assertEqual(row["basis"], [0., 0., 0., 1.])
        self.assertEqual(row["pivot"], [0., -1.])
        self.assertEqual(row["spinYZ"], [math.radians(10)]*2)
        self.assertEqual(row["variationYZ"], [math.radians(-20)]*2)
        self.assertEqual(row["range"], math.pi / 4)
        self.assertEqual(row["alphaSegments"]["keys"][0], [0., 0., -.1, .2])
        self.assertEqual(row["birthWindow"], [float(np.float32(.65)), 2.25])
        self.assertEqual(glb.samplers[glb.textures[row["texture"]]["sampler"]]["wrapT"], 33071)

    def test_does_not_erase_other_axes_or_clocks(self):
        for key, value in (("spin3d", [1., 0., 0.]), ("spinVariation3d", [1., 0., 0.]),
                           ("angle3d", [0., 1., 0.]), ("spinOverLife3d", [1., 1., 1.]),
                           ("number", 50.1), ("number", 61), ("numberVariation", .1), ("startTime", 2.249),
                           ("velocity", 0.), ("velocityVariation", .1), ("endTime", 100.), ("isLooped", True),
                           ("softParticles", False), ("inheritChangesScale", True), ("pivotPoint3d", [0., 1., 1.]),
                           ("spriteSampler", 0x201150), ("colorRandom", 0), ("enableMask", True)):
            with self.subTest(key=key):
                self.assertIsNone(emit({key: value})[0])
        for opts in (dict(live=False), dict(matrix=np.diag([1., 2., 1., 1.])),
                     dict(start=EffectStart(.5, True, 1)), dict(effect={"pe.inheritScale": True}),
                     dict(emitter={"emissionVector": [0., 0., 0.]}), dict(frames=[[0., 0., 1., 1., 0., 0., .1, 1.]])):
            self.assertIsNone(emit(**opts)[0])

    def test_exact_budget(self):
        plan, stats, _ = emit(count=17)
        self.assertEqual(len(plan["layers"]), 16)
        self.assertEqual(stats, {"requires_joint_burst_inputs": 16, "unsupported_joint_burst_budget": 1})


if __name__ == "__main__":
    unittest.main()
