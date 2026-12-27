"""Finite nested ribbons reuse the same sampled trajectory as their sibling sprites."""
import unittest
from unittest.mock import patch

import numpy as np

import export_tank_attachments  # Set up the exporter's module paths.
from export_attachment_particles import _nested_point_sprites, _nested_rate, _socket_stripes, _inside_branch


class NestedPathTests(unittest.TestCase):
    def test_short_birth_window_is_not_expanded_to_the_entire_particle_life(self):
        from export_attachment_particles import _rate_window
        layer = {"layerType": "particles", "startTime": 0., "endTime": .1, "isLooped": False}
        entry = {"duration": 10000., "life": 10000., "lifeVariation": 0., "count": 22., "countVariation": 0.}
        _rate_window(entry, layer, None, False)
        self.assertEqual(entry.pop("spawnWindow"), [0., .1])
        self.assertNotIn("repeatCount", entry)
        for bad in [{"isLooped": True}, {"startTime": .5}, {"endTime": 10000.}]:
            _rate_window(entry, {**layer, **bad}, None, False)
            self.assertNotIn("spawnWindow", entry)
        expanded = {**entry, "life": .05}
        _rate_window(expanded, layer, 3, False)
        self.assertEqual(expanded["birthWindow"], [0., .1])
        self.assertEqual(expanded["repeatCount"], 3)

    def setUp(self):
        self.lod = [True, True, True, False]
        self.child = dict(layerType="particlesStripe", name="trail", activeLODS=self.lod,
                          inheritPosition=False, particleOrientation=32, spritePath="a", spriteSampler=0x201150,
                          blending=1, life=1., startTime=0., endTime=.1, stripeStartSize=.5, stripeLifetime=.25,
                          stripeVertexSpawnStep=.01, alphaOverLife=.8)
        self.inner = {"type": 0, "layers": [self.child]}
        self.parent = dict(activeLODS=self.lod, inheritPosition=False, number=2, life=1., velocity=3.,
                           startTime=0., endTime=1., innerEmitter=self.inner)

    def bake(self, lod=None):
        def pose(t):
            matrix = np.eye(4)
            matrix[0, 3] = t
            return matrix

        paths = []
        _, complete = _nested_point_sprites(
            self.parent, {"type": 0, "emissionVector": [0, 0, 1]}, np.eye(4), np.zeros(3), 1., 3., 2.,
            lambda path: (0, []), socket_pose=pose, paths=paths, lod=lod,
            texture_atlas=lambda path, sampler: (1 if path == "noise" else 0, [[0, 0, 1, 1]]))
        return paths, complete

    def test_bakes_socket_at_birth_and_keeps_both_materials_on_same_path(self):
        self.inner["layers"].append({**self.child, "blending": 3, "enableNoise": True, "noisePath": "noise",
                                     "noiseScale": .15, "noiseSampler": 0x201150})
        rows, complete = self.bake()
        self.assertTrue(complete)
        self.assertEqual([r["offset"] for r in rows], [2.5, 2.5, 3., 3.])
        self.assertEqual([r["matrix"][12] for r in rows], [2.5, 2.5, 3., 3.])
        self.assertEqual(rows[0]["parentPath"], rows[1]["parentPath"])
        self.assertEqual(len(rows[0]["parentPath"]), 60)
        self.assertAlmostEqual(rows[0]["parentPath"][-1][2], 59 * 3 / 60)
        self.assertEqual(rows[0]["blend"], "alpha")
        self.assertEqual(rows[1]["blend"], "additive")
        self.assertEqual(rows[1]["noise"], {"texture": 1, "strength": .15})
        self.assertEqual(rows[0]["duration"], 1.25)
        self.assertEqual(rows[0]["opacity"]["keys"][0][1], .8)

    def test_implicit_edge_lifetime_is_independent_of_longer_child_and_parent_clocks(self):
        del self.child["stripeLifetime"]
        self.child.update(life=1.5, activeLODS=[False, True, True, True])
        self.assertEqual(self.bake(), ([], False))
        rows, complete = self.bake([1., 4., 9., 100.])
        self.assertTrue(complete)
        self.assertEqual(rows[0]["lod"]["active"], [False, True, True, False])
        self.assertEqual((rows[0]["life"], rows[0]["opacityDuration"], rows[0]["end"], rows[0]["duration"]),
                         (1., 1.5, 1., 2.))
        self.child["stripeLifetime"] = None
        self.assertEqual(self.bake([1., 4., 9., 100.]), ([], False))

    def test_tail_velocity_keeps_the_socket_orientation_at_parent_birth(self):
        self.child["velocity"] = .2
        self.inner["emissionVector"] = [0., 1., 0.]
        matrix = np.array([[0., -1., 0., 0.], [1., 0., 0., 0.], [0., 0., 1., 0.], [0., 0., 0., 1.]])
        paths = []
        _, complete = _nested_point_sprites(
            self.parent, {"type": 0, "emissionVector": [0, 0, 1]}, np.eye(4), np.zeros(3), 1., 3., 0.,
            lambda p: (0, []), socket_pose=lambda t: matrix if t == .5 else np.eye(4), paths=paths,
            texture_atlas=lambda path, sampler: (1, [[0, 0, 1, 1]]))
        self.assertTrue(complete)
        self.assertEqual([r["nodeVelocity"] for r in paths], [[-.2, 0., 0.], [0., .2, 0.]])

    def test_invalid_tail_keeps_its_sibling_but_cannot_claim_full_support(self):
        for bad in [{"stripeLifetime": None}, {"enableNoise": True}, {"inheritPosition": True},
                    {"life": .5}, {"blending": 8}, {"velocityVariation": .2}]:
            self.inner["layers"] = [self.child, {**self.child, **bad}]
            rows, complete = self.bake()
            self.assertEqual(len(rows), 2)
            self.assertFalse(complete)

    def test_nested_rates_intersect_lod_only_with_known_distances(self):
        child = dict(layerType="particles", isSingle=False, inheritPosition=False, endTime=.5,
                     spritePath="child", activeLODS=[False, True, True, True])
        def row(lod):
            return _nested_rate(child, {"type": 4}, self.parent, 1., lambda p: (7, [[0, 0, 1, 1]]), lod)
        with patch("export_map_ambient_sprites._battle_one_shot_layer", return_value=({"shape": "sphere"}, True)):
            self.assertIsNone(row(None))
            self.assertEqual(row([2, 6, 10, 100])["lod"]["active"], [False, True, True, False])
            child["activeLODS"] = [False, False, False, True]
            self.assertIsNone(row([2, 6, 10, 100]))

    def test_point_parent_stays_bound_to_the_correct_branch_and_rejects_unknown_wind(self):
        lod = [3., 35., 75., 150.]
        child = {**self.child, "inheritPosition": True, "inheritChangesRotation": True, "life": 4.}
        layer = {**self.parent, "layerType": "superEmitter", "inheritPosition": True,
                 "inheritChangesRotation": True, "innerEmitter": {"type": 0, "layers": [child]}}
        emitter = {"type": 0, "emissionVector": [0., 0., 1.], "emissionRange": 10.,
                   "generateOnSurface": False, "shockwaveMode": 0}
        effect = {"pe.startFromTime": 0., "pe.effectDuration": 4., "pe.inheritScale": False}
        def bake():
            return _socket_stripes(layer, emitter, effect, (2, np.eye(4)), None, np.array([0., 1., 2.]),
                                   3., lod, 1, lambda path, sampler: (1, [[0, 0, 1, 1]]))
        row, = bake()
        self.assertEqual(row["matrix"][12:15], [0., 1., 2.])
        self.assertAlmostEqual(row["parent"]["cone"], np.pi / 36)
        self.assertEqual(row["parent"]["radius"], 0)
        self.assertTrue(_inside_branch([{"children": [1]}, {"children": [2]}, {}], 0, 2))
        self.assertFalse(_inside_branch([{"children": [1]}, {}, {}], 0, 2))
        layer["forces"] = [{"forceIsActive": True, "forceType": "wind", "forceWindFreq": 3.}]
        self.assertEqual(bake(), [])
        layer["forces"] = []
        effect["pe.inheritScale"] = True
        self.assertEqual(bake(), [])

    def test_single_zero_power_point_uses_joint_motion_and_distinct_projection_bits(self):
        child = {**self.child, "particleOrientation": 33, "life": 6.}
        layer = {**self.parent, "layerType": "superEmitter", "inheritPosition": True,
                 "inheritChangesRotation": True, "innerEmitter": {"type": 0, "layers": [child]},
                 "isSingle": True, "life": 7., "endTime": 7.}
        emitter = {"type": 0, "emissionVector": [0., 0., 0.], "emissionRange": 20.,
                   "generateOnSurface": False, "shockwaveMode": 0}
        effect = {"pe.startFromTime": 2., "pe.effectDuration": 10000., "pe.inheritScale": False}
        matrix = np.diag([11., 11., 11., 1.])
        matrix[0, 3] = 3.
        def bake():
            return _socket_stripes(layer, emitter, effect, (3, matrix), None, np.zeros(3),
                                   0., [1., 50., 250., 1000.], 1, lambda *_: (1, [[0, 0, 1, 1]]))
        row, = bake()
        self.assertTrue(row["socketHead"])
        self.assertEqual(row["matrix"][12], 3.)
        self.assertEqual((row["basis"], row["end"], row["prewarm"]), (33, 6., 2.))
        self.assertIsNone(row["parent"])
        self.assertEqual(row["width"], .5)
        for key, value in [("lifeVariation", .2), ("endTime", 8.), ("applyGlobalForces", True),
                           ("forces", [{"forceType": "wind", "forceIsActive": True}])]:
            with patch.dict(layer, {key: value}):
                self.assertEqual(bake(), [])
        matrix[1, 1] = 10.
        self.assertEqual(bake(), [])

    def test_sphere_burst_keeps_source_birth_poses_and_rejects_complex_shapes(self):
        from attachment_particle_bursts import sphere_flights
        layer = {**self.parent, "layerType": "superEmitter", "inheritChangesRotation": False,
                 "inheritChangesScale": False, "lifeVariation": .2, "size3d": [2., 1., 0.],
                 "number": 120, "endTime": .2}
        emitter = {"type": 4, "emissionVector": [0., 0., 1.], "emissionRange": 0.,
                   "generateOnSurface": True, "shockwaveMode": 0, "radius": .25}
        def pose(t):
            result = np.eye(4)
            result[0, 3] = t
            return result
        rows = sphere_flights(layer, emitter, 1., 2., pose)
        self.assertEqual(len(rows["parents"]), 24)
        first, last = rows["parents"][0], rows["parents"][-1]
        self.assertEqual(first["at"], 1/60)
        self.assertEqual(last["at"], .2)
        for item in (first, last):
            self.assertAlmostEqual(np.linalg.norm(np.array(item["position"]) - [2. + item["at"], 0., 0.]), .25)
            self.assertEqual(item["velocity"], [0., 0., 3.])
            self.assertTrue(1. <= item["life"] <= 1.2)
            self.assertEqual(item["size"], [2., 1.])
        self.assertEqual(rows, sphere_flights(layer, emitter, 1., 2., pose))
        for bad in [{"isLooped": True}, {"number": 5000}, {"life": 7}, {"inheritPosition": True}]:
            with self.assertRaises(ValueError):
                sphere_flights({**layer, **bad}, emitter, 1., 2., pose)
        with self.assertRaises(ValueError):
            sphere_flights(layer, emitter, 1., 2., lambda _: np.diag([1., 2., 1., 1.]))

    def test_surface_ribbon_samples_authored_random_width_and_integrates_scroll_separately(self):
        from attachment_particle_bursts import flight_stripes
        c = {**self.child, "stripeStartSize": [2, [[4, 2., 0., 1., 0.], [1, 1., 1.]]],
             "stripeVScrollSpeed": [2, [[1, .4, 0.], [1, 0., 1.]]], "endTime": 1.}
        layer = {**self.parent, "layerType": "superEmitter", "inheritChangesRotation": False,
                 "innerEmitter": {"type": 0, "layers": [c]}, "life": .5}
        emitter = {"type": 4, "emissionVector": [0., 0., 1.], "emissionRange": 0.,
                   "generateOnSurface": True, "shockwaveMode": 0, "radius": .25}
        def bake():
            return flight_stripes(layer, emitter, 1., 2., lambda _: np.eye(4), [1., 4., 9., 100.],
                                  lambda *_: (0, [[0, 0, 1, 1]]))
        a, b = bake()
        self.assertEqual([a, b], bake())
        self.assertEqual((a["end"], a["offset"], a["opacityDuration"]), (.5, 2.5, 1.))
        self.assertEqual(a["flight"]["parents"][0]["at"], .5)
        self.assertEqual(len(a["widthSamples"]), 30)
        self.assertNotEqual(a["widthSamples"], b["widthSamples"])
        for index, value in enumerate(a["widthSamples"]):
            t = index/60
            self.assertLessEqual(abs(value - (2 - t)), (1-t)/2)
        self.assertEqual(a["scrollCurve"]["keys"][0][:2], [0., .4])
        c["stripeStartSize"][1][0][0] = 18
        self.assertEqual(bake(), [])

    def test_distance_only_sphere_preserves_the_turbulence_frequency_and_rejects_mixed_rates(self):
        mask = [True, True, True, True]
        child = dict(layerType="particles", isSingle=False, inheritPosition=False, startTime=0, endTime=1.,
                     spritePath="child", activeLODS=mask, numberDistanceVariation=7., enableFog=True,
                     forces=[{"forceType": "wind", "forceIsActive": True, "dragForceTimingType": "ovr_prt",
                              "windTurbulenceFrequency": [2, [[1, 4., 0.], [1, 1., 1.]]]}])
        def bake():
            return _nested_rate(child, {"type": 4}, {"activeLODS": mask}, 1., lambda p: (7, [[0, 0, 1, 1]]), None)
        with patch("export_map_ambient_sprites._battle_one_shot_layer", return_value=(
                {"shape": "sphere", "frequencyWinds": [{"turbulence": 2.}]}, True)):
            row = bake()
            self.assertEqual((row["count"], row["distanceRate"]), (0., 7.))
            self.assertEqual(row["turbulenceCurve"]["keys"][-1][:2], [1., 1.])
            self.assertTrue(row["environmentFog"])
            child["number"] = 1.
            self.assertIsNone(bake())
            child.pop("number")
            child["forces"][0]["dragForceTimingType"] = "seconds"
            self.assertIsNone(bake())


if __name__ == "__main__":
    unittest.main()
