"""A synthetic mount uses different ids, state order, clocks and draw bounds from the client."""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from test_attachment_action_queue import commands, connect, fn, literal
from camouflage_destroyed_idle import apply_destroyed_idle, destroyed_idle, mounted_actions
from export_tank_camouflage import export_preset, visit
from export_tank_glb import entity_components


def _event(name, **pins):
    return {"ScenarioEventNode.eventName": name, "defaults": pins}


def _member(name):
    return {"scenarioGetMemberNode.className": "Entity", "scenarioGetMemberNode.fieldName": name}


def _script(nodes, edges):
    nodes.update(commands(("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"})))
    for edge in edges:
        connect(nodes, *edge)
    return {"version": 0, "variables": {}, "nodes": nodes}


def _controller():
    nodes = commands(
        ("born", "Event", _event("Added")),
        ("timer", "Event", _event("Alarm Clock")),
        ("returned", "Event", _event("State Activated", State=literal("int64", 1))),
        ("shoot", "Event", _event("Custom", **{"Event Name": literal("String", "OnShoot")})),
        ("shot", "Function", fn("ActivateState", state=literal("int64", 2))),
        ("shotActor", "Function", fn("FindChildByName", name=literal("String", "shot"))),
        ("shotPlay", "Function", fn("StartAnimation", repeats=literal("int64", 1))),
        ("draw", "Function", {**fn("Random", n=literal("int64", 2)), "scenarioFunctionNode.className": "Random"}),
        ("test", "Function", {**fn("==", b=literal("int64", 2)), "scenarioFunctionNode.className": "int64"}),
        ("choice", "Branch", {}),
        ("rest", "Function", fn("FindChildByName", name=literal("String", "rest"))),
        ("visible", "GetMember", _member("stateSwitcherVisibility")),
        ("visibleGate", "Branch", {}),
        ("switch", "Function", fn("ActivateState", state=literal("int64", 0))),
        ("actor", "Function", fn("FindChildByName", name=literal("String", "actor"))),
        ("play", "Function", fn("StartAnimation", repeats=literal("int64", 1))),
        ("wait", "SetAlarmClock", {"defaults": {"delay": literal("float32", 2.)}}))
    return _script(nodes, [
        ("born", "event", "choice", "exec"), ("timer", "event", "choice", "exec"),
        ("shoot", "event", "shot", "exec"), ("self", "entity", "shot", "entity"),
        ("shot", "exit", "shotPlay", "exec"), ("self", "entity", "shotActor", "entity"),
        ("shotActor", "result", "shotPlay", "entity"),
        ("draw", "result", "test", "a"), ("test", "result", "choice", "condition"),
        ("choice", "false", "wait", "exec"), ("choice", "true", "visibleGate", "exec"),
        ("self", "entity", "rest", "entity"), ("rest", "result", "visible", "object"),
        ("visible", "stateSwitcherVisibility", "visibleGate", "condition"),
        ("visibleGate", "true", "switch", "exec"), ("self", "entity", "switch", "entity"),
        ("self", "entity", "actor", "entity"), ("actor", "result", "play", "entity"),
        ("switch", "exit", "play", "exec"), ("play", "exit", "wait", "exec"),
        ("returned", "event", "wait", "exec"), ("self", "entity", "wait", "entity")])


def _actor(key, name, script=None, shot=False):
    table = {"comp.typename": "ActionComponent"}
    signals = ["OnShoot"] if shot else ["", "TankDeadInBattle", "TankDeadInHangar"]
    table["ac.actionCount"] = len(signals)
    for i, signal in enumerate(signals):
        table[f"{i:04d}"] = {"act.type": 4 if i else 1, "act.event": 2 if signal else 1,
                             "act.entityName": "emitter", "act.userEventId": signal, "act.stopWhenEmpty": False,
                             "act.stopAfterNRepeats": 1 if signal else -1, "act.stateActivated": -1,
                             "act.eventToTrigger": "", "act.delay": 0., "act.delayVariation": 0.}
    parts = {"0000": table, "count": 1}
    if script:
        parts.update({"0001": {"comp.typename": "ScenarioComponent", "scenario.scriptId": script},
                      "0002": {"comp.typename": "MotionComponent", "motion.filepath": name + ".anim",
                               "simpleMotion.rewindOnFinish": False, "motion.playbackRate": 1.}, "count": 3})
    return {"id": key, "name": name, "components": parts, "#hierarchy": [
        {"id": 100 + key, "name": "emitter", "components": {
            "count": 1, "0000": {"comp.typename": "ParticleEffectComponent", "pe.repeatsCount": 0xffffffff}}}]}


