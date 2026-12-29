"""A Scenario speed is relative to the clip's component, never to its last command."""
import math
import unittest

from test_attachment_action_queue import commands, connect, fn, literal
from test_attachment_scenario_trace import event, scene_for
from attachment_scenario_trace import ScenarioSession


def make_session(rate=.5, duration=4., *, speeds=None, finish=True, parent=False):
    nodes = commands(("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}))
    if finish:
        nodes.update(commands(("done", "Event", event("Motion Fragment Stop"))))
    controls = {"play": fn("StartAnimation", repeats=literal("int64", 1)), "stop": fn("StopAnimation"),
                "resume": fn("MotionResume")}
    for name, value in (speeds or {"fast": 2., "slow": .5, "pause": 0., "reverse": -1.}).items():
        controls[name] = fn("MotionUpdateSpeed", speed=literal("float32", value))
    for name, body in controls.items():
        nodes.update(commands((name, "Event", event("Custom")), (name + "-op", "Function", body)))
        connect(nodes, name, "event", name + "-op", "exec")
        connect(nodes, "self", "entity", name + "-op", "entity")
    scene = scene_for(nodes)
    actor = scene["#hierarchy"][0]
    actor["components"]["2"] = {"comp.typename": "MotionComponent", "motion.filepath": "clip"}
    if rate is not None:
        actor["components"]["2"]["motion.playbackRate"] = rate
    if parent:
        select = commands(("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}))
        for name, index in (("leave", 0), ("return", 1)):
            select.update(commands((name, "Event", event("Custom")),
                                   (name + "-op", "Function", fn("ActivateState", state=literal("int64", index)))))
            connect(select, name, "event", name + "-op", "exec")
            connect(select, "self", "entity", name + "-op", "entity")
        scene["#sceneComponents"]["0"]["ssc.scripts"]["parent"] = {"nodes": select}
        scene["#hierarchy"] = [{"id": 9, "name": "parent", "#hierarchy": [actor], "components": {
            "0": {"comp.typename": "StateSwitcherComponent", "ssc.activeState": 1, "ssc.state0": "off",
                  "ssc.state1": actor["name"]},
            "1": {"comp.typename": "ScenarioComponent", "scenario.scriptId": "parent"}}}]
    return ScenarioSession(scene, [], clips={"clip": duration})


def inputs(*rows):
    return [dict(owner=9 if name in ("leave", "return") else 2, at=at, entry=name) for at, name in rows]


def completions(report):
    return [e["at"] for e in report["events"] if e["entry"] == "done"]


class ComponentSpeedTest(unittest.TestCase):
    def test_same_time_order_keeps_component_clock_and_raw_command(self):
        base, multiplier = .6499999761581421, .8999999761581421
        end = 16 / (base * multiplier)
        for order in (("play", "speed"), ("speed", "play")):
            host = make_session(base, 16., speeds={"speed": multiplier})
            state = host.run(inputs(*[(0., entry) for entry in order]), end)
            self.assertEqual(state["status"], "ok")
            self.assertEqual(completions(state), [end])
            self.assertEqual(host.motion.clocks(host), [[2, 16., base, False]])
            self.assertEqual(state["events"][order.index("speed")]["commands"], [("MotionUpdateSpeed", 2, multiplier)])
            self.assertFalse(completions(host.seek(math.nextafter(end, 0.))))
            self.assertEqual(host.seek(end), state)

    def test_change_pause_and_restore_do_not_compound(self):
        host = make_session()
        # At two seconds the local time is 1, then 2 by three seconds.
        # A repeated 2x must still mean 1 clip second per host second.
        sequence = inputs((0., "play"), (2., "fast"), (3., "fast"), (4., "pause"), (8., "slow"))
        result = host.run(sequence, 16.)
        self.assertEqual(completions(result), [12.])
        self.assertFalse(completions(host.seek(11.9999)))
        self.assertEqual(host.seek(16.), result)
        default = make_session(None)
        self.assertEqual(completions(default.run(inputs((0., "fast"), (0., "play")), 10.)), [2.])

    def test_boundary_stop_and_containing_switch_discard_only_stale_completions(self):
        state = make_session().run(inputs((0., "fast"), (0., "play"), (4., "slow")), 12.)
        self.assertEqual(completions(state), [4.])
        for change in ("leave", "stop"):
            middle = [(4., "leave"), (5., "return")] if change == "leave" else [(4., "stop")]
            state = make_session(parent=True).run(inputs((0., "fast"), (0., "play"), *middle, (6., "play")), 16.)
            self.assertEqual(state["status"], "ok")
            self.assertEqual(completions(state), [10.])

    def test_invalid_product_does_not_replace_a_valid_queued_finish(self):
        host = make_session(2., 4., speeds={"invalid": 1e308})
        report = host.run(inputs((0., "play"), (1., "invalid")), 2.)
        self.assertEqual(report["blocked"][0]["reason"], "invalid effective motion rate")
        self.assertEqual(completions(report), [2.])
        self.assertEqual([row["entry"] for row in report["events"]], ["play", "done"])

    def test_ordinary_speed_cannot_enable_signed_commands_or_hide_underflow(self):
        for key in ("reverse", "resume"):
            result = make_session().run(inputs((0., "play"), (2., key)), 10.)
            self.assertEqual(result["status"], "review")
            self.assertEqual(completions(result), [8.])
        for base, value in ((1e-200, 1e-200), (1e200, 1e200)):
            for finish in (True, False):
                result = make_session(base, speeds={"rate": value}, finish=finish).run(inputs((0., "rate")), 1.)
                self.assertEqual(result["status"], "review")
                self.assertEqual(result["events"], [])


if __name__ == "__main__":
    unittest.main()
