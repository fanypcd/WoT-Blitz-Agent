"""Map SimpleMotion only binds proven, independently triggered rigid meshes."""

import json
from pathlib import Path
import struct
import unittest
from unittest.mock import patch

import numpy as np

from export_map_battle_motion import (
    collect_battle_motion_switches, collect_fragment_switches,
    write_battle_motion_visibility, write_fragment_visibility,
)
from export_map_glb import GlbBuilder, component_by_type, iter_entities_recursive
from export_map_motion import (
    collect_inline_animations, collect_map_motion, collect_motion_wreck_paths,
    uses_rigid_root, write_inline_animations, write_map_motion,
)


IDENTITY = np.eye(4).tolist()
MAIN_PATH = "$.#hierarchy[0].#hierarchy[0]"
WORLD = {"translation": [4, 5, 6], "rotation": [0, 0, 0, 1], "scale": [1, 1, 1]}


def _scene():
    action = {
        "act.type": 6, "act.event": 1, "act.entityName": "*** Self ***",
        "act.delay": 0.25, "act.delayVariation": 0, "act.stateActivated": -1,
        "act.switchIndex": -1, "act.motionFrameTime": 0, "act.motionSpeed": 1,
        "act.stopAfterNRepeats": -1,
    }
    render = {
        "ro.batches": {"0000": {"rb.datasource": 2, "rb.nmatname": 3}},
        "skinnedObject.batch0.targetsData": {"$bytes": "00000000"},
    }
    bind = [list(row) for row in IDENTITY]
    bind[3][:3] = [1, 2, 3]
    mesh = {"name": "aircraft", "components": {
        "0": {"comp.typename": "ActionComponent", "0000": action},
        "1": {"comp.typename": "MotionComponent", "motion.filepath": "object.anim",
              "motion.playbackRate": 0.5, "simpleMotion.repeatsCount": 9,
              "simpleMotion.rewindOnFinish": True},
        "2": {"comp.typename": "SkeletonComponent", "jointsCount": 1, "joints": {"0000": {
            "joint.uid": "aircraft-joint", "joint.parentIndex": 0xffffff,
            "joint.bindPose": bind, "joint.invBindPose": IDENTITY,
        }}},
        "3": {"comp.typename": "RenderComponent", "rc.renderObj": render},
    }}
    return {"#hierarchy": [{"name": "variant", "#hierarchy": [mesh]}]}, action, render


def _group(last_joint=0):
    return {"vertexFormat": (1 << 0) | (1 << 9), "vertexCount": 2,
            "vertices": {"$bytes": struct.pack("<8f", 0, 0, 0, 0, 1, 2, 3, last_joint).hex()}}


def _clip():
    channels = [
        {"target": target, "interpolation": interpolation, "times": np.array([0., 2.]),
         "values": np.array(values)}
        for target, interpolation, values in [
            ("translation", 0, [[1, 2, 3], [7, 8, 9]]),
            ("rotation", 1, [[0, 0, 0, 1], [1, 0, 0, 0]]),
            ("scale", 0, [[1], [2]]),
        ]
    ]
    return 2., [{"uid": "other-joint", "channels": []}, {"uid": "aircraft-joint", "channels": channels}]


def _collect(scene, group):
    instances = [("aircraft", WORLD, 2, 3, MAIN_PATH, "SkinnedMesh", 0, None)]
    with patch("export_map_motion.read_attachment_clip", return_value=_clip()):
        return collect_map_motion(
            Path("client"), iter_entities_recursive(scene), instances, {2: group},
            component_by_type, {"$.#hierarchy[0]": "md1"})