def _entry():
    finish = _script(commands(
        ("done", "Event", _event("Motion Fragment Stop")),
        ("parent", "GetMember", _member("parent")),
        ("stop", "Function", fn("ActivateState", state=literal("int64", 1)))),
        [("done", "event", "stop", "exec"), ("parent", "parent", "stop", "entity"),
         ("self", "entity", "parent", "object")])
    shot = _script(commands(
        ("fire", "Event", _event("Custom", **{"Event Name": literal("String", "OnShoot")})),
        ("animate", "Function", fn("StartAnimation", repeats=literal("int64", 1)))),
        [("fire", "event", "animate", "exec"), ("self", "entity", "animate", "entity")])
    scripts = {"1": _controller(), "2": finish, "3": shot}
    switch = {"comp.typename": "StateSwitcherComponent", "ssc.activeState": 1, "ssc.statesCount": 3,
              "ssc.state0": "actor", "ssc.state1": "rest", "ssc.state2": "shot"}
    selector = {"id": 10, "name": "selector", "components": {
        "count": 2, "0000": switch, "0001": {"comp.typename": "ScenarioComponent", "scenario.scriptId": "1"}},
        "#hierarchy": [_actor(8, "rest"), _actor(7, "shot", "2", True), _actor(6, "actor", "2")]}
    scene = {"#sceneComponents": {"count": 1, "0000": {"comp.typename": "ScenarioSingletonComponent",
              "ssc.scripts": scripts, "ssc.names": {k: k for k in scripts}}},
             "#hierarchy": [selector, _actor(5, "other", "3")]}
    return {"item": "prop", "slot": "slot", "path": Path("3d/Tanks/Customization/prop.sc2.dvpl"),
            "garage": False, "companion": True, "scene": scene, "targets": [({}, None, None)],
            "ignored": [{"owner": 8, "component": "0001", "reason": "unboundScriptPlaceholder"}]}


