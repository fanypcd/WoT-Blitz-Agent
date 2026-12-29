"""Restricted low-rate model particles on an animated socket."""
import math
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from export_tank_glb import Glb
from attachment_sparse_mesh import sparse_joints
from export_attachment_particles import EffectStart, export_attachment_particles


def binding(cues=None):
    glb = Glb()
    bone = glb.node("arm")
    skin = glb.skin([bone], np.eye(4).reshape(1, 16))
    glb.skins[skin]["extras"] = {"wotbJointUids": ["joint"]}
    body = glb.node("body", mesh=0)
    glb.nodes[body]["skin"] = skin
    proof = {"schema": 2, "owners": 1, "unboundOwners": 0, "skins": [skin],
             "tracks": [{"uid": "joint", "targets": [bone], "paths": ["rotation"]}]}
    clip = {"name": "idle", "extras": {"wotbMotionBinding": proof},
            "channels": [{"target": {"node": bone, "path": "rotation"}}]}
    starts = [{"at": 0., "repeats": 1}] if cues is None else cues
    records = [{"skin": skin, "joints": {"joint": bone}, "schedule": starts}]
    return glb, [body, bone], records, [clip], {"idle": starts}


def emit(changes=None, *, effect=None, emitter=None, instance=None, frames=None, local=None, collect=True,
         start=EffectStart(0., False), count=1, geometry=None):
    layer = {
        "layerType": "mesh", "meshGeometryId": 3, "isSingle": False, "isLooped": True,
        "particleOrientation": 8, "cullMode": 2, "blending": 3, "activeLODS": [False, True, True, False],
        "inheritChangesRotation": True, "inheritChangesScale": True, "inheritPosition": True,
        "startTime": 0., "endTime": 10000., "loopEndTime": 10000., "number": 0., "numberVariation": .5,
        "life": 1.7000000476837158, "size3d": [1.] * 3, "colorRandom": 0xffffffff,
        "alphaOverLife": [2, [[0, .1, 0.], [2, 1., .1, .2, -.2], [1, 0., .8]]],
        "spritePath": "color", "maskSpritePath": "mask", "spriteSampler": 0x201150, "maskSampler": 0x201155,
        "enableMask": True, "enableUvScale": True, "enableUvScroll": True, "uvScale": [1., 1.],
        "uvScrollSpeed": [.550000011920929, 0.], **(changes or {}),
    }
    point = {"type": 0, "emissionVector": [1., 0., 0.], "emissionRange": 0., "shortEffect": False,
             "shockwaveMode": 0, "life": 10000., "generateOnSurface": False, "layers": [layer] * count,
             **(emitter or {})}
    source = {"emitter.position": [0.] * 3, "emitter.scale": [1.] * 3, "emitter.rotation": [0., 0., 0., 1.],
              **(instance or {})}
    component = {"comp.typename": "ParticleEffectComponent", "pe.effectDuration": 10000.,
                 "pe.repeatsCount": 0xffffffff, "pe.clearOnRestart": True, "pe.stopWhenEmpty": False,
                 "pe.inheritScale": False, "pe.startFromTime": 0., "pe.emitters": [source], **(effect or {})}
    lod = {"comp.typename": "LodComponent", "lc.loddist": {f"distance{i}": d for i, d in enumerate([2, 25, 70, 150])}}
    owner = {"name": "spark", "components": {"0": component, "1": lod}}
    group = {"vertexFormat": 11, "indexFormat": 0, "rhi_primitiveType": 1, **(geometry or {})}
    shape = SimpleNamespace(groups={3: group}, indices=lambda _: [0, 1, 2], verts=lambda _: np.array(
        [[0., 0., 0., 0., 0., 1., 0., 0.], [1., 0., 0., 0., 0., 1., 1., 0.], [0., 1., 0., 0., 0., 1., 0., 1.2]]))
    glb = Glb()
    bone = glb.node("arm")
    legacy = []

    def poses(*args, live, **kwargs):
        live[id(owner)] = (bone, np.eye(4) if local is None else local)
        return {id(owner): lambda _: np.eye(4)}

    def atlas(_root, name):
        return name.encode(), (frames or {}).get(name, [[0., 0., 1., 1., 0., 0., 1., 1.]])

    with (patch("export_attachment_particles._emitter", return_value=point),
          patch("export_attachment_particles.particle_socket_poses", side_effect=poses),
          patch("export_attachment_particles._atlas", side_effect=atlas), patch.object(Path, "is_file", return_value=True),
          patch("export_attachment_particles.Geometry", return_value=shape)):
        rates, sprites, stats = export_attachment_particles(
            {"#hierarchy": [owner]}, Path("test.sc2.dvpl"), glb, Path("."), effect_starts={id(owner): start},
            sparse_mesh_joints={bone: "joint"} if collect else None, live_socket_rates=True, mesh_entries=legacy)
    assert not rates and not sprites and not legacy
    return glb.nodes[bone].get("extras", {}).get("wotbSparseMeshes"), stats, glb


