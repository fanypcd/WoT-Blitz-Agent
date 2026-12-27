"""Graph, activation and clip evidence for the live turret-angle driver."""
from copy import deepcopy
from dataclasses import replace
import unittest

from test_attachment_action_queue import commands, connect, fn, literal
from test_camouflage_alarm_scope import custom, fixture
from attachment_preview_actions import attachment_actions, apply_attachment_preview, preview_events
from camouflage_turret_motion import bind_turret_motion, turret_motion


def scene_for_driver():
    scene, parent, actor, nodes = fixture()
    for script in scene["#sceneComponents"]["0"]["ssc.scripts"].values():
        script.update(version=0, variables={})
    actor["components"]["0"].update({"motion.filepath": "move.anim", "motion.playbackRate": 1.,
                                     "simpleMotion.rewindOnFinish": False})

    def op(group, name, **pins):
        return {**fn(name, **pins), "scenarioFunctionNode.className": group}

    def alarm():
        return {"defaults": {"delay": literal("float32", .25)}}

    nodes["alarm"]["node"] = alarm()
    nodes.update(commands(
        ("play", "Function", fn("StartAnimation", repeats=literal("int64", 1))),
        ("test", "Branch", {}), ("either", "Function", op("bool", "Or")),
        ("lo", "Function", op("float32", "<=", b=literal("float32", -72.))),
        ("hi", "Function", op("float32", ">=", b=literal("float32", 72.))),
        ("angle", "Function", op("TankComponent", "GetTurretAngle")),
        ("tank", "Function", fn("FindParentTankComponent")),
        ("up", "SetAlarmClock", alarm()), ("down", "SetAlarmClock", alarm()),
        ("positive", "Function", fn("MotionUpdateSpeed", speed=literal("float32", 1.))),
        ("negative", "Function", fn("MotionUpdateSpeed", speed=literal("float32", -1.))),
        ("back", "Function", fn("MotionResume"))))
    for node in nodes.values():
        node["connections"].clear()
    for key in ("tank", "play", "reverse", "alarm", "up", "down", "positive", "negative", "resume", "back"):
        connect(nodes, "self", "entity", key, "entity")
    connect(nodes, "start", "event", "reverse", "exec")
    connect(nodes, "wake", "event", "test", "exec")
    connect(nodes, "tank", "result", "angle", "tank")
    connect(nodes, "either", "result", "test", "condition")
    for pin, value in (("a", "hi"), ("b", "lo")):
        connect(nodes, "angle", "result", value, "a")
        connect(nodes, value, "result", "either", pin)
    for a, b, c in (("reverse", "play", "alarm"), ("up", "positive", "resume"), ("down", "negative", "back")):
        connect(nodes, a, "exit", b, "exec")
        connect(nodes, b, "exit", c, "exec")
    connect(nodes, "test", "true", "up", "exec")
    connect(nodes, "test", "false", "down", "exec")
    return scene, actor, nodes


def evaluate(scene, state="battle"):
    actions, pending = attachment_actions(scene, report_unsupported=True)
    events = preview_events(state, actions)
    apply_attachment_preview(scene, actions, events, motion_starts={})
    return actions, events, pending


