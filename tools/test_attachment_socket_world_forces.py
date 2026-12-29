"""Detached socket particles inherit one birth pose and then follow world forces."""

from pathlib import Path
import math
import unittest
from unittest.mock import patch

import numpy as np

from export_tank_glb import Glb
from export_attachment_particles import EffectStart, export_attachment_particles
from test_attachment_ordered_forces import DRAG, GRAV, WIND


GUST = dict(WIND, turbulenceLine=.5, windTurbulenceFrequency=25., isVelocityTurbulence=True,
            dragForceLine=[0., 1., 0.])


def moving(at):
    c, s = math.cos(at), math.sin(at)
    return np.array([[c, -s, 0., at], [s, c, 0., 0.], [0., 0., 1., 0.], [0., 0., 0., 1.]])


def export(changes=None, *, effect_changes=None, socket=moving, repeats=4, relaxed=False):
    layer = {
        "activeLODS": [True] * 4, "spritePath": "sprite", "layerType": "particles",
        "isSingle": False, "isLooped": False, "endTime": .2, "number": 200.,
        "inheritPosition": False, "inheritChangesRotation": False, "inheritChangesScale": False,
        "particleOrientation": 1, "blending": 1, "size3d": [1., 1., 0.], "life": .5,
        "velocity": 3., "velocityVariation": 12., "forces": [GRAV, WIND, DRAG],
        **(changes or {}),
    }
    emitter = {"type": 0, "shockwaveMode": 0, "layers": [layer]}
    effect = {
        "comp.typename": "ParticleEffectComponent", "pe.effectDuration": 1.,
        "pe.repeatsCount": 0xffffffff, "pe.startFromTime": 0., "pe.clearOnRestart": False,
        "pe.inheritScale": False, "pe.stopWhenEmpty": False, "pe.emitters": [{"emitter.position": [1., 0., 0.]}],
        **(effect_changes or {}),
    }
    owner = {"name": "test", "components": {"0": effect}}
    poses = {} if socket is None else {id(owner): socket}
    start = EffectStart(2., repeats == 1, repeats)
    with (patch("export_attachment_particles._emitter", return_value=emitter),
          patch("export_attachment_particles.particle_socket_poses", return_value=poses),
          patch("export_attachment_particles._atlas", return_value=(b"pixels", [[0, 0, 1, 1, 0, 0, 1, 1]]))):
        rows, _, stats = export_attachment_particles(
            {"#hierarchy": [owner]}, Path("effect.sc2.dvpl"), Glb(), Path("."),
            effect_starts={id(owner): start}, allow_legacy_approximation=relaxed)
    return rows, stats


