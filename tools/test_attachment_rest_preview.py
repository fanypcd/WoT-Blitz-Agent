"""A zero observation belongs to an explicit preview, never to the replay itself."""
from copy import deepcopy
from math import nextafter
from pathlib import Path
import unittest
from unittest.mock import patch

from test_attachment_action_queue import commands, connect, fn, literal
from attachment_rest_preview import rest_preview
from attachment_scenario_trace import ScenarioSession
from export_tank_glb import entity_components


def actor(key, name, *children, **components):
    return {"id": key, "name": name, "#hierarchy": list(children), "components": {
        k: {"comp.typename": k, **v} for k, v in components.items()}}


def custom():
    return {"ScenarioEventNode.eventName": "Custom",
            "defaults": {"Event Name": literal("String", "TankAliveInBattle")}}


def call(group, function, **pins):
    return {"scenarioFunctionNode.className": group, "scenarioFunctionNode.functionName": function,
            "defaults": pins}


def controller():
    nodes = commands(
        ("enter", "Event", custom()),
        ("scene", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentScene"}),
        ("tank", "Function", call("Scene", "GetPlayerTankComponent")),
        ("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}),
        ("select", "Function", fn("ActivateState", state=literal("int64", 0))),
        ("first", "Function", fn("FindChildByName", name=literal("String", "intro"))),
        ("play", "Function", fn("StartAnimation", repeats=literal("int64", 1))),
        ("activated", "Event", {"ScenarioEventNode.eventName": "State Activated",
                                 "defaults": {"State": literal("int64", 1)}}),
        ("loop", "Function", fn("FindChildByName", name=literal("String", "idle"))),
        ("repeat", "Function", fn("StartAnimation", repeats=literal("int64", -1))),
        ("timer", "SetAlarmClock", {"defaults": {"delay": literal("float32", 4.)}}),
        ("alarm", "Event", {"ScenarioEventNode.eventName": "Alarm Clock"}),
        ("pick", "Function", call("Random", "Random", n=literal("int64", 2))),
        ("decide", "Function", call("int64", "==", b=literal("int64", 2))),
        ("if", "Branch", {}))
    # The evidence is bound to connected pins, independent of names, IDs
    # or the order used by the real scene.
    previous, pin = "enter", "event"
    for name in ("GetSpeed", "GetTurretAngle", "GetGunAngle"):
        read, eq, test = "read" + name, "compare" + name, "check" + name
        nodes.update(commands(
            (read, "Function", call("TankComponent", name)),
            (eq, "Function", call("float32", "==", b=literal("float32", 0.))),
            (test, "Branch", {})))
        connect(nodes, "tank", "result", read, "tank")
        connect(nodes, read, "result", eq, "a")
        connect(nodes, eq, "result", test, "condition")
        connect(nodes, previous, pin, test, "exec")
        previous, pin = test, "true"
    for edge in [
        ("scene", "scene", "tank", "scene"), (previous, pin, "select", "exec"),
        ("self", "entity", "select", "entity"), ("select", "exit", "play", "exec"),
        ("self", "entity", "first", "entity"), ("first", "result", "play", "entity"),
        ("activated", "event", "repeat", "exec"), ("self", "entity", "loop", "entity"),
        ("loop", "result", "repeat", "entity"), ("self", "entity", "timer", "entity"),
        ("repeat", "exit", "timer", "exec"), ("alarm", "event", "if", "exec"),
        ("pick", "result", "decide", "a"), ("decide", "result", "if", "condition"),
    ]:
        connect(nodes, *edge)
    return nodes


def fixture():
    select = commands(
        ("battle", "Event", custom()),
        ("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}),
        ("choose", "Function", fn("ActivateState", state=literal("int64", 0))))
    connect(select, "battle", "event", "choose", "exec")
    connect(select, "self", "entity", "choose", "entity")
    finish = commands(
        ("done", "Event", {"ScenarioEventNode.eventName": "Motion Fragment Stop"}),
        ("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}),
        ("parent", "GetMember", {"scenarioGetMemberNode.className": "Entity",
                                 "scenarioGetMemberNode.fieldName": "parent"}),
        ("choose", "Function", fn("ActivateState", state=literal("int64", 1))))
    connect(finish, "done", "event", "choose", "exec")
    connect(finish, "self", "entity", "parent", "object")
    connect(finish, "parent", "parent", "choose", "entity")

    def effect(state, path, delay):
        return {"act.type": 1, "act.event": 11, "act.stateActivated": state, "act.entityName": path,
                "act.delay": delay, "act.delayVariation": 0., "act.stopAfterNRepeats": 1, "act.stopWhenEmpty": False}

    first = actor(74, "intro", actor(45, "dust", ParticleEffectComponent={}),
                  MotionComponent={"motion.filepath": "../animations/first.anim"},
                  ScenarioComponent={"scenario.scriptId": "finish"})
    idle = actor(50, "idle", actor(99, "glow", ParticleEffectComponent={}),
                 MotionComponent={"motion.filepath": "../animations/loop.anim"})
    control = actor(15, "control", first, idle,
                    ScenarioComponent={"scenario.scriptId": "conditional"},
                    ActionComponent={"ac.actionCount": 2, "0000": effect(0, "intro->dust", .5),
                                     "0001": effect(1, "idle->glow", 0.)},
                    StateSwitcherComponent={"ssc.activeState": 1, "ssc.statesCount": 2,
                                            "ssc.state0": "intro", "ssc.state1": "idle"})
    outer = actor(11, "layout", actor(12, "visible", control), actor(13, "other"),
                  ScenarioComponent={"scenario.scriptId": "select"},
                  StateSwitcherComponent={"ssc.activeState": 0, "ssc.statesCount": 2,
                                          "ssc.state0": "visible", "ssc.state1": "other"})
    scripts = {"select": {"nodes": select}, "conditional": {"nodes": controller()}, "finish": {"nodes": finish}}
    return {"#hierarchy": [outer], "#sceneComponents": {"0": {"ssc.scripts": scripts}}}, control, scripts


def preview(scene):
    def duration(path):
        return ({"first.anim.dvpl": 2., "loop.anim.dvpl": 3.}[path.name], [])
    with patch("attachment_rest_preview.read_attachment_clip", side_effect=duration):
        return rest_preview(scene, Path(__file__).parent / "data/parts/model.sc2.dvpl")


class RestPreviewTest(unittest.TestCase):
    def test_motion_particle_bindings_use_copy_identity_and_keep_next_draw_unresolved(self):
        scene, _, _ = fixture()
        original = deepcopy(scene)
        model, effects, starts, timelines, proof = preview(scene)
        self.assertEqual(original, scene)
        actors = ScenarioSession(model, ()).owners
        switch = entity_components(actors[15])["StateSwitcherComponent"]
        self.assertEqual(timelines, {id(switch): [(0., 0), (2., 1)]})
        self.assertEqual(switch["ssc.activeState"], 0)
        self.assertEqual(starts[id(actors[74])], [{"at": 0., "repeats": 1}])
        self.assertEqual(starts[id(actors[50])], [{"at": 2., "repeats": -1}])
        self.assertEqual(effects[id(actors[45])].delay, .5)
        self.assertEqual(effects[id(actors[99])].delay, 2.)
        self.assertEqual(proof["particles"], [dict(entity=45, at=.5, repeats=1), dict(entity=99, at=2., repeats=1)])
        self.assertEqual(proof["nextDraw"], dict(owner=15, entry="alarm", ordinal=0, node="pick", at=6., n=2))
        self.assertEqual(proof["idle"], dict(owner=15, state=1, entity=50, clip="loop.anim", duration=3., at=2., repeats=-1))
        self.assertEqual([r["owner"] for r in proof["receivers"]], [11, 15])
        self.assertEqual([r["function"] for r in proof["observations"]], ["GetSpeed", "GetTurretAngle", "GetGunAngle"])

    def test_rewind_and_each_nonzero_reading(self):
        scene, _, _ = fixture()
        proof = preview(scene)[-1]
        clips = {"../animations/first.anim": 2., "../animations/loop.anim": 3.}
        observations = proof["observations"]
        events = [dict(at=0., custom=proof["signal"], owner=r["owner"]) for r in proof["receivers"]]
        session = ScenarioSession(scene, [], observations, clips=clips)
        delayed = session.run(events, nextafter(.5, 0.))
        self.assertEqual(delayed["status"], "ok")
        dust = session.seek(.5)
        self.assertEqual(dust["events"][-1]["commands"], [(1, 45, 1)])
        end = session.seek(2.)
        self.assertEqual(end["events"][-1]["commands"], [(1, 99, 1)])
        self.assertEqual(session.seek(6.)["blocked"][0]["required"]["node"], "pick")
        self.assertEqual(session.seek(2.), end)
        self.assertEqual(session.seek(.5), dust)
        for index, row in enumerate(observations):
            for sign in (-1., 1.):
                values = [*observations[:index], {**row, "value": sign}]
                result = ScenarioSession(scene, [], values, clips=clips).run(events, 10.)
                self.assertEqual(result["status"], "ok")
                self.assertEqual([e["commands"] for e in result["events"]], [[(8, 11, 0)], []])

    def test_invalid_clock_paths_and_collision_stop_the_preview(self):
        for path in ("../../outside/first.anim", "C:/first.anim", "/tmp/first.anim",
                     "../a/../first.anim", "..\\first.anim", "../animations/loop.anim"):
            scene, control, _ = fixture()
            control["#hierarchy"][0]["components"]["MotionComponent"]["motion.filepath"] = path
            self.assertIsNone(preview(scene), path)

    def test_reject_changed_gate_trigger_callback_or_incomplete_effect_bindings(self):
        for edit in (
            lambda c, n: n["tank"]["node"].update({"scenarioFunctionNode.functionName": "GetOtherTank"}),
            lambda c, n: n["readGetSpeed"]["node"].update({"scenarioFunctionNode.functionName": "GetTurretAngle"}),
            lambda c, n: n["compareGetGunAngle"]["node"]["defaults"]["b"].update({"any.value": .01}),
            lambda c, n: n["compareGetTurretAngle"]["node"]["defaults"]["b"].update({"any.type": "int64"}),
            lambda c, n: n["enter"]["node"]["defaults"]["Event Name"].update({"any.value": "OnShoot"}),
            lambda c, n: n["timer"]["node"]["defaults"]["delay"].update({"any.value": 0.}),
            lambda c, n: n["repeat"]["node"]["defaults"]["repeats"].update({"any.value": 1}),
            lambda c, n: c["components"]["ActionComponent"].update({"ac.actionCount": 7}),
            lambda c, n: c["components"]["ActionComponent"]["0000"].update({"act.entityName": "unknown"}),
            lambda c, n: c["components"]["ActionComponent"]["0000"].update({"act.delay": 2.1}),
            lambda c, n: c["#hierarchy"][0]["components"]["MotionComponent"].update({"motion.playbackRate": .5}),
            lambda c, n: c["#hierarchy"][1]["#hierarchy"].append(actor(8, "extra", ParticleEffectComponent={})),
            lambda c, n: connect(n, "checkGetSpeed", "false", "select", "exec"),
        ):
            scene, control, scripts = fixture()
            edit(control, scripts["conditional"]["nodes"])
            self.assertIsNone(preview(scene), edit)
        self.assertIsNone(preview({}))
        scene, _, _ = fixture()
        scene["#hierarchy"][0]["#hierarchy"][0]["#hierarchy"].append(actor(86, "passive", ParticleEffectComponent={}))
        self.assertIsNone(preview(scene))
        scene, _, _ = fixture()
        scene["#sceneComponents"]["more"] = deepcopy(scene["#sceneComponents"]["0"])
        self.assertIsNone(preview(scene))


if __name__ == "__main__":
    unittest.main()