class MapMotionTest(unittest.TestCase):
    def test_explicit_shared_motion_reference_stays_in_a_declared_resource_tree(self):
        for path in ("../00_shared_content/models/part.anim", "../00_global_content/part.anim", "local/part.anim"):
            scene, _, _ = _scene()
            scene["#hierarchy"][0]["#hierarchy"][0]["components"]["1"]["motion.filepath"] = path
            motions, skipped = _collect(scene, _group())
            self.assertEqual(skipped, {})
            self.assertEqual(set(motions), {MAIN_PATH})
        for path in ("../00_shared_content/../../part.anim", "../00_shared_content_other/part.anim",
                     "../other/part.anim", "C:/other/part.anim", "/other/part.anim"):
            scene, _, _ = _scene()
            scene["#hierarchy"][0]["#hierarchy"][0]["components"]["1"]["motion.filepath"] = path
            motions, skipped = _collect(scene, _group())
            self.assertIn(MAIN_PATH, skipped)
            self.assertFalse(motions)

    def test_clips_use_native_uid_and_emit_standard_gltf_channels_under_world_mount(self):
        scene, _, _ = _scene()
        motions, skipped = _collect(scene, _group())
        self.assertEqual(skipped, {})
        self.assertEqual(set(motions), {MAIN_PATH})
        glb = GlbBuilder()
        glb.meshes.append({"primitives": []})
        glb.add_node(0, WORLD, "aircraft")
        schedules = write_map_motion(glb, motions, {MAIN_PATH: [0]}, skipped)
        blob = glb.finish("test", {"mapMotions": schedules})
        length = struct.unpack_from("<I", blob, 12)[0]
        doc = json.loads(blob[20:20+length])
        self.assertEqual(schedules, [{"clip": "wotb-map-motion-1", "delay": .25, "playbackRate": .5,
                                      "duration": 2., "repeats": 0, "rewindOnFinish": True}])
        self.assertEqual(doc["scenes"][0]["nodes"], [2])
        self.assertEqual(doc["nodes"][2]["extras"], {"mdVariant": "md1"})
        self.assertEqual(doc["nodes"][2]["translation"], WORLD["translation"])
        self.assertEqual(doc["nodes"][1]["translation"], [1, 2, 3])
        self.assertEqual(doc["nodes"][1]["children"], [0])
        self.assertEqual(doc["nodes"][0]["extras"], {"mapMotion": True})
        self.assertNotIn("translation", doc["nodes"][0])
        self.assertEqual([c["target"] for c in doc["animations"][0]["channels"]], [
            {"node": 1, "path": "translation"}, {"node": 1, "path": "rotation"},
            {"node": 1, "path": "scale"},
        ])
        scale = doc["animations"][0]["samplers"][2]["output"]
        view = doc["bufferViews"][doc["accessors"][scale]["bufferView"]]
        self.assertEqual(struct.unpack_from("<6f", glb.buffer, view["byteOffset"]), (1, 1, 1, 2, 2, 2))

    def test_timed_branch_maps_weighted_batch_slots_to_joint_uids(self):
        scene, start, render = _scene()
        owner = scene["#hierarchy"][0]
        live = owner["#hierarchy"][0]
        skeleton = live["components"]["2"]
        skeleton["jointsCount"] = 2
        skeleton["joints"]["0001"] = {
            **skeleton["joints"]["0000"], "joint.uid": "second-joint", "joint.parentIndex": 0,
        }
        live["components"].pop("0")
        initial = {"name": "initial", "components": {"0": {"comp.typename": "RenderComponent"}}}
        owner["#hierarchy"].append(initial)
        initial_path = "$.#hierarchy[0].#hierarchy[1]"
        owner["components"] = {"0": {
            "comp.typename": "StateSwitcherComponent", "ssc.statesCount": 2,
            "ssc.activeState": 0, "ssc.state0": "initial", "ssc.state1": "aircraft",
        }, "1": {
            "comp.typename": "ActionComponent",
            "0000": {**start, "act.type": 9, "act.event": 2, "act.userEventId": "onBattleStart",
                     "act.delay": 0.125, "act.switchIndex": 1},
            "0001": {**start, "act.event": 2, "act.userEventId": "onBattleStart",
                     "act.entityName": "aircraft", "act.stopAfterNRepeats": 1},
        }}
        render["skinnedObject.batch0.targetsData"] = {"$bytes": "0100000000000000"}
        one_vertex = struct.pack("<11f", 0, 0, 0, 0, 1, 0, 0, .75, .25, 0, 0)
        group = {"vertexFormat": 1 | (1 << 14) | (1 << 15), "vertexCount": 1,
                 "vertices": {"$bytes": one_vertex.hex()}}
        entities = list(iter_entities_recursive(scene))
        switches = collect_battle_motion_switches(entities, component_by_type)
        self.assertEqual(set(switches), {MAIN_PATH})
        duration, tracks = _clip()
        tracks.append({"uid": "second-joint", "channels": tracks[-1]["channels"]})
        instances = [("aircraft", WORLD, 2, 3, MAIN_PATH, "SkinnedMesh", 0, None)]
        with patch("export_map_motion.read_attachment_clip", return_value=(duration, tracks)):
            motions, skipped = collect_map_motion(
                Path("client"), entities, instances, {2: group}, component_by_type, {}, active_state_paths=switches)
        self.assertEqual(skipped, {})
        glb = GlbBuilder()
        glb.meshes.append({"primitives": [{"attributes": {}}]})
        glb.add_node(0, WORLD, "aircraft")
        glb.add_node(0, WORLD, "initial")
        mounts = {}
        schedules = write_map_motion(glb, motions, {MAIN_PATH: [0]}, skipped, mounts_by_path=mounts)
        self.assertEqual(schedules[0]["startEvent"], "battleStart")
        self.assertEqual(schedules[0]["delay"], .25)
        self.assertEqual(len(glb.animations[0]["channels"]), 6)
        self.assertEqual(glb.skins[0]["joints"], [2, 3])
        self.assertEqual(glb.nodes[2]["children"], [3])
        attrs = glb.meshes[glb.nodes[0]["mesh"]]["primitives"][0]["attributes"]
        accessor = glb.accessors[attrs["JOINTS_0"]]
        offset = glb.buffer_views[accessor["bufferView"]]["byteOffset"]
        self.assertEqual(struct.unpack_from("<4H", glb.buffer, offset), (1, 0, 1, 1))
        counts = {MAIN_PATH: (1, 1)}
        self.assertFalse(write_battle_motion_visibility(glb, switches, mounts, {}, counts, {}))
        self.assertIn(mounts[MAIN_PATH], glb.inactive_nodes)
        glb.inactive_nodes.clear()
        states = {MAIN_PATH: [0], initial_path: [1]}
        events = write_battle_motion_visibility(glb, switches, mounts, states, counts, skipped)
        self.assertEqual([row["at"] for row in events], [.125, .125])
        self.assertEqual([row["after"] for row in events], [False, True])
        self.assertEqual(glb.nodes[-1]["children"], [mounts[MAIN_PATH]])
        self.assertTrue(glb.nodes[-1]["extras"]["mapInitiallyHidden"])

    def test_static_battle_switch_needs_both_authored_branches(self):
        def mesh(name):
            return {"name": name, "components": {"0": {"comp.typename": "RenderComponent"}}}

        node = {"name": "tower", "#hierarchy": [mesh("tower"), mesh("debris")], "components": {
            "0": {"comp.typename": "StateSwitcherComponent", "ssc.statesCount": 2,
                  "ssc.activeState": 0, "ssc.state0": "tower", "ssc.state1": "debris"},
            "1": {"comp.typename": "ActionComponent", "0000": {
                "act.type": 9, "act.event": 2, "act.entityName": "*** Self ***",
                "act.userEventId": "onBattleStart", "act.delay": 3., "act.delayVariation": 0,
                "act.stateActivated": 0, "act.switchIndex": 1,
            }},
        }}
        scene = {"#hierarchy": [node]}
        switches = collect_battle_motion_switches(list(iter_entities_recursive(scene)), component_by_type)
        owner = "$.#hierarchy[0]"
        self.assertIsNone(switches[owner].motion_path)
        counts = {owner: (1, 1)}
        glb = GlbBuilder()
        for mesh_index in range(2):
            glb.add_node(mesh_index, WORLD, f"batch-{mesh_index}")
        nodes = {owner + ".#hierarchy[0]": [0], owner + ".#hierarchy[1]": [1]}
        events = write_battle_motion_visibility(glb, switches, {}, nodes, counts, {})
        self.assertEqual([(r["at"], r["after"]) for r in events], [(3., False), (3., True)])
        self.assertEqual(glb.nodes[-1]["children"], [1])
        self.assertTrue(glb.nodes[-1]["extras"]["mapInitiallyHidden"])
        skipped = {}
        del nodes[owner + ".#hierarchy[1]"]
        self.assertFalse(write_battle_motion_visibility(glb, switches, {}, nodes, counts, skipped))
        self.assertIn(owner, skipped)

    def test_visible_destructible_state_binds_only_the_exact_parent_entity(self):
        scene, _, _ = _scene()
        owner = scene["#hierarchy"][0]
        active = owner["#hierarchy"][0]
        active.update(name="initial", visibility=0)
        owner["id"] = 8011
        owner["#hierarchy"].append({"name": "wreck", "visibility": 2,
                                    "#hierarchy": [{"name": "impact"}]})
        owner["components"] = {
            "0": {"comp.typename": "StateSwitcherComponent", "ssc.activeState": 0,
                  "ssc.statesCount": 2, "ssc.state0": "initial", "ssc.state1": "wreck"},
            "1": {"comp.typename": "ActionComponent",
                  "0": {"act.event": 11, "act.stateActivated": 1, "act.type": 1,
                        "act.entityName": "wreck->impact"}},
        }
        motions, skipped = _collect(scene, _group())
        self.assertEqual(skipped, {})
        self.assertEqual(motions[MAIN_PATH][3]["destructibleId"], 8011)
        for invalid in (
            {"act.entityName": "wreck->missing"},
            {"act.event": 2},
            {"act.stateActivated": 0},
        ):
            action = owner["components"]["1"]["0"]
            original = action.copy()
            action.update(invalid)
            self.assertFalse(_collect(scene, _group())[0])
            action.update(original)
        owner["components"]["0"]["ssc.activeState"] = 1
        self.assertFalse(_collect(scene, _group())[0])

    def test_damaged_state_is_hidden_until_its_matching_replay_event(self):
        from copy import deepcopy

        scene, _, _ = _scene()
        owner = scene["#hierarchy"][0]
        active = owner["#hierarchy"][0]
        active.update(name="initial", visibility=0)
        wreck = deepcopy(active)
        wreck.update(name="wreck", visibility=2, **{"#hierarchy": [{"name": "impact"}]})
        owner["#hierarchy"].append(wreck)
        owner.update(id=8011, components={
            "0": {"comp.typename": "StateSwitcherComponent", "ssc.activeState": 0,
                  "ssc.statesCount": 2, "ssc.state0": "initial", "ssc.state1": "wreck"},
            "1": {"comp.typename": "ActionComponent",
                  "0": {"act.event": 11, "act.stateActivated": 1, "act.type": 1,
                        "act.entityName": "wreck->impact"}},
        })
        entities = list(iter_entities_recursive(scene))
        [wreck_path] = collect_motion_wreck_paths(entities, component_by_type)
        render = [("boat", WORLD, 2, 3, path, "SkinnedMesh", 0, None) for path in (MAIN_PATH, wreck_path)]
        with patch("export_map_motion.read_attachment_clip", return_value=_clip()):
            motions, sk = collect_map_motion(Path("client"), entities, render, {2: _group()}, component_by_type, {})
        self.assertFalse(sk)
        glb = GlbBuilder()
        glb.meshes.append({"primitives": []})
        for name in ("initial", "wreck"):
            glb.add_node(0, WORLD, name)
        mounts = {}
        active, wreck = write_map_motion(glb, motions, {MAIN_PATH: [0], wreck_path: [1]}, sk, mounts_by_path=mounts)
        self.assertNotIn("mapInitiallyHidden", glb.nodes[mounts[MAIN_PATH]].get("extras", {}))
        self.assertIs(glb.nodes[mounts[wreck_path]]["extras"]["mapInitiallyHidden"], True)
        self.assertEqual(active["destructibleId"], wreck["destructibleId"])
        self.assertTrue(wreck["showAfterDestruction"])

    def test_partial_bindings_fail_closed(self):
        scene, _, render = _scene()
        self.assertTrue(uses_rigid_root(render, 2, 3, _group()))
        self.assertFalse(uses_rigid_root(render, 2, 3, _group(last_joint=1)))
        bad_target = {**render, "skinnedObject.batch0.targetsData": {"$bytes": "01000000"}}
        self.assertFalse(uses_rigid_root(bad_target, 2, 3, _group()))
        motions, skipped = _collect(scene, _group(last_joint=1))
        self.assertEqual(motions, {})
        self.assertIn("skin vertex index outside", skipped[MAIN_PATH])

    def test_a_second_owner_disables_scene_added_motion_and_missing_batches_remain_static(self):
        scene, action, _ = _scene()
        scope = scene["#hierarchy"][0]
        scope["components"] = {"0": {"comp.typename": "ActionComponent", "0000": {
            **action, "act.type": 7, "act.event": 2, "act.entityName": "aircraft",
        }}}
        motions, skipped = _collect(scene, _group())
        self.assertEqual(motions, {})
        self.assertIn("another action", skipped[MAIN_PATH])

        del scope["components"]
        motions, skipped = _collect(scene, _group())
        glb = GlbBuilder()
        self.assertEqual(write_map_motion(glb, motions, {}, skipped), [])
        self.assertEqual(glb.animations, [])
        self.assertIn("were not exported", skipped[MAIN_PATH])

    def test_authored_fragment_finish_uses_switch_index_not_the_state_event_filter(self):
        scene, start, _ = _scene()
        start.update({"act.event": 2, "act.userEventId": "onBattleStart", "act.stopAfterNRepeats": 1})
        mesh = scene["#hierarchy"][0]["#hierarchy"][0]
        crash = {"act.type": 9, "act.event": 3, "act.entityName": "condition",
                 "act.delay": 0.5, "act.delayVariation": 0,
                 "act.stateActivated": 1, "act.switchIndex": 1}
        mesh["components"]["0"]["0001"] = crash
        wreck = {"name": "wreck", "components": {"0": {"comp.typename": "RenderComponent"}}}
        switch = {"name": "condition", "#hierarchy": [{"name": "helper"}, wreck], "components": {
            "0": {"comp.typename": "StateSwitcherComponent", "ssc.statesCount": 2, "ssc.activeState": 0,
                  "ssc.state0": "helper", "ssc.state1": "wreck"},
        }}
        mesh["#hierarchy"] = [switch]
        before = collect_fragment_switches(iter_entities_recursive(scene), component_by_type)
        self.assertEqual(set(before), {MAIN_PATH})
        wreck_path, = before[MAIN_PATH].after
        self.assertTrue(wreck_path.endswith(".#hierarchy[0].#hierarchy[1]"))
        motions, skipped = _collect(scene, _group())
        self.assertFalse(skipped)
        glb = GlbBuilder()
        glb.meshes.append({"primitives": []})
        glb.add_node(0, WORLD, "aircraft")
        glb.add_node(0, WORLD, "wreck")
        by_path = {}
        write_map_motion(glb, motions, {MAIN_PATH: [0]}, skipped, by_path)
        self.assertEqual(by_path[MAIN_PATH]["startEvent"], "battleStart")
        self.assertEqual(by_path[MAIN_PATH]["repeats"], 1)
        tracks = write_fragment_visibility(glb, before, by_path, {wreck_path: [1]}, {MAIN_PATH: 1})
        self.assertEqual(tracks, [{"node": "wotb-map-visibility-4", "at": 4.75,
                                   "before": False, "after": True}])
        self.assertEqual(glb.nodes[4]["extras"], {"mapVisibilityTarget": True, "mapInitiallyHidden": True})
        self.assertEqual(glb.nodes[4]["children"], [1])

        crash["act.stateActivated"] = -1
        self.assertTrue(collect_fragment_switches(iter_entities_recursive(scene), component_by_type))
        crash["act.switchIndex"] = -1
        self.assertFalse(collect_fragment_switches(iter_entities_recursive(scene), component_by_type))


    def test_fragment_switch_with_a_missing_mesh_leaves_all_present_wreck_meshes_inactive(self):
        from export_map_battle_motion import FragmentSwitch

        glb = GlbBuilder()
        glb.meshes.append({"primitives": []})
        glb.add_node(0, WORLD, "one-visible-wreck-part")
        crash = FragmentSwitch(0, frozenset(), frozenset({"first", "missing"}))
        schedule = {"delay": 0, "duration": 2., "playbackRate": .5, "repeats": 1}
        skipped = {}
        tracks = write_fragment_visibility(
            glb, {"aircraft": crash}, {"aircraft": schedule}, {"first": [0]}, {"aircraft": -1}, skipped)
        self.assertEqual(tracks, [])
        self.assertEqual(glb.inactive_nodes, {0})
        self.assertIn("authored render batches", skipped["aircraft"])
        blob = glb.finish("test")
        length = struct.unpack_from("<I", blob, 12)[0]
        self.assertEqual(json.loads(blob[20:20+length])["scenes"][0]["nodes"], [])


