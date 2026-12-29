"""Full-frame rate flow is only exact for the supported timing and sampler pair."""
from pathlib import Path
import unittest
from unittest.mock import patch

from export_tank_glb import Glb
from export_attachment_particles import EffectStart, export_attachment_particles


def export(layer=None, effect=None, *, preview=EffectStart(0, False), gravity=None, frames=None, relaxed=False, emitter=None):
    source = {"emitter.position": [0, 0, 0], "emitter.scale": [1., 1., 1.]}
    component = {"comp.typename": "ParticleEffectComponent", "pe.effectDuration": 10000.,
                 "pe.repeatsCount": 0xffffffff, "pe.startFromTime": 5., "pe.clearOnRestart": True,
                 "pe.stopWhenEmpty": False, "pe.inheritScale": False, "pe.emitters": [source], **(effect or {})}
    owner = {"name": "test", "components": {"0": component}}
    force = {"forceType": "grav", "forceIsActive": True, "isGlobal": False, "worldAlign": True,
             "dragForceInfinityRange": True, "killParticles": False, "dragForceTimingType": "ovr_layer",
             "dragForceLine": [-.05, 0., 0.], "startTime": 0., "endTime": 15., **(gravity or {})}
    row = {"layerType": "particles", "isSingle": False, "isLooped": False, "activeLODS": [True] * 4,
           "startTime": 0., "endTime": 100000., "number": 30., "inheritPosition": True,
           "particleOrientation": 1, "blending": 1, "size3d": [.3, .3, 0.], "life": 1., "lifeVariation": .5,
           "spritePath": "color", "spriteSampler": 0x201155, "enableFlow": True, "flowmapPath": "flow",
           "flowmapSampler": 0x201150, "flowSpeed": .1, "flowOffset": 1.5, "forces": [force],
           "enableFog": True, "softParticles": True, "depthDifferenceSlope": 99., **(layer or {})}
    emitter = {"type": 1, "size": [.5, .35, .05], "shockwaveMode": 1, "layers": [row], **(emitter or {})}
    glb = Glb()

    def atlas(_, path):
        return path.encode(), (frames or {}).get(path, [[0, 0, 1, 1, 0, 0, 1, 1]])

    with (patch("export_attachment_particles._emitter", return_value=emitter),
          patch("export_attachment_particles._atlas", side_effect=atlas)):
        rows, _, stats = export_attachment_particles(
            {"#hierarchy": [owner]}, Path("test.sc2.dvpl"), glb, Path("."),
            effect_starts={id(owner): preview}, allow_legacy_approximation=relaxed)
    return rows, stats, glb


