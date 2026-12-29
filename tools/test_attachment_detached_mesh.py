"""Validate moving, detached sphere bursts with the ordinary SCG and material writers."""
import math
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from export_tank_glb import Glb
from export_attachment_particles import EffectStart, export_attachment_particles
from test_attachment_socket_world_forces import moving


def emit(changes=None, *, effect=None, emitter=None, instance=None, frames=None, geometry=None,
         pose=moving, collect=True, count=1, start=EffectStart(.5, True, 1), branch=False):
    size = [[1, 0., 0.], [1, .6, .125], [1, 1.4, 1.]]
    layer = {
        "layerType": "mesh", "meshGeometryId": 3, "isSingle": False, "isLooped": True,
        "isLong": False, "particleOrientation": 8, "cullMode": 0, "blending": 3,
        "activeLODS": [True, True, True, False], "softParticles": True, "depthDifferenceSlope": 5.,
        "enableFog": True, "inheritChangesRotation": False, "inheritChangesScale": False, "inheritPosition": False,
        "startTime": 0., "endTime": .30000001192092896, "deltaTime": .6000000238418579, "loopEndTime": 1000.,
        "number": 45., "numberVariation": 25., "life": .05000000074505806, "lifeVariation": .10000000149011612,
        "velocity": 1., "velocityVariation": 1., "velocityOverLife": [2, [[1, 1., 0.], [1, .01, 1.]]],
        "angle3d": [0.] * 3, "angleVariation3d": [360., 360., -360.], "size3d": [.1] * 3,
        "sizeVariation3d": [.2] * 3, "sizeOverLife3ds": [2, size, size, size],
        "colorOverLife": 0x93c2ffff, "alphaOverLife": [2, [[0, .9, 0.], [0, 0., .125], [1, .9, .25]]],
        "spritePath": "color", "maskSpritePath": "mask", "vertexAnimationPath": "noise",
        "spriteSampler": 0x201150, "maskSampler": 0x201150, "vertexAnimationSampler": 0x201150,
        "enableMask": True, "enableUvScale": True, "enableUvScroll": True, "uvScale": [1., 1.],
        "uvScrollSpeed": [2., 0.], "enableMaskUvScale": True, "enableMaskUvScroll": True,
        "maskUvScale": [.3, .3], "maskUvScrollSpeed": [2., 0.], "enableVertexAnimation": True,
        "vertexAnimationAmplitude": .5, "vertexAnimationUvScrollSpeed": [1., 1.],
        "vertexAnimationUvScrollSpeedOverLife": [1., 1.], "frameOverLifeEnabled": False,
        "frameOverLifeFPS": 32., "loopSpriteAnimation": True, **(changes or {}),
    }
    sphere = {"type": 4, "emissionVector": [1., 0., 0.], "emissionRange": 0., "shortEffect": False,
              "shockwaveMode": 1, "radius": .1, "innerRadius": 0., "generateOnSurface": False,
              "layers": [layer] * count, **(emitter or {})}
    source = {"emitter.position": [1., 0., 0.], "emitter.scale": [1., 1., 1.], **(instance or {})}
    component = {"comp.typename": "ParticleEffectComponent", "pe.effectDuration": 3., "pe.repeatsCount": 1,
                 "pe.clearOnRestart": False, "pe.stopWhenEmpty": False, "pe.inheritScale": False,
                 "pe.startFromTime": 0., "pe.emitters": [source], **(effect or {})}
    lod = {"comp.typename": "LodComponent", "lc.loddist": {f"distance{i}": d for i, d in enumerate([5, 35, 75, 150])}}
    owner = {"name": "flash", "components": {"0": component, "1": lod}}
    socket = {"name": "mount", "#hierarchy": [owner]}
    binding = {"comp.typename": "SkeletonJointBindingComponent", "map": {"0": {"entityUid": "mount"}}}
    parent = {"name": "root", "components": {"0": binding}, "#hierarchy": [socket]}
    group = {"vertexFormat": 11, "indexFormat": 0, "rhi_primitiveType": 1, **(geometry or {})}
    shape = SimpleNamespace(groups={3: group}, indices=lambda _: [0, 1, 2], verts=lambda _: np.array(
        [[0., 0., 0., 0., 0., 1., 0., 0.], [1., 0., 0., 0., 0., 1., 1., 0.], [0., 1., 0., 0., 0., 1., 0., 1.]]))

    def atlas(_root, name):
        return name.encode(), (frames or {}).get(name, [[0., 0., 1., 1., 0., 0., 1., 1.]])

    glb, legacy, rows = Glb(), [], []
    with (patch("export_attachment_particles._emitter", return_value=sphere),
          patch("export_attachment_particles.particle_socket_poses", return_value={id(owner): pose}),
          patch("export_attachment_particles._atlas", side_effect=atlas), patch.object(Path, "is_file", return_value=True),
          patch("export_attachment_particles.Geometry", return_value=shape)):
        rates, sprites, stats = export_attachment_particles(
            {"#hierarchy": [parent]}, Path("test.sc2.dvpl"), glb, Path("."), effect_starts={id(owner): start},
            motion_starts={id(parent): [{"at": 0., "repeats": -1}]}, branch_nodes={1: 1} if branch else None,
            detached_mesh_entries=rows if collect else None, mesh_entries=legacy, allow_legacy_approximation=True)
    assert not rates and not sprites and not legacy
    return rows, stats, glb


