"""Recover only the motion prefix backed by the existing state timeline."""
from copy import deepcopy
from math import nextafter
import unittest

from attachment_activation_prefix import bind_activation_prefix
from attachment_preview_actions import attachment_actions
from attachment_scenario_trace import ScenarioSession
from export_tank_glb import entity_components
from test_attachment_action_queue import commands, connect, fn, literal


def source():
    nodes = commands(
        ("input", "Event", {"ScenarioEventNode.eventName": "Custom",
                            "defaults": {"Event Name": literal("String", "OnShoot")}}),
        ("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}),
        ("enter", "Function", fn("ActivateState", state=literal("int64", 1))),
        ("launch", "Function", fn("StartAnimation", repeats=literal("int64", 1))),
        ("intro", "Function", fn("FindChildByName", name=literal("String", "intro"))),
        ("set", "SetVar", {"scenarioSetVarNode.varPath": "armed", "defaults": {"set": literal("bool", True)}}),
        ("return", "Event", {"ScenarioEventNode.eventName": "State Activated",
                             "defaults": {"State": literal("int64", 0)}}),
        ("branch", "Branch", {}),
        ("armed", "GetVar", {"scenarioGetVarNode.varPath": "armed"}),
        ("start", "Function", fn("StartAnimation", repeats=literal("int64", 1))),
        ("idle", "Function", fn("FindChildByName", name=literal("String", "idle"))))
    for edge in [("self", "entity", "intro", "entity"), ("self", "entity", "idle", "entity"),
                 ("input", "event", "enter", "exec"), ("enter", "exit", "launch", "exec"),
                 ("self", "entity", "enter", "entity"), ("intro", "result", "launch", "entity"),
                 ("launch", "exit", "set", "exec"), ("return", "event", "branch", "exec"),
                 ("armed", "value", "branch", "condition"), ("branch", "true", "start", "exec"),
                 ("idle", "result", "start", "entity")]:
        connect(nodes, *edge)
    intro = {"name": "intro", "id": 51, "components": {
        "0": {"comp.typename": "MotionComponent", "motion.filepath": "a", "motion.playbackRate": 2.},
        "1": {"comp.typename": "ActionComponent", "0": {
            "act.type": 9, "act.event": 3, "act.switchIndex": 0, "act.delay": 0., "act.entityName": "root"}}}}
    idle = {"name": "idle", "id": 52, "components": {
        "0": {"comp.typename": "MotionComponent", "motion.filepath": "b"},
        "1": {"comp.typename": "ScenarioComponent", "scenario.scriptId": "tail"}}}
    root = {"name": "root", "id": 50, "#hierarchy": [intro, idle], "components": {
        "0": {"comp.typename": "StateSwitcherComponent", "ssc.activeState": 0,
              "ssc.state0": "idle", "ssc.state1": "intro"},
        "1": {"comp.typename": "ScenarioComponent", "scenario.scriptId": "main"}}}
    tail = commands(
        ("end", "Event", {"ScenarioEventNode.eventName": "Motion Fragment Stop"}),
        ("draw", "Function", {"scenarioFunctionNode.className": "Random",
                              "scenarioFunctionNode.functionName": "Random", "defaults": {"n": literal("int64", 3)}}),
        ("save", "SetVar", {"scenarioSetVarNode.varPath": "value"}))
    connect(tail, "end", "event", "save", "exec")
    connect(tail, "draw", "result", "save", "set")
    return {"#hierarchy": [root], "#sceneComponents": {"0": {"ssc.scripts": {
        "main": {"nodes": nodes, "variables": {"armed": literal("bool", False)}},
        "tail": {"nodes": tail, "variables": {"value": literal("int64", 0)}}}}}}


def sample():
    original = source()
    scene = deepcopy(original)
    switch = entity_components(scene["#hierarchy"][0])["StateSwitcherComponent"]
    switch["ssc.activeState"] = 1
    tracks = {id(switch): [(0., 1), (2., 0)]}
    intro, idle = scene["#hierarchy"][0]["#hierarchy"]
    stats = {"attachmentSkins": [{"skin": 4, "sourceEntity": id(intro), "motion": "a"},
                                 {"skin": 8, "sourceEntity": id(idle), "motion": "b"}]}

    def clip(name, skin, duration, rate):
        return {"name": name, "extras": {
            "wotbMotionBinding": {"owners": 1, "unboundOwners": 0, "skins": [skin], "schema": 2},
            "wotbMotionClock": {"duration": duration, "playbackRate": rate, "rewindOnFinish": False}}}
    clips = [clip("second", 8, 3., 1.), clip("first", 4, 4., 2.)]
    extras = {"wotbAttachmentMotion": {"first": [{"at": 0., "repeats": 1}]}}
    return original, scene, ("OnShoot",), tracks, stats, clips, extras


class ActivationPrefixTest(unittest.TestCase):
    def test_uses_preceding_assignment_and_real_clocks_without_consuming_tail(self):
        args = sample()
        original = args[0]
        before = deepcopy(args)
        self.assertEqual(attachment_actions(original, report_unsupported=True)[1], {"State Activated"})
        bind_activation_prefix(*args)
        self.assertEqual(args[:-1], before[:-1])
        self.assertEqual(args[-1]["wotbAttachmentMotion"], {
            "first": [{"at": 0., "repeats": 1}], "second": [{"at": 2., "repeats": 1}]})
        trace = ScenarioSession(original, (), clips={"a": 4., "b": 3.}).run(
            [{"at": 0., "owner": 50, "custom": "OnShoot"}], 6.)
        self.assertEqual(trace["events"][-1]["commands"], [(6, 52, 1)])
        self.assertEqual(trace["blocked"][0]["at"], 5.)
        self.assertEqual(trace["blocked"][0]["required"]["kind"], "draw")

    def test_duplicate_script_ids_are_rejected_in_both_orders(self):
        for original_first in (True, False):
            args = sample()
            components = args[0]["#sceneComponents"]
            changed = deepcopy(components["0"]["ssc.scripts"]["main"])
            changed["nodes"]["start"]["node"]["defaults"]["repeats"]["any.value"] = 2
            components["1"] = {"ssc.scripts": {"main": changed}}
            if not original_first:
                args[0]["#sceneComponents"] = dict(reversed(components.items()))
            before = deepcopy(args[-1])
            bind_activation_prefix(*args)
            self.assertEqual(args[-1], before)

    def test_rejects_incomplete_or_inconsistent_binding(self):
        for change in [
                lambda a: a[3].clear(),
                lambda a: a[0]["#hierarchy"][0]["components"]["0"].update({"ssc.activeState": 1}),
                lambda a: a[1]["#hierarchy"][0]["components"]["0"].update({"ssc.activeState": 0}),
                lambda a: a[1]["#hierarchy"][0]["components"].update({"2": {"comp.typename": "ParticleEffectComponent"}}),
                lambda a: next(iter(a[3].values())).__setitem__(1, (nextafter(2., 3.), 0)),
                lambda a: a[4].update(unresolved_attachment_switch=True),
                lambda a: a[4]["attachmentSkins"][1].update(motion="other"),
                lambda a: a[4]["attachmentSkins"][1].update(sourceEntity=0),
                lambda a: a[5][0]["extras"]["wotbMotionBinding"].update(skins=[4]),
                lambda a: a[5][0]["extras"]["wotbMotionBinding"].update(owners=2),
                lambda a: a[5][0]["extras"]["wotbMotionClock"].update(playbackRate=2.),
                lambda a: a[5][0]["extras"]["wotbMotionClock"].update(duration=float("inf")),
                lambda a: a[5][1]["extras"]["wotbMotionClock"].update(duration=3.),
                lambda a: a[5][0].update(name="first"),
                lambda a: a[6]["wotbAttachmentMotion"].update(second=[{"at": .1, "repeats": 1}]),
                lambda a: a[6]["wotbAttachmentMotion"]["first"][0].update(at=.2)]:
            args = sample()
            change(args)
            before = deepcopy(args)
            bind_activation_prefix(*args)
            self.assertEqual(args, before)

    def test_no_fallback_for_unresolved_or_competing_signals(self):
        for case in ("unknown", "multiple", "no-effect", "alarm", "missing-input", "conflict"):
            with self.subTest(case=case):
                args = sample()
                nodes = args[0]["#sceneComponents"]["0"]["ssc.scripts"]["main"]["nodes"]
                if case == "unknown":
                    nodes["input"]["node"]["defaults"]["Event Name"]["any.value"] = "other"
                elif case == "multiple":
                    nodes["other"] = deepcopy(nodes["input"])
                elif case == "no-effect":
                    nodes["set"]["node"]["defaults"]["set"]["any.value"] = False
                elif case == "alarm":
                    nodes["alarm"] = {"type": "ScenarioSetAlarmClockNode"}
                elif case == "missing-input":
                    nodes["armed"] = {"type": "ScenarioFunctionNode",
                                      "node": fn("GetVisibility")}
                else:
                    nodes["extra"] = deepcopy(nodes["start"])
                    connect(nodes, "start", "exit", "extra", "exec")
                before = deepcopy(args)
                bind_activation_prefix(*args)
                self.assertEqual(args, before)


if __name__ == "__main__":
    unittest.main()
