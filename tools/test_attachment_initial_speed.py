"""An isolated preview may adjust only the explicitly started single clip."""
from copy import deepcopy
import json
import math
from pathlib import Path
import struct
import unittest
from unittest.mock import patch

import numpy as np

from test_attachment_action_queue import commands, connect, fn, literal
from test_attachment_clip import clip, track, wrap
from test_attachment_scenario_trace import event, scene_for
from export_tank_attachments import export_attachment_part

GARAGE = ("TankAliveInHangar", "TankIsShownInNewScreen")
BASE = .6499999761581421
SPEED = .8999999761581421


def fixture(*, speed=SPEED, duplicate=False, repeats=1, shared=False, second=False, delayed=False):
    activate = {**event("Custom"), "defaults": {"Event Name": literal("String", GARAGE[0])}}
    nodes = commands(
        ("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}),
        ("added", "Event", event("Added")), ("garage", "Event", activate),
        ("choose", "Function", fn("ActivateState", state=literal("int64", 0))),
        ("idle", "Function", fn("FindChildByName", name=literal("String", "idle"))),
        ("other", "Function", fn("FindChildByName", name=literal("String", "other"))),
        ("play", "Function", fn("StartAnimation", repeats=literal("int64", repeats))),
        ("adjust", "Function", fn("MotionUpdateSpeed", speed=literal("float32", speed))),
        ("next", "Function", fn("MotionUpdateSpeed", speed=literal("float32", .75))))
    for key in ("choose", "idle", "other"):
        connect(nodes, "self", "entity", key, "entity")
    connect(nodes, "added", "event", "choose", "exec")
    connect(nodes, "choose", "exit", "play", "exec")
    connect(nodes, "idle", "result", "play", "entity")
    connect(nodes, "garage", "event", "adjust", "exec")
    connect(nodes, "idle", "result", "adjust", "entity")
    if delayed:
        nodes.update(commands(
            ("timer", "SetAlarmClock", {"defaults": {"delay": literal("float32", .5)}}),
            ("alarm", "Event", event("Alarm Clock"))))
        connect(nodes, "adjust", "exit", "timer", "exec")
        connect(nodes, "self", "entity", "timer", "entity")
        connect(nodes, "alarm", "event", "next", "exec")
    else:
        connect(nodes, "adjust", "exit", "next", "exec")
    connect(nodes, "idle" if duplicate else "other", "result", "next", "entity")
    if second:
        nodes.update(commands(("again", "Event", deepcopy(activate))))
        connect(nodes, "again", "event", "adjust", "exec")
    scene = scene_for(nodes)
    script = scene["#sceneComponents"]["0"]["ssc.scripts"]["x"]
    script.update(version=0, variables={})
    root = scene["#hierarchy"][0]
    root["components"]["1"].update({"ssc.statesCount": 2, "ssc.state0": "idle", "ssc.state1": "other"})

    def actor(owner, name, rate):
        motion = {"comp.typename": "MotionComponent", "motion.filepath": name + ".anim",
                  "motion.playbackRate": rate, "simpleMotion.rewindOnFinish": False}
        entity = {"id": owner, "name": name, "components": {"0": motion}}
        if shared:
            entity["components"]["1"] = dict(root["components"]["0"])
        return entity

    idle, other = actor(8, "idle", BASE), actor(11, "other", .7)
    root["#hierarchy"] = [idle, other]
    return scene, idle, other, {id(idle): [{"at": 0., "repeats": 1}]}


def preview_clocks(scene):
    # Supply the rig that export_visual would have captured, without requiring
    # a client installation. Keep the real event queue, DVAF parser and GLB writer.
    def rig(_source, glb, *_args, scene, **_kw):
        idle = scene["#hierarchy"][0]["#hierarchy"][0]
        motion = idle["components"]["0"]
        bone = glb.node("bind")
        skin = glb.skin([bone], np.eye(4).reshape(1, 16))
        glb.skins[skin]["extras"] = {"wotbJointUids": ["bind"]}
        record = {"motion": motion["motion.filepath"], "sourceEntity": id(idle), "skin": skin,
                  "joints": {"bind": bone}, "playbackRate": motion["motion.playbackRate"],
                  "rewindOnFinish": motion["simpleMotion.rewindOnFinish"]}
        return [bone], {"attachmentSkins": [record], "meshes": 1}, {}

    payload = wrap(clip(1, track("bind", [1.])))
    with (patch("export_tank_attachments.scene_at", return_value=scene),
          patch("export_tank_attachments.preview_states", return_value=("garage", "battle")),
          patch("export_tank_attachments.export_visual", side_effect=rig),
          patch.object(Path, "is_file", return_value=True),
          patch.object(Path, "read_bytes", return_value=payload),
          patch.object(Path, "write_bytes") as output):
        asset = export_attachment_part(Path("."), Path("."), "~res:/3d/Tanks/Customization/demo.sc2")
    raw, = output.call_args.args
    doc = json.loads(raw[20:20 + struct.unpack_from("<I", raw, 12)[0]])
    for state, selector in asset["states"].items():
        extras = doc["scenes"][selector["scene"]]["extras"]
        index, = extras["wotbPreviewAnimations"]
        yield state, doc["animations"][index]["extras"]["wotbMotionClock"], extras, selector


class InitialSpeedTest(unittest.TestCase):
    def test_written_glb_has_an_independent_clock_per_state_and_keeps_diagnostics(self):
        scene, *_ = fixture(shared=True)
        before = deepcopy(scene)
        rows = list(preview_clocks(scene))
        self.assertEqual([state for state, *_ in rows], ["garage", "battle"])
        for state, clock, extras, selector in rows:
            rate = BASE * SPEED if state == "garage" else BASE
            self.assertEqual(clock, {"duration": 2., "playbackRate": rate, "rewindOnFinish": False})
            self.assertEqual(extras["wotbAttachmentDuration"], 2 / rate)
            self.assertEqual(extras["wotbAttachmentMotion"], {"idle.anim": [{"at": 0., "repeats": 1}]})
            self.assertTrue(extras["wotbPreviewSupport"]["actionPartial"] and selector["partial"])
        self.assertEqual(scene, before)

    def test_rejected_update_never_changes_the_exported_clip(self):
        for opts in ({"speed": 0.}, {"speed": -1.}, {"duplicate": True}, {"delayed": True}):
            with self.subTest(opts=opts):
                scene, *_ = fixture(shared=True, **opts)
                for _, clock, _, selector in preview_clocks(scene):
                    self.assertEqual(clock["playbackRate"], BASE)
                    self.assertTrue(selector["partial"])

    def test_only_the_started_target_changes_in_a_shared_script(self):
        from attachment_initial_speed import apply_initial_speed

        scene, idle, _, starts = fixture(shared=True)
        expected = deepcopy(scene)
        expected["#hierarchy"][0]["#hierarchy"][0]["components"]["0"]["motion.playbackRate"] = BASE * SPEED
        self.assertTrue(apply_initial_speed(scene, GARAGE, starts))
        self.assertEqual(scene, expected)
        self.assertEqual(starts, {id(idle): [{"at": 0., "repeats": 1}]})

    def test_ambiguous_or_unsupported_speeds_leave_all_targets_untouched(self):
        from attachment_initial_speed import apply_initial_speed

        cases = [{"speed": value} for value in (-1., 0., math.inf, math.nan)]
        cases.extend([{"duplicate": True}, {"repeats": -1}, {"repeats": 2}, {"second": True}, {"delayed": True}])
        for options in cases:
            with self.subTest(options=options):
                scene, _, _, starts = fixture(**options)
                before = deepcopy(scene)
                self.assertFalse(apply_initial_speed(scene, GARAGE, starts))
                self.assertEqual(scene, before)

    def test_unstarted_targets_cannot_hide_invalid_commands(self):
        from attachment_initial_speed import apply_initial_speed

        for command in (fn("StopAnimation"), fn("MotionUpdateSpeed", speed=literal("float32", 0.))):
            scene, _, _, starts = fixture()
            script = scene["#sceneComponents"]["0"]["ssc.scripts"]["x"]
            script["nodes"]["next"]["node"] = command
            before = deepcopy(scene)
            self.assertFalse(apply_initial_speed(scene, GARAGE, starts))
            self.assertEqual(scene, before)

    def test_repeated_binding_cannot_borrow_another_lookup_scope(self):
        from attachment_initial_speed import apply_initial_speed

        for names in (("idle",), ("idle", "idle")):
            scene, _, other, starts = fixture(shared=True)
            other["#hierarchy"] = [{"id": 100 + i, "name": name, "components": {}}
                                   for i, name in enumerate(names)]
            before = deepcopy(scene)
            self.assertFalse(apply_initial_speed(scene, GARAGE, starts))
            self.assertEqual(scene, before)

    def test_no_matching_signal_or_missing_ambiguous_and_delayed_schedules(self):
        from attachment_initial_speed import apply_initial_speed

        scene, idle, other, starts = fixture()
        before = deepcopy(scene)
        for events, schedule in (
                ((), starts), (("TankAliveInBattle",), starts), (GARAGE, {}), (GARAGE, {id(idle): []}),
                (GARAGE, {id(idle): [{"at": .1, "repeats": 1}]}),
                (GARAGE, {id(idle): [{"at": 0., "repeats": -1}]}),
                (GARAGE, {id(idle): [{"at": 0., "repeats": 2}]}),
                (GARAGE, {id(idle): [*starts[id(idle)], {"at": 1., "repeats": 1}]}),
                (GARAGE, {id(other): starts[id(idle)]}), (GARAGE, {**starts, id(other): starts[id(idle)]})):
            with self.subTest(events=events, schedule=schedule):
                self.assertFalse(apply_initial_speed(scene, events, schedule))
                self.assertEqual(scene, before)


if __name__ == "__main__":
    unittest.main()
