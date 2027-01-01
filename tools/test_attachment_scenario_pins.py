"""Archived links must identify the actual output used by a preview or a trace."""
from copy import deepcopy
import json
import unittest

from attachment_scenario_trace import replay
from test_attachment_idle_choice import fixture, plan
from test_attachment_action_queue import commands, connect, fn, literal
from test_attachment_scenario_trace import context, event, random_graph, scene_for


def pair(nodes, source, target, pin):
    forward, = (edge for edge in nodes[source]["connections"].values()
                if edge["target"] == target and edge["pinOut"] == pin)
    reverse, = (edge for edge in nodes[target]["connections"].values()
                if edge["target"] == source and edge["pinIn"] == pin)
    return forward, reverse


def rewire(nodes, source, target, pin, output):
    forward, reverse = pair(nodes, source, target, pin)
    forward["pinIn"] = reverse["pinOut"] = output


class ScenarioPinTest(unittest.TestCase):
    def test_reciprocal_invalid_outputs_cannot_prove_an_idle_choice(self):
        self.assertIsNotNone(plan(fixture())[0])
        for source, target, pin, wrong in [
                ("random", "eq", "a", "n"), ("eq", "if", "condition", "a"),
                ("me", "again", "entity", "scene"), ("me", "parent", "object", "result"),
                ("parent", "find", "entity", "object"), ("parent", "change", "entity", "entity"),
                ("find", "play", "entity", "entity")]:
            with self.subTest(source=source, target=target):
                scene = fixture()
                nodes = scene["#sceneComponents"]["0"]["ssc.scripts"]["tail"]["nodes"]
                rewire(nodes, source, target, pin, wrong)
                choice, starts = plan(scene)
                self.assertIsNone(choice)
                self.assertEqual(list(starts.values()), [[dict(at=0., repeats=1)]])

    def test_broken_draw_wiring_never_consumes_an_observation(self):
        for mode in ("wrong", "one-sided", "duplicate", "missing", "lost-input"):
            with self.subTest(mode=mode):
                scene = random_graph()
                nodes = scene["#sceneComponents"]["0"]["ssc.scripts"]["x"]["nodes"]
                forward, reverse = pair(nodes, "random", "set", "set")
                if mode == "wrong":
                    rewire(nodes, "random", "set", "set", "value")
                elif mode == "one-sided":
                    forward["pinIn"] = "invalid"
                elif mode == "duplicate":
                    nodes["random"]["connections"]["10"] = deepcopy(forward)
                elif mode == "missing":
                    nodes["random"]["connections"].clear()
                else:
                    target = nodes["set"]["connections"]
                    del target[next(k for k, row in target.items() if row is reverse)]
                data = json.dumps(scene).encode()
                report = replay(data, context(data))
                self.assertEqual(report["status"], "review")
                self.assertTrue(report["blocked"])
                self.assertEqual(report["used"], 0)
                self.assertEqual(len(report["unused"]), 1)

    def test_both_ends_renamed_must_not_select_defaults_or_hide_an_event(self):
        for pin in ("invalid", "get", "exec", "event"):
            with self.subTest(pin=pin):
                scene = random_graph()
                nodes = scene["#sceneComponents"]["0"]["ssc.scripts"]["x"]["nodes"]
                if pin == "event":
                    rewire(nodes, "wake", "set", "exec", "invalid")
                else:
                    forward, reverse = pair(nodes, "random", "set", "set")
                    forward["pinOut"] = reverse["pinIn"] = pin
                raw = json.dumps(scene).encode()
                request = context(raw)
                request["draws"] = []
                report = replay(raw, request)
                self.assertEqual(report["status"], "review")
                self.assertEqual(report["blocked"][0]["entry"], "wake")
                self.assertFalse(any(row["entry"] == "wake" for row in report["events"]))

    def test_unreached_broken_input_does_not_cancel_an_independent_event(self):
        scene = random_graph()
        nodes = scene["#sceneComponents"]["0"]["ssc.scripts"]["x"]["nodes"]
        rewire(nodes, "random", "set", "set", "invalid")
        raw = json.dumps(scene).encode()
        request = context(raw)
        request.update(draws=[], events=request["events"][1:])
        report = replay(raw, request)
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["events"][0]["commands"], [(8, 2, 0)])

    def test_engine_tick_delta_reaches_rate_only_from_the_delta_output(self):
        for output in ("Delta Time", "event", "result"):
            with self.subTest(output=output):
                nodes = commands(
                    ("tick", "Event", event("Engine Tick")),
                    ("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}),
                    ("rate", "Function", fn("MotionUpdateSpeed")))
                connect(nodes, "tick", "event", "rate", "exec")
                connect(nodes, "self", "entity", "rate", "entity")
                connect(nodes, "tick", output, "rate", "speed")
                scene = scene_for(nodes)
                scene["#hierarchy"][0]["components"]["2"] = {"comp.typename": "MotionComponent"}
                raw = json.dumps(scene).encode()
                request = dict(context(raw), draws=[], events=[dict(owner=2, entry="tick", at=0., delta=.5)])
                result = replay(raw, request)
                if output == "Delta Time":
                    self.assertEqual(result["status"], "ok")
                    self.assertEqual(result["events"][0]["commands"], [("MotionUpdateSpeed", 2, .5)])
                else:
                    self.assertEqual(result["status"], "review")
                    self.assertFalse(result["events"])

    def test_set_variable_readback_requires_get_and_preserves_same_event_order(self):
        for output in ("get", "value", "result"):
            with self.subTest(output=output):
                nodes = commands(
                    ("start", "Event", event("Added")),
                    ("set", "SetVar", {"scenarioSetVarNode.varPath": "v", "defaults": {"set": literal("int64", 1)}}),
                    ("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}),
                    ("switch", "Function", fn("ActivateState")))
                connect(nodes, "start", "event", "set", "exec")
                connect(nodes, "set", "exit", "switch", "exec")
                connect(nodes, "set", output, "switch", "state")
                connect(nodes, "self", "entity", "switch", "entity")
                raw = json.dumps(scene_for(nodes)).encode()
                request = dict(context(raw), draws=[], events=[dict(at=0., owner=2, entry="start")])
                result = replay(raw, request)
                if output == "get":
                    self.assertEqual(result["status"], "ok")
                    self.assertEqual(result["events"][0]["commands"], [(8, 2, 1)])
                else:
                    self.assertEqual(result["status"], "review")
                    self.assertFalse(result["events"])

    def test_malformed_edges_and_tables_are_local_to_the_affected_path(self):
        for defect in ("no-output", "no-input", "no-target", "bad-target", "non-record", "null", "list"):
            with self.subTest(defect=defect):
                scene = random_graph()
                nodes = scene["#sceneComponents"]["0"]["ssc.scripts"]["x"]["nodes"]
                forward, reverse = pair(nodes, "random", "set", "set")
                if defect == "no-output":
                    del reverse["pinOut"]
                elif defect == "no-input":
                    del forward["pinIn"]
                elif defect == "no-target":
                    del reverse["target"]
                elif defect == "bad-target":
                    reverse["target"] = []
                elif defect == "non-record":
                    nodes["random"]["connections"]["0"] = None
                else:
                    nodes["random"]["connections"] = None if defect == "null" else []
                raw = json.dumps(scene).encode()
                request = context(raw)
                independent = dict(request, draws=[], events=request["events"][1:])
                result = replay(raw, independent)
                self.assertEqual(result["status"], "ok")
                self.assertEqual(result["events"][0]["commands"], [(8, 2, 0)])
                for draws in (request["draws"], []):
                    report = replay(raw, dict(request, draws=draws))
                    self.assertEqual(report["status"], "review")
                    self.assertEqual([row["entry"] for row in report["blocked"]], ["wake"])
                    self.assertEqual(report["used"], 0)
                    self.assertEqual(len(report["unused"]), len(draws))
                    self.assertEqual(report["events"][-1]["commands"], [(8, 2, 0)])

    def test_variable_cannot_be_read_from_an_input_pin(self):
        scene = random_graph()
        nodes = scene["#sceneComponents"]["0"]["ssc.scripts"]["x"]["nodes"]
        rewire(nodes, "get", "switch", "state", "set")
        raw = json.dumps(scene).encode()
        report = replay(raw, context(raw))
        self.assertEqual(report["status"], "review")
        self.assertFalse(any(row["commands"] for row in report["events"]))


if __name__ == "__main__":
    unittest.main()