class DetachedMeshTest(unittest.TestCase):
    def test_current_facing_pose_extends_beyond_the_frozen_birth(self):
        rows, stats, glb = emit()
        row, = rows
        self.assertEqual(stats, {"requires_detached_mesh_inputs": 1})
        self.assertEqual((row["orientation"], row["angleVariation"]), (8, [math.tau, math.tau, -math.tau]))
        self.assertTrue(np.allclose(row["emissionBasis"], [0., math.sqrt(.5), 0., math.sqrt(.5)]))
        self.assertEqual((row["count"], row["countVariation"], row["repeatCount"]), (45., 25., 1))
        self.assertEqual(row["sizeOverLife"], [[0., 0.], [.125, .6], [1., 1.4]])
        self.assertEqual(row["velocityOverLife"], [[0., 1.], [1., .01]])
        self.assertEqual(row["color"], [147/255, 194/255, 1.])
        self.assertEqual(row["alphaSegments"]["hold"], [1, 1, 0])
        self.assertEqual(row["lod"]["active"], [True, True, True, False])
        self.assertTrue(row["doubleSided"] and row["environmentFog"] and row["softDepthSlope"] == 5.)
        self.assertEqual(row["duration"], 3.150000002235174)
        plan = row["detachedBurst"]
        self.assertEqual((plan["schema"], plan["finish"], len(plan["poses"])), (1, 3., 190))
        for tick in (1, 18, 56, 111, 166, 180, 189, 190):
            pose = plan["poses"][tick-1]
            at = .5 + tick / 60
            self.assertTrue(np.allclose(pose[:3], [at + math.cos(at), math.sin(at), 0.]))
            self.assertAlmostEqual(2 * pose[5] * pose[6], math.sin(at))
        self.assertNotEqual(plan["poses"][179][3:], plan["poses"][-1][3:])
        primitive, = glb.meshes[row["mesh"]]["primitives"]
        self.assertEqual(primitive["mode"], 4)
        self.assertEqual(set(primitive["attributes"]), {"POSITION", "NORMAL", "TEXCOORD_0"})

    def test_native_material_owns_three_distinct_linear_repeat_textures(self):
        rows, _, glb = emit()
        row, = rows
        mask, vertex = row["mask"], row["vertexAnimation"]
        self.assertEqual((row["uvSpeed"], mask["speed"], mask["scale"]), ([2., 0.], [2., 0.], [.3, .3]))
        self.assertEqual((vertex["amplitude"], vertex["speed"], vertex["masked"]), (.5, [1., 1.], False))
        self.assertEqual(vertex["overLife"], {"keys": [[0., 1., 0., 0.]], "hold": [0]})
        self.assertNotIn("fps", row)
        self.assertEqual(len({r["texture"] for r in (row, mask, vertex)}), 3)
        for r in (row, mask, vertex):
            sampler = glb.textures[r["texture"]]["sampler"]
            self.assertEqual(glb.samplers[sampler], {"wrapS": 10497, "wrapT": 10497,
                                                     "minFilter": 9729, "magFilter": 9729})
            self.assertEqual(r["frames"], [[0., 0., 1., 1.]])

    def test_reject_unknown_direction_clock_force_or_material(self):
        external = [0, "host", [2, [[1, 1., 0.]]], 0.]
        cases = [{"changes": {k: v}} for k, v in (
            ("isLong", True), ("particleOrientation", 24), ("inheritChangesRotation", True), ("cullMode", 2),
            ("angle3d", [0., 0., .1]), ("spin3d", [1., 0., 0.]), ("randomSpinDirection", True),
            ("number", 0.), ("numberVariation", 200.), ("life", 2.), ("deltaVariation", 1.), ("endTime", 3.),
            ("loopVariation", .2), ("blending", 1), ("forces", [{"forceType": "wind"}]),
            ("vertexAnimationSampler", 0x201155), ("maskSampler", 1), ("enableVertexAnimationMask", True),
            ("maskSpritePath", "noise"), ("frameOverLifeEnabled", True), ("alphaOverLife", external),
            ("colorOverLife", 0), ("velocityOverLife", external), ("sizeOverLife3ds", external),
            ("size3d", [1., 2., 1.]), ("sizeVariation3d", [.1, .1, .2]),
            ("sizeOverLife3ds", [2, [[1, 1., 0.]], [[1, .8, 0.]], [[1, 1., 0.]]]),
            ("velocityVariation", -1.), ("colorRandom", 0), ("uvScrollSpeed", [1.5, 0.]),
            ("maskUvScaleVariation", [1., 2.]), ("vertexAnimationUvScrollSpeedOverLife", [0., 1.]),
            ("vertexAnimationAmplitude", external), ("vertexAnimationAmplitudeOverLife", 0.),
            ("enableNoise", True), ("enableFog", False), ("depthDifferenceSlope", 0.))]
        cases.extend({"emitter": {k: v}} for k, v in (
            ("emissionVector", [1.001, 0., 0.]), ("radius", 0.), ("innerRadius", .1),
            ("shockwaveMode", 2), ("generateOnSurface", True), ("emissionRange", 45.), ("colorOverLife", 0)))
        cases.extend({"effect": {k: v}} for k, v in (
            ("pe.startFromTime", .1), ("pe.clearOnRestart", True), ("pe.stopWhenEmpty", True),
            ("pe.effectDuration", 10.5), ("pe.repeatsCount", 2)))
        cases.extend([{"instance": {"emitter.rotation": [0., 0., 1., 0.]}}, {"branch": True}, {"collect": False},
                      {"start": EffectStart(0., True, 1, ((0., True),))}, {"pose": None},
                      {"pose": lambda t: moving(t) if t <= 3.5 else np.diag([2., 1., 1., 1.])},
                      {"geometry": {"rhi_primitiveType": 2}}, {"geometry": {"vertexFormat": 15}}])
        cases.extend({"frames": {channel: [[0., 0., 1., 1., 0., .2, 1., .8]]}}
                     for channel in ("color", "mask", "noise"))
        for case in cases:
            with self.subTest(case=case):
                rows, stats, _ = emit(**case)
                self.assertFalse(rows)
                self.assertFalse(stats.get("requires_detached_mesh_inputs"))
                self.assertTrue(stats)

    def test_last_pose_and_capacity_use_grid_time_not_a_rounded_product(self):
        # Python's 60 * (248 / 60) is slightly greater than 248.
        row, = emit({"life": 248 / 60 - 3, "lifeVariation": 0., "number": 30., "numberVariation": 0.})[0]
        self.assertEqual(len(row["detachedBurst"]["poses"]), 248)
        # 31 steps at 121/s need 63 slots. One ULP more needs 65.
        limits = {"life": 31 / 60, "lifeVariation": 0., "number": 121., "numberVariation": 0.}
        self.assertEqual(len(emit(limits)[0]), 1)
        self.assertFalse(emit({**limits, "life": math.nextafter(31 / 60, math.inf)})[0])

    def test_descriptor_is_only_emitted_in_the_selected_state(self):
        from export_tank_attachments import export_attachment_part

        row, = emit()[0]
        selected = iter([False, False, True])

        def render(*args, detached_mesh_entries, **kwargs):
            if not next(selected):
                return [], [], {}
            detached_mesh_entries.append(row)
            return [], [], {"requires_detached_mesh_inputs": 1}

        scene = {"#hierarchy": [], "#sceneComponents": {"count": 0}}
        with (patch("export_tank_attachments.scene_at", return_value=scene),
              patch("export_tank_attachments.preview_states", return_value=["garage", "battle", "damaged"]),
              patch("export_tank_attachments.export_attachment_particles", side_effect=render),
              patch.object(Glb, "finish", return_value=b"model") as finish,
              patch.object(Path, "write_bytes")):
            asset = export_attachment_part(Path("."), Path("."), "~res:/3d/Tanks/Customization/test.sc2")
        scenes = finish.call_args.kwargs["preview_scenes"]
        self.assertEqual([s["extras"].get("wotbDetachedMeshes") for s in scenes],
                         [None, None, {"schema": 1, "layers": [row]}])
        self.assertEqual(asset["states"]["damaged"], {"scene": 2, "partial": True})
        self.assertNotIn("ambientMeshParticles", scenes[2]["extras"])

    def test_slot_and_layer_limits(self):
        exact = {"life": 1., "lifeVariation": 0., "number": 64., "numberVariation": 0.}
        self.assertEqual(len(emit(exact)[0]), 1)
        self.assertFalse(emit({**exact, "number": 65.})[0])
        rows, stats, glb = emit(count=17)
        self.assertEqual((len(rows), len(glb.meshes)), (16, 1))
        self.assertEqual(stats, {"requires_detached_mesh_inputs": 16, "unsupported_detached_mesh_budget": 1})


if __name__ == "__main__":
    unittest.main()
