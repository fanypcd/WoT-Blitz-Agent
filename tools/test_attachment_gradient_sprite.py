"""SC2 gradient pairs must stay off the ordinary sprite and legacy paths."""
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np

from export_tank_glb import Glb
from export_attachment_particles import EffectStart, export_attachment_particles


def emit(changes=None, *, collect=True, moving=False, branch=False, effect=None, emitter=None, count=1,
         instance=None, frames=None, initial=None, joint=True, external=False, duplicate=False, motion="fixture.anim",
         local_scale=100., authored_scale=.01, schedule=None, clip_scale=1., start=EffectStart(0., False), relaxed=False):
    layer = {
        "layerType": "particles", "isSingle": True, "isLooped": False, "particleOrientation": 10,
        "blending": 3, "spriteSampler": 0x201155, "cullMode": 0, "spritePath": "color",
        "activeLODS": [False, True, True, False], "angle3d": [0., 0., -90.],
        "pivotPoint3d": [0., -.6, 0.], "size3d": [.2, 1.4, 0.], "life": 1.,
        "startTime": 0., "endTime": 100000., "alphaOverLife": .4, "loopSpriteAnimation": False,
        "inheritPosition": True, "inheritChangesRotation": True, "inheritChangesScale": True,
        "softParticles": True, "depthDifferenceSlope": 2., "useFresToAlpha": True,
        "fresToAlphaPower": 2., "fresToAlphaBias": 0., "useThreePointGradient": True,
        "gradientColorForBlack": 0x000000ff, "gradientColorForMiddle": 0xff660080,
        "gradientColorForWhite": 0xff8400ff, "gradientMiddlePoint": .5,
        "enableNoise": False, "enableNoiseScroll": True, "noiseUScrollSpeed": [2, [[1, .1, 0.]]],
        **(changes or {}),
    }
    point = {"type": 0, "shockwaveMode": 0, "emissionVector": [1., 0., 0.], "emissionRange": 0.,
             "shortEffect": False, "generateOnSurface": False, "layers": [layer] * count, **(emitter or {})}
    source = {"emitter.position": [.5, .25, 0.], "emitter.scale": [1.] * 3,
              "emitter.rotation": [0., 0., 0., 1.], **(instance or {})}
    component = {"comp.typename": "ParticleEffectComponent", "pe.startFromTime": 5.,
                 "pe.effectDuration": 10000., "pe.clearOnRestart": True, "pe.inheritScale": False,
                 "pe.stopWhenEmpty": False, "pe.repeatsCount": 0xffffffff, "pe.emitters": [source], **(effect or {})}
    lod = {"comp.typename": "LodComponent", "lc.loddist": {f"distance{i}": d for i, d in enumerate([2, 35, 75, 150])}}

    def transform(translation, scale):
        return {"comp.typename": "TransformComponent", "tc.localTranslation": translation,
                "tc.localRotation": [0., 0., 0., 1.], "tc.localScale": [scale] * 3}

    particle = {"name": "beam", "components": {"0": component, "1": lod,
                                                "2": transform([0., 20., 0.], local_scale)}}
    socket = {"name": "socket", "components": {"0": transform([1., 0., 0.], authored_scale)}, "#hierarchy": [particle]}
    matrix = np.diag([.01, .01, .01, 1.])
    matrix[0, 3] = 1.
    skeleton = {"comp.typename": "SkeletonComponent", "joints": {"0": {
        "joint.uid": "lamp", "joint.parentIndex": 0xffffff, "joint.bindPose": matrix.T.tolist(),
    }}}
    link = {"entityUid": "socket", "jointUid": "lamp"}
    binding = {"comp.typename": "SkeletonJointBindingComponent", "map": {"0": link}}
    if duplicate:
        binding["map"]["1"] = link
    components = {"0": skeleton, "1": binding}
    if moving:
        components["2"] = {"comp.typename": "MotionComponent", "motion.filepath": motion}
    owner = {"name": "actor", "components": components, "#hierarchy": [socket]}
    scene = {"#hierarchy": [{"name": "root", "#hierarchy": [owner]}]}
    glb, root_layers = Glb(), []
    bone = glb.node("joint")
    actor = glb.node("actor", children=[] if external else [bone])
    cues = [{"at": 0., "repeats": 1}] if schedule is None else schedule
    atlas = frames if frames is not None else [[.25, 0., .25, .5, 0., 0., 1., 1.]]
    track = {"uid": "lamp", "channels": [{"target": "scale", "times": np.array([0., 2.]),
                                           "values": np.array([[.01], [.01 * clip_scale]])}]}
    with (patch("export_attachment_particles._emitter", return_value=point),
          patch("attachment_particle_sockets.read_attachment_clip", return_value=(2., [track])),
          patch("export_attachment_particles._atlas", return_value=(b"pixels", atlas))):
        rates, sprites, stats = export_attachment_particles(
            scene, Path("test.sc2.dvpl"), glb, Path("."), initial_transform=initial,
            effect_starts={id(particle): start}, motion_starts={id(owner): cues} if moving else {},
            joint_nodes={id(owner): {"lamp": bone}} if moving and joint else {},
            branch_nodes={id(owner): actor} if branch else {}, allow_legacy_approximation=relaxed,
            gradient_entries=root_layers if collect else None)
    assert not rates and not sprites
    assert all("ambientSprites" not in n.get("extras", {}) for n in glb.nodes)
    return root_layers, stats, glb


