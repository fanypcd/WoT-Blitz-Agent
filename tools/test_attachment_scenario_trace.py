"""Trace input is explicit test evidence, never a substitute for a replay's missing RNG."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from test_attachment_action_queue import commands, connect, literal, fn
from attachment_preview_actions import attachment_actions, apply_attachment_preview
from attachment_scenario_trace import ScenarioSession, replay


def event(name):
    return {"ScenarioEventNode.eventName": name}


def scene_for(nodes):
    root = {"name": "root", "id": 2, "components": {
        "0": {"comp.typename": "ScenarioComponent", "scenario.scriptId": "x"},
        "1": {"comp.typename": "StateSwitcherComponent", "ssc.activeState": 0,
              "ssc.state0": "empty", "ssc.state1": "live"}}}
    script = {"nodes": nodes, "variables": {"v": literal("int64", 0)}}
    return {"#hierarchy": [root], "#sceneComponents": {"0": {"ssc.scripts": {"x": script}}}}


def random_graph():
    nodes = commands(
        ("enter", "Event", event("Added")),
        ("alarm", "SetAlarmClock", {"defaults": {"delay": literal("float32", .25)}}),
        ("wake", "Event", event("Alarm Clock")),
        ("set", "SetVar", {"scenarioSetVarNode.varPath": "v", "defaults": {"set": literal("int64", 0)}}),
        ("read", "Event", event("Motion Fragment Stop")),
        ("get", "GetVar", {"scenarioGetVarNode.varPath": "v"}),
        ("random", "Function", {"scenarioFunctionNode.className": "Random",
                               "scenarioFunctionNode.functionName": "Random", "defaults": {"n": literal("int64", 1)}}),
        ("switch", "Function", fn("ActivateState", state=literal("int64", 0))),
        ("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}))
    for edge in [("enter", "event", "alarm", "exec"), ("self", "entity", "alarm", "entity"),
                 ("wake", "event", "set", "exec"), ("random", "result", "set", "set"),
                 ("read", "event", "switch", "exec"), ("get", "value", "switch", "state"),
                 ("self", "entity", "switch", "entity")]:
        connect(nodes, *edge)
    return scene_for(nodes)


def context(data):
    return dict(schema=1, sceneSha256=hashlib.sha256(data).hexdigest(), until=2.,
                events=[dict(at=0., owner=2, entry="enter"), dict(at=.4, owner=2, entry="read")],
                draws=[dict(owner=2, entry="wake", node="random", ordinal=0, n=1, value=1)])


class TraceTests(unittest.TestCase):
    def test_resolved_entity_without_switch_continues_but_missing_target_does_not(self):
        nodes = commands(
            ("enter", "Event", event("Added")),
            ("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}),
            ("child", "Function", fn("FindChildByName", name=literal("String", "part"))),
            ("optional", "Function", fn("ActivateState", state=literal("int64", 0))),
            ("show", "Function", fn("ActivateState", state=literal("int64", 1))))
        for edge in [("self", "entity", "child", "entity"), ("child", "result", "optional", "entity"),
                     ("enter", "event", "optional", "exec"), ("optional", "exit", "show", "exec"),
                     ("self", "entity", "show", "entity")]:
            connect(nodes, *edge)
        scene = scene_for(nodes)
        inputs = [dict(at=0., owner=2, entry="enter")]
        self.assertEqual(ScenarioSession(scene, []).run(inputs, 1.)["status"], "review")
        scene["#hierarchy"][0]["#hierarchy"] = [{"id": 5, "name": "part"}]
        result = ScenarioSession(scene, []).run(inputs, 1.)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["events"][0]["commands"], [(8, 2, 1)])
        self.assertEqual(result["events"][0]["ignored"][0]["target"], 5)

    @staticmethod
    def tank_scene(method):
        nodes = commands(
            ("enter", "Event", event("Added")),
            ("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}),
            ("switch", "Function", fn("ActivateState", state=literal("int64", 1))),
            ("read", "Function", {"scenarioFunctionNode.className": "TankComponent",
                                  "scenarioFunctionNode.functionName": method}),
            ("zero", "Function", {"scenarioFunctionNode.className": "float32",
                                  "scenarioFunctionNode.functionName": "==",
                                  "defaults": {"b": literal("float32", 0.)}}),
            ("branch", "Branch", {}),
            ("hide", "Function", fn("ActivateState", state=literal("int64", 0))))
        for edge in [("enter", "event", "switch", "exec"), ("self", "entity", "switch", "entity"),
                     ("switch", "exit", "branch", "exec"), ("read", "result", "zero", "a"),
                     ("zero", "result", "branch", "condition"), ("branch", "true", "hide", "exec"),
                     ("self", "entity", "hide", "entity")]:
            connect(nodes, *edge)
        return scene_for(nodes)

    def test_json_trace_does_not_turn_underflow_into_explicit_zero(self):
        script = Path(__file__).with_name("attachment_scenario_trace.py")
        with TemporaryDirectory() as tmp:
            scene, trace = Path(tmp) / "scene.json", Path(tmp) / "trace.json"
            for method in ("GetGunAngle", "GetTurretAngle", "GetSpeed"):
                data = json.dumps(self.tank_scene(method)).encode()
                scene.write_bytes(data)
                for ok, tokens in [(False, ["1e-400", "-1e-400", "1e-323", "-2.0E-999"]),
                                   (True, ["0", "-0.0", "0e-400", "-0.00E-400"])]:
                    events = [dict(at=i, owner=2, entry="enter") for i in range(len(tokens))]
                    readings = [dict(owner=2, entry="enter", node="read", ordinal=i, value=f"raw{i}")
                                for i in range(len(tokens))]
                    raw = json.dumps(dict(schema=1, sceneSha256=hashlib.sha256(data).hexdigest(),
                                          events=events, observations=readings, until=len(tokens)))
                    for i, number in enumerate(tokens):
                        raw = raw.replace(f'"raw{i}"', number)
                    trace.write_text(raw, encoding="utf8")
                    result = subprocess.run([sys.executable, script, scene, trace], capture_output=True, timeout=30)
                    with self.subTest(method=method, ok=ok):
                        self.assertEqual(result.returncode, 0 if ok else 2, result.stderr)
                        report = json.loads(result.stdout)
                        self.assertEqual(report["status"], "ok" if ok else "review")
                        self.assertEqual(len(report["unusedHost"]), 0 if ok else len(tokens))
                        self.assertEqual(len(report["blocked"]), 0 if ok else len(tokens))
                        self.assertEqual([event["commands"] for event in report["events"]],
                                         [[[8, 2, 1], [8, 2, 0]]] * len(tokens) if ok else [])

    def test_tank_readings_must_survive_float32_without_turning_into_zero(self):
        events = [dict(at=.5, owner=2, entry="enter")]
        for method in ("GetGunAngle", "GetTurretAngle", "GetSpeed"):
            scene = self.tank_scene(method)
            for value in (1e100, -1e100, 1e-100, -1e-100, 10**500, 2.**-150, True, float("inf")):
                with self.subTest(method=method, value=value):
                    observed = [dict(owner=2, entry="enter", ordinal=0, node="read", value=value)]
                    host = ScenarioSession(scene, [], observed)
                    result = host.run(events, 1.)
                    self.assertEqual(result["status"], "review")
                    self.assertEqual(result["events"], [])
                    self.assertIn("float32", result["blocked"][0]["reason"])
                    self.assertEqual(len(result["unusedHost"]), 1)
                    self.assertEqual(host.seek(0.)["blocked"], [])
                    self.assertEqual(host.seek(1.), result)
            for value in (0., -0., 2.**-149, -2.**-149, .1, (2**24-1) * 2**104):
                observed = [dict(owner=2, entry="enter", ordinal=0, node="read", value=value)]
                result = ScenarioSession(scene, [], observed).run(events, 1.)
                self.assertEqual(result["status"], "ok")
                self.assertEqual(result["events"][0]["commands"], [(8, 2, 1)] + ([(8, 2, 0)] if not value else []))

    def test_two_finish_receivers_commit_one_equal_switch_or_reject_at_the_boundary(self):
        nodes = commands(
            ("enter", "Event", event("Added")), ("end", "Event", event("Motion Fragment Stop")),
            ("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}),
            ("start", "Function", fn("StartAnimation", repeats=literal("int64", 1))),
            ("show", "Function", fn("ActivateState", state=literal("int64", 1))))
        for edge in [("self", "entity", "start", "entity"), ("self", "entity", "show", "entity"),
                     ("enter", "event", "start", "exec"), ("end", "event", "show", "exec")]:
            connect(nodes, *edge)
        scene = scene_for(nodes)
        parts = scene["#hierarchy"][0]["components"]
        parts["2"] = {"comp.typename": "MotionComponent", "motion.filepath": "take"}
        finish = {"act.type": 9, "act.event": 3, "act.delay": 0., "act.entityName": "*** Self ***",
                  "act.switchIndex": 1, "act.stopAfterNRepeats": -1}
        parts["3"] = {"comp.typename": "ActionComponent", "0000": finish}
        start = dict(owner=2, at=0., added=True)
        session = ScenarioSession(scene, [], clips={"take": 2.})
        accepted = session.run([start], 2.)
        self.assertEqual(accepted["status"], "ok")
        self.assertEqual([e["commands"] for e in accepted["events"]], [[(6, 2, 1)], [(8, 2, 1)], []])
        self.assertEqual(accepted["events"][-1]["ignored"][0]["reason"], "identical finish")
        self.assertEqual(len(session.seek(1.)["events"]), 1)
        self.assertEqual(session.seek(2.), accepted)
        finish["act.switchIndex"] = 0
        session = ScenarioSession(scene, [], clips={"take": 2.})
        self.assertEqual(session.run([start], 1.99)["status"], "ok")
        self.assertEqual(session.seek(2.)["blocked"][0]["reason"], "conflicting event receivers")
        self.assertFalse(session.switches)
        # Restarting early cancels the unresolved old finish, not the new start.
        delayed = ScenarioSession(scene, [], clips={"take": 2.}).run([start, {**start, "at": 1.}], 2.)
        self.assertEqual([e["at"] for e in delayed["events"]], [0., 1.])
        self.assertEqual(delayed["status"], "ok")

    def test_custom_stop_ignores_unrelated_repeat_and_activation_fields(self):
        scene = scene_for({})
        parts = scene["#hierarchy"][0]["components"]
        parts["2"] = {"comp.typename": "MotionComponent", "motion.filepath": "take"}
        action = {"act.event": 2, "act.type": 7, "act.userEventId": "off", "act.entityName": "*** Self ***",
                  "act.stopAfterNRepeats": 0, "act.delay": 0., "act.stateActivated": 4}
        parts["3"] = {"comp.typename": "ActionComponent", "0000": action}
        inputs = [dict(owner=2, at=1., custom="off")]
        result = ScenarioSession(scene, [], clips={"take": 2.}).run(inputs, 2.)
        self.assertEqual(result["events"][0]["commands"], [(7, 2, 0)])
        action["act.type"] = 6
        self.assertEqual(ScenarioSession(scene, [], clips={"take": 2.}).run(inputs, 2.)["status"], "review")

    def test_timed_assignment_crosses_events_and_is_scoped_to_one_execution(self):
        data = json.dumps(random_graph()).encode()
        trace = context(data)
        a = replay(data, trace)
        self.assertEqual(a["status"], "ok")
        self.assertEqual([e["at"] for e in a["events"]], [0, .25, .4])
        self.assertEqual(a["events"][-1]["commands"], [(8, 2, 1)])
        self.assertEqual(a["used"], 1)
        trace["draws"][0]["value"] = 0
        self.assertEqual(replay(data, trace)["events"][-1]["commands"], [(8, 2, 0)])
        self.assertEqual(a["events"][-1]["commands"], [(8, 2, 1)])

    def test_missing_wrong_or_reused_observation_cannot_advance_the_random_node(self):
        data = json.dumps(random_graph()).encode()
        for change in [{"n": 2}, {"owner": 3}, {"node": "other"}, {"value": 2}, {"ordinal": 1}]:
            trace = context(data)
            trace["draws"][0].update(change)
            result = replay(data, trace)
            self.assertEqual(result["status"], "review")
            self.assertEqual(result["used"], 0)
            self.assertEqual(result["blocked"][0]["entry"], "wake")
        trace = context(data)
        trace["events"].append(dict(at=1., owner=2, entry="enter"))
        result = replay(data, trace)
        self.assertEqual(result["used"], 1)
        self.assertEqual(result["blocked"][0]["ordinal"], 1)
        self.assertEqual(result["blocked"][0]["required"],
                         dict(kind="draw", owner=2, entry="wake", ordinal=1, node="random", n=1))
        with self.assertRaises(ValueError):
            replay(data + b" ", trace)
        trace["draws"] *= 2
        with self.assertRaises(ValueError):
            replay(data, trace)

    def test_unsupported_tail_rolls_back_assignment_and_random_consumption(self):
        scene = random_graph()
        nodes = scene["#sceneComponents"]["0"]["ssc.scripts"]["x"]["nodes"]
        nodes["bad"] = {"type": "ScenarioFunctionNode", "node": fn("Unknown"), "connections": {}}
        connect(nodes, "set", "exit", "bad", "exec")
        data = json.dumps(scene).encode()
        result = replay(data, context(data))
        self.assertEqual(result["used"], 0)
        self.assertEqual(result["events"][-1]["commands"], [(8, 2, 0)])
        self.assertEqual(result["status"], "review")

    def test_fragment_stop_returns_to_parent_state_only_after_natural_finish(self):
        nodes = commands(
            ("finish", "Event", event("Motion Fragment Stop")),
            ("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}),
            ("parent", "GetMember", {"scenarioGetMemberNode.className": "Entity",
                                     "scenarioGetMemberNode.fieldName": "parent"}),
            ("switch", "Function", fn("ActivateState", state=literal("int64", 1))))
        for edge in [("finish", "event", "switch", "exec"), ("self", "entity", "parent", "object"),
                     ("parent", "parent", "switch", "entity")]:
            connect(nodes, *edge)
        scene = scene_for(nodes)
        root = scene["#hierarchy"][0]
        child = {"name": "intro", "id": 3, "components": {
            "0": root["components"].pop("0"), "1": {"comp.typename": "MotionComponent", "motion.filepath": "intro.anim"},
            "2": {"comp.typename": "ActionComponent", "0": {"act.type": 6, "act.event": 1,
                  "act.entityName": "*** Self ***", "act.delay": 0., "act.stopAfterNRepeats": 1}}}}
        root["#hierarchy"] = [child]
        actions, pending = attachment_actions(scene)
        self.assertFalse(pending)
        timelines = {}
        with patch("export_attachment_motion.read_attachment_clip", return_value=(2., [])):
            _, partial = apply_attachment_preview(scene, actions, (), source=Path("root.sc2"), switch_timelines=timelines)
        self.assertFalse(partial)
        self.assertEqual(timelines[id(root["components"]["1"])], [(0., 0), (2., 1)])


class ScenarioSchedulingTests(unittest.TestCase):
    def test_lookup_across_top_level_roots_and_reject_duplicate_or_foreign_targets(self):
        nodes = commands(
            ("go", "Event", event("Added")),
            ("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}),
            ("parent", "GetMember", {"scenarioGetMemberNode.className": "Entity",
                                     "scenarioGetMemberNode.fieldName": "parent"}),
            ("find", "Function", fn("FindChildByName", name=literal("String", "sibling"))),
            ("start", "Function", fn("StartAnimation", repeats=literal("int64", 1))))
        for edge in [("self", "entity", "parent", "object"), ("parent", "parent", "find", "entity"),
                     ("find", "result", "start", "entity"), ("go", "event", "start", "exec")]:
            connect(nodes, *edge)
        scene = scene_for(nodes)
        inputs = [dict(at=0., owner=2, entry="go")]
        self.assertEqual(ScenarioSession(scene, []).run(inputs, 1.)["status"], "review")
        item = {"name": "sibling", "id": 8, "components": {"1": {"comp.typename": "MotionComponent"}}}
        scene["#hierarchy"].append(item)
        self.assertEqual(ScenarioSession(scene, []).run(inputs, 1.)["events"][0]["commands"], [(6, 8, 1)])
        scene["#hierarchy"].append({**item, "id": 9})
        result = ScenarioSession(scene, []).run(inputs, 1.)
        self.assertEqual(result["status"], "review")
        self.assertEqual(result["events"], [])
        self.assertEqual(result["blocked"][0]["lookup"],
                         dict(node="find", method="FindChildByName", root=None, name="sibling", matches=2))

    def test_shared_script_does_not_borrow_the_root_or_siblings(self):
        for method, pin in [("FindChildByName", "name"), ("FindChildByPath", "path")]:
            nodes = commands(
                ("go", "Event", event("Added")),
                ("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}),
                ("find", "Function", fn(method, **{pin: literal("String", "part")})),
                ("start", "Function", fn("StartAnimation", repeats=literal("int64", 1))))
            for edge in [("self", "entity", "find", "entity"), ("find", "result", "start", "entity"),
                         ("go", "event", "start", "exec")]:
                connect(nodes, *edge)
            scene = scene_for(nodes)
            root = scene["#hierarchy"][0]
            actor = {"id": 8, "name": "part", "components": {"0": root["components"]["0"],
                     "1": {"comp.typename": "MotionComponent"}}}
            root["#hierarchy"] = [actor, {**actor, "id": 9, "name": "other"}]
            session = ScenarioSession(scene, [])
            inputs = [dict(at=i, owner=owner, entry="go") for i, owner in enumerate([2, 8, 9])]
            result = session.run(inputs, 3.)
            self.assertEqual([event["commands"] for event in result["events"]], [[(6, 8, 1)]])
            self.assertEqual([b["lookup"] for b in result["blocked"]], [
                dict(node="find", method=method, root=owner, name="part", matches=0) for owner in [8, 9]])
            self.assertTrue(all("required" not in b for b in result["blocked"]))
            result["blocked"][0]["lookup"]["matches"] = 99
            session.seek(0.)
            self.assertEqual(session.seek(3.)["blocked"][0]["lookup"]["matches"], 0)

    def test_zero_delay_runs_after_queued_input_and_synchronous_cycle_is_bounded(self):
        scene = random_graph()
        nodes = scene["#sceneComponents"]["0"]["ssc.scripts"]["x"]["nodes"]
        nodes["alarm"]["node"]["defaults"]["delay"]["any.value"] = 0.
        data = json.dumps(scene).encode()
        trace = context(data)
        trace["events"][1]["at"] = 0
        state = replay(data, trace)
        self.assertEqual([r["entry"] for r in state["events"]], ["enter", "read", "wake"])
        self.assertEqual(state["events"][1]["commands"], [(8, 2, 0)])
        connect(nodes, "set", "exit", "alarm", "exec")
        result = ScenarioSession(scene, trace["draws"]).run(trace["events"], 2.)
        self.assertEqual(result["status"], "review")
        self.assertIn("cycle", result["blocked"][0]["reason"])
        self.assertEqual(result["used"], 0)

    def test_alarm_dispatches_independent_receivers_and_rejects_conflicts_atomically(self):
        nodes = commands(
            ("enter", "Event", event("Added")),
            ("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}),
            ("alarm", "SetAlarmClock", {"defaults": {"delay": literal("float32", .2)}}))
        connect(nodes, "enter", "event", "alarm", "exec")
        connect(nodes, "self", "entity", "alarm", "entity")
        scene = scene_for(nodes)
        root = scene["#hierarchy"][0]
        root["#hierarchy"] = []
        for i, name in enumerate(["left", "right"]):
            root["#hierarchy"].append({"name": name, "id": i+3, "components": {
                "0": {"comp.typename": "StateSwitcherComponent", "ssc.activeState": -1, "ssc.state0": "on"}}})
            nodes.update(commands(
                (name, "Event", event("Alarm Clock")),
                ("find"+name, "Function", fn("FindChildByPath", path=literal("String", name))),
                ("change"+name, "Function", fn("ActivateState", state=literal("int64", 0)))))
            connect(nodes, "self", "entity", "find"+name, "entity")
            connect(nodes, "find"+name, "result", "change"+name, "entity")
            connect(nodes, name, "event", "change"+name, "exec")
        inputs = [dict(at=0., owner=2, entry="enter")]
        result = ScenarioSession(scene, []).run(inputs, .2)
        self.assertEqual(result["status"], "ok")
        self.assertEqual([e["commands"] for e in result["events"]], [[], [(8, 3, 0)], [(8, 4, 0)]])
        nodes["findright"]["node"]["defaults"]["path"]["any.value"] = "left"
        host = ScenarioSession(scene, [])
        result = host.run(inputs, 1.)
        self.assertEqual(result["status"], "review")
        self.assertEqual(host.switches, {})
        self.assertIn("conflict", result["blocked"][0]["reason"])

    def test_seek_restores_pending_actions_draw_locations_and_live_variables(self):
        scene = random_graph()
        trace = context(json.dumps(scene).encode())
        session = ScenarioSession(scene, trace["draws"])
        batch = [dict(at=0., owner=2, entry="read") for _ in range(270)]
        batch.extend(trace["events"])
        result = session.run(batch, 1.)
        self.assertEqual(result["status"], "ok")
        original = json.dumps(result)
        result["events"][-1]["commands"].clear()
        self.assertEqual(session.seek(.3)["used"], 1)
        self.assertEqual(session.seek(.2)["used"], 0)
        self.assertEqual(session.variables[2], {})
        self.assertEqual(session.seek(.25)["used"], 1)
        self.assertEqual(session.variables[2]["v"], 1)
        self.assertEqual(json.dumps(session.seek(1.)), original)
        self.assertEqual(session.seek(1.), ScenarioSession(scene, trace["draws"]).run(batch, 1.))
        with self.assertRaises(ValueError):
            session.seek(float("nan"))

    def test_ambiguous_visibility_is_valid_only_when_all_candidates_agree(self):
        nodes = commands(
            ("enter", "Event", event("Added")),
            ("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}),
            ("find", "Function", fn("FindChildByName", name=literal("String", "same"))),
            ("visible", "GetMember", {"scenarioGetMemberNode.className": "Entity",
                                       "scenarioGetMemberNode.fieldName": "stateSwitcherVisibility"}),
            ("branch", "Branch", {}),
            ("switch", "Function", fn("ActivateState", state=literal("int64", 1))))
        for edge in [("self", "entity", "find", "entity"), ("find", "result", "visible", "object"),
                     ("visible", "stateSwitcherVisibility", "branch", "condition"),
                     ("enter", "event", "branch", "exec"), ("branch", "true", "switch", "exec"),
                     ("self", "entity", "switch", "entity")]:
            connect(nodes, *edge)
        scene = scene_for(nodes)
        root = scene["#hierarchy"][0]
        first, second = {"id": 5, "name": "same"}, {"id": 6, "name": "same"}
        root["#hierarchy"] = [{"name": "empty", "id": 3, "#hierarchy": [first, second]},
                              {"name": "live", "id": 4}]
        inputs = [dict(at=0., owner=2, entry="enter")]
        self.assertEqual(ScenarioSession(scene, []).run(inputs, 1.)["events"][0]["commands"], [(8, 2, 1)])
        root["#hierarchy"][0]["#hierarchy"].remove(second)
        root["#hierarchy"][1]["#hierarchy"] = [second]
        result = ScenarioSession(scene, []).run(inputs, 1.)
        self.assertEqual(result["status"], "review")
        self.assertEqual(result["blocked"][0]["lookup"], dict(
            node="find", method="FindChildByName", root=2, name="same", matches=2))

    def test_custom_alarm_is_compiled_at_source_time_only_once(self):
        nodes = commands(
            ("hit", "Event", {**event("Custom"), "defaults": {"Event Name": literal("String", "OnShoot")}}),
            ("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}),
            ("alarm", "SetAlarmClock", {"defaults": {"delay": literal("float32", .2)}}),
            ("wake", "Event", event("Alarm Clock")),
            ("switch", "Function", fn("ActivateState", state=literal("int64", 1))))
        for edge in [("hit", "event", "alarm", "exec"), ("self", "entity", "alarm", "entity"),
                     ("wake", "event", "switch", "exec"), ("self", "entity", "switch", "entity")]:
            connect(nodes, *edge)
        scene = scene_for(nodes)
        state = ScenarioSession(scene, []).run([dict(at=.5, owner=2, custom="OnShoot")], 1.)
        self.assertEqual([row["at"] for row in state["events"]], [.5, .7])
        actions, pending = attachment_actions(scene)
        self.assertFalse(pending)
        self.assertEqual([a.delay for a in actions if a.event == "OnShoot"], [.2])
        tracks = {}
        apply_attachment_preview(scene, actions, ("OnShoot",), switch_timelines=tracks)
        self.assertEqual(list(tracks.values()), [[(0., 0), (.2, 1)]])
        # A same-named receiver on an unreached script is not covered.
        script = scene["#sceneComponents"]["0"]["ssc.scripts"]
        script["other"] = {"nodes": commands(("wake", "Event", event("Alarm Clock")))}
        scene["#hierarchy"].append({"id": 77, "name": "other", "components": {
            "0": {"comp.typename": "ScenarioComponent", "scenario.scriptId": "other"}}})
        self.assertIn("", attachment_actions(scene)[1])
        scene["#hierarchy"].pop()
        nodes["hit"]["node"]["defaults"]["Event Name"]["any.value"] = "UnknownSignal"
        self.assertIn("", attachment_actions(scene)[1])
        nodes["hit"]["node"]["defaults"]["Event Name"]["any.value"] = "OnShoot"
        nodes["alarm"]["node"]["defaults"]["delay"]["any.value"] = 150.
        self.assertIn("", attachment_actions(scene)[1])
        nodes["alarm"]["node"]["defaults"]["delay"]["any.value"] = .2
        self.assertEqual(scene["#hierarchy"][0]["components"]["1"]["ssc.activeState"], 0)
        with self.assertRaises(ValueError):
            ScenarioSession(scene, []).run([dict(at=0., owner=2, custom="Other")], 1.)

    def test_replay_host_binding_keeps_external_triggers_separate_from_callbacks(self):
        scene = random_graph()
        scene["#sceneComponents"]["0"]["ssc.scripts"]["x"]["nodes"]["enter"]["node"] = {
            **event("Custom"), "defaults": {"Event Name": literal("String", "OnShoot")}}
        data = json.dumps(scene).encode()
        trace = context(data)
        trace.update(host=dict(replaySha256='a'*64, effectsSha256='b'*64, owner=2, vehicle=7, signals=["OnShoot"]),
                     events=[dict(at=1., owner=2, custom="OnShoot")])
        with self.assertRaises(ValueError):
            replay(data, trace)
        result = replay(data, trace, effects=({}, 'b'*64))
        self.assertEqual(result["host"], trace["host"])
        self.assertEqual([e.get("custom") for e in result["events"]], ["OnShoot", None])
        for change in [dict(vehicle=0), dict(replaySha256="bad"), dict(owner=3), dict(signals=["Other"])]:
            with self.assertRaises(ValueError):
                replay(data, {**trace, "host": {**trace["host"], **change}}, effects=({}, 'b'*64))

    def test_real_time_fragment_switch_reenters_and_before_after_seek_does_not_leak_callbacks(self):
        nodes = commands(
            ("start", "Event", event("Added")),
            ("halt", "Event", event("Custom")),
            ("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}),
            ("find", "Function", fn("FindChildByName", name=literal("String", "empty"))),
            ("play", "Function", fn("StartAnimation", repeats=literal("int64", 1))),
            ("stop", "Function", fn("StopAnimation")),
            ("live", "Event", {**event("State Activated"), "defaults": {"State": literal("int64", 1)}}),
            ("idle", "Function", fn("ActivateState", state=literal("int64", 0))))
        for edge in [("self", "entity", "find", "entity"), ("start", "event", "play", "exec"),
                     ("halt", "event", "stop", "exec"), ("find", "result", "play", "entity"),
                     ("find", "result", "stop", "entity"), ("live", "event", "idle", "exec"),
                     ("self", "entity", "idle", "entity")]:
            connect(nodes, *edge)
        scene = scene_for(nodes)
        child = {"name": "empty", "id": 3, "components": {
            "1": {"comp.typename": "MotionComponent", "motion.filepath": "take.anim", "motion.playbackRate": 2.},
            "2": {"comp.typename": "ActionComponent", "0": {"act.type": 9, "act.event": 8,
                  "act.entityName": "root", "act.delay": 0., "act.switchIndex": 1, "act.stopAfterNRepeats": -1}}}}
        scene["#hierarchy"][0]["#hierarchy"] = [child]
        inputs = [dict(at=i, owner=2, entry=e) for i, e in [(0., "start"), (.5, "start"), (2., "start"), (2.1, "halt")]]
        session = ScenarioSession(scene, [], clips={"take.anim": 2.})
        result = session.run(inputs, 4.)
        self.assertEqual(result["status"], "ok")
        self.assertEqual([e["at"] for e in result["events"]], [0., .5, 1.5, 1.5, 2., 2.1])
        self.assertEqual([e["commands"] for e in result["events"][2:4]], [[(8, 2, 1)], [(8, 2, 0)]])
        self.assertEqual(len(session.seek(1.4999)["events"]), 2)
        self.assertEqual(len(session.seek(1.5)["events"]), 4)
        self.assertEqual(session.seek(4.), result)
        self.assertEqual(ScenarioSession(scene, [], clips={}).run(inputs, 4.)["status"], "review")
        child["components"]["2"]["0"]["act.type"] = 15
        self.assertEqual(ScenarioSession(scene, [], clips={"take.anim": 2.}).run(inputs, 4.)["status"], "review")

    def test_frame_set_and_restart_pair_reenters_after_remaining_duration_in_both_event_flavors(self):
        for event_id in (3, 8):
            scene = scene_for({})
            root = scene["#hierarchy"][0]
            root["components"]["2"] = {"comp.typename": "MotionComponent", "motion.filepath": "magic.anim"}
            action = {"act.type": 6, "act.entityName": "*** Self ***", "act.delay": 0., "act.stopAfterNRepeats": 1}
            root["components"]["3"] = {
                "comp.typename": "ActionComponent", "0000": {**action, "act.event": 1},
                "0001": {**action, "act.event": event_id, "act.type": 15, "act.motionFrameTime": 3.},
                "0002": {**action, "act.event": event_id}}
            host = ScenarioSession(scene, [], clips={"magic.anim": 11.})
            events = [dict(at=0, owner=2, added=True)]
            report = host.run(events, 28)
            self.assertEqual(report["status"], "ok")
            self.assertEqual([e["at"] for e in report["events"]], [0., 11., 19., 27.])
            self.assertEqual(report["events"][1]["commands"], [("MotionSetFrame", 2, 3.), (6, 2, 1)])
            self.assertEqual(len(host.seek(18.999)["events"]), 2)
            self.assertEqual(host.seek(28), report)
            root["components"]["3"]["0001"]["act.motionFrameTime"] = 11.
            invalid = ScenarioSession(scene, [], clips={"magic.anim": 11.}).run(events, 23)
            self.assertEqual(invalid["status"], "review")
            self.assertEqual(len(invalid["events"]), 1)

    def test_added_motion_triggers_its_own_fades_not_a_stale_named_custom_event(self):
        scene = scene_for({})
        root = scene["#hierarchy"][0]
        del root["components"]["0"]
        action = {"act.entityName": "*** Self ***", "act.delay": .25, "act.stopAfterNRepeats": 1,
                  "act.userEventId": "KillEnemy"}
        root["components"].update({
            "2": {"comp.typename": "MotionComponent", "motion.filepath": "deer.anim"},
            "3": {"comp.typename": "ActionComponent",
                  "0": {**action, "act.event": 1, "act.type": 6, "act.delay": .5},
                  "1": {**action, "act.event": 4, "act.type": 13},
                  "2": {**action, "act.event": 4, "act.type": 14}},
            "4": {"comp.typename": "FadeInComponent", "fadeIn.startDelay": 1.3, "fadeIn.duration": 2.,
                  "fadeIn.initialAlpha": 0.},
            "5": {"comp.typename": "FadeOutComponent", "fadeOut.startDelay": 14.5, "fadeOut.duration": 1.,
                  "fadeOut.afterFinishDuration": 60.}})
        actions, pending = attachment_actions(scene, report_unsupported=True)
        self.assertFalse(pending)
        fades = {}
        _, partial = apply_attachment_preview(scene, actions, ("KillEnemy",), material_fades=fades)
        self.assertFalse(partial)
        self.assertEqual(fades[id(root)], [[.75, 13, 1.3, 2., 0.], [.75, 14, 14.5, 1., 60.]])
        root["components"]["4"]["fadeIn.duration"] = 0
        self.assertTrue(attachment_actions(scene, report_unsupported=True)[1])

    def test_state_activation_particles_share_queue_and_are_cancelled_when_state_exits(self):
        nodes = commands(
            ("enter", "Event", {**event("Custom"), "defaults": {"Event Name": literal("String", "OnShoot")}}),
            ("back", "Event", event("Added")),
            ("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}),
            ("show", "Function", fn("ActivateState", state=literal("int64", 1))),
            ("hide", "Function", fn("ActivateState", state=literal("int64", 0))))
        for src, dst in [("enter", "show"), ("back", "hide")]:
            connect(nodes, src, "event", dst, "exec")
            connect(nodes, "self", "entity", dst, "entity")
        scene = scene_for(nodes)
        root = scene["#hierarchy"][0]
        root["components"]["2"] = {"comp.typename": "ActionComponent",
            "0": {"act.event": 11, "act.type": 1, "act.stateActivated": 1, "act.entityName": "fx",
                  "act.delay": .5, "act.stopAfterNRepeats": 1}}
        root["#hierarchy"] = [{"id": 5, "name": "fx", "components": {"0": {"comp.typename": "ParticleEffectComponent"}}}]
        inputs = [dict(owner=2, custom="OnShoot", at=0.), dict(owner=2, entry="back", at=.2),
                  dict(owner=2, custom="OnShoot", at=1.)]
        session = ScenarioSession(scene, [], clips={})
        result = session.run(inputs, 3.)
        self.assertEqual(result["status"], "ok")
        def particles(report):
            return [e["at"] for e in report["events"] if (1, 5, 1) in e["commands"]]
        self.assertEqual(particles(result), [1.5])
        self.assertEqual(particles(session.seek(1.49)), [])
        self.assertEqual(particles(session.seek(1.5)), [1.5])
        inputs[1]["at"] = 0.
        # All external inputs at a timestamp run before the queued activation.
        simultaneous = ScenarioSession(scene, [], clips={}).run(inputs, 3.)
        self.assertEqual(particles(simultaneous), [1.5])

    def test_named_action_obeys_receiver_scope_and_updates_both_fade_clocks(self):
        scene = scene_for({})
        action = {"act.event": 2, "act.userEventId": "Flash", "act.entityName": "*** Self ***",
                  "act.stopAfterNRepeats": -1, "act.delay": 0.}
        components = {"0": {"comp.typename": "ActionComponent", "0": {**action, "act.type": 13},
                            "1": {**action, "act.type": 14}},
                      "1": {"comp.typename": "FadeInComponent", "fadeIn.initialAlpha": 0.,
                            "fadeIn.startDelay": 0., "fadeIn.duration": 1.},
                      "2": {"comp.typename": "FadeOutComponent", "fadeOut.startDelay": 2.,
                            "fadeOut.duration": 1., "fadeOut.afterFinishDuration": 3.}}
        scene["#hierarchy"].append({"id": 3, "name": "child", "components": components})
        inputs = [dict(owner=3, custom="Flash", at=1.)]
        result = ScenarioSession(scene, [], clips={}).run(inputs, 4.)
        self.assertEqual(result["events"][0]["commands"], [(13, 3, [0., 1., 0.]), (14, 3, [2., 1., 3.])])
        with self.assertRaises(ValueError):
            ScenarioSession(scene, [], clips={}).run([dict(owner=2, custom="Flash", at=0.)], 2.)

    def test_pause_rate_and_resume_replace_only_the_pending_finish_deadline(self):
        nodes = commands(("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}),
                         ("begin", "Event", event("Added")), ("play", "Function", fn("StartAnimation", repeats=literal("int64", 1))),
                         ("done", "Event", event("Motion Fragment Stop")))
        connect(nodes, "begin", "event", "play", "exec")
        connect(nodes, "self", "entity", "play", "entity")
        for name, rate in [("pause", 0.), ("fast", 2.)]:
            nodes.update(commands((name, "Event", event("Custom")),
                                  (name + "-rate", "Function", fn("MotionUpdateSpeed", speed=literal("float32", rate)))))
            connect(nodes, name, "event", name + "-rate", "exec")
            connect(nodes, "self", "entity", name + "-rate", "entity")
        scene = scene_for(nodes)
        scene["#hierarchy"][0]["components"]["2"] = {"comp.typename": "MotionComponent", "motion.filepath": "test"}
        session = ScenarioSession(scene, [], clips={"test": 4.})
        state = session.run([dict(at=t, owner=2, entry=k) for t, k in [(0., "begin"), (1., "pause"), (5., "fast")]], 9.)
        self.assertEqual(state["status"], "ok")
        self.assertEqual([(e["entry"],e["at"]) for e in state["events"]],
                         [("begin", 0.), ("pause", 1.), ("fast", 5.), ("done", 6.5)])
        self.assertEqual(len(session.seek(4.)["events"]), 2)
        self.assertEqual(session.seek(9.), state)

    def test_seek_after_natural_end_cannot_restart_the_motion_clock(self):
        nodes = commands(
            ("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}),
            ("begin", "Event", event("Added")), ("play", "Function", fn("StartAnimation", repeats=literal("int64", 1))),
            ("position", "Event", event("Custom")),
            ("seek", "Function", fn("MotionSetFrame", timeElapsed=literal("float32", 2.))),
            ("done", "Event", event("Motion Fragment Stop")))
        for key, target in [("begin", "play"), ("position", "seek")]:
            connect(nodes, key, "event", target, "exec")
            connect(nodes, "self", "entity", target, "entity")
        scene = scene_for(nodes)
        scene["#hierarchy"][0]["components"]["2"] = {"comp.typename": "MotionComponent", "motion.filepath": "test"}
        session = ScenarioSession(scene, [], clips={"test": 5.})
        result = session.run([dict(at=t, owner=2, entry=k) for t, k in
                              [(0., "begin"), (7., "position"), (11., "begin")]], 18.)
        self.assertEqual(result["status"], "ok")
        self.assertEqual([e["at"] for e in result["events"] if e["entry"] == "done"], [5., 14.])
        self.assertEqual(len(session.seek(10.)["events"]), 3)
        self.assertEqual(session.seek(18.), result)


if __name__ == "__main__":
    unittest.main()
