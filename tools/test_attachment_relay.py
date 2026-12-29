"""Finite relay preview closure and the authored empty selection."""
from dataclasses import replace
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from attachment_preview_actions import apply_attachment_preview, attachment_actions
from attachment_relay import motion_relay
from export_attachment_motion import add_attachment_animation
from export_tank_attachments import export_attachment_part
from export_tank_glb import switch_placeholder


def sample():
    def action(trigger, kind, at, **params):
        row = {"act.type": kind, "act.event": trigger, "act.delay": at, "act.stopAfterNRepeats": -1,
               "act.entityName": "*** Self ***", "act.userEventId": "again" if trigger == 2 else ""}
        row.update({"act." + key: value for key, value in params.items()})
        return row

    owner = {"name": "rig", "components": {
        "0": {"comp.typename": "StateSwitcherComponent", "ssc.activeState": 0,
              "ssc.state0": "intro", "ssc.state1": "idle", "ssc.statesCount": 2},
        "1": {"comp.typename": "ActionComponent",
              "0": action(1, 8, 1.5, switchIndex=1),
              "1": action(1, 6, 1.5, entityName="idle"),
              "2": action(1, 10, 18.5, eventToTrigger="again"),
              "3": action(2, 6, 0., entityName="intro"),
              "4": action(2, 10, 18.5, eventToTrigger="again"),
              "5": action(2, 6, 1.5, entityName="idle"),
              "6": action(2, 8, 1.5, switchIndex=1),
              "7": action(2, 8, 0., switchIndex=0)},
    }}
    intro, idle = owner["#hierarchy"] = [{"name": name, "components": {
        "0": {"comp.typename": "MotionComponent", "motion.filepath": name}}} for name in ("intro", "idle")]
    intro["components"]["1"] = {"comp.typename": "ActionComponent", "0": action(1, 6, 0.)}
    return {"#hierarchy": [owner]}, owner, intro, idle