class GradientSpriteTest(unittest.TestCase):
    def test_rgba_midpoint_and_crossed_sprite_basis(self):
        placement = np.eye(4)
        placement[0, 3] = 7.
        rows, stats, glb = emit(initial=placement)
        self.assertEqual(stats, {"rendered_gradient_sprite": 2})
        self.assertEqual([r["axes"] for r in rows], ["x", "z"])
        for row in rows:
            self.assertEqual(row["gradient"], {"midpoint": .5, "black": [0., 0., 0., 1.],
                                               "middle": [1., .4, 0., 128/255], "white": [1., 132/255, 0., 1.]})
            self.assertEqual(row["alpha"], [[0., .4]])
            self.assertEqual(row["nativeRotation"], [0., 0., -np.pi/2])
            self.assertEqual(row["pivot"], [0., -.6])
            self.assertEqual(row["position"], [8., .2, 0.])
            self.assertEqual(row["sortOrigin"], row["position"])
            self.assertTrue(row["ignoreWorldScale"])
            self.assertEqual(row["emitterOffset"], [.5, .25, 0.])
            self.assertEqual(row["size"], [.2, 1.4])
            self.assertEqual(row["fresnel"], [0., 2.])
            self.assertEqual(row["softDepthSlope"], 2.)
            self.assertEqual(row["prewarm"], 5.)
            self.assertNotIn("noise", row)
            self.assertNotIn("repeatCount", row)
            sampler = glb.textures[row["texture"]]["sampler"]
            self.assertEqual(glb.samplers[sampler], {"wrapS": 33071, "wrapT": 33071, "magFilter": 9729, "minFilter": 9729})

    def test_live_socket_and_static_branch_use_different_transform_spaces(self):
        for moving in (False, True):
            rows, stats, glb = emit(branch=True, moving=moving, start=EffectStart(0., True, 1))
            self.assertEqual((rows, stats), ([], {"rendered_gradient_sprite": 2}))
            self.assertNotIn("wotbGradientSprites", glb.nodes[int(moving)].get("extras", {}))
            plan = glb.nodes[int(not moving)]["extras"]["wotbGradientSprites"]
            self.assertEqual((plan["schema"], len(plan["layers"])), (1, 2))
            for row in plan["layers"]:
                self.assertEqual(row["position"], [0., 20., 0.] if moving else [1., .2, 0.])
                self.assertEqual(row["emitterOffset"], [.5, .25, 0.])
                self.assertEqual(row["size"], [.2, 1.4])
                self.assertEqual((row["playOnce"], row["repeatCount"]), (True, 1))

    def test_budget_never_splits_a_crossed_pair(self):
        rows, stats, _ = emit(count=33)
        self.assertEqual(len(rows), 64)
        self.assertEqual(stats, {"rendered_gradient_sprite": 64, "unsupported_gradient_sprite_budget": 1})

    def test_unproved_gradient_never_reaches_ordinary_sprites(self):
        bad = [{"changes": {key: value}} for key, value in (
            ("gradientColorForBlack", None), ("gradientColorForMiddle", True), ("gradientColorForWhite", -1),
            ("gradientColorForMiddle", 2**32), ("gradientColorForWhite", [1., 0., 0., 1.]),
            ("gradientMiddlePoint", float("nan")), ("gradientMiddlePoint", 0.), ("gradientMiddlePoint", 1.),
            ("spriteSampler", 0x201150), ("enableNoise", True), ("enableFlow", True), ("enableMask", True),
            ("loopSpriteAnimation", None), ("enableFrameBlend", True), ("alphaOverLife", [2, [[1, .5, 0.]]]), ("softParticles", False),
            ("useFresToAlpha", False), ("fresToAlphaPower", 0.), ("usePerspectiveMapping", True),
            ("particleOrientation", 4), ("depthDifferenceSlope", 0.), ("isLooped", True), ("lifeVariation", .5),
            ("colorRandom", 0), ("colorOverLife", 0), ("angleVariation3d", [0., 0., 10.]),
            ("velocity", 1.), ("sizeOverLife3ds", [0]), ("forces", [{}]), ("inheritChangesRotation", False))]
        bad.extend([
            dict(collect=False), dict(collect=False, relaxed=True), dict(duplicate=True),
            dict(local_scale=50.), dict(authored_scale=.02, local_scale=50.),
            dict(initial=np.diag([-1., 1., 1., 1.])), dict(moving=True, joint=False),
            dict(moving=True, motion="../../foreign.anim"), dict(moving=True, motion="x/fake.bin"),
            dict(moving=True, clip_scale=-1), dict(moving=True, clip_scale=0),
            dict(moving=True, branch=True, external=True), dict(moving=True, schedule=[]),
            dict(emitter={"type": 1}), dict(emitter={"colorOverLife": 0}),
            dict(effect={"pe.inheritScale": True}), dict(instance={"emitter.rotation": [0., 0., 1., 0.]}),
            dict(start=EffectStart(0., True, 1, ((.2, True),))), dict(start=EffectStart(0., True, 2)),
            dict(frames=[[0., 0., .25, .25, .1, 0., .9, 1.]]), dict(frames=[[0., 0., 1., 1., 0., 0., 1., 1.]] * 2),
        ])
        for kwargs in bad:
            with self.subTest(case=kwargs):
                rows, stats, glb = emit(**kwargs)
                self.assertFalse(rows)
                self.assertTrue(stats)
                self.assertNotIn("rendered_gradient_sprite", stats)
                self.assertTrue(all("wotbGradientSprites" not in n.get("extras", {}) for n in glb.nodes))


if __name__ == "__main__":
    unittest.main()
