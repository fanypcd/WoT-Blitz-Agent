"""Bound idle outcomes must be generated from two complete Scenario runs."""
from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

from attachment_idle_choice import idle_choice
from export_tank_glb import entity_components
from test_attachment_action_queue import commands, connect, fn, literal
from test_attachment_activation_prefix import source


def fixture():
    original = source()
    root, = original["#hierarchy"]
    root["components"]["0"].update({"ssc.state2": "extra", "ssc.statesCount": 3})
    root["#hierarchy"][0]["components"]["0"]["motion.playbackRate"] = 1.
    extra = deepcopy(root["#hierarchy"][0])
    extra.update(name="extra", id=55)
    extra["components"]["0"]["motion.filepath"] = "c"
    root["#hierarchy"].append(extra)
    script = original["#sceneComponents"]["0"]["ssc.scripts"]["tail"]
    nodes = script["nodes"] = commands(
        ("stop", "Event", {"ScenarioEventNode.eventName": "Motion Fragment Stop"}),
        ("me", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}),
        ("parent", "GetMember", {"scenarioGetMemberNode.className": "Entity",
                                 "scenarioGetMemberNode.fieldName": "parent"}),
        ("find", "Function", fn("FindChildByName", name=literal("String", "extra"))),
        ("random", "Function", {"scenarioFunctionNode.className": "Random",
                                "scenarioFunctionNode.functionName": "Random", "defaults": {"n": literal("int64", 2)}}),
        ("eq", "Function", {"scenarioFunctionNode.className": "int64",
                            "scenarioFunctionNode.functionName": "==", "defaults": {"b": literal("int64", 2)}}),
        ("if", "Branch", {}),
        ("change", "Function", fn("ActivateState", state=literal("int64", 2))),
        ("again", "Function", fn("StartAnimation", repeats=literal("int64", 1))),
        ("play", "Function", fn("StartAnimation", repeats=literal("int64", 1))))
    for edge in [("stop", "event", "if", "exec"), ("random", "result", "eq", "a"),
                 ("eq", "result", "if", "condition"), ("if", "false", "again", "exec"),
                 ("me", "entity", "again", "entity"), ("me", "entity", "parent", "object"),
                 ("parent", "parent", "find", "entity"), ("parent", "parent", "change", "entity"),
                 ("if", "true", "change", "exec"), ("change", "exit", "play", "exec"),
                 ("find", "result", "play", "entity")]:
        connect(nodes, *edge)
    return original


def plan(original):
    scene = deepcopy(original)
    root, = scene["#hierarchy"]
    switch = entity_components(root)["StateSwitcherComponent"]
    switch["ssc.activeState"] = 1
    starts = {id(root["#hierarchy"][0]): [dict(at=0., repeats=1)]}
    path = Path(__file__).parent / "scene/actor.sc2"
    with patch("attachment_idle_choice.read_attachment_clip",
               side_effect=lambda p: ({"a": 2., "b": 3., "c": 4.}[p.stem], [])):
        choice = idle_choice(original, scene, ("OnShoot",), {id(switch): [(0., 1), (2., 0)]}, starts, path)
    return choice, starts


def output(choice, starts):
    timeline, = choice.timeline.values()
    animations, nodes, records, branches, schedules = [], [], [], {}, {}
    for i, (actor, state) in enumerate(choice.roles.values()):
        name = "clip" + str(i)
        motion = entity_components(actor)["MotionComponent"]["motion.filepath"]
        records.append(dict(sourceEntity=id(actor), skin=i, motion=motion))
        branches[id(actor)] = i
        nodes.append({"extras": {"wotbAttachmentVisibility": [[t, v == state] for t, v in timeline]}})
        schedules[name] = starts[id(actor)]
        animations.append(dict(name=name, extras={
            "wotbMotionBinding": dict(schema=2, skins=[i], owners=1, unboundOwners=0),
            "wotbMotionClock": dict(duration=choice.durations[motion], playbackRate=1., rewindOnFinish=False)}))
    stats = dict(attachmentSkins=records, attachmentParticleBranches=branches)
    return stats, nodes, animations, {"wotbAttachmentMotion": schedules}


class IdleChoiceTests(unittest.TestCase):
    def test_prefix_unchanged_with_dormant_third_skin(self):
        original = fixture()
        before = deepcopy(original)
        choice, starts = plan(original)
        self.assertEqual(original, before)
        self.assertEqual(list(choice.timeline.values()), [[(0., 1), (2., 0), (5., 2), (9., 0)]])
        args = output(choice, starts)
        choice.finish(*args)
        _, nodes, _, extras = args
        proof = extras["wotbIdlePreview"]
        self.assertEqual(proof["draw"], dict(owner=52, entry="stop", ordinal=0, node="random", n=2))
        self.assertEqual((proof["repeat"], proof["alternate"]), (0, 2))
        self.assertEqual(proof["branch"], dict(entity=55, state=2, clip="clip2"))
        self.assertEqual(extras["wotbAttachmentMotion"], {
            "clip0": [dict(at=0., repeats=1)], "clip1": [dict(at=2., repeats=1)], "clip2": [dict(at=0., repeats=0)]})
        self.assertEqual([node["extras"]["wotbAttachmentVisibility"] for node in nodes],
                         [[[0., True], [2., False]], [[0., False], [2., True]], [[0., False]]])

    def test_missing_or_unproven_outcomes_leave_original_schedules(self):
        for change in [
            lambda root, nodes: nodes["eq"]["node"]["defaults"]["b"].update({"any.value": 1}),
            lambda root, nodes: nodes["again"]["node"]["defaults"]["repeats"].update({"any.value": 2}),
            lambda root, nodes: nodes["random"]["node"]["defaults"]["n"].update({"any.value": 17}),
            lambda root, nodes: root["#hierarchy"][2]["components"].pop("1"),
            lambda root, nodes: root["#hierarchy"][2]["components"]["0"].update({"motion.playbackRate": 2.}),
            lambda root, nodes: root["#hierarchy"][2].update(name="other"),
            lambda root, nodes: root["#hierarchy"][1]["components"].update({"2": {"comp.typename": "ParticleEffectComponent"}}),
        ]:
            original = fixture()
            change(original["#hierarchy"][0], original["#sceneComponents"]["0"]["ssc.scripts"]["tail"]["nodes"])
            choice, starts = plan(original)
            self.assertIsNone(choice)
            self.assertEqual(list(starts.values()), [[dict(at=0., repeats=1)]])

    def test_mismatched_clock_skin_or_visibility_rejected(self):
        for mutation in [
            lambda args: args[2][2]["extras"]["wotbMotionClock"].update(duration=5.),
            lambda args: args[2][1]["extras"]["wotbMotionBinding"].update(unboundOwners=1),
            lambda args: args[1][2]["extras"]["wotbAttachmentVisibility"].pop(),
            lambda args: args[3]["wotbAttachmentMotion"]["clip2"][0].update(repeats=1),
        ]:
            choice, starts = plan(fixture())
            args = output(choice, starts)
            mutation(args)
            with self.assertRaises(ValueError):
                choice.finish(*args)
