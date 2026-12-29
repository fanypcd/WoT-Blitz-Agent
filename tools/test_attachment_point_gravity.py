"""Point attractors keep their native clock and report absent per-battle inputs."""
import math
import unittest

from attachment_point_gravity import _static_leaf
from export_attachment_particles import EffectStart
from test_attachment_rate_flow import export


def attract(*, layer=None, emitter=None, effect=None, force=None, frames=None, **options):
    point = {"forceType": "pointgr", "killParticles": True, "pointGravityUseRandomPointsOnSphere": True,
             "pointGravityRadius": .5, "dragForcePosition": [0., 1.5, .6], "dragForceLine": [.4] * 3}
    source = {"enableFlow": False, "softParticles": False, "inheritChangesScale": False,
              "inheritChangesRotation": True, "autoFPS": False, "frameOverLifeEnabled": True,
              "frameOverLifeFPS": 20., "enableFrameBlend": True, "loopSpriteAnimation": True,
              "randomFrameOnStart": False, "number": 70., "life": .6, "lifeVariation": 1.2,
              "angle3d": [0., 0., 100.], "angleVariation3d": [0., 0., 100.],
              "spin3d": [0., 0., 15.], "spinVariation3d": [0., 0., 25.], "randomSpinDirection": True,
              "velocity": 5., "velocityVariation": 5., "colorOverLife": 0xffffffff, "blending": 3}
    return export({**source, **(layer or {})}, {"pe.startFromTime": 2., **(effect or {})},
                  emitter={"shockwaveMode": 0, "emissionRange": 0., "emissionVector": [0.] * 3, **(emitter or {})},
                  gravity={**point, **(force or {})}, frames=frames, **options)


