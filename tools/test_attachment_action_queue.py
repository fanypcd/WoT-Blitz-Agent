"""Causal ordering and asset-independent regression cases for attachment graphs."""
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np

import export_tank_attachments  # Initialize the exporter tool paths.
from attachment_action_queue import schedule_actions
from attachment_preview_actions import Action, apply_attachment_preview, attachment_actions
from attachment_preview_scenario import cosmetic_scenario_actions
from export_attachment_particles import _nested_point_sprites


def target(name):
    return {"name": name, "components": {"0": {"comp.typename": "MotionComponent", "motion.filepath": name}}}


def commands(*nodes):
    result = {}
    for key, kind, params in nodes:
        result[key] = {"type": "Scenario" + kind + "Node", "node": params, "connections": {}}
    return result


def connect(nodes, a, out, b, pin):
    for left, right, src, dst in [(a, b, out, pin), (b, a, pin, out)]:
        edges = nodes[left]["connections"]
        edges[str(len(edges))] = {"target": right, "pinIn": src, "pinOut": dst}


def literal(kind, value):
    return {"any.type": kind, "any.value": value}


def fn(name, /, **defaults):
    return {"scenarioFunctionNode.className": "Entity", "scenarioFunctionNode.functionName": name,
            "defaults": defaults}


class ActionGraphTests(unittest.TestCase):
    def test_delayed_particle_stop_and_repeated_restarts_do_not_leak_across_activations(self):
        from export_attachment_particles import EffectStart
        component = {"comp.typename": "ParticleEffectComponent", "pe.clearOnRestart": True}
        effect = {"name": "smoke", "components": {"0": component}}
        scene = {"#hierarchy": [effect]}
        def play(*events):
            actions = [Action((effect,), kind, "", delay, repeats) for kind, delay, repeats in events]
            starts, partial = apply_attachment_preview(scene, actions, ())
            return starts[id(effect)], partial
        self.assertEqual(play((1, .1, 1), (4, .3, -1), (4, .4, -1), (1, 2., 1), (1, 3., 1)),
                         (EffectStart(.1, True, 1, ((.1, True), (.3, False), (2., True), (3., True))), False))
        self.assertEqual(play((4, .5, -1)), (EffectStart(0., False, None, ((0., True), (.5, False))), False))
        self.assertEqual(play((1, 0., 1), (4, 0., -1)), (None, False))
        self.assertEqual(play((4, 0., -1), (1, 0., 1)), (EffectStart(0., True, 1), False))
        self.assertTrue(play((1, 0., 1), (1, 2., -1))[1])
        component["pe.clearOnRestart"] = False
        self.assertTrue(play((1, 0., 1), (1, 2., 1))[1])

    def test_isolated_seek_restart_pair_belongs_to_destination_even_for_external_start(self):
        from attachment_motion_cues import motion_time
        from attachment_preview_actions import component_actions

        actor = target("actor")
        base = {"act.entityName": "*** Self ***", "act.delay": 0., "act.stopAfterNRepeats": 1}
        edges = actor["components"]["1"] = {"comp.typename": "ActionComponent",
            "0": {**base, "act.event": 1, "act.type": 15, "act.motionFrameTime": 2.},
            "1": {**base, "act.event": 1, "act.type": 6},
            "2": {**base, "act.event": 3, "act.type": 15, "act.motionFrameTime": 1.},
            "3": {**base, "act.event": 3, "act.type": 6}}
        root = {"name": "launcher", "#hierarchy": [actor], "components": {"0": {
            "comp.typename": "ActionComponent", "0": {**base, "act.entityName": "actor", "act.type": 6,
                                                       "act.event": 2, "act.userEventId": "OnShoot"}}}}
        scene = {"#hierarchy": [root]}
        actions, pending = attachment_actions(scene, report_unsupported=True)
        self.assertFalse(pending)
        self.assertEqual(len(actions), 2)
        # The separate trace interpreter still sees the individual instructions.
        self.assertEqual(component_actions(scene, report_unsupported=True)[1], {""})
        tracks = {}
        apply_attachment_preview(scene, actions, ("OnShoot",), motion_starts=tracks)
        first, second = tracks[id(actor)]
        self.assertEqual(first, {"at": 0., "repeats": 1, "frameOffset": 2., "restartFrame": 1.})
        self.assertEqual(second, {"at": 0., "repeats": 1, "restartFrame": 1.})
        for t, expected in [(0., 2.), (1., 4.), (1.5, 1.), (3.5, 1.), (4., 2.), (.5, 3.)]:
            self.assertEqual(motion_time(first, t, 5., 2., True), expected)
        with self.assertRaisesRegex(ValueError, "frameOffset"):
            motion_time(first, 0., 2., 1., False)
        for bad in ({"act.event": 8}, {"act.delay": 1.}, {"act.entityName": "other"},
                    {"act.motionFrameTime": -1.}, {"act.type": 6}):
            original = edges["2"]
            edges["2"] = {**original, **bad}
            self.assertTrue(attachment_actions(scene, report_unsupported=True)[1])
            edges["2"] = original

    def test_first_request_for_authored_state_still_dispatches_initial_activation(self):
        switch = {"ssc.activeState": 0}
        actions = [Action((switch,), 8, "go", 0., 1, 0),
                   Action(({},), 1, "", 0., 1, activation=(id(switch), 0))]
        rows, partial = schedule_actions(actions, ("go",), None, [])
        self.assertFalse(partial)
        self.assertEqual([action.kind for _, _, _, action in rows], [8, 1])

    def test_setting_the_current_state_does_not_retrigger_or_invalidate_its_activation(self):
        switch = {"ssc.activeState": 0}
        actions = [Action((switch,), 8, "go", at, 1, value) for at, value in [(0., 0), (.2, 1), (.5, 1)]]
        actions.extend([Action(({},), 1, "", 1., 1, activation=(id(switch), value)) for value in (0, 1)])
        rows, partial = schedule_actions(actions, ("go",), None, [])
        self.assertFalse(partial)
        self.assertEqual([at for at, _, _, a in rows if a.kind == 1], [1.2])

    def test_replaced_activation_cancels_old_delayed_effect_but_allows_later_reentry(self):
        switch, effect = {}, {}
        actions = [
            Action((switch,), 8, "OnShoot", 0., 1, 1),
            Action((effect,), 1, "", .5, 1, activation=(id(switch), 1)),
            Action((switch,), 8, "OnShoot", .1, 1, 0),
            Action((switch,), 8, "OnShoot", 1., 1, 1),
        ]
        rows, partial = schedule_actions(actions, ("OnShoot",), None, [])
        self.assertFalse(partial)
        self.assertEqual([t for t, _, _, action in rows if action.kind == 1], [1.5])

    def test_finish_causes_activation_then_another_finish_regardless_of_archive_order(self):
        a, b = target("intro"), target("reaction")
        switch = {"ssc.activeState": 0}
        actions = [
            Action((switch,), 8, "", .25, 1, 2, finish_owner=id(b)),
            Action((b,), 6, "", .5, 1, activation=(id(switch), 1)),
            Action((switch,), 8, "", 0, 1, 1, finish_owner=id(a)),
            Action((a,), 6, "OnShoot", 1, 1),
        ]
        tracks, motion = {}, {}
        with patch("export_attachment_motion.read_attachment_clip", return_value=(2., [])):
            _, partial = apply_attachment_preview({}, actions, ("OnShoot",), source=Path("x.sc2"),
                                                   switch_timelines=tracks, motion_starts=motion)
        self.assertFalse(partial)
        self.assertEqual(tracks[id(switch)], [(0., 0), (3., 1), (5.75, 2)])
        self.assertEqual(motion[id(b)], [{"at": 3.5, "repeats": 1}])

    def test_stop_cancels_only_its_own_callback_then_restart_can_finish(self):
        a = target("start")
        switch = {}
        actions = [Action((switch,), 8, "", 0, 1, 0, finish_owner=id(a)),
                   Action((a,), 6, "go", 0, 1), Action((a,), 7, "go", .5, 1),
                   Action((a,), 6, "go", 1, 1)]
        with patch("export_attachment_motion.read_attachment_clip", return_value=(2., [])):
            rows, partial = schedule_actions(actions, ("go",), Path("x.sc2"), [])
        self.assertFalse(partial)
        self.assertEqual([(t, a.kind) for t, _, _, a in rows], [(0, 6), (.5, 7), (1, 6), (3, 8)])

    def test_cyclic_activation_is_bounded_and_partial(self):
        switch = {}
        actions = [Action((switch,), 8, "", 0, 1, 0),
                   Action((switch,), 8, "", 0, 1, 1, activation=(id(switch), 0)),
                   Action((switch,), 8, "", 0, 1, 0, activation=(id(switch), 1))]
        rows, partial = schedule_actions(actions, (), None, [])
        self.assertTrue(partial)
        self.assertEqual(len(rows), 3)

    def test_typed_assignment_boolean_branch_and_stop_are_one_transaction(self):
        nodes = commands(
            ("event", "Event", {"ScenarioEventNode.eventName": "Custom",
                               "defaults": {"Event Name": literal("String", "OnShoot")}}),
            ("set", "SetVar", {"scenarioSetVarNode.varPath": "b", "defaults": {"set": literal("bool", False)}}),
            ("get", "GetVar", {"scenarioGetVarNode.varPath": "b"}),
            ("not", "Function", {"scenarioFunctionNode.className": "bool", "scenarioFunctionNode.functionName": "Not"}),
            ("branch", "Branch", {}), ("stop", "Function", fn("StopAnimation")),
            ("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}))
        for edge in [("event", "event", "set", "exec"), ("set", "exit", "branch", "exec"),
                     ("get", "value", "not", "a"), ("not", "result", "branch", "condition"),
                     ("branch", "true", "stop", "exec"), ("self", "entity", "stop", "entity")]:
            connect(nodes, *edge)
        actor = target("actor")
        actor["components"]["1"] = {"comp.typename": "ScenarioComponent", "scenario.scriptId": "x"}
        script = {"nodes": nodes, "variables": {"b": literal("bool", True)}}
        scene = {"#hierarchy": [actor], "#sceneComponents": {"0": {"ssc.scripts": {"x": script}}}}
        self.assertEqual(cosmetic_scenario_actions(scene, ("OnShoot",)), ([("OnShoot", 7, actor, 0, None)], set()))
        nodes["set"]["node"]["defaults"]["set"] = literal("int64", 0)
        self.assertEqual(cosmetic_scenario_actions(scene, ("OnShoot",)), ([], {"OnShoot"}))

    def test_spherical_children_keep_per_birth_origins_and_reject_unsupported_siblings(self):
        lod = [True, True, True, False]
        child = {"layerType": "particles", "isSingle": False, "inheritPosition": False, "endTime": .5,
                 "spritePath": "child", "activeLODS": lod}
        parent = {"activeLODS": lod, "number": 2, "life": 1., "velocity": 2., "size3d": [2., 3., 1.],
                  "startTime": 0., "endTime": 1., "innerEmitter": {"type": 4, "layers": [child]}}
        output = []
        def bake():
            output.clear()
            with patch("export_map_ambient_sprites._battle_one_shot_layer",
                       return_value=({"size": [1., 1.], "sizeVariation": [0., 0.]}, True)):
                return _nested_point_sprites(parent, {"type": 0, "emissionVector": [0, 0, 1]}, np.eye(4),
                                             np.zeros(3), 1., 2., 5., lambda p: (7, [[0, 0, 1, 1]]),
                                             rate_rows=output)
        self.assertEqual(bake(), ([], True))
        self.assertEqual([r["offset"] for r in output], [5.5, 6.])
        self.assertEqual(output[0]["size"], [2, 3])
        self.assertEqual(len(output[0]["parentPath"]), 60)
        self.assertAlmostEqual(output[0]["parentPath"][-1][2], 59 * 2 / 60)
        parent["innerEmitter"]["layers"].append({**child, "inheritPosition": True})
        self.assertEqual(bake(), ([], False))
        self.assertEqual(len(output), 2)

    def test_inactive_state_listens_for_activation_without_firing_at_entry(self):
        nodes = commands(
            ("event", "Event", {"ScenarioEventNode.eventName": "State Activated",
                               "defaults": {"State": literal("int64", 1)}}),
            ("current", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}),
            ("find", "Function", fn("FindChildByPath", path=literal("String", "flash"))),
            ("start", "Function", fn("StartParticles", **{"repeats": literal("int64", 1),
                                                          "stop when empty": literal("bool", False)})))
        connect(nodes, "event", "event", "start", "exec")
        connect(nodes, "current", "entity", "find", "entity")
        connect(nodes, "find", "result", "start", "entity")
        switch = {"comp.typename": "StateSwitcherComponent", "ssc.activeState": 0,
                  "ssc.state0": "off", "ssc.state1": "on"}
        effect = {"name": "flash", "components": {"0": {"comp.typename": "ParticleEffectComponent"}}}
        owner = {"name": "actor", "#hierarchy": [effect], "components": {
            "0": switch, "1": {"comp.typename": "ScenarioComponent", "scenario.scriptId": "script"}}}
        scene = {"#hierarchy": [owner], "#sceneComponents": {
            "0": {"ssc.scripts": {"script": {"nodes": nodes}}}}}
        actions, pending = attachment_actions(scene)
        self.assertFalse(pending)
        self.assertEqual(apply_attachment_preview(scene, actions, ("State Activated",))[0][id(effect)], None)
        actions.append(Action((switch,), 8, "OnShoot", 0, 1, 1))
        starts, partial = apply_attachment_preview(scene, actions, ("OnShoot",))
        self.assertFalse(partial)
        self.assertEqual(starts[id(effect)].repeats, 1)


class SpriteLayerTests(unittest.TestCase):
    def test_authored_single_birth_interval_and_sampler_axes(self):
        from export_attachment_particles import _sprite_entry
        layer = {"layerType": "particles", "isSingle": True, "particleOrientation": 1,
                 "size3d": [1., 1., 0.], "blending": 3, "life": 1.2, "startTime": .1, "endTime": .2,
                 "isLooped": True, "deltaTime": 3., "loopEndTime": 10000., "enableUvScroll": True,
                 "uvScrollSpeed": [0., 1.], "spriteSampler": 0x201151}
        def sprite(**fields):
            return _sprite_entry({**layer, **fields}, {"type": 0}, [0., 0., 0.], None, 0, [], 100., 0.,
                                 native_life=True)
        self.assertEqual(sprite()["singleLoop"], {"gap": 3., "finish": 100.})
        self.assertEqual(sprite()["uvClamp"], [1, 0])
        self.assertEqual(sprite(spriteSampler=0x201154)["uvClamp"], [0, 1])
        for invalid in [dict(spriteSampler=0x201152), dict(deltaVariation=1.), dict(life=4.),
                        dict(lifeVariation=.1), dict(uvScrollSpeedOverLife=[1, 1])]:
            self.assertIsNone(sprite(**invalid))

    def test_constant_simplified_force_preserves_its_life_multiplier(self):
        from export_attachment_particles import _rate_sprite_layer
        force = {"force": [-2., 3., 4.], "forceOverLife": [2, [[1, .5, 0.], [1, 1., 1.]]], "worldAlign": True}
        row = _rate_sprite_layer({"simplifiedForces": [force], "life": 2.})
        self.assertEqual(row["_simpleForce"], {"world": True, "axes": [[[0, -2]], [[0, 3]], [[0, 4]]],
                                               "overLife": [[0, .5], [1, 1.]]})
        self.assertFalse(row["simplifiedForces"])
        self.assertNotIn("_simpleForce", _rate_sprite_layer({"simplifiedForces": [force, force], "life": 2.}))


class SocketBasisTests(unittest.TestCase):
    def test_finite_motion_splits_into_explicit_intro_and_a_held_repeating_pose(self):
        from export_attachment_particles import _socket_rate_windows
        from attachment_particle_sockets import _settled_after

        row = {"count": 25., "countVariation": 0., "offset": 0., "duration": 2.,
               "position": [0., 0., 0.], "life": .1, "lifeVariation": 0.,
               "spawnWindow": [0., .4], "simpleForce": {"axes": [[[0, 1]], [[0, 0]], [[0, 0]]], "world": False}}
        def sample(t):
            m = np.eye(4)
            if t >= .05:
                m[:2, :2] = [[0., 1.], [-1., 0.]]
            m[0, 3] = min(t, 1.)
            return m

        held = _settled_after([{"at": 0., "repeats": 1}], 2., 2.)
        intro, tail = _socket_rate_windows({**row, "_settledAfter": held}, sample, np.eye(4), 1.)
        self.assertNotIn("_settledAfter", intro)
        self.assertEqual(intro["repeatCount"], 1)
        self.assertNotIn("repeatCount", tail)
        self.assertTrue(tail["clearOnRestart"])
        self.assertEqual(tail["offset"], 2.)
        self.assertEqual(intro["socketBirthPoses"][0][0], .04)
        self.assertEqual(tail["socketBirthPoses"][0][0], 1.)
        table = intro["socketForces"]
        self.assertEqual(table["frequency"], 300)
        self.assertEqual(len(table["values"]), 151)
        self.assertEqual(table["values"][12], [1., 0., 0.])
        self.assertEqual(table["values"][17], [0., -1., 0.])
        self.assertIsNone(_settled_after([{"at": 0., "repeats": 1, "restartFrame": .1}], 2., 2.))
        self.assertIsNone(_settled_after([{"at": 0., "repeats": -1}], 2., 2.))
        for bad in [{}, {"_settledAfter": 150.}, {"_settledAfter": held, "duration": .4},
                    {"repeatCount": 1, "count": 101.}, {"repeatCount": 1, "orientation": 8}]:
            self.assertEqual(_socket_rate_windows({**row, **bad}, sample, np.eye(4), 1.), [])


class MotionOwnershipTests(unittest.TestCase):
    def test_joint_driven_binding_requires_complete_skin_evidence_and_keeps_unused_tracks(self):
        from export_attachment_motion import add_attachment_animation
        from export_tank_glb import Glb

        tracks = [{"uid": uid, "channels": [{"target": "translation", "times": np.array([0.]),
                   "values": np.zeros((1, 3))}]} for uid in ("active", "other")]

        def bind(records, *, inventory=True):
            glb = Glb()
            for i, record in enumerate(records):
                glb.node(f"joint{i}")
                glb.skin([i], np.eye(4).reshape(1, 16))
                if inventory:
                    glb.skins[i]["extras"] = {"wotbJointUids": [record[0]]}
            data = {"attachmentSkins": [{"skin": i, "joints": {target: i}, "motion": "shared.anim"}
                                        for i, (_, target) in enumerate(records)]}
            with patch("export_attachment_motion.read_attachment_clip", return_value=(1., tracks)):
                add_attachment_animation(glb, Path("pack.sc2"), data)
            return data, glb.animations[0]["extras"]["wotbMotionBinding"]

        owners = [("active", "active"), ("active", "active")]
        data, proof = bind(owners)
        self.assertEqual((proof["schema"], proof["skins"]), (2, [0, 1]))
        self.assertEqual([t["targets"] for t in proof["tracks"]], [[0, 1], []])
        self.assertEqual(data["attachment_animation_outside_skin"], 1)
        self.assertNotIn("attachment_animation_unbound", data)
        for data, proof in (bind(owners, inventory=False), bind(owners + [("idle", "idle")])):
            self.assertEqual(proof["schema"], 1)
            self.assertNotIn("skins", proof)
            self.assertEqual(data["attachment_animation_unbound"], 1)
        self.assertEqual(data["attachment_unbound_skins"], 1)
        with self.assertRaisesRegex(ValueError, "inventory"):
            bind([("active", "other")])
        tracks.append(tracks[0])
        with self.assertRaisesRegex(ValueError, "duplicate DVAF"):
            bind(owners)

    def test_source_clock_controls_clip_sharing_and_visibility_even_with_a_short_track(self):
        from export_attachment_motion import add_attachment_animation
        from export_tank_glb import Glb

        tracks = [{"uid": "arm", "channels": [{"target": "translation", "times": np.array([0., 1.]),
                   "values": np.array([[0., 0., 0.], [0., 1., 0.]])}]}]
        data = {"attachmentSkins": [{"motion": "part.anim", "joints": {"arm": i}, "node": i,
                 "showDuringMotion": True, "schedule": [{"at": 1., "repeats": 1}],
                 "playbackRate": rate, "rewindOnFinish": rewind}
                 for i, (rate, rewind) in enumerate([(.5, False), (1., True), (1., False)])]}
        glb = Glb()
        for name in ("left", "right", "base"):
            glb.node(name)
        with patch("export_attachment_motion.read_attachment_clip", return_value=(2., tracks)):
            meta = add_attachment_animation(glb, Path("body.sc2"), data)
            self.assertEqual(len(glb.animations), 3)
            self.assertEqual(meta["wotbAttachmentDuration"], 4.)
            self.assertEqual(glb.animations[1]["extras"]["wotbMotionClock"],
                             {"duration": 2., "playbackRate": 1., "rewindOnFinish": True})
            self.assertEqual(glb.nodes[0]["extras"]["wotbAttachmentVisibility"][-1], (5., False))
            data["attachmentSkins"][0]["playbackRate"] = 0
            with self.assertRaises(ValueError):
                add_attachment_animation(glb, Path("body.sc2"), data)

    def test_shared_source_tracks_are_covered_by_joint_uid_only_in_the_same_playback(self):
        from export_attachment_motion import add_attachment_animation
        from export_tank_glb import Glb

        tracks = [{"uid": name, "channels": [{"target": "translation", "times": np.array([0., 1.]),
                   "values": np.array([[0., 0., 0.], [0., 1., 0.]])}]} for name in ["a", "b"]]
        def bind(skins):
            data = {"attachmentSkins": [{"motion": "part.anim", "joints": {uid: n}, "schedule": schedule}
                                        for n, (uid, schedule) in enumerate(skins)]}
            glb = Glb()
            with patch("export_attachment_motion.read_attachment_clip", return_value=(1., tracks)):
                add_attachment_animation(glb, Path("pack.sc2"), data)
            return data, glb.animations
        data, clips = bind([("a", None), ("b", None)])
        self.assertNotIn("attachment_animation_unbound", data)
        proof = clips[0]["extras"]["wotbMotionBinding"]
        self.assertEqual(proof["owners"], 2)
        self.assertEqual([r["targets"] for r in proof["tracks"]], [[0], [1]])
        data, _ = bind([("a", None), ("b", [{"at": 1., "repeats": 1}])])
        self.assertEqual(data["attachment_animation_unbound"], 2)
        data, _ = bind([("a", None), ("b", None), ("unknown", None)])
        self.assertEqual(data["attachment_unbound_skins"], 1)


if __name__ == "__main__":
    unittest.main()
