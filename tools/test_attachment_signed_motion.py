"""The explicit host trace can resume only a fully proven single-clip driver."""
import hashlib
import json
import unittest
from copy import deepcopy

from attachment_scenario_trace import ScenarioSession, replay
from test_attachment_action_queue import commands, connect, fn, literal
from test_attachment_scenario_trace import event
from test_camouflage_turret_motion import scene_for_driver


def inputs(at=0.):
    return [dict(owner=owner, custom="TankAliveInBattle", at=at) for owner in (2, 4)]


def readings(*angles):
    return [dict(owner=4, entry="wake", ordinal=i, node="angle", value=a) for i, a in enumerate(angles)]


def session(scene, observations=(), clips=None):
    return ScenarioSession(scene, (), observations, clips={"move.anim": .5} if clips is None else clips)


class SignedTurretTest(unittest.TestCase):
    def test_signed_clock_and_ordered_resume_commands(self):
        scene, _, _ = scene_for_driver()
        source = json.dumps(scene).encode()
        trace = dict(schema=1, sceneSha256=hashlib.sha256(source).hexdigest(), until=1.5, events=inputs(.5),
                     observations=readings(72., -72., 71.99, -71.99))
        report = replay(source, trace, effects=({"move.anim": .5}, "a" * 64))
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["signedMotionOwners"], [4])
        self.assertEqual(report["motionClocks"], [[4, .5, 1., False]])
        self.assertEqual(report["effectsSha256"], "a" * 64)
        parent, start, *alarms = report["events"]
        self.assertEqual((parent["custom"], start["custom"]), ("TankAliveInBattle",) * 2)
        self.assertEqual((parent["at"], start["at"]), (.5, .5))
        self.assertEqual(parent["commands"], [(8, 2, 1)])
        self.assertEqual(start["commands"], [("MotionUpdateSpeed", 4, -1), (6, 4, 1)])
        self.assertEqual([row["at"] for row in alarms], [.75, 1., 1.25, 1.5])
        for i, (row, speed) in enumerate(zip(alarms, (1, 1, -1, -1), strict=True)):
            self.assertNotIn("custom", row)
            self.assertEqual((row["ordinal"], row["entry"], row["draws"]), (i, "wake", []))
            self.assertEqual(row["commands"], [("MotionUpdateSpeed", 4, speed), ("MotionResume", 4, 1)])
        for digest in ("A" * 64, "a", "z" * 64, None):
            with self.assertRaisesRegex(ValueError, "effects digest"):
                replay(source, trace, effects=({"move.anim": .5}, digest))

    def test_same_trajectory_after_a_checkpoint_and_before_the_activation(self):
        scene, _, _ = scene_for_driver()
        original = deepcopy(scene)
        observations = readings(*([0., 180., 0., -180.] * 70))
        host = session(scene, observations)
        end = host.run(inputs(1.), 71.)
        self.assertEqual(end["status"], "ok")
        self.assertEqual(len(end["events"]), 282)
        self.assertEqual(host.seek(67.), session(scene, observations).run(inputs(1.), 67.))
        self.assertNotIn("signedMotionOwners", host.seek(.99))
        self.assertEqual(host.seek(71.), end)
        self.assertEqual(scene, original)

    def test_missing_or_invalid_observation_cannot_commit_the_alarm(self):
        scene, _, _ = scene_for_driver()
        for obs in ([], readings(None), readings(True), readings(181.), readings(-181.), readings(float("nan"))):
            with self.subTest(obs=obs):
                result = session(scene, obs).run(inputs(), 1.)
                self.assertEqual(result["status"], "review")
                self.assertNotIn("signedMotionOwners", result)
                self.assertEqual(len(result["events"]), 2)
                self.assertEqual(result["blocked"][0]["at"], .25)
                if not obs:
                    self.assertEqual(result["blocked"][0]["required"], dict(
                        owner=4, entry="wake", ordinal=0, node="angle", kind="host", function="GetTurretAngle"))
                else:
                    self.assertTrue(result["unusedHost"])

    def test_reject_unbound_trigger_injection_and_reentry(self):
        scene, _, _ = scene_for_driver()
        parent, start = inputs()
        for events in ([start], [start, parent], [parent, {**start, "at": .1}],
                       [parent, dict(at=0., owner=4, entry="start")], [parent, start, start],
                       [parent, start, dict(at=.25, owner=4, entry="wake")],
                       [parent, start, dict(at=.1, owner=2, custom="TankAliveInHangar")]):
            with self.subTest(events=events):
                result = session(scene, readings(72.)).run(events, .25)
                self.assertTrue(result["blocked"])
                self.assertNotIn("signedMotionOwners", result)
        for clips in (None, {}, {"other.anim": .5}, {"move.anim": 0.}):
            result = ScenarioSession(scene, (), clips=clips).run(inputs(), .25)
            self.assertTrue(result["blocked"])
            self.assertNotIn("signedMotionOwners", result)

    def test_selector_can_also_start_an_independently_bound_sibling(self):
        scene, _, _ = scene_for_driver()
        sibling = scene["#hierarchy"][0]["#hierarchy"][0]
        sibling["components"] = {"0": {"comp.typename": "MotionComponent", "motion.filepath": "idle.anim"}}
        parent = scene["#sceneComponents"]["0"]["ssc.scripts"]["x"]["nodes"]
        parent.update(commands(
            ("find", "Function", fn("FindChildByName", name=literal("String", sibling["name"]))),
            ("idle", "Function", fn("StartAnimation", repeats=literal("int64", -1)))))
        connect(parent, "self", "entity", "find", "entity")
        connect(parent, "find", "result", "idle", "entity")
        connect(parent, "fight", "exit", "idle", "exec")
        result = session(scene, readings(0.), clips={"move.anim": .5, "idle.anim": 2.}).run(inputs(), .25)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["events"][0]["commands"], [(8, 2, 1), (6, 3, -1)])
        self.assertEqual(result["signedMotionOwners"], [4])
        unbound = session(scene, readings(0.)).run(inputs(), .25)
        self.assertEqual(unbound["status"], "review")
        self.assertFalse(unbound["events"])
        self.assertNotIn("signedMotionOwners", unbound)

    def test_reject_unknown_programs_and_completion_subscriptions(self):
        for change in (
            lambda actor, nodes: actor["components"]["0"].update({"motion.playbackRate": 2.}),
            lambda actor, nodes: actor["components"]["0"].update({"simpleMotion.rewindOnFinish": True}),
            lambda actor, nodes: nodes["positive"]["node"]["defaults"].update(speed=literal("float32", 2.)),
            lambda actor, nodes: nodes["play"]["node"]["defaults"].update(repeats=literal("int64", 2)),
            lambda actor, nodes: nodes["angle"]["node"].update({"scenarioFunctionNode.functionName": "GetGunAngle"}),
            lambda actor, nodes: nodes.update(commands(("finish", "Event", event("Motion Fragment Stop")))),
            lambda actor, nodes: nodes.update(commands(("end", "Event", event("Motion Sequence Stop")))),
            lambda actor, nodes: actor["components"].update({"2": {"comp.typename": "ActionComponent",
                                               "0": {"act.type": 9, "act.event": 3}}})):
            scene, actor, nodes = scene_for_driver()
            change(actor, nodes)
            result = session(scene, readings(72.)).run(inputs(), .25)
            self.assertTrue(result["blocked"])
            self.assertNotIn("signedMotionOwners", result)
        scene, _, nodes = scene_for_driver()
        nodes.update(commands(("detached", "Event", event("Added"))))
        connect(nodes, "detached", "event", "resume", "exec")
        result = session(scene).run([dict(at=0., owner=4, added=True)], 1.)
        self.assertIn("unproven motion resume", result["blocked"][0]["reason"])
        self.assertNotIn("signedMotionOwners", result)
