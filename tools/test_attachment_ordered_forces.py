"""An ordered rate row must represent every active world-space force."""

import unittest

from test_attachment_particle_rate import EffectStart, export, wind_layer


def source(kind, power, **fields):
    defaults = dict(wind_layer()["forces"][-1], forceType=kind, dragForceTimingType="ovr_layer",
                    dragForceLine=power, turbulenceLine=0., backwardTurbulenceProbability=0)
    return {**defaults, **fields}


DRAG = source("drag", [.2, 1., 1.])
GRAV = source("grav", [1., 0., 0.], dragForceTimingType="ovr_prt")
WIND = source("wind", [.1, 0., 0.], forceDirection=[.1, .1, .5])
GUST = source("wind", [0., 1., 1.], forceDirection=[.1, .1, .5], dragForceTimingType="ovr_prt",
              isVelocityTurbulence=True, windTurbulenceFrequency=2., backwardTurbulenceProbability=15,
              turbulenceLine=[2, [[1, .16, 0.], [1, .02, .04], [1, 0., 1.]]])


class OrderedForceTest(unittest.TestCase):
    def test_repeating_drag_requires_a_full_clear_and_no_survivors(self):
        from attachment_particle_rate import repeating_drag_rate
        from export_attachment_particles import _particle_segments
        layer = {"forces": [DRAG], "isLooped": False, "isSingle": False, "layerType": "particles",
                 "endTime": .5, "number": [2, [[1, 20., 0.], [1, 0., .5]]], "life": .5}
        force = {"mode": 1, "power": DRAG["dragForceLine"], "window": [0., 1.]}
        row = repeating_drag_rate(layer, 1., _particle_segments, [force])
        self.assertTrue(row["clearOnRestart"])
        self.assertNotIn("repeatCount", row)
        self.assertEqual(row["birthWindow"], [0., .5])
        for delta in ({"lifeVariation": .1}, {"forces": [DRAG, WIND]}, {"number": [0, "vehicle_speed", [], 1.]}):
            self.assertIsNone(repeating_drag_rate({**layer, **delta}, 1., _particle_segments, [force]))
        self.assertIsNone(repeating_drag_rate(layer, 1., _particle_segments, [dict(force, window=[0., .9])]))

    def test_zero_power_curved_gust_and_birth_velocity_are_independent(self):
        layer = {"number": 250., "endTime": .2, "life": 1.3, "lifeVariation": 1.5,
                 "velocity": [2, [[1, 1.4, 0.], [1, 1.2, .2]]], "velocityVariation": .8,
                 "forces": [GRAV, GUST, DRAG]}
        rows, stats = export(layer, duration=5., relaxed=False)
        self.assertEqual(stats, {"rendered": 1})
        row, = rows
        self.assertEqual(row["orderedWorldForces"], 1)
        self.assertEqual(row["birthSpeed"], [[0., 1.4], [.2, 1.2]])
        self.assertEqual((row["speed"], row["speedVariation"]), (1.4, .8))
        self.assertEqual(row["birthWindow"], [0., .2])
        self.assertEqual(row["repeatCount"], 1)
        self.assertEqual(row["countSegments"]["keys"], [[0., 250., 0., 0.]])
        self.assertEqual([f["mode"] for f in row["constantForces"]], [1, 2])
        wind, = row["frequencyWinds"]
        self.assertEqual(wind["direction"], [.1, .1, .5])
        self.assertEqual((wind["power"], wind["frequency"], wind["turbulence"]), (0., 0., 0.))
        self.assertEqual((wind["turbulenceFrequency"], wind["backward"]), (2., 15))
        self.assertTrue(wind["velocityTurbulence"])
        self.assertEqual([k[:2] for k in wind["turbulenceSegments"]["keys"]],
                         [[0., .16], [.04, .02], [1., 0.]])
        self.assertNotIn("turbulenceCurve", row)
        self.assertNotIn("wind", row)
        self.assertNotIn("winds", row)

    def test_stable_type_order_preserves_zero_frequency_wind_and_dying_tail(self):
        drag2 = source("drag", [.1, .2, .3])
        turbulent = dict(WIND, isVelocityTurbulence=True, turbulenceLine=.01)
        layer = {"life": 1., "lifeVariation": .5, "forces": [
            GRAV, WIND, DRAG, dict(WIND, forceIsActive=False), turbulent, drag2, GUST]}
        rows, stats = export(layer, duration=1., relaxed=False)
        self.assertEqual(stats, {"rendered": 1})
        row, = rows
        self.assertEqual(row["birthWindow"], [0., .5])
        self.assertEqual(row["duration"], 2.)
        self.assertEqual([f["power"] for f in row["constantForces"]],
                         [[.2, 1., 1.], [.1, .2, .3], [1., 0., 0.]])
        a, b, c = row["frequencyWinds"]
        self.assertEqual((a["frequency"], a["turbulence"], a["power"]), (0., 0., .1))
        self.assertEqual((b["turbulenceFrequency"], b["turbulence"]), (0., .01))
        self.assertIn("turbulenceSegments", c)

    def test_velocity_over_life_retains_signed_cubic_and_step_segments(self):
        curve = [2, [[2, 13., 0., -3., -39.], [0, -.25, .9], [1, 0., 1.]]]
        for start in (EffectStart(0., True, 1), EffectStart(0., False)):
            rows, stats = export({"forces": [DRAG, WIND], "number": 20., "velocityOverLife": curve},
                                 start=start, relaxed=False)
            self.assertEqual(stats, {"rendered": 1})
            row, = rows
            self.assertNotIn("velocityOverLife", row)
            self.assertEqual(row["velocitySegments"], {
                "keys": [[0., 13., -3., -39.], [.9, -.25, 0., 0.], [1., 0., 0., 0.]], "hold": [0, 1, 0]})
        row, = export({"forces": [DRAG, WIND], "velocityOverLife": [2, [[1, 12., 0.], [1, 2., 1.]]]})[0]
        self.assertEqual(row["velocityOverLife"], [[0., 12.], [1., 2.]])
        self.assertNotIn("velocitySegments", row)

    def test_only_one_independent_gravity_curve_can_follow_the_wind(self):
        power = [2, [[0, 0., 0.], [1, 12.9, .3]], [[1, 0., 0.]], [[1, 0., 0.]]]
        gravity = dict(GRAV, dragForceLine=power)
        gust = dict(WIND, dragForceLine=[0., 0., 0.], forceDirection=[0., 0., 0.], turbulenceLine=.1)
        layer = {"number": 150., "endTime": .1, "life": 1.1, "lifeVariation": .4,
                 "velocity": 3., "velocityOverLife": [2, [[2, 1.7, 0., 0., -12.7], [1, .07, .36]]],
                 "forces": [gravity, gust, DRAG]}
        rows, stats = export(layer, duration=100., relaxed=False)
        self.assertEqual(stats, {"rendered": 1})
        row, = rows
        drag, fall = row["constantForces"]
        self.assertEqual(drag["mode"], 1)
        self.assertEqual(fall, {"mode": 2, "power": [0., 0., 0.], "window": [0., 15.],
                                "gravitySegments": {"keys": [[0., 0., 0., 0.], [.3, 12.9, 0., 0.]],
                                                    "hold": [1, 0]}})
        self.assertEqual(row["velocitySegments"]["keys"][0], [0., 1.7, 0., -12.7])
        self.assertEqual(row["frequencyWinds"][0]["turbulence"], .1)
        for forces in ([gravity, GRAV], [gravity, gravity], [dict(gravity, dragForceTimingType="ovr_layer")],
                       [dict(gravity, dragForceLine=[*power[:3], [[1, 1., 0.]]])],
                       [dict(gravity, dragForceLine=[2, [[1, 1., 1.1]], *power[2:]])],
                       [dict(gravity, dragForceLine=[2, [[1, True, 0.]], *power[2:]])]):
            with self.subTest(forces=forces):
                self.assertEqual(export({"forces": [*forces, WIND, DRAG]}), ([], {"unsupported": 1}))
        rows, stats = export(layer, duration=100., prewarm=.1, relaxed=False)
        self.assertEqual((rows, stats), ([], {"unsupported": 1}))

    def test_only_a_short_cleared_window_can_reuse_an_unbounded_schedule(self):
        layer = {"number": 10., "life": .5, "endTime": .5, "forces": [WIND, GRAV]}
        start = EffectStart(0., False)
        rows, stats = export(layer, duration=1., start=start)
        self.assertEqual(stats, {"rendered": 1})
        row, = rows
        self.assertEqual(row["forceCycle"], 1.)
        self.assertEqual(row["birthWindow"], [0., .5])
        self.assertEqual(row["layerLoop"]["finish"], .5)
        self.assertNotIn("repeatCount", row)
        self.assertNotIn("birthSpeed", row)
        for changes, options in [
                ({"endTime": 1.}, {}), ({"life": .6}, {}), ({"startTime": .1}, {}),
                ({"velocity": [2, [[1, 1., 0.], [1, 2., .5]]]}, {}),
                ({}, {"prewarm": .1}), ({}, {"start": EffectStart(0., False, 2)}),
                ({}, {"start": EffectStart(0., True, 1, ((0., True), (.3, False)))})]:
            with self.subTest(changes=changes, options=options):
                rows, stats = export({**layer, **changes}, **{"duration": 1., "start": start, **options})
                self.assertEqual(stats, {"approximate_particle_forces": 1, "rendered": 1})
                self.assertNotIn("orderedWorldForces", rows[0])

    def test_ambiguous_or_partial_stack_preserves_previous_refusal_and_scalar_diagnostic(self):
        invalid = [
            [DRAG, GUST, GUST], [DRAG, WIND, source("pointgr", [1., 0., 0.])],
            [DRAG, *([WIND] * 5)],
            [dict(DRAG, startTime=.1), GUST], [DRAG, dict(GUST, endTime=.6)],
            [DRAG, dict(GUST, worldAlign=False)], [DRAG, dict(GUST, isGlobal=True)],
            [DRAG, dict(GUST, forceDirection=[0., False, 1.])],
            [DRAG, dict(GUST, dragForceInfinityRange=False)], [DRAG, dict(GUST, killParticles=True)],
            [DRAG, dict(GUST, isVelocityTurbulence=1)], [DRAG, dict(GUST, forceWindFreq=-1.)],
            [DRAG, dict(GUST, windTurbulenceFrequency=float("nan"))],
            [DRAG, dict(GUST, backwardTurbulenceProbability=101)],
            [DRAG, dict(GUST, dragForceTimingType="ovr_layer")],
            [DRAG, dict(GUST, forcePowerLine=[1.])],
        ]
        for line in ([2, [[1, 1., .1], [1, .5, .1]]], [2, [[1, 1., 1.1]]],
                     [2, [[2, 0., 0., -1., 1.], [1, 1., 1.]]], [2, [[1, 101., .2]]],
                     [2, [[1, 1., i / 16] for i in range(17)]], [0, "external", [], 1.]):
            invalid.append([DRAG, dict(GUST, turbulenceLine=line)])
        for forces in invalid:
            with self.subTest(forces=forces):
                self.assertEqual(export({"forces": forces}), ([], {"unsupported": 1}))
                rows, stats = export({"number": 5., "forces": forces})
                self.assertEqual(stats, {"rendered": 1, "approximate_particle_forces": 1})
                self.assertNotIn("orderedWorldForces", rows[0])
        self.assertEqual(export({"forces": [*([DRAG] * 5), WIND]}), ([], {"unsupported": 1}))

    def test_unrepresented_birth_inputs_do_not_disappear(self):
        for change in ({"velocity": [2, [[2, 1., 0., 1., 1.], [1, 2., .5]]]},
                       {"velocityVariation": [2, [[1, .1, 0.]]]},
                       {"velocityOverLife": [2, [[1, 1., .5], [1, .1, .5]]]},
                       {"velocityOverLife": [2, [[1, 1., i / 8] for i in range(9)]]},
                       {"velocityOverLife": [2, [[2, 1., 0., -4e6, 0.], [1, 0., 1.]]]},
                       {"velocityOverLife": [0, "external", [], 1.]},
                       {"velocity": [2, [[1, 1., .1]]]}, {"numberDistanceVariation": 1.},
                       {"number": [2, [[1, 20000., 0.]]]}, {"colorRandom": [0, "external", [], .5]}):
            with self.subTest(change=change):
                self.assertEqual(export({"forces": [DRAG, WIND], **change}), ([], {"unsupported": 1}))

    def test_relaxed_draw_after_sprite_rejection_never_claims_ordered_forces(self):
        layer = {"number": 30., "forces": [DRAG, GUST], "enableNoise": True,
                 "alphaOverLife": [2, [[0, 1., 0.], [1, 0., 1.]]]}
        self.assertEqual(export(layer, relaxed=False), ([], {"unsupported": 1}))
        rows, stats = export(layer)
        self.assertEqual(stats, {"rendered": 1, "approximate_sprite_layer": 1,
                                 "approximate_particle_forces": 1})
        self.assertFalse({"orderedWorldForces", "constantForces", "frequencyWinds", "countSegments"} & rows[0].keys())


if __name__ == "__main__":
    unittest.main()