class AttachmentRateFlowTest(unittest.TestCase):
    def test_full_lifetime_active_gravity_and_independent_samplers(self):
        for blend, rate, offset in ((1, 30., 1.5), (3, 15., .6)):
            rows, stats, glb = export({"blending": blend, "number": rate, "flowOffset": offset})
            self.assertEqual(stats, {"rendered": 1})
            row, = rows
            self.assertEqual(row["flow"], {"texture": 1, "speed": .1, "strength": offset})
            self.assertEqual((row["texture"], row["count"], row["prewarm"]), (0, rate, 5.))
            self.assertTrue(row["clearOnRestart"] and row["environmentFog"])
            self.assertEqual((row["softDepthSlope"], row["birthWindow"]), (99., [0., 10000.]))
            self.assertEqual(row["constantForces"], [{"mode": 2, "power": [-.05, 0., 0.], "window": [0., 10000.]}])
            for texture, wrap in zip(glb.textures, (33071, 10497), strict=True):
                self.assertEqual(glb.samplers[texture["sampler"]],
                                 {"wrapS": wrap, "wrapT": wrap, "magFilter": 9729, "minFilter": 9729})

    def test_distinct_clocks_materials_and_forces_do_not_inherit_this_path(self):
        cases = [{"layer": {key: value}} for key, value in (
            ("enableNoise", True), ("flowSpeedOverLife", 1.), ("flowOffsetVariation", .1),
            ("alphaErosionOverLife", 0.), ("flowSpeed", float("inf")), ("flowOffset", False), ("enableFlowAnimation", True),
            ("spriteSampler", 0x201150), ("flowmapSampler", 0x201155), ("alphaErosionOverLife", .2),
            ("number", 18.), ("number", 2.5), ("numberVariation", 1.), ("endTime", 100.),
            ("velocity", [2, [[1, 0., 0.], [1, 1., 1.]]]), ("velocityOverLife", 0.),
            ("startTime", 1.), ("life", 5.), ("forces", []), ("velocityVariation", .1))]
        cases.extend({"effect": {key: value}} for key, value in (
            ("pe.startFromTime", 0.), ("pe.startFromTime", 5.01), ("pe.repeatsCount", 1),
            ("pe.inheritScale", True), ("pe.stopWhenEmpty", True), ("pe.clearOnRestart", False)))
        cases.extend({"gravity": {key: value}} for key, value in (
            ("forceType", "drag"), ("forcePowerLine", [2]), ("dragForceTimingType", "ovr_prt"),
            ("dragForceInfinityRange", False), ("worldAlign", False), ("forceIsActive", False),
            ("dragForceLine", [1., 0., 1.])))
        cases.extend({"frames": {key: [[0., 0., 1., 1., .1, 0., .9, 1.]]}} for key in ("color", "flow"))
        cases.append({"preview": EffectStart(0., True)})
        for case in cases:
            with self.subTest(case=case):
                rows, stats, _ = export(**case)
                self.assertFalse(rows)
                self.assertTrue(stats.get("unsupported"))

    def test_dynamic_emission_and_birth_colors_cannot_be_sampled_at_zero(self):
        line = [2, [[1, 0., 0.], [1, 90., 1.]]]
        for key in ("emissionRange", "emissionAngle", "emissionAngleVariation"):
            with self.subTest(key=key):
                self.assertEqual(export({"velocity": 2.}, emitter={key: line})[:2], ([], {"unsupported": 1}))
        for packed in (0, 0xffffffff):
            for case in ({"layer": {"colorRandom": packed}}, {"emitter": {"colorOverLife": packed}}):
                with self.subTest(case=case):
                    self.assertEqual(export(**case)[:2], ([], {"unsupported": 1}))
                    rows, stats, _ = export(**case, relaxed=True)
                    self.assertTrue(stats["approximate_sprite_layer"])
                    self.assertNotIn("flow", rows[0])

    def test_color_alpha_follows_its_own_keys_unless_opacity_is_explicit(self):
        rgb = [[[1, 1., 0.]] for _ in range(3)]
        for start, end in ((0., 0.), (1., 1.), (0., 1.)):
            color = [2, *rgb, [[1, start, 0.], [1, end, 1.]]]
            row = export({"colorOverLife": color})[0][0]
            self.assertEqual([k[1] for k in row["alphaSegments"]["keys"]], [start, end])
            self.assertEqual(row["alpha"], 1.)
            row = export({"colorOverLife": color, "alphaOverLife": .5})[0][0]
            self.assertNotIn("alphaSegments", row)
            self.assertEqual(row["alphaOverLife"], [[0., .5]])
        self.assertEqual(export({"colorOverLife": 0})[0][0]["alpha"], 0.)
        curve = [2, [[2, 0., 0., 1., 2.], [1, 1., 1.]]]
        row = export({"colorOverLife": 0, "alphaOverLife": curve})[0][0]
        self.assertEqual(row["alpha"], 1.)
        self.assertEqual(row["alphaSegments"]["keys"][0], [0., 0., 1., 2.])
        for color in ([2, *rgb, []], [2, [[2, 1., 0., 1., 2.]], *rgb]):
            self.assertEqual(export({"colorOverLife": color})[:2], ([], {"unsupported": 1}))

    def test_sampler_bitfields_require_actual_integers(self):
        for key, bits in (("spriteSampler", 0x201155), ("flowmapSampler", 0x201150)):
            for value in (float(bits), True, None, "invalid"):
                with self.subTest(key=key, value=value):
                    self.assertEqual(export({key: value})[:2], ([], {"unsupported": 1}))
                    rows, stats, _ = export({key: value}, relaxed=True)
                    self.assertEqual(stats["approximate_sprite_layer"], 1)
                    self.assertNotIn("flow", rows[0])

    def test_legacy_approximation_cannot_claim_flow(self):
        rows, stats, _ = export({"usePerspectiveMapping": True}, relaxed=True)
        self.assertEqual(stats["approximate_sprite_layer"], 1)
        self.assertNotIn("flow", rows[0])
        self.assertNotIn("clearOnRestart", rows[0])