class SocketWorldForceTest(unittest.TestCase):
    def test_per_tick_pose_and_world_axes_for_each_burst(self):
        layer = {"endTime": .20000000298023224,
                 "velocityOverLife": [2, [[2, 1., 0., -1., -3.], [1, -.25, 1.]]],
                 "colorRandom": [2, *([[1, v, 0.]] for v in (.4, .6, 1., .8))]}
        rows, stats = export(layer)
        self.assertEqual(stats, {"rendered": 4})
        self.assertEqual([r["offset"] for r in rows], [2., 3., 4., 5.])
        for row in rows:
            self.assertEqual((row["orderedWorldForces"], row["mapSingleCycle"], row["repeatCount"]), (1, True, 1))
            self.assertEqual(row["birthWindow"], [0., layer["endTime"]])
            self.assertEqual((row["count"], row["countVariation"]), (200., 0.))
            self.assertEqual(row["velocitySegments"]["keys"][0], [0., 1., -1., -3.])
            self.assertEqual(row["birthTint"][3], [[0., .8]])
            self.assertEqual([f["mode"] for f in row["constantForces"]], [1, 2])
            self.assertEqual(row["frequencyWinds"][0]["direction"], WIND["forceDirection"])
            self.assertFalse({"spawnWindow", "countSegments", "countVariationSegments", "socketBirthPoses",
                              "velocityOverLife", "socketForces", "forceCycle", "clearOnRestart"} & row.keys())
            poses = row["socketStepPoses"]
            self.assertEqual(len(poses), 13)
            for i, pose in enumerate(poses):
                t = row["offset"] + min(layer["endTime"], (i + 1) / 60)
                np.testing.assert_allclose(pose[:3], [t + math.cos(t) - 1., math.sin(t), 0.], atol=1e-7)
                self.assertAlmostEqual(abs(pose[5]), abs(math.sin(t / 2)))

    def test_pose_count_uses_seconds_on_both_sides_of_an_exact_tick(self):
        for end, steps in ((math.nextafter(2.05, 0.), 123), (2.05, 123), (math.nextafter(2.05, 3.), 124)):
            with self.subTest(end=end):
                rows, stats = export({"number": 60., "endTime": end}, repeats=1,
                                     effect_changes={"pe.effectDuration": 3.})
                self.assertEqual(stats, {"rendered": 1})
                poses = rows[0]["socketStepPoses"]
                self.assertEqual(len(poses), steps)
                self.assertAlmostEqual(poses[-1][0], 2. + end + math.cos(2. + end) - 1.)

    def test_wind_only_overlaps_keep_their_tail_and_cadence(self):
        layer = {"number": 100., "endTime": .1, "life": .05, "lifeVariation": .1,
                 "isLong": True, "particleOrientation": 0, "scaleVelocityBase": 1.,
                 "scaleVelocityFactor": .15, "forces": [GUST]}
        rows, stats = export(layer, effect_changes={"pe.effectDuration": .2}, repeats=6)
        self.assertEqual(stats, {"rendered": 6})
        for i, row in enumerate(rows):
            self.assertAlmostEqual(row["offset"], 2. + .2 * i)
            self.assertAlmostEqual(row["duration"], .25)
            self.assertEqual(row["repeatCount"], 1)
            self.assertEqual(row["stretchVelocity"], [1., .15])
            self.assertEqual(len(row["socketStepPoses"]), 6)
            self.assertNotIn("constantForces", row)
            self.assertEqual(row["frequencyWinds"][0]["turbulence"], .5)
            self.assertTrue(row["frequencyWinds"][0]["velocityTurbulence"])

    def test_single_key_mixed_burst_keeps_the_same_rate_and_window_as_its_socket(self):
        for end in (.1, .2, .3):
            layer = {"forces": [DRAG, WIND], "number": 10., "endTime": end, "life": .5}
            static, moving_rows = [export(layer, socket=pose, repeats=1)[0] for pose in (None, moving)]
            a, = static
            b, = moving_rows
            self.assertEqual(a["countSegments"]["keys"], [[0., 10., 0., 0.]])
            self.assertEqual(a["countVariationSegments"]["keys"], [[0., 0., 0., 0.]])
            self.assertEqual(a["birthWindow"], [0., end])
            for field in ("count", "countVariation", "birthWindow", "repeatCount",
                          "orderedWorldForces", "frequencyWinds", "constantForces"):
                self.assertEqual(a[field], b[field])
            self.assertEqual(len(b["socketStepPoses"]), round(end * 60))

    def test_static_single_velocity_wind_keeps_explicit_birth_schedule(self):
        rows, stats = export({"forces": [GUST], "number": 25., "endTime": .55}, socket=None, repeats=1)
        self.assertEqual(stats, {"rendered": 1})
        row, = rows
        self.assertEqual(row["orderedWorldForces"], 1)
        self.assertEqual(row["countSegments"]["keys"], [[0., 25., 0., 0.]])
        self.assertNotIn("constantForces", row)
        self.assertNotIn("socketStepPoses", row)
        self.assertNotIn("mapSingleCycle", row)
        for forces in ([GUST, GUST], [dict(GUST, isVelocityTurbulence=False)]):
            self.assertEqual(export({"forces": forces}, socket=None, repeats=1), ([], {"unsupported": 1}))

    def test_legacy_constant_only_and_plain_wind_keep_per_birth_poses(self):
        for forces in ([DRAG, GRAV], [dict(WIND, forceWindBias=1.)]):
            rows, stats = export({"forces": forces, "number": 20.})
            self.assertEqual(stats, {"rendered": 4})
            row = rows[0]
            self.assertNotIn("orderedWorldForces", row)
            self.assertNotIn("socketStepPoses", row)
            self.assertEqual(len(row["socketBirthPoses"]), 4)
            self.assertEqual(row["spawnWindow"], [0., .2])

    def test_unknown_inputs_retain_prior_force_diagnostics(self):
        for changes, effect in [
                ({"inheritPosition": True}, {}), ({"inheritChangesRotation": True}, {}),
                ({"inheritChangesScale": True}, {}), ({"numberVariation": 1.}, {}),
                ({"velocity": [2, [[1, 1., 0.], [1, .5, .2]]]}, {}),
                ({"forces": [DRAG, dict(WIND, isGlobal=True)]}, {}),
                ({"forces": [DRAG, dict(WIND, endTime=.6)]}, {}),
                ({"forces": [DRAG, WIND, dict(WIND, forceType="pointgr")]}, {}),
                ({"number": 80., "endTime": .025}, {}),
                ({}, {"pe.inheritScale": True}), ({}, {"pe.stopWhenEmpty": True}),
                ({}, {"pe.clearOnRestart": True})]:
            with self.subTest(changes=changes, effect=effect):
                rows, stats = export(changes, effect_changes=effect)
                self.assertEqual(stats, {"rendered": 4, "approximate_particle_forces": 1})
                self.assertTrue(all("orderedWorldForces" not in row for row in rows))

    def test_prewarm_or_unstable_scale_cannot_produce_a_partial_pose_archive(self):
        for options in ({"effect_changes": {"pe.startFromTime": .5}},
                        {"socket": lambda t: moving(t) @ np.diag([1., 2., 1., 1.])},
                        {"repeats": 65}):
            rows, stats = export(**options)
            self.assertEqual(rows, [])
            self.assertEqual(stats["unsupported_particle_socket"], 1)


if __name__ == "__main__":
    unittest.main()