class AttachmentPointGravityTest(unittest.TestCase):
    def test_constant_point_force_with_scattered_frames_and_coincident_opacity_keys(self):
        frames = [[.5, .25, .125, .25, 0., 0., 1., 1.], [.125, .5, .125, .25, 0., 0., 1., 1.]]
        alpha = [2, [[0, 1., 0.], [0, 1., .5], [0, .4, .5], [1, .2, 1.]]]
        colors = [2, [[1, 1., 0.]], [[1, .6, 0.], [1, .3, .9]], [[1, .2, 0.]], [[1, 1., 0.]]]
        rows, stats, glb = attract(layer={"colorOverLife": colors, "alphaOverLife": alpha},
                                   frames={"color": frames}, relaxed=True)
        self.assertEqual(stats, {"rendered": 1, "requires_point_gravity_inputs": 1})
        row, = rows
        self.assertEqual(row["pointGravity"], {
            "center": [0., 1.5, .6], "radius": .5, "power": [.4] * 3, "powerVariation": [0.] * 3,
            "spin": [0., 0., math.radians(15)], "spinVariation": [0., 0., math.radians(25)]})
        self.assertEqual((row["shape"], row["count"], row["prewarm"]), ("rect", 70, 2.))
        self.assertEqual((row["speed"], row["speedVariation"], row["spin"], row["spinVariation"]), (0.,) * 4)
        self.assertEqual(row["colorOverLife"][1], [[0., .6], [.9, .3]])
        self.assertEqual(row["alphaSegments"]["hold"], [1, 1, 1, 0])
        self.assertEqual(row["alphaSegments"]["keys"][2][:2], [.5, .4])
        self.assertEqual((row["blend"], row["frameFPS"], row["frames"]), ("additive", 20., frames))
        self.assertTrue(row["clearOnRestart"] and row["randomSpinDirection"] and row["environmentFog"])
        self.assertTrue(row["loopFrames"] and row["blendFrames"])
        self.assertEqual(row["birthWindow"], [0., 10000.])
        self.assertFalse({"constantForces", "spinOverLife", "animSpeedOverLife"}.intersection(row))
        self.assertEqual(glb.samplers[glb.textures[row["texture"]]["sampler"]],
                         {"wrapS": 33071, "wrapT": 33071, "magFilter": 9729, "minFilter": 9729})

    def test_signed_three_axis_spread_and_triaxial_spin_retain_the_authored_clock(self):
        frames = [[i / 16, 0., 1 / 16, 1., 0., 0., 1., 1.] for i in range(15)]
        line = [2, [[1, .65, 0.]], [[1, .6, 0.]], [[1, .65, 0.]], 3., 3., 5.]
        layer = {"spin3d": [15., 25., 35.], "spinVariation3d": [35., 25., 25.], "blending": 1,
                 "life": 1., "lifeVariation": 1.5, "frameOverLifeFPS": 1.,
                 "loopSpriteAnimation": False, "enableFrameBlend": False,
                 "animSpeedOverLife": [2, [[2, 3.6, 0., 0., 40.], [1, 18.8, 1.]]]}
        rows, stats, _ = attract(layer=layer, force={"dragForceLine": line}, frames={"color": frames})
        self.assertEqual(stats, {"rendered": 1, "requires_point_gravity_inputs": 1})
        row, = rows
        point = row["pointGravity"]
        self.assertEqual(point["power"], [.65, .6, .65])
        self.assertEqual(point["powerVariation"], [3., 3., 5.])
        self.assertEqual(point["spin"], list(map(math.radians, [15., 25., 35.])))
        self.assertEqual(point["spinVariation"], list(map(math.radians, [35., 25., 25.])))
        self.assertEqual(point["animation"], {"keys": [[0., 3.6, 0., 40.], [1., 18.8, 0., 0.]], "hold": [0, 0]})
        self.assertNotIn("animSpeedOverLife", row)
        self.assertEqual((row["spin"], row["spinVariation"]), (0., 0.))
        self.assertEqual(row["rotation"], math.radians(100))
        self.assertEqual((row["frames"], row["loopFrames"], row["blendFrames"]), (frames, False, False))
        self.assertEqual((row["prewarm"], row["life"] + row["lifeVariation"]), (2., 2.5))

    def test_step_opacity_replaces_packed_alpha_and_handles_duplicate_times(self):
        row, = attract(layer={"colorOverLife": 0, "alphaOverLife": [2, [[0, 1., 0.], [1, .5, 1.]]]})[0]
        self.assertEqual(row["alpha"], 1.)
        self.assertEqual(row["alphaSegments"]["hold"], [1, 0])
        row, = attract(layer={"colorOverLife": 0})[0]
        self.assertEqual(row["alpha"], 0.)

    def test_only_static_ancestry_and_identity_emitter_are_accepted(self):
        child = {"name": "arbitrary", "components": {"e": {"comp.typename": "ParticleEffectComponent"}}}
        parent = {"name": "root", "#hierarchy": [child, {"name": "other"}]}
        scene = {"#hierarchy": [parent]}
        instance = {"emitter.position": [0.] * 3, "emitter.scale": [1.] * 3}
        self.assertTrue(_static_leaf(scene, child, instance))
        for component in ("MotionComponent", "StateSwitcherComponent", "SkeletonJointBindingComponent"):
            parent["components"] = {"0": {"comp.typename": component}}
            self.assertFalse(_static_leaf(scene, child, instance))
        parent["components"] = {"0": {"comp.typename": "TransformComponent", "tc.localScale": [1., 2., 1.]}}
        self.assertFalse(_static_leaf(scene, child, instance))
        del parent["components"]
        for key, value in (("scale", [1., 2., 1.]), ("position", [0., .001, 0.]),
                           ("rotation", [0., 0., .1, 1.]), ("rotation", [0., 0., 0., True])):
            self.assertFalse(_static_leaf(scene, child, {**instance, "emitter." + key: value}))

    def test_bounds_on_world_values_and_animation_controls(self):
        for key, value in (("dragForceLine", [1e6 + 1, 1., 1.]), ("pointGravityRadius", 1e6 + 1),
                           ("dragForcePosition", [0., 0., -1e6 - 1])):
            self.assertEqual(attract(force={key: value})[:2], ([], {"unsupported": 1}))
        for key, value in (("spinVariation3d", [-1., 0., 0.]), ("spin3d", [0., 0., math.degrees(1e6 + 1)]),
                           ("spin3d", [math.degrees(1e6), 0., 0.]),
                           ("frameOverLifeFPS", 61.), ("frameOverLifeFPS", 0.),
                           ("sizeOverLife3ds", [2, [[2, 1., 0., 0., 1.]], [[1, 1., 0.]], [[1, 1., 0.]]]),
                           ("animSpeedOverLife", [2, [[1, 1., .01]]]),
                           ("animSpeedOverLife", [2, [[2, 1., 0., -4., 0.], [1, 1., 1.]]]),
                           ("animSpeedOverLife", [2, [[2, 1., 0., 3e6, 0.], [1, 1., 1.]]]),
                           ("animSpeedOverLife", [2, [[1, 1., i / 8] for i in range(9)]])):
            with self.subTest(key=key, value=value):
                self.assertEqual(attract(layer={key: value})[:2], ([], {"unsupported": 1}))
        row, = attract(layer={"frameOverLifeFPS": 60., "spin3d": [math.nextafter(math.degrees(1e6), 0.), 0., 0.],
                              "animSpeedOverLife": [2, [[1, 1e6, 0.], [1, 1e6, 1.]]]},
                       force={"pointGravityRadius": 1e6})[0]
        self.assertEqual(row["frameFPS"], 60.)
        self.assertEqual(row["pointGravity"]["radius"], 1e6)
        self.assertLessEqual(row["pointGravity"]["spin"][0], 1e6)

    def test_multiple_force_terms_cannot_claim_the_attractor(self):
        point = {"forceType": "pointgr", "forceIsActive": True, "worldAlign": True, "isGlobal": False,
                 "dragForceInfinityRange": True, "dragForceTimingType": "ovr_layer", "killParticles": True,
                 "pointGravityUseRandomPointsOnSphere": True, "pointGravityRadius": 1.,
                 "dragForceLine": [1.] * 3, "dragForcePosition": [0.] * 3, "startTime": 0., "endTime": 15.}
        self.assertEqual(attract(layer={"forces": [point, point]})[:2], ([], {"unsupported": 1}))

    def test_budget_edges(self):
        for rate, warm, duration in ((1., 0., 1.), (120., 1., 10000.)):
            rows, stats, _ = attract(layer={"number": rate, "life": 1., "lifeVariation": 2.},
                                     effect={"pe.startFromTime": warm, "pe.effectDuration": duration})
            self.assertEqual(stats["requires_point_gravity_inputs"], 1)
            self.assertEqual((rows[0]["count"], rows[0]["prewarm"], rows[0]["duration"]), (rate, warm, duration))

    def test_unsupported_inputs_never_acquire_exact_point_metadata(self):
        for kind, changes in (
                ("force", (("pointGravityUseRandomPointsOnSphere", False), ("pointGravityRadius", 0.),
                           ("pointGravityRadius", True), ("dragForcePosition", [0., math.inf, 0.]),
                           ("worldAlign", False), ("forceIsActive", False), ("killParticles", False),
                           ("isGlobal", True), ("dragForceInfinityRange", False), ("dragForceTimingType", "sec"),
                           ("forcePowerLine", 1.), ("dragForceLine", [1., True, 2.]),
                           ("dragForceLine", [2, [[1, 1., 0.], [1, 2., 1.]], [[1, 1., 0.]], [[1, 1., 0.]], 3., 3., 5.]),
                           ("dragForceLine", [2, [[1, 1., 0.]], [[1, 1., 0.]], [[1, 1., 0.]], 3., -3., 5.]))),
                ("effect", (("pe.startFromTime", .25), ("pe.startFromTime", 10000.), ("pe.clearOnRestart", False),
                            ("pe.repeatsCount", 1), ("pe.stopWhenEmpty", True), ("pe.inheritScale", True),
                            ("pe.effectDuration", 10001.), ("pe.effectDuration", 2.5),
                            ("pe.emitters", [{"emitter.scale": [1.] * 3, "emitter.position": [1., 0., 0.]}]))),
                ("emitter", (("emissionVector", [1e-8, 0., 0.]), ("emissionRange", 1.), ("shockwaveMode", 1),
                             ("emissionAngle", [2, [[1, 0., 0.]]]), ("colorOverLife", 0))),
                ("layer", (("number", 121.), ("number", 1.5), ("numberVariation", 1.), ("life", 2.),
                           ("startTime", 1.), ("endTime", 2.), ("isLooped", True), ("spriteSampler", 0x201150),
                           ("spriteSampler", float(0x201155)), ("randomFrameOnStart", True), ("autoFPS", True),
                           ("spinOverLife3d", [0., 0., 1.]), ("colorRandom", 0), ("alphaErosionOverLife", .5),
                           ("softParticles", True), ("useThreePointGradient", True), ("applyGlobalForces", True),
                           ("enableFlow", True), ("enableNoise", True), ("inheritChangesRotation", False),
                           ("animSpeedOverLife", [2, [[1, 1., 0.], [1, 0., 1.1]]]))),
                ("frames", (("color", [[0., 0., 1., 1., 0., .2, 1., .8]]),
                            ("color", [[.125, 0., 1., 1., 0., 0., 1., 1.]])))):
            for key, value in changes:
                with self.subTest(kind=kind, key=key, value=value):
                    rows, stats, _ = attract(**{kind: {key: value}}, relaxed=True)
                    self.assertNotIn("requires_point_gravity_inputs", stats)
                    self.assertFalse(any("pointGravity" in row for row in rows))

    def test_nonstationary_or_finite_starts_do_not_upgrade_legacy_approximation(self):
        for preview in [EffectStart(.1, False), EffectStart(0, True), EffectStart(0, False, 2),
                        EffectStart(0, False, cues=((0., True), (1., False)))]:
            with self.subTest(preview=preview):
                rows, stats, _ = attract(preview=preview, relaxed=True)
                self.assertFalse(any("pointGravity" in row for row in rows))
                self.assertNotIn("requires_point_gravity_inputs", stats)
                self.assertTrue(stats.get("approximate_sprite_layer") or stats.get("unsupported"))


if __name__ == "__main__":
    unittest.main()
