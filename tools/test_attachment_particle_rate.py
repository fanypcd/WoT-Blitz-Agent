"""Check that animated birth rates cannot silently become static maxima."""

from pathlib import Path
import unittest
from unittest.mock import patch

from export_tank_glb import Glb  # Initialize the SC2 tool path for standalone test execution.
from attachment_particle_rate import steady_wind
from export_attachment_particles import EffectStart, export_attachment_particles


def export(layer, *, start=EffectStart(.25, True), prewarm=0., duration=2., relaxed=True, clear=True):
    effect = {"comp.typename": "ParticleEffectComponent", "pe.effectDuration": duration,
              "pe.repeatsCount": 0xffffffff, "pe.startFromTime": prewarm, "pe.clearOnRestart": clear, "pe.stopWhenEmpty": False,
              "pe.emitters": [{"emitter.position": [0, 0, 0]}]}
    owner = {"name": "emitter", "components": {"0": effect}}
    defaults = {
        "activeLODS": [True] * 4, "spritePath": "sprite", "layerType": "particles",
        "isSingle": False, "isLooped": False, "endTime": .5, "inheritPosition": True,
        "particleOrientation": 1, "blending": 1, "size3d": [1, 1, 1], "life": .2,
        "number": [2, [[1, 12., 0.], [1, 6., .5]]],
    }
    emitter = {"type": 0, "shockwaveMode": 0, "layers": [{**defaults, **layer}]}
    frames = [[0, 0, 1, 1, 0, 0, 1, 1]]
    with (patch("export_attachment_particles._emitter", return_value=emitter),
          patch("export_attachment_particles._atlas", return_value=(b"pixels", frames))):
        rows, _, stats = export_attachment_particles(
            {"#hierarchy": [owner]}, Path("effect.sc2.dvpl"), Glb(), Path("."),
            effect_starts={id(owner): start}, allow_legacy_approximation=relaxed)
    return rows, stats


def wind_layer():
    wind = {"forceType": "wind", "forceIsActive": True, "isGlobal": False, "worldAlign": True,
            "dragForceInfinityRange": True, "killParticles": False, "forceWindFreq": 0., "forceWindBias": 0.,
            "forceDirection": [0., 1., 0.], "dragForceLine": [1., 0., 0.], "startTime": 0., "endTime": 15.,
            "turbulenceLine": 3., "windTurbulenceFrequency": 0., "isVelocityTurbulence": False}
    return {"endTime": 3., "number": 3., "life": 1., "lifeVariation": 1.5, "velocity": 7.,
            "sizeOverLife3ds": [.45, .7, 0.], "pivotPoint3d": [0., .25, 0.],
            "colorRandom": [2, *([[1, v, 0.]] for v in (.4, .6, 1., .8))], "alphaOverLife": 1.,
            "forces": [{"forceIsActive": False, "forceType": "drag"}, wind]}