INLINE_PATH = "$.#hierarchy[0].#hierarchy[0]"


def _inline_scene(*, delay=2.0, variation=0.0, repeats=1, event=1):
    action = {
        "act.type": 6, "act.event": event, "act.entityName": "*** Self ***",
        "act.delay": delay, "act.delayVariation": variation, "act.stateActivated": -1,
        "act.switchIndex": -1, "act.motionFrameTime": 0, "act.motionSpeed": 1,
        "act.stopAfterNRepeats": repeats, "act.stopWhenEmpty": False, "act.userEventId": "",
    }
    entity = {"name": "flak", "components": {
        "0": {"comp.typename": "ActionComponent", "0000": action},
        "1": {"comp.typename": "AnimationComponent", "animation": 123,
              "animationTimeScale": 1.0, "repeatsCount": 0xFFFFFFFF},
        "2": {"comp.typename": "RenderComponent", "rc.renderObj": {}},
        "3": {"comp.typename": "TransformComponent",
              "tc.worldTranslation": [4, 5, 6], "tc.worldRotation": [0, 0, 0, 1],
              "tc.worldScale": [1, 1, 1]},
    }}
    scene = {"#hierarchy": [{"name": "root", "#hierarchy": [entity]}]}
    data = {
        "##name": "AnimationData", "#id": {"$bytes": (123).to_bytes(8, "little").hex()},
        "duration": 2.0, "keyCount": 3,
        "key_0_time": 0.0, "key_0_translation": [0, 0, 0],
        "key_0_rotation": [0, 0, 0, 1], "key_0_scale": [1, 1, 1],
        "key_1_time": 1.0, "key_1_translation": [1, 2, 3],
        "key_1_rotation": [0, 0, 0, 2], "key_1_scale": [2, 2, 2],
        "key_2_time": 2.0, "key_2_translation": [4, 5, 6],
        "key_2_rotation": [0, 0, 0, -1], "key_2_scale": [1, 1, 1],
    }
    return scene, [data]


