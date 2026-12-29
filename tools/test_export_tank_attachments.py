"""Check attachment mounts, animation bindings, and particle preview selection."""
from copy import deepcopy
import json
import math
from pathlib import Path
import random
import struct
import tempfile
import unittest
from unittest.mock import patch
import zlib

import numpy as np

from export_attachment_effects import animation_clip, declared_attachment_parts, emitter_layers, sprite_bindings
from export_attachment_flow import material_track
from export_attachment_motion import add_attachment_animation
from attachment_preview_actions import (Action, apply_attachment_preview, attachment_actions,
                                        preview_events, preview_states, unmapped_action_targets)
from attachment_particle_sockets import particle_socket_poses
from export_attachment_particles import (EffectStart, _alpha_segments, _emitted_direction, _finite_spawn_windows,
                                         _inherited_socket_rate, _owns_joint,
                                         _fuse_blend_edges, _nested_point_sprites,
                                         _preview_particle_starts, _mesh_particle_entry, _moving_mesh_entries,
                                         _relaxed_layer, _sample_mesh_birth_scalar, _soft_depth_slope, _sprite_entry,
                                         _styled_mesh_material, export_attachment_particles)
from export_tank_attachments import TESLA_PREVIEW_EVENTS, collect_slots, export_attachment_part, tesla_preview
from export_tank_camouflage import export_preset
from export_tank_glb import Glb, Image, TexStore, decode_dds, export_visual, imagecodecs, matrix_trs


def _quat_matrix(quat) -> np.ndarray:
    x, y, z, w = quat
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ])


def _native_basis(angle_z: float) -> np.ndarray:
    """WotbTools nativeSpriteBasis('z', [0, 0, angle_z])."""
    c, s = np.cos(angle_z), np.sin(angle_z)
    rotation = np.array([[c, s, 0.0], [-s, c, 0.0], [0.0, 0.0, 1.0]])
    base = np.array([[0.0, 1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, -1.0]])
    return base @ rotation


