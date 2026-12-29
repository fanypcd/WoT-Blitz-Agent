"""A detached point mesh must retain its complete timed erosion material."""
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np

from export_tank_glb import Glb
from attachment_particle_timeline import timed_mesh_entries
from export_attachment_particles import EffectStart, export_attachment_particles, _particle_segments


def layer(**changes):
    return {
        "layerType": "mesh", "name": "burst", "meshGeometryId": 7, "spritePath": "atlas",
        "activeLODS": [True] * 4, "spriteSampler": 0x201150, "blending": 1, "cullMode": 0,
        "particleOrientation": 4, "inheritChangesRotation": False, "inheritPosition": False,
        "inheritChangesScale": False, "enableNoise": False, "enableFrameBlend": False,
        "enableFlow": False, "enableMask": False, "enableUvScroll": False, "enableUvScale": False,
        "useVertexColor": False, "useFresToAlpha": False, "softParticles": False, "enableFog": False,
        "life": .06, "lifeVariation": .03, "number": 4., "isSingle": False, "isLooped": False,
        "startTime": 0., "endTime": .55, "size3d": [.7, .8, .8], "sizeVariation3d": [.8, .4, .6],
        "angle3d": [0., 0., -720.], "angleVariation3d": [0., 0., 360.], "loopSpriteAnimation": True,
        "frameOverLifeEnabled": True, "frameOverLifeFPS": 64., "randomFrameOnStart": True,
        "alphaErosionOverLife": [2, [[2, 1.5, 0., .25, 0.], [1, -1., 1.]]],
        "alphaErosionAcceleration": 3., **changes,
    }


def export(*, source=None, effect=None, changes=None, start=EffectStart(1., True, 1)):
    instance = {"emitter.position": [.1, .2, .3], "emitter.scale": [1., 1., 1.], **(source or {})}
    component = {"comp.typename": "ParticleEffectComponent", "pe.emitters": [instance],
                 "pe.effectDuration": 3., "pe.startFromTime": 0., "pe.repeatsCount": 0xffffffff,
                 "pe.inheritScale": False, "pe.clearOnRestart": False, "pe.stopWhenEmpty": False,
                 **(effect or {})}
    owner = {"name": "owner", "components": {"0": component}}
    emitter = {"type": 0, "shockwaveMode": 0, "layers": [layer(**(changes or {}))]}
    frames = [[i / 4, 0, .25, 1, 0, 0, 1, 1] for i in range(4)]
    meshes = []
    with (patch("export_attachment_particles._emitter", return_value=emitter),
          patch("export_attachment_particles._atlas", return_value=(b"png", frames)),
          patch.object(Path, "is_file", return_value=True),
          patch("export_attachment_particles.Geometry"),
          patch("export_attachment_particles._mesh_particle_geometry", return_value=2)):
        _, _, stats = export_attachment_particles(
            {"#hierarchy": [owner]}, Path("part.sc2.dvpl"), Glb(), Path("."),
            effect_starts={id(owner): start}, mesh_entries=meshes, allow_legacy_approximation=True)
    return meshes, stats


class MeshErosionTest(unittest.TestCase):
    def test_one_shot_preserves_signed_curve_facing_and_both_births(self):
        rows, stats = export()
        self.assertEqual(stats, {"rendered_mesh": 2})
        self.assertEqual([r["motion"]["birthTick"] for r in rows], [15, 30])
        for row in rows:
            self.assertEqual((row["playOnce"], row["repeatCount"], row["offset"]), (True, 1, 1.))
            self.assertEqual(row["matrix"][12:15], [.1, .2, .3])
            self.assertEqual((row["fps"], row["loopFrames"], len(row["frames"])), (64., True, 4))
            self.assertTrue(row["doubleSided"])
            self.assertEqual(row["blend"], "alpha")
            clock = row["motion"]
            self.assertEqual(clock["facing"], [0., 0., 1., 1., 0., 0., 0., 1., 0.])
            self.assertEqual(clock["erosion"], {"keys": [[0., 1.5, .25, 0.], [1., -1., 0., 0.]], "hold": [0, 0]})
            self.assertEqual(clock["erosionAcceleration"], 3.)
            self.assertTrue(clock["randomFrame"])
            self.assertEqual(clock["lifeSpread"], .03)

    def test_material_and_clock_rejections_cannot_fall_back_to_plain_mesh(self):
        for change in ({"alphaErosionOverLife": [2, []]}, {"alphaErosionOverLife": [2, [[1, 1., 1.1]]]},
                       {"alphaErosionOverLife": [2, [[1, 1e100, 0.]]]},
                       {"enableFlowAnimation": True}, {"enableUvScale": True}, {"useVertexColor": True},
                       {"alphaErosionOverLife": [0, "custom", [], 1.]}, {"alphaErosionAcceleration": -1.},
                       {"alphaErosionAcceleration": True}, {"alphaErosionAcceleration": float("nan")},
                       {"enableNoise": True}, {"useFresToAlpha": True}, {"enableFrameBlend": True},
                       {"enableFog": True}, {"blending": 3}, {"cullMode": 2}, {"inheritPosition": True},
                       {"velocity": .01}, {"lifeVariation": 3.}, {"number": 7.}, {"numberVariation": 1.}):
            with self.subTest(change=change):
                self.assertEqual(export(changes=change), ([], {"unsupported_mesh": 1}))
        for options in ({"start": EffectStart(0., False)}, {"start": EffectStart(1., False, 2)},
                        {"source": {"emitter.scale": [1., 1., 2.]}}, {"effect": {"pe.startFromTime": 1.}},
                        {"effect": {"pe.clearOnRestart": True}}, {"effect": {"pe.stopWhenEmpty": True}}):
            with self.subTest(options=options):
                self.assertEqual(export(**options), ([], {"unsupported_mesh": 1}))

    def test_unsupported_orientation_does_not_drop_the_erosion_line(self):
        for orientation in (1, 8, 24):
            changes = {"particleOrientation": orientation, "inheritPosition": True, "inheritChangesRotation": True}
            self.assertEqual(export(changes=changes), ([], {"unsupported_mesh": 1}))

    def test_only_an_unrotated_point_with_explicit_lifetime_proof_may_opt_in(self):
        args = [layer(), {"type": 0}, np.eye(4), np.zeros(3), 1., 3., 1., _particle_segments]
        self.assertIsNone(timed_mesh_entries(*args))
        args[1] = {"type": 1}
        self.assertIsNone(timed_mesh_entries(*args, detached=True))
        args[1] = {"type": 0}
        args[2][:3, :3] = np.diag([-1, -1, 1])
        self.assertIsNone(timed_mesh_entries(*args, detached=True))


if __name__ == "__main__":
    unittest.main()
