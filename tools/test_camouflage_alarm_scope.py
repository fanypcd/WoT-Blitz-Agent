"""Do not let another preview's self-timer downgrade a proven inactive leaf."""
from copy import deepcopy
from dataclasses import replace
import unittest

from test_attachment_action_queue import commands, connect, literal, fn
from test_attachment_scenario_trace import event, scene_for
from attachment_preview_actions import Action, attachment_actions, preview_events
from camouflage_alarm_scope import unreachable_motion_alarm
from attachment_scenario_trace import ScenarioSession


def custom(name):
    return {**event("Custom"), "defaults": {"Event Name": literal("String", name)}}


def fixture():
    info = {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}
    selector = commands(
        ("self", "SceneInfo", info),
        ("garage", "Event", custom("TankAliveInHangar")),
        ("battle", "Event", custom("TankAliveInBattle")),
        ("park", "Function", fn("ActivateState", state=literal("int64", 0))),
        ("fight", "Function", fn("ActivateState", state=literal("int64", 1))))
    for entry, action in (("garage", "park"), ("battle", "fight")):
        connect(selector, entry, "event", action, "exec")
        connect(selector, "self", "entity", action, "entity")

    child = commands(
        ("self", "SceneInfo", dict(info)),
        ("start", "Event", custom("TankAliveInBattle")),
        ("reverse", "Function", fn("MotionUpdateSpeed", speed=literal("float32", -1.))),
        ("alarm", "SetAlarmClock", {"defaults": {"delay": literal("float32", 1.)}}),
        ("wake", "Event", event("Alarm Clock")),
        ("resume", "Function", fn("MotionResume")))
    for edge in [("start", "event", "reverse", "exec"), ("reverse", "exit", "alarm", "exec"),
                 ("wake", "event", "resume", "exec")]:
        connect(child, *edge)
    for key in ("alarm", "reverse", "resume"):
        connect(child, "self", "entity", key, "entity")
    scene = scene_for(selector)
    scene["#sceneComponents"]["0"]["ssc.scripts"]["other"] = {"nodes": child}
    parent = scene["#hierarchy"][0]
    actor = {"id": 4, "name": "live", "components": {
        "0": {"comp.typename": "MotionComponent"},
        "1": {"comp.typename": "ScenarioComponent", "scenario.scriptId": "other"}}}
    parent["#hierarchy"] = [{"id": 3, "name": "empty"}, actor]
    return scene, parent, actor, child


def unreachable(scene, state="garage"):
    actions, pending = attachment_actions(scene, report_unsupported=True)
    return unreachable_motion_alarm(scene, actions, preview_events(state, actions), pending)


class AlarmScopeTest(unittest.TestCase):
    def test_only_the_dormant_preview_can_ignore_its_alarm(self):
        scene, *_ = fixture()
        before = deepcopy(scene)
        self.assertTrue(unreachable(scene))
        for state in ("battle", "shoot", "destroyed", "alarm-clock", None):
            self.assertFalse(unreachable(scene, state))
        self.assertEqual(scene, before)
        self.assertEqual(attachment_actions(scene, report_unsupported=True)[1],
                         {"", "TankAliveInBattle", "Alarm Clock"})

    def test_same_state_written_by_two_receivers_is_still_a_conflict(self):
        scene, parent, _, _ = fixture()
        self.assertTrue(unreachable(scene))
        parent["components"]["2"] = {"comp.typename": "ActionComponent", "0": {
            "act.type": 8, "act.event": 2, "act.userEventId": "TankAliveInHangar",
            "act.entityName": "*** Self ***", "act.delay": 0., "act.switchIndex": 0}}
        result = ScenarioSession(scene, (), clips={}).run([
            {"owner": parent["id"], "custom": "TankAliveInHangar", "at": 0.}], 0.)
        self.assertIn("conflicting event receivers", result["blocked"][0]["reason"])
        self.assertFalse(unreachable(scene))

    def test_delayed_or_external_commands_block_the_proof(self):
        scene, _, actor, _ = fixture()
        actions, pending = attachment_actions(scene, report_unsupported=True)
        select = next(a for a in actions if a.event == "TankAliveInHangar")
        for change in [replace(select, delay=.1), replace(select, ambiguous=True),
                       replace(select, switch_index=1), replace(select, relay="TankAliveInBattle"),
                       Action((actor,), 6, "", 0., 1), replace(select, finish_owner=id(actor))]:
            self.assertFalse(unreachable_motion_alarm(scene, [*actions, change], ("TankAliveInHangar",), pending))

    def test_unrelated_failure_with_the_same_pending_key_survives(self):
        scene, parent, _, _ = fixture()
        parent["components"]["2"] = {"comp.typename": "ActionComponent", "0": {
            "act.type": 1, "act.event": 1, "act.entityName": "missing", "act.delay": 0.,
            "act.stopAfterNRepeats": 1}}
        self.assertFalse(unreachable(scene))
        self.assertEqual(attachment_actions(scene, report_unsupported=True)[1],
                         {"", "TankAliveInBattle", "Alarm Clock"})

    def test_disconnected_timer_and_unmatched_trigger_are_not_evidence(self):
        scene, _, _, nodes = fixture()
        edge = next(v for v in nodes["reverse"]["connections"].values() if v["pinIn"] == "exit")
        edge["target"] = "reverse"
        self.assertFalse(unreachable(scene))
        scene, _, _, nodes = fixture()
        nodes["start"]["node"] = custom("UnknownSignal")
        self.assertFalse(unreachable(scene))

    def test_unknown_or_observable_graph_remains_limited(self):
        for kind, node in [("Event", event("Added")), ("Event", event("Motion Fragment Stop")),
                           ("Function", fn("TriggerCustomEvent")), ("Function", fn("ActivateState")),
                           ("SetAlarmClock", {}), ("Mystery", {})]:
            scene, _, _, nodes = fixture()
            nodes.update(commands(("extra", kind, node)))
            self.assertFalse(unreachable(scene))
        scene, _, _, nodes = fixture()
        nodes["self"]["node"]["scenarioSceneInfoNode.infoKind"] = "GetCurrentScene"
        self.assertFalse(unreachable(scene))

    def test_ambiguous_identity_missing_script_and_nested_binding_remain_limited(self):
        scene, _, actor, _ = fixture()
        actor["id"] = 3
        self.assertFalse(unreachable(scene))
        scene, _, actor, _ = fixture()
        actor["#hierarchy"] = [{"id": 5, "name": "child"}]
        self.assertFalse(unreachable(scene))
        scene, parent, _, _ = fixture()
        parent["#hierarchy"][0]["components"] = {"0": {"comp.typename": "ScenarioComponent"}}
        self.assertFalse(unreachable(scene))


if __name__ == "__main__":
    unittest.main()
