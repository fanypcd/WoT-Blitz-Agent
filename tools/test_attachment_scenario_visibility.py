"""Strict replay-only visibility reads from a single state switch."""

from copy import deepcopy
import hashlib
import json
import math
import unittest

from test_attachment_action_queue import commands, connect, fn, literal
from attachment_scenario_trace import ScenarioSession


def scene_for_switch():
    nodes = commands(
        ("read", "Event", {"ScenarioEventNode.eventName": "Custom",
                           "defaults": {"Event Name": literal("String", "observe")}}),
        ("reset", "Event", {"ScenarioEventNode.eventName": "Custom",
                            "defaults": {"Event Name": literal("String", "reset")}}),
        ("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}),
        ("find", "Function", fn("FindChildByName", name=literal("String", "target"))),
        ("show", "Function", fn("ActivateState", state=literal("int64", 1))),
        ("hide", "Function", fn("ActivateState", state=literal("int64", 0))),
        ("visible", "Function", fn("GetVisibility", arg1=literal("int64", 1))),
        ("branch", "Branch", {}))
    for edge in (("self", "entity", "find", "entity"), ("find", "result", "visible", "arg0"),
                 ("visible", "result", "branch", "condition"), ("read", "event", "branch", "exec"),
                 ("branch", "false", "show", "exec"), ("self", "entity", "show", "entity"),
                 ("reset", "event", "hide", "exec"), ("self", "entity", "hide", "entity")):
        connect(nodes, *edge)
    switch = {"comp.typename": "StateSwitcherComponent", "ssc.activeState": 0, "ssc.statesCount": 2,
              "ssc.state0": "idle", "ssc.state1": "running"}
    target = {"name": "target", "id": 4, "visibility": 6}
    root = {"name": "root", "id": 1, "visibility": 0, "components": {
        "0": {"comp.typename": "ScenarioComponent", "scenario.scriptId": "x"}, "1": switch},
        "#hierarchy": [{"name": "idle", "id": 2, "visibility": 0},
                       {"name": "running", "id": 3, "visibility": 2, "#hierarchy": [target]}]}
    scene = {"#hierarchy": [root], "#sceneComponents": {"0": {"ssc.scripts": {"x": {"nodes": nodes}}}}}
    return scene, nodes, root, switch, target


def read(at, delta=1 / 60):
    return dict(at=at, owner=1, entry="read", delta=delta)


def observed(value, ordinal=0):
    return [dict(owner=1, entry="read", ordinal=ordinal, node="visible", value=value)]


def bound(scene, observations=(), *, clips=None):
    raw = json.dumps(scene).encode()
    return ScenarioSession.from_trace(raw, dict(schema=1, sceneSha256=hashlib.sha256(raw).hexdigest(),
                                                observations=observations), clips=clips)


class VisibilityTest(unittest.TestCase):
    def test_preview_compilers_do_not_infer_a_replay_observation(self):
        scene = scene_for_switch()[0]
        self.assertEqual(ScenarioSession(scene, []).run([read(0.)], 1.)["status"], "review")
        supplied = ScenarioSession(scene, [], observed(True)).run([read(0.)], 1.)
        self.assertEqual(supplied["status"], "ok")
        with self.assertRaisesRegex(ValueError, "digest"):
            ScenarioSession.from_trace(json.dumps(scene).encode(), {"schema": 1, "sceneSha256": "0" * 64})

    def test_mask_not_render_visibility_and_rewind_after_a_snapshot(self):
        scene, _, root, switch, target = scene_for_switch()
        inputs = [read(0.)] + [read(.25)] * 260 + [dict(at=.5, owner=1, entry="reset"), read(1.)]
        session = bound(scene)
        report = session.run(inputs, 2.)
        self.assertEqual(report["status"], "ok")
        self.assertEqual([e["commands"] for e in report["events"] if e["commands"]],
                         [[(8, 1, 1)], [(8, 1, 0)], [(8, 1, 1)]])
        self.assertEqual(session.seek(.25), bound(scene).run(inputs, .25))
        self.assertEqual(session.seek(2.), report)
        self.assertEqual(switch["ssc.activeState"], 0)
        self.assertEqual(target["visibility"], 6)
        # Other channels may hide a rendered object without hiding this channel.
        switch["ssc.activeState"] = 1
        idle, active = root["#hierarchy"]
        idle["visibility"], active["visibility"], target["visibility"] = 2, 0, 4
        self.assertEqual(bound(scene).run([read(0.)], 1.)["events"][0]["commands"], [])

    def test_unknown_read_requires_a_typed_observation(self):
        for issue in ("mask", "initial", "parent", "name", "root", "channel", "dynamic", "owner",
                      "nested", "count", "duplicate", "writer", "invalid"):
            scene, nodes, root, switch, target = scene_for_switch()
            if issue == "mask":
                target.pop("visibility")
            elif issue == "initial":
                switch["ssc.activeState"] = 1
            elif issue == "parent":
                root["visibility"] = 2
            elif issue == "name":
                root["#hierarchy"][0]["name"] = "target"
            elif issue == "root":
                scene["#hierarchy"].append({"name": "extra", "id": 5, "visibility": 0})
            elif issue == "channel":
                nodes["visible"]["node"]["defaults"]["arg1"] = literal("int64", 0)
            elif issue == "dynamic":
                connect(nodes, "self", "entity", "visible", "arg1")
            elif issue == "owner":
                nodes["self"]["node"]["scenarioSceneInfoNode.infoKind"] = "GetCurrentScene"
            elif issue == "nested":
                target["components"] = {"0": deepcopy(switch)}
            elif issue == "count":
                switch["ssc.statesCount"] = True
            elif issue == "duplicate":
                root["components"]["2"] = deepcopy(switch)
            elif issue == "writer":
                nodes.update(commands(("mutate", "Function", fn("SetVisibility"))))
            elif issue == "invalid":
                target["visibility"] = True
            with self.subTest(issue=issue):
                report = bound(scene).run([read(0.)], 1.)
                self.assertEqual(report["blocked"][0]["required"]["function"], "GetVisibility")
                supplied = bound(scene, observed(True)).run([read(0.)], 1.)
                self.assertEqual(supplied["status"], "ok")
                self.assertEqual(supplied["events"][0]["commands"], [])

    def test_duplicate_script_binding_must_not_hide_an_earlier_writer(self):
        scene, _, root, *_ = scene_for_switch()
        scene["#sceneComponents"]["0"]["ssc.scripts"]["y"] = {
            "nodes": commands(("write", "Function", fn("SetVisibility")))}
        root["components"] = {"earlier": {"comp.typename": "ScenarioComponent", "scenario.scriptId": "y"},
                              **root["components"]}
        result = bound(scene).run([read(0.)], 1.)
        self.assertEqual(result["blocked"][0]["required"]["function"], "GetVisibility")

    def test_missing_finish_clock_cannot_prove_visibility_on_another_entity(self):
        for name in ("Motion Fragment Stop", "Motion Sequence Stop"):
            scene, nodes, root, *_ = scene_for_switch()
            root["components"]["motion"] = {"comp.typename": "MotionComponent", "motion.filepath": "a"}
            nodes.update(commands(("added", "Event", {"ScenarioEventNode.eventName": "Added"}),
                                  ("play", "Function", fn("StartAnimation", repeats=literal("int64", 1))),
                                  ("done", "Event", {"ScenarioEventNode.eventName": name})))
            connect(nodes, "added", "event", "play", "exec")
            connect(nodes, "self", "entity", "play", "entity")
            connect(nodes, "done", "event", "show", "exec")
            stream = [dict(at=0., owner=1, added=True), read(.25)]
            for duration, expected in ((.1, []), (.5, [(8, 1, 1)])):
                result = bound(scene, clips={"a": duration}).run(stream, .3)
                self.assertEqual(result["status"], "ok")
                self.assertEqual(result["events"][-1]["commands"], expected)
            missing = bound(scene).run(stream, .3)
            self.assertEqual(missing["status"], "review")
            self.assertEqual(missing["blocked"][0]["required"]["function"], "GetVisibility")
            supplied = bound(scene, observed(True)).run(stream, .3)
            self.assertEqual(supplied["status"], "ok")
            self.assertFalse(supplied["unusedHost"])
            self.assertFalse(supplied["events"][-1]["commands"])

    def test_contradictory_evidence_is_not_consumed(self):
        scene = scene_for_switch()[0]
        for value in (True, 1):
            session = bound(scene, observed(value))
            report = session.run([read(0.)], 1.)
            self.assertEqual(report["status"], "review")
            self.assertEqual(len(report["unusedHost"]), 1)
            self.assertFalse(session.switches)
            self.assertFalse(session.switch_times)
        self.assertEqual(bound(scene, observed(False)).run([read(0.)], 1.)["status"], "ok")

    def test_unbound_component_switch_cannot_be_inferred_from_an_empty_added(self):
        scene, nodes, root, *_ = scene_for_switch()
        nodes.update(commands(("added", "Event", {"ScenarioEventNode.eventName": "Added"})))
        action = {"act.type": 8, "act.event": 1, "act.entityName": "*** Self ***",
                  "act.delay": 0., "act.delayVariation": 0., "act.switchIndex": 1}
        root["components"]["2"] = {"comp.typename": "ActionComponent", "0": action}
        stream = [dict(at=0., owner=1, added=True), read(.25)]
        for kind in (8, 9):
            action["act.type"] = kind
            result = bound(scene).run(stream, 1.)
            self.assertEqual(result["blocked"][0]["required"]["function"], "GetVisibility")
            self.assertEqual(bound(scene, observed(True)).run(stream, 1.)["status"], "ok")
        action["act.type"] = 8
        raw = json.dumps(scene).encode()
        trace = {"schema": 1, "sceneSha256": hashlib.sha256(raw).hexdigest()}
        skipped = ScenarioSession.from_trace(raw, trace, clips={}).run(stream[1:], 1.)
        self.assertEqual(skipped["blocked"][0]["required"]["function"], "GetVisibility")
        host = ScenarioSession.from_trace(raw, trace, clips={})
        result = host.run(stream, 1.)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["events"][-1]["commands"], [])

    def test_forwarded_component_added_needs_a_committed_receiver(self):
        scene, nodes, root, *_ = scene_for_switch()
        nodes.update(commands(("activate", "Event", {"ScenarioEventNode.eventName": "Custom",
                              "defaults": {"Event Name": literal("String", "activate")}})))
        connect(nodes, "activate", "event", "show", "exec")
        root["components"]["2"] = {"comp.typename": "ActionComponent", "0": {
            "act.type": 10, "act.event": 1, "act.entityName": "*** Self ***", "act.delay": 0.,
            "act.stopAfterNRepeats": 1, "act.eventToTrigger": "activate"}}
        for clips in (None, {}):
            self.assertEqual(bound(scene, clips=clips).run([read(.25)], .3)["status"], "review")
            explicit = bound(scene, observed(True), clips=clips).run([read(.25)], .3)
            self.assertEqual(explicit["status"], "ok")
            self.assertEqual(explicit["events"][-1]["commands"], [])
        full = bound(scene, clips={}).run([dict(at=0., owner=1, added=True), read(.25)], .3)
        self.assertEqual(full["status"], "ok")
        self.assertEqual(full["events"][-1]["commands"], [])

    def test_scenario_added_requires_history_even_when_both_observations_are_possible(self):
        scene, nodes, *_ = scene_for_switch()
        nodes.update(commands(("added", "Event", {"ScenarioEventNode.eventName": "Added"})))
        connect(nodes, "added", "event", "show", "exec")
        sample = dict(at=.25, owner=1, custom="observe", delta=1 / 60)
        for clips in (None, {}):
            report = bound(scene, clips=clips).run([sample], .3)
            self.assertEqual(report["status"], "review")
            self.assertEqual(report["blocked"][0]["required"]["function"], "GetVisibility")
            for value in (False, True):
                explicit = bound(scene, observed(value), clips=clips).run([sample], .3)
                self.assertEqual(explicit["status"], "ok")
                self.assertEqual(explicit["events"][-1]["commands"], [] if value else [(8, 1, 1)])
            stream = [dict(at=0., owner=1, added=True), sample]
            complete = bound(scene, clips=clips).run(stream, .3)
            self.assertEqual(complete["status"], "ok")
            self.assertEqual(complete["events"][-1]["commands"], [])
            self.assertEqual(bound(scene, observed(False), clips=clips).run(stream, .3)["status"], "review")

    def test_omitted_added_via_host_and_backtracking_never_marks_it_as_executed(self):
        from attachment_scenario_trace import replay

        scene, nodes, *_ = scene_for_switch()
        nodes.update(commands(("added", "Event", {"ScenarioEventNode.eventName": "Added"})))
        connect(nodes, "added", "event", "show", "exec")
        raw = json.dumps(scene).encode()
        event = dict(at=.25, owner=1, custom="observe", delta=1 / 60)
        trace = dict(schema=1, until=.3, sceneSha256=hashlib.sha256(raw).hexdigest(), events=[event],
                     host=dict(owner=1, vehicle=3, signals=["observe"], replaySha256="a" * 64, effectsSha256="b" * 64))
        self.assertEqual(replay(raw, trace, effects=({}, "b" * 64))["status"], "review")
        result = replay(raw, {**trace, "observations": observed(True)}, effects=({}, "b" * 64))
        self.assertEqual(result["status"], "ok")
        self.assertFalse(result["events"][0]["commands"])
        monitor = bound(scene, clips={})
        later = monitor.run([event, dict(at=.5, owner=1, added=True)], 1.)
        self.assertEqual(monitor.seek(.3)["status"], "review")
        self.assertEqual(monitor.seek(1.), later)

    def test_initial_mask_reassertion_with_bound_clocks_is_not_an_unseen_state_change(self):
        scene, nodes, *_ = scene_for_switch()
        nodes.update(commands(("added", "Event", {"ScenarioEventNode.eventName": "Added"})))
        connect(nodes, "added", "event", "hide", "exec")
        self.assertEqual(bound(scene, clips={}).run([read(.25)], .3)["status"], "ok")
        connect(nodes, "hide", "exit", "show", "exec")
        self.assertEqual(bound(scene, clips={}).run([read(.25)], .3)["status"], "review")

    def test_queued_switch_needs_a_full_step_or_explicit_evidence(self):
        scene = scene_for_switch()[0]
        step = 1 / 60
        for second in (read(0.), read(1e-7), read(math.nextafter(step, 0.)), read(1., None),
                       read(1., 0.), read(1., True), read(1., float("nan"))):
            request = [read(0.), second]
            report = bound(scene).run(request, 1.)
            self.assertEqual(report["blocked"][0]["required"]["ordinal"], 1)
            supplied = bound(scene, observed(True, 1)).run(request, 1.)
            self.assertEqual(supplied["status"], "ok")
        for at in (step, math.nextafter(step, 1.)):
            report = bound(scene).run([read(0.), read(at)], 1.)
            self.assertEqual(report["status"], "ok")
            self.assertEqual(report["events"][-1]["commands"], [])

    def test_nonzero_switch_uses_its_absolute_step_deadline(self):
        scene = scene_for_switch()[0]
        deadline = 1. + 1 / 60
        for at, expected in ((math.nextafter(deadline, 0.), "review"),
                             (deadline, "ok"), (math.nextafter(deadline, 2.), "ok")):
            report = bound(scene).run([read(1.), read(at)], 2.)
            self.assertEqual(report["status"], expected, at)
            if expected == "ok":
                self.assertEqual(report["events"][-1]["commands"], [])

    def test_same_receiver_cannot_read_its_uncommitted_switch(self):
        scene, nodes, *_ = scene_for_switch()
        connect(nodes, "hide", "exit", "branch", "exec")
        host = bound(scene)
        report = host.run([read(0.), dict(at=1., owner=1, entry="reset", delta=1 / 60)], 1.)
        self.assertEqual(report["blocked"][0]["required"]["function"], "GetVisibility")
        self.assertEqual(list(host.switches.values()), [1])
        self.assertEqual(list(host.switch_times.values()), [0.])

    def test_sibling_switch_write_conflicts_even_when_the_read_takes_no_action(self):
        scene, nodes, *_ = scene_for_switch()
        nodes["reset"]["node"]["defaults"]["Event Name"] = literal("String", "observe")
        session = bound(scene)
        report = session.run([read(0.), dict(at=1., owner=1, custom="observe", delta=1 / 60)], 1.)
        self.assertIn("conflicting", report["blocked"][0]["reason"])
        self.assertEqual(len(report["events"]), 1)
        self.assertEqual(list(session.switches.values()), [1])


if __name__ == "__main__":
    unittest.main()