class RelayTest(unittest.TestCase):
    def test_initial_pass_and_repeating_restart_are_complete(self):
        scene, owner, intro, idle = sample()
        actions, pending = attachment_actions(scene, report_unsupported=True)
        self.assertFalse(pending)
        actions, period = motion_relay(scene, actions, pending, {"", "OnShoot"})
        self.assertEqual(period, 18.5)
        starts, switches = {}, {}
        _, partial = apply_attachment_preview(scene, actions, (), motion_starts=starts, switch_timelines=switches)
        self.assertFalse(partial)
        self.assertEqual([cue["at"] for cue in starts[id(intro)]], [0., 18.5])
        self.assertEqual([cue["at"] for cue in starts[id(idle)]], [1.5, 20.])
        self.assertEqual(switches[id(owner["components"]["0"])], [(0., 0), (1.5, 1), (18.5, 0), (20., 1)])

    def test_unproven_period_or_conflicting_inputs_stay_partial(self):
        scene, owner, intro, _ = sample()
        actions, pending = attachment_actions(scene, report_unsupported=True)
        again = next(i for i, a in enumerate(actions) if a.relay and a.event)
        reset = next(i for i, a in enumerate(actions) if a.kind == 8 and a.event and a.delay == 0)
        for group in [actions[:again] + [replace(actions[again], **update)] + actions[again + 1:]
                      for update in ({"delay": 0.}, {"delay": 17.}, {"owner": id(intro)}, {"activation": (5, 3)})]:
            self.assertIsNone(motion_relay(scene, group, pending, set())[1])
        for group in [actions[:reset] + actions[reset+1:], actions[:-1], actions + [actions[reset]]]:
            self.assertIsNone(motion_relay(scene, group, pending, set())[1])
        self.assertIsNone(motion_relay(scene, actions, {"other"}, set())[1])
        self.assertIsNone(motion_relay(scene, actions, pending, {"again"})[1])
        owner["components"]["2"] = {"comp.typename": "ParticleEffectComponent"}
        self.assertIsNone(motion_relay(scene, actions, pending, set())[1])
        self.assertTrue(apply_attachment_preview(scene, actions, ())[1])

    def test_period_requires_every_skin_even_when_owners_share_a_clip(self):
        # Two different source entities use one file with the same two starts.
        # Dropping a single skin therefore does not change the clip count.
        for missing in (0, 1, 2):
            with self.subTest(missing=missing):
                scene, owner, intro, idle = sample()
                intro["components"]["0"]["motion.filepath"] = "idle"
                intro["components"]["1"]["0"]["act.delay"] = 1.5
                owner["components"]["1"]["3"]["act.delay"] = 1.5
                for node in (intro, idle)[:missing]:
                    del node["components"]["0"]["motion.filepath"]
                doc = self._export(scene)
                self.assertEqual(len(doc.get("animations", [])), 2 if missing < 2 else 0)
                for row in doc["scenes"]:
                    extras = row["extras"]
                    self.assertEqual(extras.get("wotbAttachmentRelayPeriod"), None if missing else 18.5)
                    self.assertEqual(extras["wotbPreviewSupport"]["actionPartial"], bool(missing))
                    self.assertEqual(extras["wotbPreviewSupport"]["partial"], bool(missing))

    def test_recheck_channels_and_both_cues_in_each_exported_scene(self):
        def remove_channel(glb, extras):
            glb.animations[-1]["channels"].clear()

        def shift_start(glb, extras):
            extras["wotbAttachmentMotion"][glb.animations[-1]["name"]][1]["at"] += .5

        def remove_proof(glb, extras):
            del glb.animations[-1]["extras"]["wotbMotionBinding"]

        def swap_owner(glb, extras):
            proof = glb.animations[-1]["extras"]["wotbMotionBinding"]
            proof["skins"] = glb.animations[-2]["extras"]["wotbMotionBinding"]["skins"]

        for corrupt in (remove_channel, shift_start, remove_proof, swap_owner):
            with self.subTest(corrupt=corrupt.__name__):
                doc = self._export(sample()[0], corrupt)
                first, second = [row["extras"] for row in doc["scenes"]]
                self.assertEqual(first["wotbAttachmentRelayPeriod"], 18.5)
                self.assertNotIn("wotbAttachmentRelayPeriod", second)
                self.assertTrue(second["wotbPreviewSupport"]["actionPartial"])

    @staticmethod
    def _export(scene, corrupt=None):
        def visual(source, glb, *_args, scene, **_kwargs):
            records, roots = [], []
            for child in scene["#hierarchy"][0]["#hierarchy"]:
                path = child["components"]["0"].get("motion.filepath")
                if not path:
                    roots.append(glb.node(child["name"]))
                    continue
                joint = glb.node("joint")
                skin = len(glb.skins)
                glb.skins.append({"joints": [joint], "extras": {"wotbJointUids": ["joint"]}})
                batch = glb.node("batch", mesh=0)
                glb.nodes[batch]["skin"] = skin
                roots.append(glb.node(child["name"], children=[joint, batch]))
                records.append({"entity": child["name"], "sourceEntity": id(child), "motion": path,
                                "node": roots[-1], "joints": {"joint": joint}, "skin": skin})
            return roots, {"attachmentSkins": records}, None

        def animation(glb, *args, **kwargs):
            extras = add_attachment_animation(glb, *args, **kwargs)
            if corrupt and len(glb.animations) == 4:
                corrupt(glb, extras)
            return extras

        clip = (1., [{"uid": "joint", "channels": [{"target": "translation", "times": np.array([0.]),
                                                   "values": np.zeros((1, 3))}]}])
        with (TemporaryDirectory() as folder, patch("export_tank_attachments.scene_at", return_value=scene),
              patch("export_tank_attachments.export_visual", side_effect=visual),
              patch("export_tank_attachments.add_attachment_animation", side_effect=animation),
              patch("export_attachment_motion.read_attachment_clip", return_value=clip)):
            root = Path(folder)
            (root / "parts").mkdir()
            (root / "test.scg.dvpl").touch()
            result = export_attachment_part(root, root, "~res:/test.sc2")
            data = (root / result["file"]).read_bytes()
            length, = struct.unpack_from("<I", data, 12)
            return json.loads(data[20:20 + length])

    def test_only_an_explicit_transform_leaf_can_be_empty(self):
        leaf = {"##name": "Entity", "components": {"count": 1, "0": {"comp.typename": "TransformComponent"}}}
        self.assertTrue(switch_placeholder(leaf))
        self.assertFalse(switch_placeholder({**leaf, "#hierarchy": [leaf]}))
        self.assertFalse(switch_placeholder({**leaf, "components": {"count": 1}}))
        for kind in ("ParticleEffectComponent", "RenderComponent", "MotionComponent", "Unknown"):
            self.assertFalse(switch_placeholder({**leaf, "components": {
                **leaf["components"], "count": 2, "1": {"comp.typename": kind}}}))


if __name__ == "__main__":
    unittest.main()