class DestroyedIdleTests(unittest.TestCase):
    def setUp(self):
        clip = patch("attachment_rest_preview.read_attachment_clip", return_value=(3., []))
        self.clock = clip.start()
        self.addCleanup(clip.stop)

    def test_project_only_onto_a_fresh_destroyed_copy(self):
        entry = _entry()
        original = deepcopy(entry)
        target, proof = destroyed_idle(Path("."), [entry])
        self.assertIs(target, entry)
        self.assertEqual(proof["draw"], dict(entry="born", owner=10, node="draw", ordinal=0, n=2, value=2))
        self.assertEqual(proof["nextDraw"], dict(entry="timer", owner=10, node="draw", ordinal=0, n=2, at=2.))
        self.assertEqual(proof["stops"], [dict(owner=k, targets=[100+k]) for k in (5, 6, 8)])
        self.assertEqual(proof["equivalentUntil"], 3.)
        copy = deepcopy(entry["scene"])
        actors = {node["id"]: node for node, _, _ in visit(copy)}
        switches = {}
        starts = {id(actors[i]): None for i in (105, 106, 107, 108)}
        tracks = {id(actors[i]): [] for i in (5, 6, 7)}
        with self.assertRaises(ValueError):
            apply_destroyed_idle(copy, proof, {**starts, id(actors[106]): 0.}, tracks, switches)
        roles = apply_destroyed_idle(copy, proof, starts, tracks, switches)
        self.assertEqual(roles, {"branch": id(actors[6]), "idle": id(actors[8])})
        self.assertEqual(tracks[id(actors[6])], [{"at": 0., "repeats": 1}])
        self.assertEqual(switches, {id(actors[10]["components"]["0000"]): [(0., 0), (3., 1)]})
        self.assertEqual(entry, original)

    def test_missing_or_ambiguous_installation_is_not_a_preview(self):
        entry = _entry()
        for changes in ({"garage": True}, {"companion": False}, {"targets": entry["targets"] * 2},
                        {"ignored": []}, {"path": Path("3d/elsewhere/prop.sc2.dvpl")}):
            self.assertIsNone(destroyed_idle(Path("."), [{**entry, **changes}]))
        self.assertIsNone(destroyed_idle(Path("."), [entry, deepcopy(entry)]))
        self.assertIsNotNone(destroyed_idle(Path("."), [entry, {**entry, "garage": True}]))

    def test_mount_tree_is_an_independent_copy_of_the_original_slots(self):
        entry = _entry()
        other = entry["scene"]["#hierarchy"][1]
        children = other["#hierarchy"]
        other["#hierarchy"] = [{"id": 70, "name": "socket", "components": {"count": 0},
                                 "#hierarchy": children}]
        table = other["components"]["0000"]
        rows = [table[f"{i:04d}"] for i in range(3)]
        for row in rows:
            row.update({"act.entityName": "socket->emitter", "act.motionFrameTime": 0.,
                        "act.motionSpeed": 1., "act.switchIndex": -1})
        other["components"]["0000"] = dict(reversed(list(table.items())))
        _, doc = _export(entry=entry)
        self.assertTrue(all("wotbMountedActions" not in s["extras"] for s in doc["scenes"][:-1]))
        demo = doc["scenes"][-1]["extras"]
        proof = demo["wotbDestroyedIdle"]
        mounted = demo["wotbMountedActions"]
        self.assertEqual(mounted, mounted_actions(Path("."), entry, {**proof, "stops": []}))
        self.assertEqual(mounted["schema"], 1)
        for key in ("source", "slot", "item"):
            self.assertEqual(mounted[key], proof[key])
            with self.assertRaises(ValueError):
                mounted_actions(Path("."), entry, {**proof, key: "another"})
        switch, actor = mounted["roots"]
        self.assertEqual([switch["id"], actor["id"]], [10, 5])
        self.assertNotIn("actions", switch)
        self.assertEqual(actor["actions"], rows)
        self.assertEqual(actor["children"], [dict(id=70, name="socket", particle=False, children=[
            dict(id=105, name="emitter", particle=True, children=[])])])
        self.assertEqual([child["id"] for child in switch["children"]], [8, 7, 6])
        self.assertEqual([row["act.userEventId"] for row in switch["children"][1]["actions"]], ["OnShoot"])
        self.assertEqual([row["act.userEventId"] for row in actor["actions"]],
                         ["", "TankDeadInBattle", "TankDeadInHangar"])

    def test_invalid_source_rows_do_not_publish_partial_evidence(self):
        for index, change in [
                ("0000", {"act.stopAfterNRepeats": 1}), ("0000", {"act.userEventId": "OnShoot"}),
                ("0001", {"act.stopAfterNRepeats": -1}), ("0002", {"act.stopAfterNRepeats": True}),
                ("0001", {"act.delay": False}), ("0001", {"act.delayVariation": None}),
                ("0002", {"act.eventToTrigger": None}), ("0002", {"act.stateActivated": -1.}),
                ("0002", {"act.stopWhenEmpty": 0}), ("0002", {"act.type": 4.})]:
            with self.subTest(index=index, change=change):
                entry = _entry()
                entry["scene"]["#hierarchy"][1]["components"]["0000"][index].update(change)
                self.assertIsNone(destroyed_idle(Path("."), [entry]))
        entry = _entry()
        entry["scene"]["#hierarchy"][1]["components"]["0000"]["0001"]["act.stopAfterNRepeats"] = -1
        states, doc = _export(entry=entry)
        self.assertIn("destroyed", states)
        self.assertNotIn("destroyed-idle", states)
        self.assertTrue(all("wotbMountedActions" not in s["extras"] for s in doc["scenes"]))

    def test_every_emitter_is_a_leaf_with_one_identity(self):
        entry = _entry()
        leaf = entry["scene"]["#hierarchy"][1]["#hierarchy"][0]
        leaf["#hierarchy"] = [{"id": 999, "name": "extra", "components": {"count": 0}}]
        self.assertIsNone(destroyed_idle(Path("."), [entry]))
        leaf.pop("#hierarchy")
        leaf["id"] = 106
        self.assertIsNone(destroyed_idle(Path("."), [entry]))

    def test_every_death_signal_must_stop_each_started_emitter(self):
        for slot in ("0001", "0002"):
            for change in ({"act.stopWhenEmpty": True}, {"act.entityName": "other"}, {"act.delay": .5},
                           {"act.userEventId": "OnShoot"}, {"act.type": 1}):
                with self.subTest(slot=slot, change=change):
                    entry = _entry()
                    entry["scene"]["#hierarchy"][1]["components"]["0000"][slot].update(change)
                    self.assertIsNone(destroyed_idle(Path("."), [entry]))
        entry = _entry()
        other = entry["scene"]["#hierarchy"][1]
        other["#hierarchy"].append({**deepcopy(other["#hierarchy"][0]), "id": 999})
        self.assertIsNone(destroyed_idle(Path("."), [entry]))
        other["#hierarchy"][1]["name"] = "uncontrolled"
        self.assertIsNone(destroyed_idle(Path("."), [entry]))

    def test_reject_wrong_clock_or_any_divergence_at_the_unobserved_alarm(self):
        for duration in (0., 2., 4., float("inf")):
            self.clock.return_value = duration, []
            self.assertIsNone(destroyed_idle(Path("."), [_entry()]))
        self.clock.return_value = 3., []
        for name in ("shot", "actor", "unknown"):
            entry = _entry()
            nodes = entry["scene"]["#sceneComponents"]["0000"]["ssc.scripts"]["1"]["nodes"]
            nodes["rest"]["node"]["defaults"]["name"]["any.value"] = name
            self.assertIsNone(destroyed_idle(Path("."), [entry]))
        entry = _entry()
        nodes = entry["scene"]["#sceneComponents"]["0000"]["ssc.scripts"]["1"]["nodes"]
        connect(nodes, "visibleGate", "false", "shot", "exec")
        self.assertIsNone(destroyed_idle(Path("."), [entry]))
        entry = _entry()
        actor = entry["scene"]["#hierarchy"][0]["#hierarchy"][2]
        entity_components(actor)["MotionComponent"]["motion.playbackRate"] = .5
        self.assertIsNone(destroyed_idle(Path("."), [entry]))

    def test_append_only_after_real_cues_and_roles_bind_and_discard_failed_attempts(self):
        states, doc = _export()
        self.assertEqual(list(states)[-1], "destroyed-idle")
        self.assertEqual(states["destroyed-idle"], {"scene": len(states)-1, "partial": True})
        old = doc["scenes"][states["destroyed"]["scene"]]["extras"]
        new = doc["scenes"][-1]["extras"]
        self.assertNotIn("wotbDestroyedIdle", old)
        self.assertEqual(old["wotbPreviewSupport"], new["wotbPreviewSupport"])
        self.assertTrue(new["wotbPreviewSupport"]["actionPartial"])
        self.assertEqual(new["wotbPreviewSupport"]["particles"], {})
        proof = new["wotbDestroyedIdle"]
        self.assertEqual(proof["branch"]["clip"], "resolved")
        for role in ("idle", "branch"):
            self.assertEqual(doc["nodes"][proof[role]["node"]]["extras"]["wotbDestroyedRole"], role)
        self.assertEqual(new["wotbAttachmentMotion"], {"resolved": [{"at": 0., "repeats": 1}]})
        for kwargs in ({"broken_skin": True}, {"duplicate": True}):
            fallback, clean = _export(**kwargs)
            self.assertEqual(fallback, {k: v for k, v in states.items() if k != "destroyed-idle"})
            self.assertEqual(clean["scenes"], doc["scenes"][:-1])
            self.assertFalse(any("wotbDestroyedRole" in n.get("extras", {}) for n in clean["nodes"]))
            self.assertEqual(clean.get("animations", []), doc["animations"][:-1])
            self.assertEqual(clean["nodes"], doc["nodes"][:len(clean["nodes"])])

    def test_symmetric_bad_pins_cannot_prove_a_destroyed_branch(self):
        for script, source, pin, target, wrong in [
                ("1", "draw", "result", "test", "NOT_A_PIN"),
                ("1", "test", "result", "choice", "a"),
                ("1", "choice", "condition", "test", "exec"),
                ("1", "test", "a", "draw", "b"),
                ("1", "rest", "result", "visible", "entity"),
                ("1", "visible", "stateSwitcherVisibility", "visibleGate", "parent"),
                ("1", "actor", "result", "play", "exit"),
                ("1", "self", "entity", "switch", "result"),
                ("1", "wait", "entity", "self", "delay"),
                ("1", "switch", "exit", "play", "result"),
                ("2", "parent", "parent", "stop", "stateSwitcherVisibility"),
                ("3", "self", "entity", "animate", "bogus")]:
            with self.subTest(script=script, source=source, pin=pin, target=target):
                entry = _entry()
                nodes = entry["scene"]["#sceneComponents"]["0000"]["ssc.scripts"][script]["nodes"]
                forward, = [e for e in nodes[source]["connections"].values()
                            if e["target"] == target and e["pinIn"] == pin]
                reverse, = [e for e in nodes[target]["connections"].values()
                            if e["target"] == source and e["pinOut"] == pin]
                forward["pinIn"] = reverse["pinOut"] = wrong
                self.assertIsNone(destroyed_idle(Path("."), [entry]))
                states, doc = _export(entry=entry)
                self.assertIn("destroyed", states)
                self.assertNotIn("destroyed-idle", states)
                self.assertTrue(all("wotbDestroyedIdle" not in scene.get("extras", {}) for scene in doc["scenes"]))

    def test_inputs_must_have_a_single_typed_driver(self):
        entry = _entry()
        nodes = entry["scene"]["#sceneComponents"]["0000"]["ssc.scripts"]["1"]["nodes"]
        connect(nodes, "visible", "stateSwitcherVisibility", "choice", "condition")
        self.assertIsNone(destroyed_idle(Path("."), [entry]))

    def test_root_gradients_follow_sprite_anchors(self):
        _, doc = _export(gradients=True)
        groups = [n["extras"] for n in doc["nodes"] if n["name"] == "Native cosmetic effects"]
        self.assertTrue(groups)
        for group in groups:
            anchor = group["wotb"]["poseAnchor"]
            self.assertIn(anchor, ("turret", "gun"))
            self.assertEqual(group["wotbGradientSprites"], {"schema": 1, "layers": [{"name": anchor}]})
            self.assertEqual(group["ambientSprites"], [{"name": anchor}])