class AttachmentSlotsTests(unittest.TestCase):
    def test_variable_bursts_bind_poses_to_steps_not_to_a_guessed_birth_count(self):
        from export_attachment_particles import _socket_rate_windows

        entry = {"count": 120., "countVariation": 60., "offset": .1, "duration": 1.,
                 "repeatCount": 2, "life": .5, "lifeVariation": 1., "position": [1., 0., 0.],
                 "spawnWindow": [0., 1 / 24]}

        def sample(at):
            pose = np.eye(4)
            pose[0, 3] = 1 + at
            return pose

        def bake(**changes):
            return _socket_rate_windows({**entry, **changes}, sample, np.eye(4), 1.)

        rows = bake()
        self.assertEqual(len(rows), 2)
        for cycle, row in enumerate(rows):
            self.assertTrue(row["mapSingleCycle"])
            self.assertNotIn("spawnWindow", row)
            self.assertEqual(row["birthWindow"], entry["spawnWindow"])
            self.assertEqual(row["repeatCount"], 1)
            self.assertAlmostEqual(row["duration"], 1.5 + 1 / 24)
            np.testing.assert_allclose([pose[0] for pose in row["socketStepPoses"]],
                                       np.array([1 / 60, 2 / 60, 1 / 24]) + .1 + cycle)
        for variation in (0., 60.):
            cleared = _socket_rate_windows({**entry, "countVariation": variation}, sample, np.eye(4), 1., clear=True)
            self.assertEqual(cleared[0]["duration"], 1.)
            self.assertAlmostEqual(cleared[1]["duration"], 1.5 + 1 / 24)
            self.assertEqual([r["offset"] for r in cleared], [.1, 1.1])
        fixed = bake(countVariation=0.)[0]
        self.assertEqual(len(fixed["socketBirthPoses"]), 5)
        self.assertNotIn("socketStepPoses", fixed)
        local = {"axes": [[[0, 1]], [[0, 2]], [[0, -1]]], "world": False}
        self.assertEqual(bake(simpleForce=local)[0]["simpleForce"], local)

        def rotate_after_window(at):
            pose = sample(at)
            if .25 < at < .4:
                pose[:2, :2] = [[0., 1.], [-1., 0.]]
            return pose

        self.assertEqual(_socket_rate_windows({**entry, "simpleForce": local}, rotate_after_window,
                                              np.eye(4), 1.), [])
        self.assertEqual(len(_socket_rate_windows({**entry, "simpleForce": {**local, "world": True}},
                                                  rotate_after_window, np.eye(4), 1.)), 2)
        for invalid in ({"prewarm": 1.}, {"count": 1e6},
                        {"repeatCount": None}, {"spawnWindow": [0., 200.]}):
            self.assertEqual(bake(**invalid), [])

    def test_projectile_birth_uses_authored_socket_binding_and_animated_joint(self):
        effect = {"name": "flash", "components": {"0": {"comp.typename": "ParticleEffectComponent"},
                  "1": {"comp.typename": "TransformComponent", "tc.localTranslation": [1, 0, 0]}}}
        socket = {"name": "socket", "#hierarchy": [effect], "components": {
            "0": {"comp.typename": "TransformComponent", "tc.localTranslation": [50, 0, 0]},
        }}
        owner = {"name": "turret", "#hierarchy": [socket], "components": {
            "0": {"comp.typename": "SkeletonJointBindingComponent",
                  "map": {"0": {"entityUid": "socket", "jointUid": "barrel"}}},
            "1": {"comp.typename": "SkeletonComponent", "joints": {"0": {
                "joint.uid": "barrel", "joint.bindPose": np.eye(4).tolist(), "joint.parentIndex": 0xffffff,
            }}},
            "2": {"comp.typename": "MotionComponent", "motion.filepath": "barrel.anim"},
        }}
        rotation = {"target": "rotation", "times": np.array([0., 1.]),
                    "values": np.array([[0., 0., 0., 1.], [0., 0., 1., 0.]])}
        clip = (1., [{"uid": "barrel", "channels": [rotation]}])
        with patch("attachment_particle_sockets.read_attachment_clip", return_value=clip):
            live = {}
            def resolve():
                return particle_socket_poses({"#hierarchy": [owner]}, Path("part.sc2.dvpl"),
                                             {id(owner): [{"at": 2., "repeats": 1}]}, None,
                                             joint_nodes={id(owner): {"barrel": 0}}, live=live)[id(effect)]
            sample = resolve()
            self.assertEqual(live[id(effect)][0], 0)
            np.testing.assert_allclose(live[id(effect)][1][:3, 3], [1, 0, 0])
            table = owner["components"]["0"]["map"]
            table["1"] = dict(table["0"])
            self.assertIsNone(resolve())
            self.assertNotIn(id(effect), live)
        np.testing.assert_allclose(sample(1.)[:3, 3], [1, 0, 0])
        np.testing.assert_allclose(sample(2.5)[:3, 3], [0, 1, 0], atol=1e-8)
        np.testing.assert_allclose(sample(2.5)[:3, :3] @ [1, 0, 0], [0, 1, 0], atol=1e-8)
        np.testing.assert_allclose(sample(3.)[:3, :3] @ [1, 0, 0], [-1, 0, 0], atol=1e-8)

    def test_inherited_rate_requires_exact_joint_and_stationary_full_window(self):
        layer = dict(layerType="particles", inheritPosition=True, inheritChangesRotation=True,
                     inheritChangesScale=False, particleOrientation=1, startTime=0, endTime=100)
        entry = dict(duration=100, speed=0, count=2)
        local = np.diag([100., 100., 100., 1.])
        local[:3, 3] = [10., 20., 30.]
        def bind(config, data=entry, matrix=local):
            return _inherited_socket_rate(data, config, {"pe.inheritScale": False}, (0, matrix),
                                          None, np.array([.5, 0., 0.]), 1.)
        target, row = bind(layer)
        self.assertEqual(target, 0)
        self.assertEqual(row["position"], [60., 20., 30.])
        self.assertEqual(row["basis"], [0., 0., 0., 1.])
        self.assertTrue(row["ignoreWorldScale"])
        self.assertNotIn("position", entry)
        for key in ("inheritPosition", "inheritChangesRotation", "inheritChangesScale"):
            self.assertIsNone(bind({**layer, key: not layer[key]}))
        self.assertIsNone(bind({**layer, "endTime": 1}))
        self.assertIsNone(bind(layer, {**entry, "speed": 1}))
        self.assertIsNone(bind(layer, {**entry, "repeatCount": 1}))
        self.assertIsNone(bind(layer, matrix=np.diag([2., 1., 1., 1.])))
        nodes = [{"children": [1]}, {"children": [2]}, {}, {}]
        self.assertTrue(_owns_joint(nodes, 0, 2))
        self.assertFalse(_owns_joint(nodes, 0, 3))

    def test_single_nested_parent_uses_first_update_instead_of_rate(self):
        emitter = {"type": 0, "emissionVector": [0, 1, 0]}
        quad = {"layerType": "particles", "isSingle": True, "inheritPosition": True,
                "particleOrientation": 1, "blending": 3, "life": 1., "startTime": 0.,
                "endTime": .1, "size3d": [1., 1., 1.], "spritePath": "glow"}
        layer = {"isSingle": True, "startTime": 0., "endTime": .1, "number": 2.5,
                 "life": 1., "velocity": 40., "innerEmitter": {"type": 0, "layers": [quad]}}

        def rows(parent_layer):
            return _nested_point_sprites(parent_layer, emitter, np.eye(4), np.zeros(3), 1., 1., 2.,
                                         lambda path: (0, [[0., 0., 1., 1.]]))

        rendered, complete = rows(layer)
        self.assertTrue(complete)
        entry, = rendered
        self.assertAlmostEqual(entry["offset"], 2 + 1 / 60)
        np.testing.assert_allclose(entry["follow"]["keys"][-1], [0, 40, 0], atol=1e-10)
        self.assertEqual(rows({**layer, "isSingle": False}), ([], False))

    def test_finite_bursts_keep_existing_particles_through_the_next_burst(self):
        rate = {"spawnWindow": [0., .2], "duration": .2, "offset": 2., "repeatCount": 6,
                "life": 1., "lifeVariation": .3}
        bursts = _finite_spawn_windows(rate)
        np.testing.assert_allclose([row["offset"] for row in bursts], [2., 2.2, 2.4, 2.6, 2.8, 3.])
        self.assertTrue(all(row["spawnWindow"] == [0., .2] and row["repeatCount"] == 1
                            and row["duration"] == 1.5 for row in bursts))
        short = {**rate, "duration": 2.}
        self.assertEqual(_finite_spawn_windows(short), [short])
        long = _finite_spawn_windows({**rate, "repeatCount": 12})
        self.assertEqual(len(long), 8)
        self.assertTrue(all(row["duration"] == 1.6 for row in long))
        births = sorted(row["offset"] + i * row["duration"] for row in long for i in range(row["repeatCount"]))
        np.testing.assert_allclose(births, 2 + np.arange(12) * .2)

    def test_mesh_birth_random_segment_interpolates_center_and_width(self):
        curve = [2, [[3, 2., 0.2, 1., 3.], [1, 6., 0.6]]]
        rng = random.Random(10)
        self.assertEqual(_sample_mesh_birth_scalar(curve, 0.1, rng), 2.)
        self.assertAlmostEqual(_sample_mesh_birth_scalar(curve, 0.4, rng),
                               4. + (0.5 - random.Random(10).random()) * 2.)
        self.assertEqual(_sample_mesh_birth_scalar(curve, 0.6, rng), 6.)
        with self.assertRaises(ValueError):
            _sample_mesh_birth_scalar([2, [[9, 4., 0.2]]], 0.1, rng)

    def test_animated_mesh_channels_retain_distinct_rectangles_on_same_frame_clock(self):
        rects = [[0, 0, .5, 1], [.5, 0, .5, 1]]
        reversed_rects = rects[::-1]
        game = Path('.')
        layer = {"enableVertexAnimation": True, "spriteSampler": 0x201150,
                 "vertexAnimationPath": "displacement", "vertexAnimationSampler": 0x201150,
                 "enableNoise": True, "noisePath": "noise", "noiseSampler": 0x201150,
                 "frameOverLifeEnabled": True, "frameOverLifeFPS": 64,
                 "enableMask": True, "maskSpritePath": "mask", "maskSampler": 0x201155}
        with patch('export_attachment_particles._atlas', side_effect=[
                (b'mask', rects), (b'noise', reversed_rects), (b'displacement', reversed_rects)]):
            material = _styled_mesh_material(Glb(), game, layer, "color", b'color', rects)
        self.assertEqual((material['fps'], material['frames'], material['mask']['frames']), (64, rects, rects))
        self.assertEqual(material['noise']['frames'], reversed_rects)
        self.assertEqual(material['vertexAnimation']['frames'], reversed_rects)
        with patch('export_attachment_particles._atlas', return_value=(b'mask', rects + rects)):
            with self.assertRaisesRegex(ValueError, 'must match'):
                _styled_mesh_material(Glb(), game, layer, "color", b'color', rects)

    def test_long_alpha_ramp_preserves_authored_jump_keys(self):
        curve = [2, [[1, 0.9, 0.25], [0, 0.2, 0.25], [1, 0.3, 1.0]]]
        segments = _alpha_segments(curve)
        self.assertEqual([row[:2] for row in segments["keys"]], [[0.25, 0.9], [0.25, 0.2], [1., 0.3]])
        self.assertEqual(segments["hold"], [0, 1, 0])

    def test_zero_width_random_alpha_is_the_authored_linear_center(self):
        curve = [2, [[3, 1., 0., 0., 0.], [1, 0.5, 1.]]]
        self.assertEqual(_alpha_segments(curve), {"keys": [[0., 1., -0.5, -0.5], [1., 0.5, 0., 0.]],
                                                  "hold": [0, 0]})
        curve[1][0][3] = .25
        self.assertIsNone(_alpha_segments(curve))

    def test_native_mesh_particle_y_facing_keeps_axial_pivot_and_blend(self):
        layer = {"particleOrientation": 4, "cullMode": 2, "blending": 8,
                 "inheritPosition": True, "inheritChangesRotation": True, "inheritChangesScale": True,
                 "number": 15, "life": 1000, "startTime": 7.267, "endTime": 1000,
                 "colorOverLife": [2, *([[[1, 1, 0]]] * 4)],
                 "size3d": [1, 2, 4], "sizeOverLife3ds": [0.5, 0.5, 1],
                 "angle3d": [0, 180, 0], "pivotPoint3d": [0, 0, -0.1]}
        entry = _mesh_particle_entry(layer, {"type": 0}, np.eye(4), np.array([0, 1, 0]), 1, 1000, 0)
        matrix = np.array(entry["matrix"]).reshape(4, 4).T
        np.testing.assert_allclose(matrix @ [0, 0, 0, 1], [0, 0.6, 0, 1])
        np.testing.assert_allclose(matrix @ [0, 0, 1, 0], [0, -4, 0, 0])
        np.testing.assert_allclose(matrix @ [0, 1, 0, 0], [1, 0, 0, 0])
        self.assertEqual(entry["blend"], "premultiplied")
        self.assertIsNone(_mesh_particle_entry({**layer, "number": [0, "vehicle_speed", [], []]},
                                               {"type": 0}, np.eye(4), np.zeros(3), 1, 1000, 0))

    def test_native_point_sprite_keeps_electric_atlas_and_cubic_size(self):
        layer = {"layerType": "particles", "isSingle": True, "particleOrientation": 2,
                 "life": 1, "startTime": 0, "endTime": 1, "size3d": [1, 1, 1],
                 "blending": 8, "randomOffsetOnStart": True, "randomFrameOnStart": True,
                 "useFresToAlpha": True, "fresToAlphaBias": 0.25, "fresToAlphaPower": 2,
                 "angle3d": [90, 180, -45],
                 "alphaOverLife": [2, [[0, 1, 0], [2, 0.5, 0.4, 0, -1], [1, 0, 1]]],
                 "sizeOverLife3ds": [2, [[2, 0, 0, 3, 0], [1, 1, 1]], [[1, 1, 0]], [[1, 0, 0]]]}
        frames = [[0, 0, 0.5, 1, 0, 0, 1, 1], [0.5, 0, 0.5, 1, 0, 0, 1, 1]]
        sprite = _sprite_entry(layer, {"type": 0}, [0, 0, 0], None, 0, frames, 1, 0, native_life=True)
        self.assertEqual(sprite["frames"], frames)
        self.assertEqual(sprite["fresnel"], [0.25, 2])
        self.assertEqual(sprite["sizeRamp"], [[[0, 0, 3, 0], [1, 1, 0, 0]], [[0, 1, 0, 0]]])
        self.assertTrue(sprite["randomFrameOnStart"])
        self.assertEqual(sprite["nativeRotation"], [np.pi / 2, np.pi, -np.pi / 4])
        self.assertEqual(sprite["alphaRamp"], [[0, 1, 0, 0], [0.4, 0.5, 0, -1], [1, 0, 0, 0]])
        self.assertEqual(sprite["alphaSteps"], 1)

    def test_long_camera_quad_follows_the_emitted_velocity(self):
        layer = {"layerType": "particles", "isSingle": True, "isLong": True,
                 "particleOrientation": 0, "life": 1, "startTime": 0, "endTime": 1,
                 "size3d": [0.8, 1.5, 0.0], "blending": 3,
                 "angle3d": [0, 0, 180], "velocity": 1e-4,
                 "scaleVelocityBase": 1.0, "scaleVelocityFactor": 0.0}
        frames = [[0, 0, 1, 1, 0, 0, 1, 1]]
        sprite = _sprite_entry(layer, {"type": 0}, [0, 0, 0], None, 0, frames, 1, 0,
                               native_life=True, stretch_direction=[0.0, 1.0, 0.0])
        self.assertEqual(sprite["axes"], "z")
        self.assertEqual(sprite["size"], [0.8, 1.5])
        self.assertEqual(sprite["nativeRotation"], [0.0, 0.0, np.pi])
        total = _quat_matrix(sprite["basis"]) @ _native_basis(np.pi)
        # The authored 1.5 side (local y) runs along the tank's forward axis,
        # not vertically; the 0.8 side stays lateral.
        self.assertEqual(np.round(total @ np.array([0.0, 1.0, 0.0]), 6).tolist(), [0, -1, 0])
        self.assertEqual(np.round(total @ np.array([1.0, 0.0, 0.0]), 6).tolist(), [-1, 0, 0])

    def test_long_quad_roll_and_velocity_scale_keep_the_beam_horizontal(self):
        layer = {"layerType": "particles", "isSingle": True, "isLong": True,
                 "particleOrientation": 0, "life": 1, "startTime": 0, "endTime": 1,
                 "size3d": [1.5, 0.4, 0.0], "blending": 3,
                 "angle3d": [0, 0, 90], "velocity": 1e-4,
                 "scaleVelocityBase": 1.0, "scaleVelocityFactor": 0.0}
        frames = [[0, 0, 1, 1, 0, 0, 1, 1]]
        sprite = _sprite_entry(layer, {"type": 0}, [0, 0, 0], None, 0, frames, 1, 0,
                               native_life=True, stretch_direction=[0.0, -1.0, 0.0])
        total = _quat_matrix(sprite["basis"]) @ _native_basis(np.pi / 2)
        long_side = total @ np.array([1.0, 0.0, 0.0])
        self.assertAlmostEqual(abs(long_side[1]), 1.0, places=6)
        self.assertAlmostEqual(long_side[2], 0.0, places=6)
        # The 90-degree roll puts the velocity-aligned length on size.x.
        stretched = _sprite_entry({**layer, "scaleVelocityBase": 2.0, "velocity": 0.5},
                                  {"type": 0}, [0, 0, 0], None, 0, frames, 1, 0,
                                  native_life=True, stretch_direction=[0.0, -1.0, 0.0])
        self.assertEqual(stretched["size"], [3.0, 0.4])

    def test_long_quad_fails_closed_without_a_static_velocity_axis(self):
        layer = {"layerType": "particles", "isSingle": True, "isLong": True,
                 "particleOrientation": 0, "life": 1, "startTime": 0, "endTime": 1,
                 "size3d": [0.8, 1.5, 0.0], "blending": 3,
                 "angle3d": [0, 0, 180], "velocity": 1e-4,
                 "scaleVelocityBase": 1.0, "scaleVelocityFactor": 0.0}
        frames = [[0, 0, 1, 1, 0, 0, 1, 1]]
        self.assertIsNone(_sprite_entry(layer, {"type": 0}, [0, 0, 0], None, 0,
                                        frames, 1, 0, native_life=True))
        self.assertIsNone(_sprite_entry({**layer, "applyGlobalForces": True},
                                        {"type": 0}, [0, 0, 0], None, 0, frames, 1, 0,
                                        native_life=True, stretch_direction=[0.0, 1.0, 0.0]))
        self.assertIsNone(_sprite_entry({**layer, "angle3d": [90, 0, 0]},
                                        {"type": 0}, [0, 0, 0], None, 0, frames, 1, 0,
                                        native_life=True, stretch_direction=[0.0, 1.0, 0.0]))
        self.assertIsNone(_sprite_entry({**layer, "scaleVelocityBase": 2.0,
                                         "scaleVelocityFactor": 0.5,
                                         "velocityOverLife": 2.0},
                                        {"type": 0}, [0, 0, 0], None, 0, frames, 1, 0,
                                        native_life=True, stretch_direction=[0.0, 1.0, 0.0]))

    def test_long_quad_direction_applies_the_entity_rotation(self):
        rotation = np.array([[1.0, 0.0, 0.0],
                             [0.0, 0.0, -1.0],
                             [0.0, 1.0, 0.0]])
        self.assertEqual(np.round(_emitted_direction({"emissionVector": [0.0, 1.0, 0.0]},
                                                    rotation), 6).tolist(), [0.0, 0.0, 1.0])
        self.assertIsNone(_emitted_direction({"emissionVector": [0.0, 0.0, 0.0]}, rotation))

    def test_soft_particles_use_flag_and_shader_default(self):
        self.assertIsNone(_soft_depth_slope({"softParticles": False, "depthDifferenceSlope": 150.0}))
        self.assertEqual(_soft_depth_slope({"softParticles": True}), 2.0)
        self.assertEqual(_soft_depth_slope({"softParticles": True, "depthDifferenceSlope": 150.0}), 150.0)
        with self.assertRaisesRegex(ValueError, "depthDifferenceSlope"):
            _soft_depth_slope({"softParticles": True, "depthDifferenceSlope": float("nan")})

    def test_fixed_sprites_keep_native_blending_and_particle_orientation(self):
        layer = {"layerType": "particles", "isSingle": True, "particleOrientation": 2,
                 "life": 1, "startTime": 0, "endTime": 1, "size3d": [1, 1, 1]}
        frames = [[0, 0, 1, 1, 0, 0, 1, 1]]
        for mode, expected in {1: "alpha", 2: "rgb-add", 3: "additive", 5: "multiply",
                               7: "premultiplied", 8: "fuse-add", 4: None, 6: None}.items():
            with self.subTest(mode=mode):
                relaxed = _relaxed_layer({**layer, "blending": mode})
                sprite = _sprite_entry(relaxed, {"type": 0}, [0, 0, 0], None, 0, frames, 1, 0)
                if expected is None:
                    self.assertIsNone(sprite)
                else:
                    self.assertEqual(sprite["blend"], expected)
                    self.assertEqual(sprite["axes"], "x")

    def test_fused_blend_keeps_only_the_authored_mode_eight_edges(self):
        self.assertEqual(_fuse_blend_edges({"blending": 8, "fuseBlendAddEdges": [0, 1]}), [0.0, 1.0])
        self.assertIsNone(_fuse_blend_edges({"blending": 8}))
        self.assertIsNone(_fuse_blend_edges({"blending": 3, "fuseBlendAddEdges": [1, 0]}))
        with self.assertRaisesRegex(ValueError, "fuseBlendAddEdges"):
            _fuse_blend_edges({"blending": 8, "fuseBlendAddEdges": [0.5, 0.5]})

    def test_effect_sources_include_quality_and_vehicle_overrides(self):
        look = {"customEntities": {"slot": {"item": "base"}, "Low": {"slot": {"item": "low"}}},
                "override": {"gb": {"override": {"tank": {"customEntities": {
                    "slot": {"item": "alternate"}, "unused": {"item": "set_empty_dummy"},
                }}}}}}
        self.assertEqual(set(declared_attachment_parts(look)), {"base", "low", "alternate"})

    def test_nested_layers_keep_active_texture_dependencies(self):
        disabled = "~res:/Gfx/Particles/inactive"
        inherited = "~res:/Gfx/Particles/shared"
        emitter = {"layers": [{"flowmapPath": disabled, "enableFlow": False,
                               "maskSpritePath": inherited, "enableMask": False,
                               "innerEmitter": {"layers": [{"spritePath": inherited}]}}]}
        self.assertEqual(sprite_bindings(emitter_layers(emitter)), {disabled: False, inherited: True})

    def test_animation_header_checks_crc_and_preserves_clip_metadata(self):
        body = struct.pack("<fI", 11.0, 1) + b"native track payload"
        header = struct.pack("<4sIII", b"DVAF", 1, zlib.crc32(body), len(body))
        self.assertEqual(animation_clip(header + body), {"duration": 11.0, "trackCount": 1})
        with self.assertRaisesRegex(ValueError, "CRC"):
            animation_clip(header + body[:-1] + b"!")

    def test_inactive_prop_uses_authored_retracted_pose_without_playing_its_clip(self):
        glb = Glb()
        prop = glb.node("Spring")
        glb.nodes[prop].update({"translation": [0., 0., 2.], "scale": [1., 1., 1.]})
        records = {"attachmentSkins": [{"motion": "prop.anim", "joints": {"spring": prop}, "node": prop,
                                        "schedule": [], "showDuringMotion": True}]}
        channels = [
            {"target": "translation", "times": np.array([0., 1.]), "values": np.array([[0., 0., -1.], [0., 0., 2.]])},
            {"target": "scale", "times": np.array([0., 1.]), "values": np.array([[.01], [1.]])},
        ]
        clip = (1., [{"uid": "spring", "channels": channels}])
        with patch("export_attachment_motion.read_attachment_clip", return_value=clip):
            self.assertIsNone(add_attachment_animation(glb, Path("box.sc2.dvpl"), records, initial_clip_pose=True))
            self.assertEqual(glb.nodes[prop]["translation"], [0., 0., -1.])
            self.assertEqual(glb.nodes[prop]["scale"], [.01, .01, .01])
            self.assertEqual(glb.animations, [])
            extras = glb.nodes[prop]["extras"]
            self.assertEqual(extras["wotbAttachmentVisibility"], [(0., False)])
            schedule = [{"at": 3., "repeats": 1}, {"at": 3.5, "repeats": 0}, {"at": 6., "repeats": 1}]
            records["attachmentSkins"][0]["schedule"] = schedule
            motion = add_attachment_animation(glb, Path("box.sc2.dvpl"), records, initial_clip_pose=True)
            self.assertEqual(motion["wotbAttachmentMotion"], {"prop.anim": schedule})
            self.assertEqual(extras["wotbAttachmentVisibility"],
                             [(0., False), (3., True), (3.5, False), (6., True), (7., False)])
            self.assertEqual(len(glb.animations[0]["channels"]), 2)

    def test_skin_preserves_dava_bind_translation_and_authored_inverse(self):
        root_bind = np.array([[0, -1, 0, 3], [1, 0, 0, 4], [0, 0, 1, 5], [0, 0, 0, 1]])
        child_bind, authored_inverse, mount = np.eye(4), np.eye(4), np.eye(4)
        child_bind[:3, 3] = [6, 7, 8]
        authored_inverse[:3, 3] = [10, 11, 12]
        mount[:3, 3] = [2, 4, 6]

        def joint(uid, parent, bind, inverse):
            return {"joint.uid": uid, "joint.parentIndex": parent, "joint.bindPose": bind.T.tolist(),
                    "joint.invBindPose": inverse.T.tolist()}

        scene = {"#hierarchy": [{"name": "ghost", "components": {
            "0": {"comp.typename": "RenderComponent", "rc.renderObj": {
                "ro.batches": {"0000": {"rb.datasource": 1}},
                "skinnedObject.batch0.targetsData": {"$bytes": "01000000"},
            }},
            "1": {"comp.typename": "SkeletonComponent", "joints": {
                "0000": joint("root", 0xffffff, root_bind, np.eye(4)),
                "0001": joint("child", 0, child_bind, authored_inverse),
            }},
            "2": {"comp.typename": "MotionComponent", "motion.filepath": "ghost.anim"},
        }}]}
        scene["#hierarchy"].append(deepcopy(scene["#hierarchy"][0]))
        glb = Glb()
        with patch("export_tank_glb.Geometry") as geometry:
            geo = geometry.return_value
            geo.groups = {1: {}}
            geo.verts.return_value = np.array([[0, 0, 0, 0, 0, 1], [1, 0, 0, 0, 0, 1],
                                              [0, 1, 0, 0, 0, 1]], dtype=np.float32)
            geo.indices.return_value = [0, 1, 2]
            geo.uv_sets.return_value = []
            geo.skin.return_value = (np.zeros((3, 4), dtype=np.uint16),
                                     np.tile([1, 0, 0, 0], (3, 1)).astype(np.float32))
            _, stats, _ = export_visual(Path("ghost.sc2.dvpl"), glb, TexStore(Path("."), 0), "none", "ghost",
                                        scene=scene, initial_transform=mount, require_lod_component=False,
                                        attachment_skin=True)

        skin = glb.skins[0]
        root, child = (glb.nodes[index] for index in skin["joints"])
        np.testing.assert_allclose(root["translation"], [3, 4, 5])
        np.testing.assert_allclose(root["rotation"], [0, 0, np.sqrt(0.5), np.sqrt(0.5)])
        np.testing.assert_allclose(child["translation"], [6, 7, 8])
        accessor = glb.accessors[skin["inverseBindMatrices"]]
        view = glb.views[accessor["bufferView"]]
        inverse = np.frombuffer(glb.buf, dtype="<f4", count=32, offset=view["byteOffset"]).reshape(2, 4, 4)
        np.testing.assert_allclose(inverse[1].T, authored_inverse @ np.linalg.inv(mount))
        del inverse  # The animation exporter appends to the GLB buffer.
        tracks = [{"uid": "child", "channels": [{"target": "translation",
                   "times": np.array([0, 1]), "values": np.array([[6, 7, 8], [9, 10, 11]])}]}]
        with patch("export_attachment_motion.read_attachment_clip", return_value=(1.0, tracks)):
            add_attachment_animation(glb, Path("ghost.sc2.dvpl"), stats)
        self.assertEqual([channel["target"]["node"] for channel in glb.animations[0]["channels"]],
                         [glb.skins[0]["joints"][1], glb.skins[1]["joints"][1]])

    def test_dropped_skinned_batch_retracts_its_motion_record(self):
        root_bind = np.array([[0, -1, 0, 3], [1, 0, 0, 4], [0, 0, 1, 5], [0, 0, 0, 1]])
        child_bind = np.eye(4)
        child_bind[:3, 3] = [6, 7, 8]

        def joint(uid, parent, bind, inverse):
            return {"joint.uid": uid, "joint.parentIndex": parent, "joint.bindPose": bind.T.tolist(),
                    "joint.invBindPose": inverse.T.tolist()}

        def skeleton_scene(material_name):
            return {"#hierarchy": [{"name": "ghost", "components": {
                "0": {"comp.typename": "RenderComponent", "rc.renderObj": {
                    "ro.batches": {"0000": {"rb.datasource": 1, "rb.nmatname": material_name}},
                    "skinnedObject.batch0.targetsData": {"$bytes": "01000000"},
                }},
                "1": {"comp.typename": "SkeletonComponent", "joints": {
                    "0000": joint("root", 0xffffff, root_bind, np.eye(4)),
                    "0001": joint("child", 0, child_bind, np.eye(4)),
                }},
                "2": {"comp.typename": "MotionComponent", "motion.filepath": "ghost.anim"},
            }}]}

        def run(scene, **kwargs):
            glb = Glb()
            with patch("export_tank_glb.Geometry") as geometry:
                geo = geometry.return_value
                geo.groups = {1: {}}
                geo.verts.return_value = np.array([[0, 0, 0, 0, 0, 1], [1, 0, 0, 0, 0, 1],
                                                  [0, 1, 0, 0, 0, 1]], dtype=np.float32)
                geo.indices.return_value = [0, 1, 2]
                geo.uv_sets.return_value = []
                geo.skin.return_value = (np.zeros((3, 4), dtype=np.uint16),
                                         np.tile([1, 0, 0, 0], (3, 1)).astype(np.float32))
                return glb, export_visual(Path("ghost.sc2.dvpl"), glb, TexStore(Path("."), 0), "semantic",
                                          "ghost", scene=scene, image_format="png",
                                          require_lod_component=False, attachment_skin=True, **kwargs)

        # A missing albedo drops the only skinned batch: the record must not
        # survive or its MotionComponent clip would animate invisible joints.
        with tempfile.TemporaryDirectory() as temp:
            glb, (roots, stats, _) = run(skeleton_scene("stub"), skip_missing_base=True)
        self.assertEqual(roots, [])
        self.assertEqual(stats.get("skipped_missing_base"), 1)
        self.assertEqual(stats.get("attachmentSkins"), [])
        self.assertEqual(add_attachment_animation(glb, Path("ghost.sc2.dvpl"), stats), None)
        self.assertEqual(glb.animations, [])

        # A skinned batch that exports keeps the record (the retraction must
        # not discard healthy skins).
        glb, (roots, stats, _) = run(skeleton_scene("textured"))
        self.assertEqual(roots, [3])
        self.assertEqual(len(stats.get("attachmentSkins", ())), 1)

    def test_joint_rotations_preserve_angles_when_an_axis_dominates(self):
        angle = np.deg2rad(135)
        for axis, (a, b) in enumerate(((1, 2), (2, 0), (0, 1))):
            with self.subTest(axis=axis):
                matrix = np.eye(4)
                matrix[a, a] = matrix[b, b] = np.cos(angle)
                matrix[b, a] = np.sin(angle)
                matrix[a, b] = -matrix[b, a]
                expected = np.zeros(4)
                expected[axis] = np.sin(angle / 2)
                expected[3] = np.cos(angle / 2)
                _, q, _ = matrix_trs(matrix)
                np.testing.assert_allclose(q, expected)

    def test_rate_effect_exports_runtime_fields_and_anchor_without_geometry(self):
        emitter = {"layers": [{"activeLODS": [True, True, True, True], "spritePath": "sprite"}]}
        scene = {"#hierarchy": [{"name": "turret_01", "#hierarchy": [{"name": "emitter", "components": {
            "0": {"comp.typename": "ParticleEffectComponent", "pe.effectDuration": 3,
                  "pe.repeatsCount": 0xffffffff, "pe.startFromTime": 0.5,
                  "pe.emitters": [{"emitter.position": [1, 2, 3]}]},
        }}]}]}
        frames = [[0, 0, 1, 1, 0, 0, 1, 1]]
        glb = Glb()
        with (patch("export_attachment_particles._emitter", return_value=emitter),
              patch("export_attachment_particles._atlas", return_value=(b"pixels", frames)),
              patch("export_attachment_particles._particle_sprite", return_value={"size": [1, 1]})):
            particles, sprites, diagnostics = export_attachment_particles(
                scene, Path("source.sc2.dvpl"), glb, Path("."), track_pose=True)
        self.assertEqual(sprites, [])
        self.assertEqual(diagnostics, {"rendered": 1})
        self.assertEqual(particles, [{"particles": True, "size": [1, 1], "texture": 0,
                                     "frames": frames, "position": [1, 2, 3], "duration": 3,
                                     "offset": 0, "prewarm": 0.5, "basis": [0, 0, 0, 1],
                                     "poseAnchor": "turret_01"}])
        payload = glb.finish([], "particle test", scene_extras={"ambientParticles": particles})
        length, = struct.unpack_from("<I", payload, 12)
        asset = json.loads(payload[20:20 + length])
        self.assertNotIn("meshes", asset)
        self.assertNotIn("nodes", asset["scenes"][0])
        self.assertEqual(asset["scenes"][0]["extras"]["ambientParticles"], particles)

    def test_joint_bound_particles_preserve_local_offset_without_inheriting_scale(self):
        effect = {"name": "glow", "components": {
            "0": {"comp.typename": "ParticleEffectComponent", "pe.effectDuration": 3,
                  "pe.repeatsCount": 0xffffffff, "pe.startFromTime": 0,
                  "pe.attachementToJoint": "node-muzzle", "pe.inheritScale": False,
                  "pe.emitters": [{"emitter.position": [1, 0, 0]}]},
            "1": {"comp.typename": "TransformComponent", "tc.localTranslation": [2, 3, 4],
                  "tc.localRotation": [0, 0, 0, 1], "tc.localScale": [0.01, 0.01, 0.01]},
        }}
        owner = {"name": "armature", "#hierarchy": [effect, {"name": "sibling", "#hierarchy": [deepcopy(effect)]}]}
        scene = {"#hierarchy": [owner]}
        layer = {"isSingle": True, "activeLODS": [True, True, False, False],
                 "layerType": "particles", "life": 1, "endTime": 2, "size3d": [0.15, 0.15, 1.0],
                 "spritePath": "sprite", "particleOrientation": 2, "blending": 3}
        glb = Glb()
        joint_index = glb.node("muzzle")
        with (patch("export_attachment_particles._emitter", return_value={"type": 0, "layers": [layer]}),
              patch("export_attachment_particles._atlas", return_value=(b"pixels", [[0, 0, 1, 1, 0, 0, 1, 1]]))):
            particles, sprites, stats = export_attachment_particles(
                scene, Path("source.sc2.dvpl"), glb, Path("."),
                joint_nodes={id(owner): {"node-muzzle": joint_index}})
        self.assertEqual(particles, [])
        self.assertEqual(stats, {"rendered_sprite": 2})
        entry, = glb.nodes[joint_index]["extras"]["ambientSprites"]
        self.assertEqual(entry["position"], [2, 3, 4])
        self.assertEqual(entry["size"], [0.15, 0.15])
        self.assertEqual(entry["emitterOffset"], [1, 0, 0])
        self.assertIs(entry["ignoreWorldScale"], True)
        fallback, = sprites
        np.testing.assert_allclose(fallback["position"], [2.01, 3, 4])
        self.assertNotIn("emitterOffset", fallback)

        owner["#hierarchy"][1]["components"] = {"0": {"comp.typename": "SkeletonComponent", "joints": {
            "0": {"joint.uid": "node-muzzle"}}}}
        with (patch("export_attachment_particles._emitter", return_value={"type": 0, "layers": [layer]}),
              patch("export_attachment_particles._atlas", return_value=(b"pixels", [[0, 0, 1, 1, 0, 0, 1, 1]]))):
            _, sprites, stats = export_attachment_particles(scene, Path("source.sc2.dvpl"), glb, Path("."),
                joint_nodes={id(owner): {"node-muzzle": joint_index}})
        self.assertEqual(sprites, [])
        self.assertEqual(stats, {"rendered_sprite": 1, "unsupported_particle_joint": 1})

    def test_timed_switch_particles_follow_their_own_exported_branch(self):
        def branch(name):
            return {"name": name, "components": {"0": {"comp.typename": "ParticleEffectComponent",
                "pe.effectDuration": 3, "pe.repeatsCount": 0xffffffff, "pe.startFromTime": 0,
                "pe.emitters": [{"emitter.position": [0, 0, 0]}]}}}

        first, reset, unused = map(branch, ("first", "reset", "unused"))
        scene = {"#hierarchy": [{"name": "switch", "components": {"0": {
            "comp.typename": "StateSwitcherComponent", "ssc.activeState": 0,
            "ssc.state0": "first", "ssc.state1": "reset", "ssc.state2": "unused"}},
            "#hierarchy": [first, reset, unused]}]}
        glb = Glb()
        first_node = glb.node("first")
        reset_node = glb.node("reset")
        emitter = {"layers": [{"activeLODS": [True] * 4, "spritePath": "sprite"}]}
        with (patch("export_attachment_particles._emitter", return_value=emitter),
              patch("export_attachment_particles._atlas", return_value=(b"pixels", [[0, 0, 1, 1, 0, 0, 1, 1]])),
              patch("export_attachment_particles._particle_sprite", return_value={"size": [1, 1]})):
            particles, sprites, stats = export_attachment_particles(scene, Path("source.sc2.dvpl"), glb, Path("."),
                effect_starts={id(first): EffectStart(0, False), id(reset): EffectStart(0.25, True), id(unused): 0},
                branch_nodes={id(first): first_node, id(reset): reset_node})
        self.assertEqual((particles, sprites), ([], []))
        self.assertEqual(stats, {"rendered": 2})
        first_particle, = glb.nodes[first_node]["extras"]["ambientParticles"]
        reset_particle, = glb.nodes[reset_node]["extras"]["ambientParticles"]
        self.assertEqual(first_particle["offset"], 0)
        self.assertEqual(reset_particle["offset"], 0.25)

    def test_particle_preview_obeys_the_authored_branch_delay_and_layer_flags(self):
        effect = {"name": "effect", "components": {
            "0": {"comp.typename": "ParticleEffectComponent", "pe.effectDuration": 3,
                  "pe.repeatsCount": 0xffffffff, "pe.startFromTime": 0,
                  "pe.emitters": [{"emitter.position": [0, 0, 0]}]},
        }}
        action = {"comp.typename": "ActionComponent", "0000": {
            "act.type": 1, "act.event": 2, "act.userEventId": "TankIsShownInNewScreen",
            "act.delay": 7.25, "act.entityName": "*** Self ***",
        }}
        scene = {"#hierarchy": [
            {"name": "a", "#hierarchy": [effect]},
            {"name": "b", "components": {"0": action}, "#hierarchy": [deepcopy(effect)]},
        ]}
        layer = {"isSingle": True, "activeLODS": [True, True, True, True],
                 "spritePath": "sprite", "particleOrientation": 2, "blending": 8}
        emitter = {"layers": [layer, {**layer, "isDisabled": True}]}
        with (patch("export_attachment_particles._emitter", return_value=emitter),
              patch("export_attachment_particles._atlas", return_value=(b"pixels", [])),
              patch("export_attachment_particles._sprite_entry", return_value={"texture": 0}) as convert):
            _, sprites, _ = export_attachment_particles(scene, Path("source.sc2.dvpl"), Glb(), Path("."))
        self.assertEqual(sprites, [{"texture": 0}])
        self.assertEqual(convert.call_args.args[0], layer)
        self.assertEqual(convert.call_args.args[-2], 7.25)
        scene["#hierarchy"][0]["components"] = {"0": deepcopy(action)}
        self.assertEqual(_preview_particle_starts(scene), {})
        del scene["#hierarchy"][0]["components"]
        action["0000"]["act.entityName"] = "effect"
        self.assertEqual(_preview_particle_starts(scene), {})

    def test_attachment_actions_only_start_the_selected_event_target(self):
        def effect(name):
            return {"name": name, "components": {"0": {"comp.typename": "ParticleEffectComponent"}}}

        def action(kind, trigger, name, target, delay=0, repeats=-1):
            return {"act.type": kind, "act.event": trigger, "act.userEventId": name,
                    "act.entityName": target, "act.delay": delay, "act.stopAfterNRepeats": repeats}

        idle, hit, damage = (effect(name) for name in ("idle", "hit", "damage"))
        scene = {"#hierarchy": [{"name": "root", "components": {"0": {
            "comp.typename": "ActionComponent",
            "0": action(1, 1, "UnusedAddedEventName", "idle"),
            "1": action(1, 2, "AttackerDamagedEnemy", "mount->hit", 0.5, 2),
            "2": action(4, 2, "AttackerDamagedEnemy", "idle"),
            "3": action(1, 2, "PlayerHasDamageFromEnemy", "damage", 0, 1),
        }}, "#hierarchy": [idle, {"name": "mount", "#hierarchy": [hit]}, damage]}]}
        actions, unsupported = attachment_actions(scene)
        self.assertFalse(unsupported)
        starts, partial = apply_attachment_preview(scene, actions, ())
        self.assertFalse(partial)
        self.assertEqual(starts, {id(idle): EffectStart(0, False), id(hit): None, id(damage): None})
        starts, partial = apply_attachment_preview(scene, actions, ("AttackerDamagedEnemy",))
        self.assertFalse(partial)
        self.assertEqual(starts, {id(idle): None, id(hit): EffectStart(0.5, False, 2), id(damage): None})

    def test_preview_states_collect_events_from_body_and_mounted_parts(self):
        def action(kind, event, name, target="*** Self ***"):
            return {"act.type": kind, "act.event": event, "act.userEventId": name,
                    "act.entityName": target, "act.delay": 0, "act.stopAfterNRepeats": -1}

        body = {"#hierarchy": [{"name": "propeller", "components": {
            "0": {"comp.typename": "ActionComponent",
                  "0000": action(6, 2, "TankAliveInBattle"),
                  "0001": action(7, 2, "TankDeadInBattle")},
            "1": {"comp.typename": "MotionComponent"}}}]}
        part = {"#hierarchy": [{"name": "gear", "components": {
            "0": {"comp.typename": "ActionComponent", "0000": action(6, 2, "OnShoot")},
            "1": {"comp.typename": "MotionComponent"}}}]}
        self.assertEqual(preview_states(body, part), ("garage", "battle", "destroyed", "shoot"))
        self.assertEqual(preview_states({}), ())
        # A target the resolver cannot bind stays pending instead of creating a state.
        broken = {"#hierarchy": [{"name": "root", "components": {
            "0": {"comp.typename": "ActionComponent",
                  "0000": action(6, 2, "KillEnemy", "missing")}}}]}
        self.assertEqual(preview_states(broken), ())

    def test_unmapped_targets_preserve_owner_scoped_relays(self):
        relayed, unrelated, ambiguous = {}, {}, {}
        actions = [
            Action((), 10, "OnShoot", 0, 1, owner=1, relay="LoopEvent"),
            Action((relayed,), 6, "LoopEvent", 1, -1, owner=1),
            Action((unrelated,), 6, "LoopEvent", 1, -1, owner=2),
            Action((ambiguous,), 1, "OnShoot", 0, 1, owner=1, ambiguous=True),
        ]
        self.assertEqual(unmapped_action_targets(actions), {id(unrelated)})

    def test_unhandled_action_can_be_reported_without_resolving_it(self):
        scene = {"#hierarchy": [{"components": {"0": {
            "comp.typename": "ActionComponent",
            "0000": {"act.type": 13, "act.event": 2, "act.userEventId": "OnShoot"},
        }}}]}
        self.assertEqual(attachment_actions(scene, report_unsupported=True), ([], {"OnShoot"}))
        self.assertEqual(attachment_actions(scene), ([], set()))

    def test_static_camouflage_replays_added_particle_start(self):
        scene = {"#dataNodes": [{"configArchive_0": {"configName": "Skin_01"}}], "#hierarchy": [{
            "name": "effect", "components": {
                "0": {"comp.typename": "ActionComponent", "0": {
                    "act.type": 1, "act.event": 1, "act.entityName": "*** Self ***",
                    "act.delay": 0.5, "act.stopAfterNRepeats": 1}},
                "1": {"comp.typename": "ParticleEffectComponent"},
            },
        }]}

        def collect(scene, source, glb, root, *, effect_starts, **kwargs):
            effect, = scene["#hierarchy"]
            self.assertEqual(effect_starts, {id(effect): EffectStart(0.5, True, 1)})
            return [], [], {}

        with (tempfile.TemporaryDirectory() as directory,
              patch("export_tank_camouflage.export_visual",
                    side_effect=lambda source, glb, *_args, **_kwargs: ([glb.node("body")], {}, None)),
              patch("export_attachment_particles.export_attachment_particles", side_effect=collect) as effects):
            root = Path(directory)
            result = export_preset(root, root, root / "tank.sc2.dvpl", scene, {"preset": "Skin_01"}, {})
        effects.assert_called_once()
        self.assertNotIn("previewStates", result)
        self.assertFalse(result["partial"])

    def test_part_marks_an_unsupported_named_event_without_advertising_it(self):
        scene = {"#hierarchy": [{"name": "root", "components": {"0": {
            "comp.typename": "ActionComponent",
            "0": {"act.type": 13, "act.event": 2, "act.userEventId": "OnShoot"},
        }}}]}
        with (tempfile.TemporaryDirectory() as directory,
              patch("export_tank_attachments.scene_at", return_value=scene),
              patch("export_tank_attachments.export_visual",
                    side_effect=lambda source, glb, *_args, **_kwargs: ([glb.node("part")], {}, None))):
            root = Path(directory)
            (root / "parts").mkdir()
            (root / "part.scg.dvpl").touch()
            result = export_attachment_part(root, root, "~res:/part.sc2")
            payload = (root / result["file"]).read_bytes()
            length, = struct.unpack_from("<I", payload, 12)
            document = json.loads(payload[20:20 + length])
        self.assertNotIn("states", result)
        self.assertTrue(result["partial"])
        info = document["scenes"][0]["extras"]["wotbPreviewSupport"]
        self.assertEqual(info, {"schema": 1, "source": "~res:/part.sc2", "partial": True,
                                "actionPartial": True, "unboundChannels": 0, "particles": {}})

    def test_scenario_motion_activates_particles_and_returns_to_idle_at_sequence_finish(self):
        def function(function_name, **defaults):
            return {"type": "ScenarioFunctionNode", "node": {
                "scenarioFunctionNode.className": "Entity", "scenarioFunctionNode.functionName": function_name,
                "defaults": {key: {"any.type": "String" if isinstance(value, str) else "int64",
                                    "any.value": value} for key, value in defaults.items()},
            }}

        nodes = {
            "event": {"type": "ScenarioEventNode", "node": {"ScenarioEventNode.eventName": "Custom",
                      "defaults": {"Event Name": {"any.type": "String", "any.value": "KillEnemy"}}}},
            "current": {"type": "ScenarioSceneInfoNode", "node": {
                "scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}},
            "activate": function("ActivateState", state=1),
            "find": function("FindChildByName", name="celebrate"),
            "motion": function("StartAnimation", repeats=1),
        }

        def connect(left, left_pin, right, right_pin):
            for entry, pin, target, outgoing in ((left, left_pin, right, right_pin), (right, right_pin, left, left_pin)):
                links = nodes[entry].setdefault("connections", {})
                links[str(len(links))] = {"pinIn": pin, "pinOut": outgoing, "target": target}

        connect("event", "event", "activate", "exec")
        connect("current", "entity", "activate", "entity")
        connect("activate", "exit", "motion", "exec")
        connect("current", "entity", "find", "entity")
        connect("find", "result", "motion", "entity")

        switch = {"comp.typename": "StateSwitcherComponent", "ssc.activeState": 0, "ssc.statesCount": 2,
                  "ssc.state0": "idle", "ssc.state1": "celebrate"}
        effect = {"name": "fireworks", "components": {"0": {"comp.typename": "ParticleEffectComponent"}}}
        animation = {"name": "celebrate", "components": {
            "0": {"comp.typename": "MotionComponent", "motion.filepath": "celebrate.anim"},
            "1": {"comp.typename": "ActionComponent", "0": {
                "act.type": 9, "act.event": 8, "act.entityName": "root", "act.delay": 0,
                "act.switchIndex": 0, "act.stopAfterNRepeats": -1}},
        }, "#hierarchy": [effect]}
        scene = {"#sceneComponents": {"0": {"ssc.scripts": {"script": {"nodes": nodes}}}},
                 "#hierarchy": [{"name": "root", "components": {
                     "0": switch, "1": {"comp.typename": "ScenarioComponent", "scenario.scriptId": "script"},
                     "2": {"comp.typename": "ActionComponent", "0": {
                         "act.type": 1, "act.event": 11, "act.stateActivated": 1, "act.delay": 0.5,
                         "act.entityName": "celebrate->fireworks", "act.stopAfterNRepeats": 1}},
                 }, "#hierarchy": [{"name": "idle"}, animation]}]}
        self.assertEqual(preview_states(scene), ("garage", "battle", "kill"))
        actions, pending = attachment_actions(scene, report_unsupported=True)
        self.assertFalse(pending)
        self.assertEqual(apply_attachment_preview(scene, actions, ())[0], {id(effect): None})
        timelines, motion = {}, {}
        with patch("export_attachment_motion.read_attachment_clip", return_value=(2., [])):
            starts, partial = apply_attachment_preview(scene, actions, ("KillEnemy",), motion_starts=motion,
                                                       switch_timelines=timelines, source=Path("root.sc2.dvpl"))
        self.assertFalse(partial)
        self.assertEqual(starts, {id(effect): EffectStart(0.5, True, 1)})
        self.assertEqual(motion, {id(animation): [{"at": 0, "repeats": 1}]})
        self.assertEqual(timelines, {id(switch): [(0., 1), (2., 0)]})

    def test_switch_action_alias_uses_the_existing_trigger_and_target_rules(self):
        switch = {"comp.typename": "StateSwitcherComponent", "ssc.activeState": 0,
                  "ssc.state0": "closed", "ssc.state1": "open"}
        action = {"act.type": 9, "act.event": 2, "act.userEventId": "OnShoot",
                  "act.entityName": "*** Self ***", "act.delay": 0,
                  "act.switchIndex": 1, "act.stopAfterNRepeats": -1}
        scene = {"#hierarchy": [{"name": "hatch", "components": {
            "0": switch,
            "1": {"comp.typename": "ActionComponent", "0": action,
                  "1": {**action, "act.event": 8, "act.userEventId": "UnknownTrigger", "act.switchIndex": 0},
                  "2": {**action, "act.userEventId": "KillEnemy", "act.switchIndex": 2}},
        }}]}

        actions, pending = attachment_actions(scene, report_unsupported=True)
        self.assertEqual([value.kind for value in actions], [8])
        self.assertEqual(pending, {"UnknownTrigger", "KillEnemy"})
        self.assertEqual(preview_states(scene), ("garage", "battle", "shoot"))
        _, partial = apply_attachment_preview(scene, actions, ("OnShoot",))
        self.assertFalse(partial)
        self.assertEqual(switch["ssc.activeState"], 1)

    def test_native_flow_quad_bakes_the_client_atlas_clock_and_mask(self):
        effect = {"name": "flow", "components": {"0": {
            "comp.typename": "ParticleEffectComponent", "pe.effectDuration": 1.,
            "pe.repeatsCount": 0xffffffff, "pe.startFromTime": 0, "pe.inheritScale": False,
            "pe.emitters": [{"emitter.position": [0, 0, 0]}]}}}
        layer = {"layerType": "particles", "activeLODS": [True] * 4, "spritePath": "sprite",
                 "spriteSampler": 0x201150, "flowmapPath": "flow", "flowmapSampler": 0x201150,
                 "maskSpritePath": "mask", "maskSampler": 0x201150, "enableMask": True,
                 "enableFlow": True, "enableFlowAnimation": True, "frameOverLifeEnabled": True,
                 "loopSpriteAnimation": True, "blending": 1, "particleOrientation": 1,
                 "number": 120, "life": .05, "startTime": 0., "endTime": .1,
                 "size3d": [1, 1, 1], "alphaOverLife": 1., "frameOverLifeFPS": 30}
        emitter = {"name": "flame", "type": 1, "size": [1, 1, 0], "emissionVector": [0, 0, 1],
                   "layers": [layer]}
        atlas = (b"pixels", [[0, 0, .5, 1], [.5, 0, .5, 1]])
        entries = []
        glb = Glb()
        with (patch("export_attachment_particles._emitter", return_value=emitter),
              patch("export_attachment_particles._atlas", return_value=atlas),
              patch("export_attachment_flow._atlas", return_value=atlas)):
            particles, sprites, stats = export_attachment_particles(
                {"#hierarchy": [effect]}, Path("source.sc2.dvpl"), glb, Path("."),
                effect_starts={id(effect): 0.}, mesh_entries=entries)

        self.assertEqual((particles, sprites), ([], []))
        self.assertEqual(stats, {"rendered_native_flow": 1})
        self.assertTrue(entries)
        row = entries[0]
        self.assertTrue(row["single"])
        self.assertTrue(row["loopFrames"])
        self.assertEqual(row["rect"], [0, 0, .5, 1])
        self.assertEqual(row["nativeAtlas"]["flowFrames"], [[0, 0, .5, 1], [.5, 0, .5, 1]])
        # The client's mask channel only applies to mesh particle layers.
        self.assertNotIn("maskFrames", row["nativeAtlas"])
        self.assertEqual(len(row["nativeAtlas"]["keys"]), math.ceil(.05 / (1 / 60)) + 1)
        self.assertTrue(all(len(key) == 9 for key in row["nativeAtlas"]["keys"]))
        self.assertAlmostEqual(row["nativeAtlas"]["keys"][0][0], 0.)
        self.assertIsNone(row["motion"]["facing"])
        self.assertIn("mesh", row)
        self.assertIn("texture", row)

    def test_emitter_rotation_rotates_the_spawn_offset(self):
        effect = {"name": "rotated", "components": {"0": {
            "comp.typename": "ParticleEffectComponent", "pe.effectDuration": 1.,
            "pe.repeatsCount": 0xffffffff, "pe.startFromTime": 0, "pe.inheritScale": False,
            "pe.emitters": [{"emitter.position": [1, 0, 0],
                             "emitter.rotation": [0, 0, 2 ** -.5, 2 ** -.5]}]}}}
        layer = {"layerType": "particles", "isSingle": True, "activeLODS": [True] * 4,
                 "spritePath": "sprite", "spriteSampler": 0x201150,
                 "particleOrientation": 2, "blending": 3, "size3d": [.1, .2, 0],
                 "life": 1., "startTime": 0., "endTime": .1, "alphaOverLife": 1.,
                 "colorOverLife": 0xffffffff, "frameOverLifeFPS": 0}
        emitter = {"type": 0, "layers": [layer]}
        with (patch("export_attachment_particles._emitter", return_value=emitter),
              patch("export_attachment_particles._atlas",
                    return_value=(b"pixels", [[0, 0, 1, 1]]))):
            _, sprites, stats = export_attachment_particles(
                {"#hierarchy": [effect]}, Path("source.sc2.dvpl"), Glb(), Path("."),
                effect_starts={id(effect): 0.})

        self.assertEqual(stats, {"rendered_sprite": 1})
        np.testing.assert_allclose(sprites[0]["position"], [0, 1, 0], atol=1e-6)

    def test_fixed_sprite_binds_flow_and_noise_atlases(self):
        effect = {"name": "sprite", "components": {"0": {
            "comp.typename": "ParticleEffectComponent", "pe.effectDuration": 1.,
            "pe.repeatsCount": 0xffffffff, "pe.startFromTime": 0, "pe.inheritScale": False,
            "pe.emitters": [{"emitter.position": [0, 0, 0]}]}}}
        layer = {"layerType": "particles", "isSingle": True, "activeLODS": [True] * 4,
                 "spritePath": "sprite", "spriteSampler": 0x201150,
                 "particleOrientation": 2, "blending": 3, "size3d": [.1, .2, 0],
                 "life": 1., "startTime": 0., "endTime": .1, "alphaOverLife": 1.,
                 "colorOverLife": 0xffffffff, "frameOverLifeFPS": 0,
                 "enableFlow": True, "flowmapPath": "flow", "flowmapSampler": 0x201150,
                 "flowSpeed": .5, "flowOffset": 1.,
                 "enableUvScale": True, "uvScale": [2., 3.],
                 "enableUvScroll": True, "uvScrollSpeed": [.1, .2],
                 "enableNoise": True, "noisePath": "noise", "noiseSampler": 0x201150,
                 "noiseScale": .02, "enableNoiseScroll": True,
                 "noiseUScrollSpeed": 1., "noiseVScrollSpeed": 1.}
        emitter = {"type": 0, "layers": [layer]}
        with (patch("export_attachment_particles._emitter", return_value=emitter),
              patch("export_attachment_particles._atlas",
                    return_value=(b"pixels", [[0, 0, 1, 1]]))):
            _, sprites, stats = export_attachment_particles(
                {"#hierarchy": [effect]}, Path("source.sc2.dvpl"), Glb(), Path("."),
                effect_starts={id(effect): 0.})

        self.assertEqual(stats, {"rendered_sprite": 1})
        row = sprites[0]
        self.assertEqual(row["flow"]["speed"], .5)
        self.assertEqual(row["flow"]["strength"], 1.)
        self.assertEqual(row["flow"]["rect"], [0, 0, 1, 1])
        self.assertEqual(row["flow"]["uvScale"], [2., 3.])
        self.assertEqual(row["flow"]["uvSpeed"], [.1, .2])
        self.assertIn("texture", row["flow"])
        self.assertEqual(row["noise"]["speed"], [1., 1.])
        self.assertEqual(row["noise"]["strength"], .02)
        self.assertIn("texture", row["noise"])

    def test_unmapped_native_flow_flags_fall_back_instead_of_guessing(self):
        effect = {"name": "flow", "components": {"0": {
            "comp.typename": "ParticleEffectComponent", "pe.effectDuration": 1.,
            "pe.repeatsCount": 0xffffffff, "pe.startFromTime": 0, "pe.inheritScale": False,
            "pe.emitters": [{"emitter.position": [0, 0, 0]}]}}}
        layer = {"layerType": "particles", "activeLODS": [True] * 4, "spritePath": "sprite",
                 "spriteSampler": 0x201150, "flowmapPath": "flow", "flowmapSampler": 0x201150,
                 "enableFlow": True, "enableFlowAnimation": True, "frameOverLifeEnabled": True,
                 "loopSpriteAnimation": True, "blending": 1, "particleOrientation": 1,
                 "enableNoise": True, "number": 120, "life": .05, "startTime": 0.,
                 "endTime": .1, "size3d": [1, 1, 1], "alphaOverLife": 1., "frameOverLifeFPS": 30}
        emitter = {"name": "flame", "type": 1, "size": [1, 1, 0], "emissionVector": [0, 0, 1],
                   "layers": [layer]}
        entries = []
        with (patch("export_attachment_particles._emitter", return_value=emitter),
              patch("export_attachment_particles._atlas",
                    return_value=(b"pixels", [[0, 0, .5, 1], [.5, 0, .5, 1]])),
              patch("export_attachment_flow._atlas",
                    return_value=(b"pixels", [[0, 0, .5, 1], [.5, 0, .5, 1]]))):
            _, _, stats = export_attachment_particles(
                {"#hierarchy": [effect]}, Path("source.sc2.dvpl"), Glb(), Path("."),
                effect_starts={id(effect): 0.}, mesh_entries=entries)

        self.assertEqual(entries, [])
        self.assertNotIn("rendered_native_flow", stats)

    def test_material_uv_scaling_only_applies_to_mesh_layers(self):
        layer = {"frameOverLifeFPS": 0, "enableUvScale": True, "uvScale": [2, 2],
                 "enableUvScroll": True, "uvScrollSpeed": [1, 0]}
        sprite = material_track(layer, 0., .05, 2, random.Random(7), mesh=False, has_mask=False)
        mesh = material_track(layer, 0., .05, 2, random.Random(7), mesh=True, has_mask=False)
        self.assertEqual(sprite[0][1:3], [1., 1.])
        self.assertEqual(sprite[-1][3:5], [0., 0.])
        self.assertEqual(mesh[0][1:3], [2., 2.])
        self.assertGreater(mesh[-1][3], 0.)
        self.assertEqual(mesh[-1][4], 0.)

    def test_single_mesh_reuses_exact_loop_windows_and_active_material_channels(self):
        from export_attachment_particles import _stationary_mesh_entry, _styled_mesh_entries

        layer = {"layerType": "mesh", "particleOrientation": 8, "cullMode": 0, "blending": 1,
                 "isSingle": True, "isLooped": True, "deltaTime": 2., "loopEndTime": 6.,
                 "startTime": 0., "endTime": .1, "life": 1., "colorRandom": 0xffffffff,
                 "inheritPosition": True, "inheritChangesRotation": True}
        args = ({"type": 0}, np.eye(4), np.zeros(3), 1., 8., 0.)
        plain = _stationary_mesh_entry(layer, *args)
        self.assertTrue(plain["doubleSided"])
        self.assertEqual(plain["blend"], "alpha")
        self.assertEqual(plain["singleLoop"], {"gap": 2., "finish": 6.})
        scroll = {**layer, "enableUvScroll": True, "uvScrollSpeed": [1., -2.], "noiseScaleVariation": .2}
        moving, = _styled_mesh_entries(scroll, *args)
        self.assertEqual(moving["singleLoop"], plain["singleLoop"])
        self.assertEqual(moving["end"], .1)
        self.assertEqual(moving["motion"]["keys"][-1][9:11], [1., -2.])
        self.assertIsNone(_styled_mesh_entries({**scroll, "enableNoise": True}, *args))
        for change in ({"deltaTime": .5}, {"loopVariation": .1}, {"deltaVariation": 1.},
                       {"loopEndTime": .05}, {"cullMode": 1}):
            self.assertIsNone(_stationary_mesh_entry({**layer, **change}, *args))
            self.assertIsNone(_styled_mesh_entries({**scroll, **change}, *args))

    def test_looped_fixed_sprite_uses_the_loop_window_and_camera_default(self):
        layer = {"layerType": "particles", "isSingle": True, "particleOrientation": 0,
                 "isLooped": True, "loopEndTime": 2., "size3d": [1, 1, 0], "life": 1.,
                 "startTime": 0., "endTime": 1., "blending": 3, "colorOverLife": 0xffffffff,
                 "alphaOverLife": 1., "frameOverLifeFPS": 0}
        entry = _sprite_entry(layer, {"type": 0}, [0, 0, 0], [0, 0, 0, 1], 0,
                              [[0, 0, 1, 1]], 3., 0., native_life=True)
        self.assertEqual(entry["duration"], 2.)
        self.assertEqual(entry["end"], 2.)
        self.assertEqual(entry["life"], 1.)
        self.assertEqual(entry["axes"], "camera")

        delayed = _sprite_entry({**layer, "startTime": .5}, {"type": 0}, [0, 0, 0],
                            [0, 0, 0, 1], 0, [[0, 0, 1, 1]], 3., 0., native_life=True)
        self.assertEqual(delayed["start"], .5)
        self.assertIsNone(_sprite_entry({**layer, "loopVariation": 1.}, {"type": 0}, [0, 0, 0],
                                        [0, 0, 0, 1], 0, [[0, 0, 1, 1]], 3., 0.,
                                        native_life=True))

    def test_preview_events_replay_battle_prefix_and_league_entry(self):
        self.assertEqual(preview_events("garage", []),
                         ("TankAliveInHangar", "TankIsShownInNewScreen"))
        self.assertEqual(preview_events("kill", []), ("TankAliveInBattle", "KillEnemy"))
        self.assertEqual(preview_events("bronze", []), ("VehicleHasBronzeLeague",))
        league = [Action((), 8, "VehicleHasNoLeague", 0.0, -1)]
        self.assertEqual(preview_events("garage", league),
                         ("VehicleHasNoLeague", "TankAliveInHangar", "TankIsShownInNewScreen"))

    def test_mesh_burst_integrates_gravity_after_position_and_keeps_birth_spacing(self):
        emitter = {"type": 0, "emissionVector": [0, 1, 0]}
        layer = {"particleOrientation": 8, "cullMode": 2, "blending": 1, "startTime": 0.1,
                 "endTime": 0.21, "number": 20, "life": 0.3, "velocity": 3, "spin3d": [0, 0, 60],
                 "forces": [{"forceIsActive": True, "forceType": "grav", "dragForceTimingType": "ovr_layer",
                             "isGlobal": False, "dragForceInfinityRange": True, "worldAlign": True,
                             "startTime": 0, "endTime": 3, "dragForceLine": [18, 0, 0]}]}
        rows = _moving_mesh_entries(layer, emitter, np.eye(4), np.array([1, 2, 3]), 1, 1, 0.4)
        self.assertEqual(len(rows), 2)
        first, second = rows
        self.assertAlmostEqual(second["start"] - first["start"], 0.05)
        self.assertEqual(first["matrix"][12:15], [1, 2, 3])
        np.testing.assert_allclose(first["motion"]["keys"][1][:3], [0, 0.05, 0])
        np.testing.assert_allclose(first["motion"]["keys"][2][:3], [0, 0.10, -0.005])
        self.assertAlmostEqual(first["motion"]["keys"][2][5], np.radians(2), places=6)
        layer["forces"][0]["dragForceInfinityRange"] = False
        self.assertIsNone(_moving_mesh_entries(layer, emitter, np.eye(4), np.zeros(3), 1, 1, 0))

    def test_attachment_relay_preserves_delays_and_positive_cycle(self):
        def action(kind, event, target="*** Self ***", delay=0, relay=""):
            return {"act.type": kind, "act.event": 2, "act.userEventId": event,
                    "act.entityName": target, "act.delay": delay, "act.stopAfterNRepeats": 1,
                    "act.eventToTrigger": relay}

        def effect(name):
            return {"name": name, "components": {"0": {"comp.typename": "ParticleEffectComponent"}}}

        first, second = effect("first"), effect("second")
        owner = {"name": "projector", "components": {
            "0": {"comp.typename": "ActionComponent",
                  "0": action(1, "show", "first"), "1": action(10, "show", delay=4, relay="second"),
                  "2": action(1, "second", "second"), "3": action(10, "second", delay=16, relay="show"),
                  "4": action(6, "hit")},
            "1": {"comp.typename": "MotionComponent"},
        }, "#hierarchy": [first, second]}
        scene = {"#hierarchy": [owner]}
        actions, unsupported = attachment_actions(scene)
        self.assertFalse(unsupported)
        motions, cycles = {}, []
        starts, partial = apply_attachment_preview(scene, actions, ("show",), motion_starts=motions,
                                                   particle_loop_times=cycles)
        self.assertFalse(partial)
        self.assertEqual(cycles, [20])
        self.assertEqual(starts, {id(first): EffectStart(0, True, 1), id(second): EffectStart(4, True, 1)})
        self.assertEqual(motions, {id(owner): []})
        _, partial = apply_attachment_preview(scene, actions, ("hit",), motion_starts=motions)
        self.assertFalse(partial)
        self.assertEqual(motions, {id(owner): [{"at": 0, "repeats": 1}]})

    def test_delayed_switch_keeps_the_reset_and_stops_only_its_target_motion(self):
        node = {"name": "switch", "components": {
            "0": {"comp.typename": "StateSwitcherComponent", "ssc.activeState": 0,
                  "ssc.state0": "rest", "ssc.state1": "flash", "ssc.statesCount": 2},
        }}
        actions = {}
        for i, (kind, delay, index, event) in enumerate(
                [(8, 0, 1, "kill"), (8, 4, 0, "kill"), (6, 0, -1, ""), (7, 0, -1, "kill"),
                 (6, 4, -1, "kill")]):
            actions[str(i)] = {"act.type": kind, "act.event": 2 if event else 1, "act.userEventId": event,
                               "act.entityName": "*** Self ***", "act.delay": delay,
                               "act.switchIndex": index, "act.stopAfterNRepeats": -1}
        node["components"]["1"] = {"comp.typename": "ActionComponent", **actions}
        node["components"]["2"] = {"comp.typename": "MotionComponent"}
        scene = {"#hierarchy": [node]}
        actions, pending = attachment_actions(scene)
        motions, switches = {}, {}
        _, partial = apply_attachment_preview(scene, actions, ("kill",), motion_starts=motions,
                                              switch_timelines=switches)
        self.assertFalse(partial or pending)
        self.assertEqual(list(switches.values()), [[(0., 1), (4, 0)]])
        self.assertEqual(motions[id(node)], [{"at": 0, "repeats": -1},
                                           {"at": 0, "repeats": 0},
                                           {"at": 4, "repeats": -1}])

    def test_fixed_sprite_preserves_frame_speed_at_coincident_transition(self):
        layer = {"layerType": "particles", "isSingle": True, "size3d": [1, 1, 0], "life": 3,
                 "startTime": 0, "endTime": 3, "particleOrientation": 4, "blending": 3,
                 "frameOverLifeEnabled": True, "frameOverLifeFPS": 1,
                 "animSpeedOverLife": [2, [[1, 0, 0], [1, 0, 0.2], [1, 16, 0.2], [1, 16, 0.5]]]}
        entry = _sprite_entry(layer, {"type": 0}, [0, 0, 0], None, 0, [[0, 0, 1, 1, 0, 0, 1, 1]],
                              3, 0, native_life=True)
        self.assertEqual([key[:2] for key in entry["frameSpeed"]["keys"]],
                         [[0, 0], [0.2, 0], [0.2, 16], [0.5, 16]])

    def test_tesla_preview_separates_idle_one_shot_and_destroyed_actions(self):
        def entity(name, component, actions):
            return {"name": name, "components": {
                "0": {"comp.typename": component},
                "1": {"comp.typename": "ActionComponent", **{
                    str(i): {"act.type": kind, "act.event": 2, "act.userEventId": event,
                             "act.entityName": "*** Self ***", "act.delay": 0,
                             "act.stopAfterNRepeats": repeats}
                    for i, (event, kind, repeats) in enumerate(actions)
                }},
            }}
        alive, dead, kill = "TankAliveInBattle", "TankDeadInBattle", "KillEnemy"
        glow = entity("glow", "ParticleEffectComponent", [(alive, 1, 1), (dead, 4, -1), (kill, 1, -1)])
        idle = entity("idle", "MotionComponent", [(alive, 6, -1)])
        shoot = entity("shoot", "MotionComponent", [(kill, 6, 1)])
        scene = {"#hierarchy": [glow, idle, shoot]}
        self.assertEqual(tesla_preview(scene, TESLA_PREVIEW_EVENTS["battle"]), ({id(glow): EffectStart(0, True)}, {"idle": -1}))
        self.assertEqual(tesla_preview(scene, TESLA_PREVIEW_EVENTS["kill"]), ({id(glow): EffectStart(0, False)}, {"idle": -1, "shoot": 1}))
        self.assertEqual(tesla_preview(scene, TESLA_PREVIEW_EVENTS["destroyed"]), ({}, {"idle": -1}))

    @unittest.skipUnless(Image is not None and imagecodecs is not None, "DDS decoder dependency unavailable")
    def test_dds_mips_decode_authored_blocks_through_one_pixel(self):
        header = bytearray(128)
        header[:4] = b"DDS "
        struct.pack_into("<4I", header, 4, 124, 0x20000, 4, 4)
        struct.pack_into("<I", header, 28, 3)
        header[84:88] = b"DXT1"
        raw = bytes(header) + b"".join(struct.pack("<HHI", rgb565, 0, 0)
                                        for rgb565 in (0xf800, 0x07e0, 0x001f))
        for level, rgb in enumerate(((255, 0, 0), (0, 255, 0), (0, 0, 255))):
            pixels, decoder = decode_dds(raw, level=level)
            self.assertEqual(decoder, "DXT1")
            self.assertEqual(pixels.shape, (4 >> level, 4 >> level, 4))
            self.assertEqual(tuple(pixels[0, 0]), (*rgb, 255))
        self.assertEqual(decode_dds(raw[:-1], level=2), (None, "short"))

    def test_legacy_and_current_slots_share_the_same_pose_space(self):
        def legacy(name, translation):
            return {"comp.typename": "SlotComponent", "sc.slotName": name,
                    "sc.configFilePath": "../../Customization.yaml",
                    "sc.attachmentTranslation": translation,
                    "sc.attachmentScale": [1, 1, 1], "sc.attachmentRotation": [0, 0, 0, 1]}

        scene = {"#hierarchy": [{"name": "turret_01", "components": {
            "0": {"comp.typename": "TransformComponent", "tc.localTranslation": [50, 0, 0]},
            "1": legacy("first", [1, 2, 3]),
            "2": legacy("second", [4, 5, 6]),
        }, "#hierarchy": [{"name": "socket", "components": {
            "0": {"comp.typename": "TransformComponent", "tc.localTranslation": [0, 5, 0]},
            "1": {"comp.typename": "NewSlotComponent", "slots": {"0": {
                "name": "third", "configFilePath": "../../Customization.yaml",
                "transform": {"position": [2, 0, 3], "scale": [1, 1, 1], "quaternion": [0, 0, 0, 1]}}}},
        }}]}]}
        slots = collect_slots(scene)
        self.assertEqual(set(slots), {"first", "second", "third"})
        self.assertEqual([slots[key][0][0] for key in slots], ["turret_01"] * 3)
        self.assertEqual(slots["first"][0][2][12:15], (1, 2, 3))
        self.assertEqual(slots["second"][0][2][12:15], (4, 5, 6))
        self.assertEqual(slots["third"][0][2][12:15], (2, 5, 3))


if __name__ == "__main__":
    unittest.main()
