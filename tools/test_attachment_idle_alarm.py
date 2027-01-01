"""A selected idle example can take one delayed branch, never a second draw."""
from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

from attachment_idle_alarm import bind_idle_alarm, idle_alarm_preview
from test_attachment_action_queue import commands, connect, fn, literal
from test_attachment_scenario_trace import event


def components(*rows):
    return {"count": len(rows), **{f"{i:04d}": {"comp.typename": kind, **fields}
                                   for i, (kind, fields) in enumerate(rows)}}


def fixture():
    nodes = commands(
        ("start", "Event", {**event("State Activated"), "defaults": {"State": literal("int64", 0)}}),
        ("wake", "Event", event("Alarm Clock")),
        ("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}),
        ("wait", "SetAlarmClock", {"defaults": {"delay": literal("float32", 2.)}}),
        ("idle", "Function", fn("FindChildByName", name=literal("String", "idle"))),
        ("play", "Function", fn("StartAnimation", repeats=literal("int64", -1))),
        ("choose", "Branch", {}),
        ("pick", "Function", {"scenarioFunctionNode.className": "Random",
                              "scenarioFunctionNode.functionName": "Random", "defaults": {"n": literal("int64", 2)}}),
        ("test", "Function", {"scenarioFunctionNode.className": "int64",
                              "scenarioFunctionNode.functionName": "==", "defaults": {"b": literal("int64", 2)}}),
        ("activate", "Function", fn("ActivateState", state=literal("int64", 1))),
        ("other", "Function", fn("FindChildByName", name=literal("String", "other"))),
        ("once", "Function", fn("StartAnimation", repeats=literal("int64", 1))))
    for edge in [("start", "event", "play", "exec"), ("idle", "result", "play", "entity"),
                 ("play", "exit", "wait", "exec"), ("wake", "event", "choose", "exec"),
                 ("pick", "result", "test", "a"), ("test", "result", "choose", "condition"),
                 ("choose", "false", "wait", "exec"), ("choose", "true", "activate", "exec"),
                 ("activate", "exit", "once", "exec"), ("other", "result", "once", "entity")]:
        connect(nodes, *edge)
    for key in ("idle", "other", "activate", "wait"):
        connect(nodes, "self", "entity", key, "entity")
    reset = {"act.type": 9, "act.event": 3, "act.switchIndex": 0, "act.delay": 0., "act.entityName": "root"}
    root = dict(id=1, name="root", components=components(
        ("ScenarioComponent", {"scenario.scriptId": "controller"}),
        ("StateSwitcherComponent", {"ssc.activeState": 0, "ssc.statesCount": 2,
                                    "ssc.state0": "idle", "ssc.state1": "other"})))
    children = []
    for i, name in enumerate(("idle", "other")):
        rows = [("MotionComponent", {"motion.filepath": name + ".anim"}),
                ("RenderComponent", {}), ("SkeletonComponent", {})]
        if i:
            rows.append(("ActionComponent", {"ac.actionCount": 1, "0000": reset}))
        children.append(dict(id=i+2, name=name, components=components(*rows)))
    root["#hierarchy"] = children
    scene = {"#hierarchy": [root], "#sceneComponents": {"0000": {"ssc.scripts": {"controller": {"nodes": nodes}}}}}
    return scene, root, nodes, reset


def compile_example(scene):
    def clip(path):
        return (4. if path.stem == "idle.anim" else 5.), []
    with patch("attachment_rest_preview.read_attachment_clip", side_effect=clip):
        return idle_alarm_preview(scene, Path(__file__).parent / "stage/test.sc2.dvpl")


class TimedIdleTests(unittest.TestCase):
    def test_one_explicit_draw_with_a_new_deadline_and_unmodified_source(self):
        source = fixture()[0]
        before = deepcopy(source)
        scene, effects, starts, timelines, proof = compile_example(source)
        self.assertEqual(before, source)
        self.assertFalse(effects)
        idle, branch = scene["#hierarchy"][0]["#hierarchy"]
        self.assertEqual(list(timelines.values()), [[(0., 0), (2., 1), (7., 0)]])
        self.assertEqual(starts[id(idle)], [dict(at=0., repeats=-1), dict(at=7., repeats=-1)])
        self.assertEqual(starts[id(branch)], [dict(at=2., repeats=1)])
        self.assertEqual(proof["draw"], dict(at=2., owner=1, entry="wake", ordinal=0, node="pick", n=2, value=2))
        self.assertEqual(proof["nextDrawAt"], 9.)

    def test_export_checks_both_skin_groups_visibility_and_restart(self):
        scene, _, starts, _, proof = compile_example(fixture()[0])
        idle, branch = scene["#hierarchy"][0]["#hierarchy"]
        records = [dict(sourceEntity=id(actor), skin=i) for i, actor in enumerate((idle, branch))]
        stats = {"attachmentSkins": records, "attachmentParticleBranches": {id(idle): 0, id(branch): 1}}
        nodes = [{"extras": {"wotbAttachmentVisibility": [[0., b], [2., not b], [7., b]]}} for b in (True, False)]
        animations = [{"name": name + ".anim", "extras": {
            "wotbMotionBinding": dict(schema=2, owners=1, skins=[i], unboundOwners=0),
            "wotbMotionClock": dict(duration=4.+i, playbackRate=1., rewindOnFinish=False)}}
            for i, name in enumerate(("idle", "other"))]
        extras = {"wotbAttachmentMotion": {"idle.anim": starts[id(idle)], "other.anim": starts[id(branch)]},
                  "wotbPreviewSupport": {"unboundChannels": 0, "particles": {}}}
        for mutation in (
            lambda s, n, a, e: s["attachmentSkins"][1].update(skin=0),
            lambda s, n, a, e: n[0]["extras"]["wotbAttachmentVisibility"].pop(),
            lambda s, n, a, e: a[0]["extras"]["wotbMotionClock"].update(duration=3.),
            lambda s, n, a, e: a[1]["extras"]["wotbMotionBinding"].update(skins=[0]),
            lambda s, n, a, e: e["wotbAttachmentMotion"]["idle.anim"].pop(),
            lambda s, n, a, e: e["wotbPreviewSupport"]["particles"].update(rendered=1),
        ):
            args = deepcopy((stats, nodes, animations, extras))
            mutation(*args)
            with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                bind_idle_alarm(proof, scene, *args)
        bind_idle_alarm(proof, scene, stats, nodes, animations, extras)
        self.assertTrue(extras["wotbPreviewSupport"]["requiresIdleAlarmInput"])
        self.assertEqual([n["extras"]["wotbIdleAlarmRole"] for n in nodes], ["idle", "branch"])

    def test_wrong_branch_or_unproven_source_does_not_offer_a_choice(self):
        for edit in (
            lambda r, n, a: a.update({"act.switchIndex": 1}),
            lambda r, n, a: a.update({"act.delay": .01}),
            lambda r, n, a: n["test"]["node"]["defaults"]["b"].update({"any.value": 1}),
            lambda r, n, a: n["wait"]["node"]["defaults"]["delay"].update({"any.value": 0.}),
            lambda r, n, a: n["pick"]["node"]["defaults"]["n"].update({"any.value": 17}),
            lambda r, n, a: n["pick"]["connections"]["0"].update(pinIn="unknown"),
            lambda r, n, a: n["once"]["node"]["defaults"]["repeats"].update({"any.value": -1}),
            lambda r, n, a: r["#hierarchy"][0]["components"]["0000"].update({"motion.playbackRate": .5}),
            lambda r, n, a: r["#hierarchy"][0]["components"]["0001"].update({"comp.typename": "ParticleEffectComponent"}),
            lambda r, n, a: r["components"]["0001"].update({"ssc.activeState": 1}),
            lambda r, n, a: r["#hierarchy"][1].update(name="idle"),
        ):
            scene, root, nodes, reset = fixture()
            edit(root, nodes, reset)
            with self.subTest(edit=edit):
                self.assertIsNone(compile_example(scene))


if __name__ == "__main__":
    unittest.main()