class _Memory:
    def __truediv__(self, _):
        return self

    def write_bytes(self, data):
        self.doc = json.loads(data[20:20 + int.from_bytes(data[12:16], "little")])


def _export(broken_skin=False, duplicate=False, gradients=False, entry=None):
    if entry is None:
        entry = _entry()
    slot = {"name": "slot", "transform": {"position": [0, 0, 0], "quaternion": [0, 0, 0, 1],
                                         "scale": [1, 1, 1]}}
    body = {"#dataNodes": [{"configArchive_0": {"configName": "paint"}}],
            "#hierarchy": [{"name": "mount", "components": {"0": {"comp.typename": "NewSlotComponent",
                           "slots": {"0": slot}}}}]}
    entities = {"slot": {"item": "prop"}}
    if duplicate:
        entities["extra"] = {"slot": {"item": "prop"}}
    look = {"preset": "paint", "customEntities": entities}
    parts = {"prop": {"Path": "~res:/3d/Tanks/Customization/prop.sc2"}}

    def render(source, glb, *_args, scene, attachment_switches, **_kwargs):
        stats = {"meshes": 1, "tex_fail": []}
        if source != entry["path"] or not attachment_switches:
            return [glb.node(source.name)], stats, None
        selected = scene["#hierarchy"][0]
        timeline = attachment_switches[id(entity_components(selected)["StateSwitcherComponent"])]
        roles = stats["attachmentParticleBranches"] = {}
        for i, actor in ((0, selected["#hierarchy"][2]), (1, selected["#hierarchy"][0])):
            mesh = glb.node("geometry", mesh=0)
            if not i:
                glb.nodes[mesh]["skin"] = 10 if broken_skin else 0
            index = roles[id(actor)] = glb.node(actor["name"], children=[mesh])
            glb.nodes[index]["extras"] = {"wotbAttachmentVisibility": [[t, state == i] for t, state in timeline]}
            if not i:
                stats["attachmentSkins"] = [{"skin": 0, "sourceEntity": id(actor), "node": index,
                                             "joints": {"joint": 42}, "motion": "actor.anim"}]
        return list(roles.values()), stats, None

    def animate(glb, _source, data):
        if not data["attachmentSkins"]:
            return None
        skin, = data["attachmentSkins"]
        binding = dict(schema=2, owners=1, skins=[0], unboundOwners=0,
                       tracks=[dict(uid="joint", paths=["rotation"], targets=[42])])
        glb.animations.append({"name": "resolved", "channels": [{"target": {"node": 42, "path": "rotation"}}],
                               "extras": {"wotbMotionBinding": binding, "wotbMotionClock": {
                                   "playbackRate": 1., "rewindOnFinish": False, "duration": 3.}}})
        return {"wotbAttachmentMotion": {"resolved": skin["schedule"]}, "wotbAttachmentDuration": 3.}

    def effects(_scene, source, *_args, gradient_entries, effect_starts, **_kwargs):
        if source == entry["path"] and gradients and any(effect_starts.values()):
            rows = [{"poseAnchor": label, "name": label} for label in ("turret", "gun")]
            gradient_entries.extend(deepcopy(rows))
            return [], rows, {"rendered_gradient_sprite": 2, "rendered_sprite": 2}
        return [], [], {}

    out = _Memory()
    with (patch.object(Path, "is_file", return_value=True),
          patch("camouflage_static_scenario.mounted_preview_scene", return_value=(entry["scene"], entry["ignored"])),
          patch("export_tank_camouflage.export_visual", side_effect=render),
          patch("export_attachment_motion.add_attachment_animation", side_effect=animate),
          patch("export_attachment_particles.export_attachment_particles", side_effect=effects)):
        result = export_preset(Path("."), out, Path("body.sc2.dvpl"), body, look, parts)
    return result["previewStates"], out.doc


if __name__ == "__main__":
    unittest.main()