class InlineAnimationTest(unittest.TestCase):
    def test_collects_scene_start_delay_variation_and_normalizes_quaternions(self):
        scene, data = _inline_scene(variation=6.0)
        animations, skipped = collect_inline_animations(
            iter_entities_recursive(scene), component_by_type, data, {})
        self.assertEqual(skipped, {})
        channels, schedule, variant = animations[INLINE_PATH]
        self.assertIsNone(variant)
        self.assertNotIn("delayVariation", schedule)
        self.assertGreaterEqual(schedule["delay"], 2.0)
        self.assertLessEqual(schedule["delay"], 8.0)
        repeat_animations, _ = collect_inline_animations(
            iter_entities_recursive(scene), component_by_type, data, {})
        self.assertEqual(schedule, repeat_animations[INLINE_PATH][1])
        self.assertEqual(schedule, {
            "delay": schedule["delay"], "playbackRate": 1.0,
            "duration": 2.0, "repeats": 1, "rewindOnFinish": False,
        })
        self.assertEqual([channel["target"] for channel in channels],
                         ["translation", "rotation", "scale"])
        self.assertEqual(channels[1]["values"][1], [0.0, 0.0, 0.0, 1.0])
        self.assertEqual(channels[1]["values"][2], [0.0, 0.0, 0.0, 1.0])
        self.assertEqual(channels[2]["values"], [[1, 1, 1], [2, 2, 2], [1, 1, 1]])

    def test_writes_rigid_clip_under_world_mount_and_reuses_map_motion_contract(self):
        scene, data = _inline_scene()
        animations, skipped = collect_inline_animations(
            iter_entities_recursive(scene), component_by_type, data, {})
        self.assertEqual(skipped, {})
        glb = GlbBuilder()
        glb.meshes.append({"primitives": []})
        glb.add_node(0, WORLD, "flak")
        schedules = write_inline_animations(glb, animations, {INLINE_PATH: [0]}, skipped)
        self.assertEqual(skipped, {})
        self.assertEqual(schedules, [{
            "clip": "wotb-map-inline-1", "root": "wotb-map-inline-1-mount",
            "delay": 2.0, "playbackRate": 1.0, "duration": 2.0,
            "repeats": 1, "rewindOnFinish": False,
        }])
        self.assertNotIn("translation", glb.nodes[0])
        self.assertEqual(glb.nodes[0]["matrix"], np.eye(4).T.ravel().tolist())
        self.assertEqual(glb.nodes[1]["children"], [0])
        self.assertEqual(glb.nodes[1]["extras"], {"mapMotionJoint": True})
        self.assertEqual(glb.nodes[2]["translation"], WORLD["translation"])
        self.assertEqual(glb.nodes[2]["children"], [1])
        self.assertEqual([channel["target"] for channel in glb.animations[0]["channels"]],
                         [{"node": 1, "path": "translation"},
                          {"node": 1, "path": "rotation"},
                          {"node": 1, "path": "scale"}])

    def test_untriggered_animation_stays_fail_closed(self):
        scene, data = _inline_scene()
        entity = scene["#hierarchy"][0]["#hierarchy"][0]
        entity["components"].pop("0")
        animations, skipped = collect_inline_animations(
            iter_entities_recursive(scene), component_by_type, data, {})
        self.assertEqual(animations, {})
        self.assertIn("unsupported trigger", skipped[INLINE_PATH])


if __name__ == "__main__":
    unittest.main()
