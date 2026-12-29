"""A paired scrolling noise atlas must never silently replace a different rate material."""
import unittest

from test_attachment_rate_flow import EffectStart, export


def atlas(n=8):
    return [[i / n, 0., 1. / n, 1., 0., 0., 1., 1.] for i in range(n)]


def emit(layer=None, emitter=None, effect=None, drag=None, frames=None, **options):
    source = {"enableFlow": False, "enableNoise": True, "enableNoiseScroll": True, "noisePath": "noise",
              "noiseSampler": 0x201150, "noiseScale": .003, "noiseUScrollSpeed": 0., "noiseVScrollSpeed": .1,
              "randomFrameOnStart": True, "frameOverLifeEnabled": False, "frameOverLifeFPS": 32.,
              "loopSpriteAnimation": False, "number": 13., "life": 1.5, "lifeVariation": 1.,
              "colorOverLife": 255, "velocity": .1, "velocityVariation": .2, "pivotPoint3d": [0., .6, 0.],
              "spin3d": [0., 0., 5.], "spinVariation3d": [0., 0., 15.], "randomSpinDirection": True,
              "spinOverLife3d": [2, [[1, 4.5, 0.], [1, 0., 1.]], [[1, -.25, 0.]], [[1, .375, 0.]]],
              "alphaErosionOverLife": [2, [[2, 1.2, 0., -3., -.25], [1, 0., 1.]]]}
    shape = {"type": 2, "radius": 0., "innerRadius": 0., "emissionVector": [0., 0., 0.]}
    force = {"forceType": "drag", "dragForceLine": [1., 1., 1.]}
    return export({**source, **(layer or {})}, {"pe.effectDuration": 1000., **(effect or {})},
                  emitter={**shape, **(emitter or {})}, gravity={**force, **(drag or {})},
                  frames={"color": atlas(), "noise": atlas(), **(frames or {})}, **options)


class AttachmentRateNoiseTest(unittest.TestCase):
    def test_random_frames_preserve_source_erosion_and_constant_world_drag(self):
        rows, stats, glb = emit()
        self.assertEqual(stats, {"rendered": 1})
        row, = rows
        self.assertEqual(row["noise"], {
            "texture": 1, "scale": .003, "scroll": [0., .1],
            "erosion": {"keys": [[0., 1.2, -3., -.25], [1., 0., 0., 0.]], "hold": [0, 0]}})
        self.assertEqual((row["texture"], row["frames"], row["frameFPS"]), (0, atlas(), 0.))
        self.assertTrue(row["randomFrameOnStart"] and not row["blendFrames"])
        self.assertEqual(row["constantForces"], [{"mode": 1, "power": [1., 1., 1.], "window": [0., 1000.]}])
        self.assertEqual((row["prewarm"], row["birthWindow"], row["count"]), (5., [0., 1000.], 13.))
        self.assertEqual((row["spinOverLife"], row["pivot"]), ([[0., .375]], [0., .6]))
        self.assertTrue(row["clearOnRestart"] and row["environmentFog"] and row["randomSpinDirection"])
        self.assertEqual((row["speed"], row["speedVariation"], row["shape"]), (0., 0., "disc"))
        self.assertEqual((row["alpha"], row["alphaOverLife"]), (1., [[0., 1.]]))
        self.assertNotIn("flow", row)
        self.assertNotIn("alphaSegments", row)
        self.assertEqual([glb.samplers[t["sampler"]]["wrapS"] for t in glb.textures], [33071, 10497])

    def test_stationary_spin_and_equal_width_frames(self):
        for n in (1, 3, 64):
            rows, stats, _ = emit({"spinOverLife3d": None, "number": 30.,
                                   "alphaErosionOverLife": [2, [[0, .6, 0.], [1, .1, .8]]]},
                                  frames={"color": atlas(n), "noise": atlas(n)})
            self.assertEqual(stats, {"rendered": 1})
            self.assertEqual(rows[0]["noise"]["erosion"]["hold"], [1, 0])
            self.assertEqual(rows[0]["frames"], atlas(n))

    def test_decline_unproven_samplers_clocks_and_property_lines(self):
        animated = [2, [[1, 0., 0.], [1, 1., 1.]]]
        cases = [{"layer": {key: value}} for key, value in (
            ("alphaErosionAcceleration", 0.), ("alphaErosionOverLife", None), ("alphaErosionOverLife", True),
            ("alphaErosionOverLife", [2, [[1, 1., .1]]]), ("alphaErosionOverLife", [2, [[2, 1., 0., .5]]]),
            ("alphaErosionOverLife", [2, [[1, 1., 0.], [1, 0., 2.]]]), ("alphaOverLife", 1.),
            ("noiseScale", float("nan")), ("noiseScaleVariation", 0.), ("noiseScaleOverLife", animated),
            ("noiseVScrollSpeed", animated), ("noiseUScrollSpeedVariation", .1),
            ("noiseVScrollSpeedOverLife", 1.), ("enableNoiseScroll", False), ("noiseSampler", 0x201155),
            ("spriteSampler", 0x201150), ("noisePath", None), ("enableFlow", True), ("enableMask", True),
            ("frameOverLifeEnabled", True), ("randomFrameOnStart", False), ("enableFrameBlend", True),
            ("autoFPS", True), ("blending", 3), ("colorOverLife", 0), ("colorRandom", 0),
            ("colorOverLife", [2, *([animated[1]] * 4)]), ("velocity", animated), ("velocityVariation", animated),
            ("spinOverLife3d", [2, [], [], animated[1]]), ("number", 31.), ("number", 1.5),
            ("numberVariation", 1.), ("life", 5.), ("startTime", .25), ("endTime", 999.))]
        cases.extend({"emitter": {key: value}} for key, value in (
            ("radius", .1), ("innerRadius", .1), ("type", 1), ("shockwaveMode", 0),
            ("emissionVector", [0., 0., 1.]), ("emissionVelocityVector", [0., 0., 0.]),
            ("emissionRange", animated), ("emissionAngle", animated), ("colorOverLife", 0)))
        cases.extend({"effect": {key: value}} for key, value in (
            ("pe.startFromTime", 2.), ("pe.startFromTime", 3.5), ("pe.effectDuration", 4.),
            ("pe.effectDuration", 1000.5), ("pe.clearOnRestart", False), ("pe.stopWhenEmpty", True)))
        cases.extend({"drag": {key: value}} for key, value in (
            ("forceType", "grav"), ("worldAlign", False), ("forcePowerLine", [2]),
            ("dragForceLine", [0., 0., 0.]), ("dragForceTimingType", "ovr_prt"), ("forceIsActive", False)))
        trimmed = atlas()
        trimmed[3][6] = .75
        cases.extend([{"frames": {"color": frames, "noise": frames}} for frames in (trimmed, atlas(65))])
        cases.extend([{"frames": {"noise": atlas(4)}}, {"preview": EffectStart(0., True)}])
        for case in cases:
            with self.subTest(case=case):
                rows, stats, _ = emit(**case)
                self.assertFalse(rows)
                self.assertTrue(stats.get("unsupported"))

    def test_legacy_approximation_cannot_claim_noise(self):
        rows, stats, _ = emit({"noiseScaleVariation": .2, "pivotPoint3d": [0., 0., 0.]}, relaxed=True)
        self.assertEqual(stats["approximate_sprite_layer"], 1)
        self.assertNotIn("noise", rows[0])
        self.assertNotIn("clearOnRestart", rows[0])