class TurretMotionTest(unittest.TestCase):
    def test_only_a_fresh_active_preview_exposes_authored_literals(self):
        for state in ("battle", "shoot", "destroyed", "garage"):
            scene, actor, _ = scene_for_driver()
            args = evaluate(scene, state)
            original = deepcopy((scene, args))
            expected = (id(actor), "move.anim", {"period": .25, "thresholdDeg": 72.})
            self.assertEqual(turret_motion(scene, *args), None if state == "garage" else expected)
            self.assertEqual(original, (scene, args))

    def test_rejects_wrong_input_asymmetry_disconnected_edges_and_different_clock(self):
        for key, pin, value in [
                ("lo", "b", -70.), ("hi", "b", 0.), ("up", "delay", .5), ("down", "delay", float("nan")),
                ("play", "repeats", True), ("play", "repeats", -1), ("negative", "speed", 1.),
                ("reverse", "speed", 0.), ("positive", "speed", -1.)]:
            scene, _, nodes = scene_for_driver()
            args = evaluate(scene)
            nodes[key]["node"]["defaults"][pin]["any.value"] = value
            self.assertIsNone(turret_motion(scene, *args), (key, pin, value))
        for key, fn_name in [("angle", "GetGunAngle"), ("either", "And"), ("hi", ">"),
                             ("back", "StartAnimation"), ("tank", "FindChildByName")]:
            scene, _, nodes = scene_for_driver()
            args = evaluate(scene)
            nodes[key]["node"]["scenarioFunctionNode.functionName"] = fn_name
            self.assertIsNone(turret_motion(scene, *args), key)
        for mutate in [lambda g: connect(g, "wake", "event", "up", "exec"),
                       lambda g: connect(g, "angle", "result", "lo", "b"),
                       lambda g: g["self"]["connections"].popitem(),
                       lambda g: g["self"]["node"].update({"scenarioSceneInfoNode.infoKind": "GetCurrentScene"}),
                       lambda g: g.update(commands(("other", "Branch", {})))]:
            scene, _, nodes = scene_for_driver()
            args = evaluate(scene)
            mutate(nodes)
            self.assertIsNone(turret_motion(scene, *args))

    def test_restart_requires_an_unambiguous_selector_and_no_timer_discriminator(self):
        scene, actor, nodes = scene_for_driver()
        selector = scene["#sceneComponents"]["0"]["ssc.scripts"]["x"]["nodes"]
        for graph, target in ((nodes, "reverse"), (selector, "fight")):
            graph.update(commands(("again", "Event", custom("onBattleRestart"))))
            connect(graph, "again", "event", target, "exec")
        args = evaluate(scene)
        self.assertIsNotNone(turret_motion(scene, *args))
        nodes["up"]["node"]["defaults"]["timer"] = literal("String", "other")
        self.assertIsNone(turret_motion(scene, *args))
        del nodes["up"]["node"]["defaults"]["timer"]
        selector["again"]["node"] = custom("TankAliveInBattle")
        self.assertIsNone(turret_motion(scene, *args))
        selector["again"]["node"] = custom("onBattleRestart")
        actor["components"]["2"] = dict(actor["components"]["0"])
        self.assertIsNone(turret_motion(scene, *args))

    def test_rejects_multiple_switch_writes_foreign_starts_and_missing_identity(self):
        scene, actor, _ = scene_for_driver()
        actions, events, pending = evaluate(scene)
        selected, = [a for a in actions if a.event in events]
        for action in [selected, replace(selected, delay=.2), replace(selected, switch_index=0),
                       replace(selected, kind=6, targets=(actor,))]:
            self.assertIsNone(turret_motion(scene, [*actions, action], events, pending))
        self.assertIsNone(turret_motion(scene, actions, (*events, events[0]), pending))
        actor["components"]["0"]["simpleMotion.rewindOnFinish"] = True
        self.assertIsNone(turret_motion(scene, actions, events, pending))
        actor["components"]["0"]["simpleMotion.rewindOnFinish"] = False
        actor["id"] = 3
        self.assertIsNone(turret_motion(scene, actions, events, pending))
        actor["id"] = 4
        scene["#sceneComponents"]["1"] = {"ssc.scripts": {"other": {}}}
        self.assertIsNone(turret_motion(scene, actions, events, pending))

    def test_binds_final_name_with_exact_skin_tracks_and_no_schedule(self):
        candidate = (17, "move.anim", {"period": .25, "thresholdDeg": 72.})
        record = {"skin": 5, "motion": "move.anim", "sourceEntity": 17, "schedule": None, "joints": {"a": 3}}
        binding = {"schema": 2, "owners": 1, "skins": [5], "unboundOwners": 0,
                   "tracks": [{"uid": "a", "targets": [3], "paths": ["rotation"]}]}
        clock = {"duration": 2., "playbackRate": 1., "rewindOnFinish": False}
        clip = {"name": "move-2", "channels": [{"target": {"node": 3, "path": "rotation"}}],
                "extras": {"wotbMotionBinding": binding, "wotbMotionClock": clock}}
        schedule = {"move": [{"time": 0}]}
        extras = {"wotbAttachmentMotion": deepcopy(schedule)}
        bind_turret_motion(candidate, [record], [clip], extras)
        self.assertEqual(extras, {"wotbAttachmentMotion": schedule,
                                 "wotbTurretMotion": {"schema": 1, "bindings": {"move-2": candidate[2]}}})
        for overrides in ({"joints": {"b": 3}}, {"schedule": []}, {"motion": "wrong"}, {"sourceEntity": 3}):
            extras = {}
            bind_turret_motion(candidate, [{**record, **overrides}], [clip], extras)
            self.assertFalse(extras)
        for records, clips, cues in [([record], [clip], {"move-2": []}), ([record], [clip, clip], {}),
                                     ([record, record], [clip], {}), ([record], [{**clip, "channels": []}], {})]:
            extras = {"wotbAttachmentMotion": cues}
            bind_turret_motion(candidate, records, clips, extras)
            self.assertNotIn("wotbTurretMotion", extras)
        binding.update(owners=2, skins=[5, 6])
        extras = {}
        bind_turret_motion(candidate, [record], [clip], extras)
        self.assertFalse(extras)


if __name__ == "__main__":
    unittest.main()