class AttachmentParticleRateTest(unittest.TestCase):
    def test_keep_both_slopes_and_signed_control_points(self):
        rows, stats = export({
            "number": [2, [[2, 7., 0., -96., 0.], [1, 0., .5]]],
            "numberVariation": [2, [[2, 3., 0., -30., -24.], [1, 0., .5]]],
        })
        self.assertEqual(stats, {"rendered": 1})
        row, = rows
        self.assertEqual(row["countSegments"]["keys"][0], [0., 7., -96., 0.])
        self.assertEqual(row["countVariationSegments"]["keys"][0], [0., 3., -30., -24.])
        self.assertEqual([row["count"], row["countVariation"]], [9., 4.])
        self.assertEqual(row["birthWindow"], [0., .5])
        self.assertEqual(row["repeatCount"], 1)
        self.assertEqual(row["offset"], .25)
        self.assertNotIn("spawnWindow", row)
        self.assertNotIn("mapSingleCycle", row)

    def test_constant_peer_and_legacy_scalar(self):
        row = export({}, start=EffectStart(0, True, 1))[0][0]
        self.assertEqual(row["countSegments"]["keys"][0], [0., 12., -12., -12.])
        self.assertEqual(row["countVariationSegments"], {"keys": [[0., 0., 0., 0.]], "hold": [0]})
        row = export({"number": 12., "numberVariation": [2, [[0, 2, 0], [1, 0, .3]]]})[0][0]
        self.assertEqual(row["countSegments"]["keys"], [[0., 12., 0., 0.]])
        self.assertEqual(row["countVariationSegments"]["hold"], [1, 0])
        self.assertNotIn("countSegments", export({"number": 12.})[0][0])

    def test_scoped_curve_preserves_the_entire_active_force_stack(self):
        wind = wind_layer()["forces"][-1]
        drag = {**wind, "forceType": "drag", "dragForceLine": [.1, .1, .1], "turbulenceLine": 0.}
        gravity = {**drag, "forceType": "grav", "dragForceLine": [1., 0., 0.]}
        start = EffectStart(0., True, 1)
        for sibling in (wind, {**wind, "forceType": "pointgr"}):
            for relaxed in (True, False):
                result = export({"forces": [drag, sibling, gravity]}, start=start, relaxed=relaxed)
                self.assertEqual(result, ([], {"unsupported": 1}))
        rows, stats = export({"forces": [drag, {**wind, "forceIsActive": False}, gravity]}, start=start)
        self.assertEqual(stats, {"rendered": 1})
        self.assertEqual([force["mode"] for force in rows[0]["constantForces"]], [1, 2])

    def test_scalar_legacy_layer_retains_draws_but_accounts_for_a_dropped_wind_once(self):
        wind = wind_layer()["forces"][-1]
        drag = {**wind, "forceType": "drag", "dragForceLine": [.1, .1, .1], "turbulenceLine": 0.}
        rows, stats = export({"number": 5., "forces": [drag, wind, wind]})
        self.assertEqual(stats, {"rendered": 1, "approximate_particle_forces": 1})
        self.assertEqual(rows[0]["constantForces"], [{"mode": 1, "power": [.1, .1, .1], "window": [0., 15.]}])
        self.assertEqual(export({"number": 5., "forces": [drag, {**wind, "forceIsActive": False}]})[1],
                         {"rendered": 1})

    def test_full_wind_window_cannot_clear_previous_births_by_repeating_only_the_force_clock(self):
        for duration, life, prewarm in [(1., 2., 0.), (1000., 1., 0.), (1000., 1., 15.)]:
            layer = {**wind_layer(), "endTime": duration, "life": life, "lifeVariation": 0.}
            with self.subTest(duration=duration, prewarm=prewarm):
                result = export(layer, start=EffectStart(0., False), prewarm=prewarm, duration=duration, relaxed=False)
                self.assertEqual(result, ([], {"unsupported": 1}))

    def test_legacy_constant_wind_cannot_lose_stop_or_restart(self):
        plain = dict(wind_layer()["forces"][-1], turbulenceLine=0., forceWindBias=1.)
        start = EffectStart(0., False)
        for end, forces in ((1., [plain]), (.5, [plain]), (.5, [plain, plain])):
            layer = {"number": 3., "life": 2., "endTime": end, "forces": forces}
            with self.subTest(end=end, winds=len(forces)):
                self.assertEqual(export(layer, duration=1., start=start, relaxed=False),
                                 ([], {"unsupported": 1}))
                rows, stats = export(layer, duration=1., start=start)
                self.assertEqual(stats, {"rendered": 1, "approximate_wind_window": 1})
                self.assertEqual(len(rows), 1)
        # A legitimate finite legacy window already has both cutoff and reset.
        layer = {"number": 3., "life": 2., "endTime": .5, "forces": [plain]}
        rows, stats = export(layer, duration=3., start=start, relaxed=False)
        self.assertEqual(stats, {"rendered": 1})
        row, = rows
        self.assertEqual(row["spawnWindow"], [0., .5])
        self.assertTrue(row["clearOnRestart"])
        # A one-shot effect has a separate lifetime. It is never a loop.
        rows, stats = export(layer, duration=1., start=EffectStart(0., True, 1), relaxed=False)
        self.assertEqual(stats, {"rendered": 1})
        self.assertEqual(rows[0]["repeatCount"], 1)

    def test_short_wind_keeps_constant_size_pivot_and_seeded_color(self):
        wind = wind_layer()
        rows, stats = export(wind, start=EffectStart(0., False), duration=1000.)
        self.assertEqual(stats, {"rendered": 1})
        entry, = rows
        self.assertEqual(entry["sizeOverLife"], [[0., .45]])
        self.assertEqual(entry["sizeOverLifeY"], [[0., .7]])
        self.assertEqual(entry["pivot"], [0., .25])
        self.assertEqual(entry["birthTint"][0], [[0., .4]])
        self.assertEqual(entry["birthTint"][3], [[0., 1.]])
        self.assertEqual(entry["forceCycle"], entry["duration"])
        self.assertEqual(entry["frequencyWinds"][0]["turbulence"], 3.)
        self.assertEqual(entry["birthWindow"], [0., 3.])
        row = export({"colorRandom": wind["colorRandom"]})[0][0]
        self.assertEqual(row["birthTint"][3], [[0., .8]])

    def test_short_wind_window_ends_at_the_last_emission_tick(self):
        start = EffectStart(0., False)
        layer = {**wind_layer(), "endTime": 3.}
        for count in (3., 150.):
            rows, stats = export({**layer, "number": count}, start=start, duration=1000.)
            row, = rows
            self.assertEqual(stats, {"rendered": 1})
            self.assertEqual(row["layerLoop"], {"finish": 3., "gap": 0., "gapVariation": 0., "activeVariation": 0.})
            self.assertEqual(row["birthWindow"], [0., 3.])
            self.assertEqual(row["forceCycle"], 1000.)
            self.assertNotIn("repeatCount", row)
        for duration, prewarm, count in [(1000., .5, 3.), (4., 0., 3.), (1025., 0., 3.), (1000., 0., 2731.)]:
            self.assertEqual(export({**layer, "number": count}, start=start, duration=duration,
                                    prewarm=prewarm, relaxed=False), ([], {"unsupported": 1}))

    def test_velocity_turbulence_preserves_zero_power_and_stretch(self):
        layer = wind_layer()
        layer["forces"][-1].update(dragForceLine=[0., 0., 0.], forceDirection=[0., 0., 0.],
                                    windTurbulenceFrequency=.1, turbulenceLine=.5, isVelocityTurbulence=True)
        layer.update(isLong=True, particleOrientation=0, scaleVelocityBase=1., scaleVelocityFactor=.15)
        del layer["sizeOverLife3ds"]
        entry = export(layer, start=EffectStart(0., False), duration=1000.)[0][0]
        self.assertEqual(entry["stretchVelocity"], [1., .15])
        self.assertEqual(entry["frequencyWinds"][0]["power"], 0.)
        self.assertTrue(entry["frequencyWinds"][0]["velocityTurbulence"])

    def test_reject_unrepresented_sibling_forces_and_excess_wind_lifetime(self):
        layer = wind_layer()
        for changes in ({"forces": [*layer["forces"], {"forceType": "pointgr", "forceIsActive": True}]},
                        {"forces": [{**layer["forces"][-1], "isGlobal": True}]},
                        {"forces": [layer["forces"][-1]] * 5}, {"life": 6.1}, {"endTime": 1001.},
                        {"colorRandom": [0, "external", [], 1.]}, {"sizeOverLife3ds": [1, 1, 1]}):
            with self.subTest(change=changes):
                rows, stats = export({**layer, **changes}, start=EffectStart(0., False),
                                     duration=1000., relaxed=False)
                self.assertEqual((rows, stats), ([], {"unsupported": 1}))

    def test_malformed_steady_winds_are_not_partial_exports_of_unknown_inputs(self):
        layer = {**wind_layer(), "isSingle": False, "isLooped": False, "layerType": "particles", "endTime": 3.}
        self.assertIsNotNone(steady_wind(layer, 1000., 0.))
        for invalid in (None, False, "1", [2, []], float("nan"), float("inf"), -1):
            for key in ("number", "life", "lifeVariation", "startTime", "endTime"):
                with self.subTest(key=key, invalid=invalid):
                    self.assertIsNone(steady_wind({**layer, key: invalid}, 1000., 0.))
            self.assertIsNone(steady_wind(layer, invalid, 0.))
            self.assertIsNone(steady_wind(layer, 1000., invalid))
        del layer["life"]
        self.assertIsNone(steady_wind(layer, 1000., 0.))
        for forces in ([None], {"bad": True}, [1, 2], ["wind"]):
            self.assertEqual(export({"forces": forces}, relaxed=False), ([], {"unsupported": 1}))

    def test_reject_unresolved_inputs_and_unsafe_windows_even_in_legacy_mode(self):
        for changes in ({"number": [0, "vehicle_speed", [], 1.]},
                        {"numberVariation": [0, "vehicle_speed", [], 2.]},
                        {"numberVariation": -1.}, {"number": [2, [[3, 1, 0, 2, 1]]]},
                        {"number": [2, [[1, 1, 0], [1, 2, 0]]]},
                        {"number": [2, [[1, True, 0]]]}, {"number": [2, [[1, 5, float("nan")]]]},
                        {"number": [2, [[2, 1, 0, 1e6, 0], [1, 2, 1]]]},
                        {"endTime": 4.}, {"startTime": .1}, {"isLooped": True},
                        {"numberDistanceVariation": 1.}, {"enableNoise": True}):
            with self.subTest(layer=changes):
                self.assertEqual(export(changes), ([], {"unsupported": 1}))
        for options in ({"prewarm": .1}, {"start": EffectStart(0., False)},
                        {"start": EffectStart(0., False, 2)}):
            with self.subTest(options=options):
                self.assertEqual(export({}, **options), ([], {"unsupported": 1}))


if __name__ == "__main__":
    unittest.main()