class SparseMeshTest(unittest.TestCase):
    def test_skin_clip_and_scene_must_agree_with_the_live_socket(self):
        self.assertEqual(sparse_joints(*binding()), {0: "joint"})
        start = {"at": 0., "repeats": 1}
        restart = {"at": 3., "repeats": 1}
        self.assertEqual(sparse_joints(*binding([start, restart])), {0: "joint"})
        for cues in ([], [restart], [start, start], [start, dict(restart, repeats=-1)], [dict(start, repeats=True)]):
            with self.subTest(cues=cues):
                self.assertFalse(sparse_joints(*binding(cues)))
        for invalidate in (
            lambda glb, roots, records, clips, schedules: glb.skins.append(glb.skins[0]),
            lambda glb, roots, records, clips, schedules: glb.skins[0]["extras"].update(wotbJointUids=["other"]),
            lambda glb, roots, records, clips, schedules: roots.pop(0),
            lambda glb, roots, records, clips, schedules: roots.pop(),
            lambda glb, roots, records, clips, schedules: records.append(records[0]),
            lambda glb, roots, records, clips, schedules: clips.append(dict(clips[0], name="other")),
            lambda glb, roots, records, clips, schedules: clips[0]["channels"][0]["target"].update(node=1),
            lambda glb, roots, records, clips, schedules: schedules.clear(),
        ):
            args = binding()
            invalidate(*args)
            self.assertFalse(sparse_joints(*args))

    def test_joint_local_translation_and_independent_color_and_mask_uv(self):
        local = np.eye(4)
        local[:3, 3] = [.2, .1, .3]
        plan, stats, glb = emit(local=local)
        self.assertEqual(stats, {"requires_sparse_mesh_inputs": 1})
        self.assertEqual((plan["schema"], plan["jointUid"]), (1, "joint"))
        row, = plan["layers"]
        self.assertEqual((row["matrix"], row["ignoreWorldScale"]), (local.T.ravel().tolist(), True))
        self.assertEqual((row["orientation"], row["color"], row["size"]), (8, [1.] * 3, [1.] * 3))
        self.assertEqual((row["count"], row["countVariation"], row["offset"]), (0., .5, 0.))
        self.assertNotIn("repeatCount", row)
        self.assertEqual(row["alphaSegments"]["hold"], [1, 0, 0])
        self.assertEqual(row["alphaSegments"]["keys"][1], [.1, 1., .2, -.2])
        self.assertEqual(row["uvSpeed"], [.550000011920929, 0.])
        self.assertNotIn("speed", row["mask"])
        self.assertNotEqual(row["texture"], row["mask"]["texture"])
        for channel, wrap in ((row, 10497), (row["mask"], 33071)):
            self.assertEqual(channel["frames"], [[0., 0., 1., 1.]])
            sampler = glb.textures[channel["texture"]]["sampler"]
            self.assertEqual(glb.samplers[sampler], {"wrapS": wrap, "wrapT": wrap, "minFilter": 9729, "magFilter": 9729})
        primitive, = glb.meshes[row["mesh"]]["primitives"]
        self.assertEqual(set(primitive["attributes"]), {"POSITION", "NORMAL", "TEXCOORD_0"})

    def test_single_delayed_start_and_exact_capacity_bounds(self):
        plan, _, _ = emit(start=EffectStart(.5, True, 1))
        row, = plan["layers"]
        self.assertEqual((row["offset"], row["repeatCount"], row["duration"]), (.5, 1, 10000.))
        for variation, life in ((.5, 2.), (1., 1.)):
            self.assertTrue(emit({"numberVariation": variation, "life": life})[0])
            self.assertFalse(emit({"numberVariation": variation, "life": math.nextafter(life, math.inf)})[0])
        plan, stats, glb = emit(count=17)
        self.assertEqual((len(plan["layers"]), len(glb.meshes)), (16, 1))
        self.assertEqual(stats, {"requires_sparse_mesh_inputs": 16, "unsupported_sparse_mesh_budget": 1})

    def test_reject_unproven_timing_material_transform_or_external_properties(self):
        external = [0, "host", [2, [[1, 1., 0.]]], 0.]
        cases = [{"changes": {k: v}} for k, v in (
            ("particleOrientation", 4), ("inheritChangesRotation", False), ("cullMode", 0),
            ("angle3d", [0., 0., .1]), ("spin3d", [1., 0., 0.]), ("randomSpinDirection", True),
            ("number", .25), ("numberVariation", .6), ("lifeVariation", .1), ("deltaTime", .2),
            ("loopVariation", .2), ("blending", 1), ("forces", [{"forceType": "wind"}]),
            ("spriteSampler", 0x201155), ("maskSampler", 0x201150), ("enableVertexAnimation", True),
            ("maskSpritePath", "color"), ("frameOverLifeEnabled", True), ("alphaOverLife", external),
            ("colorOverLife", 0), ("velocityOverLife", external), ("sizeOverLife3ds", external),
            ("size3d", [1., 2., 1.]), ("sizeVariation3d", [.1, .1, .2]), ("velocityVariation", -1.),
            ("colorRandom", 0), ("uvScrollSpeed", external), ("uvScrollSpeedOverLife", 0.),
            ("enableMaskUvScroll", True), ("enableNoise", True), ("enableFog", True))]
        cases.extend({"emitter": {k: v}} for k, v in (
            ("life", 3.), ("shockwaveMode", 2), ("emissionRange", 45.), ("colorOverLife", 0)))
        cases.extend({"effect": {k: v}} for k, v in (
            ("pe.startFromTime", .1), ("pe.clearOnRestart", False), ("pe.stopWhenEmpty", True),
            ("pe.effectDuration", 10001.), ("pe.inheritScale", True), ("pe.repeatsCount", 2)))
        cases.extend({"start": start} for start in (
            EffectStart(0., True, 1), EffectStart(.1, False), EffectStart(.1, True, 2),
            EffectStart(0., False, None, ((0., True),))))
        cases.extend([{"instance": {"emitter.position": [1., 0., 0.]}}, {"collect": False},
                      {"local": np.diag([2., 1., 1., 1.])}, {"local": np.diag([-1., 1., 1., 1.])},
                      {"geometry": {"rhi_primitiveType": 2}}, {"geometry": {"vertexFormat": 15}}])
        cases.extend({"frames": {name: [[0., 0., 1., 1., 0., .2, 1., .8]]}} for name in ("color", "mask"))
        for case in cases:
            with self.subTest(case=case):
                plan, stats, _ = emit(**case)
                self.assertIsNone(plan)
                self.assertFalse(stats.get("requires_sparse_mesh_inputs"))
                self.assertTrue(stats)


if __name__ == "__main__":
    unittest.main()
