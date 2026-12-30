"""A repeated filename is not a playback identity."""
from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np

from export_tank_glb import Glb
from export_attachment_motion import add_attachment_animation
from attachment_preview_delay import preview_delay_records
from test_attachment_clip import clip, track, wrap


def example():
    glb, roots, records, entities = Glb(), [], [], []
    for owner, spread in ((3, .25), (6, .5), (7, 0.)):
        action = {"act.event": 1, "act.type": 6, "act.entityName": "*** Self ***", "act.delay": 0.,
                  "act.stopAfterNRepeats": -1, "act.stopWhenEmpty": False, "act.delayVariation": spread}
        parts = {str(i): {"comp.typename": k+"Component"} for i, k in enumerate(
            ("Action", "Motion", "Render", "Skeleton", "Transform"))}
        parts["0"].update({"0000": action, "ac.actionCount": 1})
        parts["1"]["motion.filepath"] = "shared.anim"
        entity = {"id": owner, "name": "same", "components": dict(parts, count=5)}
        entities.append(entity)
        node = glb.node("bind")
        skin = glb.skin([node], np.eye(4).reshape(1, 16))
        glb.skins[skin]["extras"] = {"wotbJointUids": ["bind"]}
        roots.append(node)
        records.append(dict(node=node, sourceEntity=id(entity), skin=skin, motion="shared.anim",
                            joints={"bind": node}, schedule=None if spread else [{"at": 0., "repeats": -1}]))
    return {"#sceneComponents": {"count": 0}, "#hierarchy": entities}, roots, records, glb


class PreviewDelayTest(unittest.TestCase):
    def test_equal_times_do_not_merge_independent_owners(self):
        s, roots, records, glb = example()
        before = deepcopy((s, records))
        rows = preview_delay_records(s, roots, records)
        self.assertEqual((s, records), before)
        self.assertEqual([r["schedule"][0]["at"] for r in rows], [.1875, .1875, 0.])
        with patch.object(Path, "read_bytes", return_value=wrap(clip(1, track("bind", [1.])))):
            data = add_attachment_animation(glb, Path("test.sc2"), {"attachmentSkins": rows})
        self.assertEqual(len(glb.animations), 3)
        for skin, anim in enumerate(glb.animations):
            self.assertEqual(anim["extras"]["wotbMotionBinding"]["skins"], [skin])
            self.assertEqual(data["wotbAttachmentMotion"][anim["name"]], rows[skin]["schedule"])
            self.assertEqual(anim["extras"].get("wotbPreviewDelay"), rows[skin].get("previewDelay"))

    def test_unmatched_variable_or_fixed_skin_rolls_back_the_entire_group(self):
        for missing in (0, 1, 2):
            with self.subTest(missing=missing):
                scene, roots, records, glb = example()
                glb.skins[missing]["extras"]["wotbJointUids"] = ["other"]
                records[missing]["joints"] = {"other": roots[missing]}
                rows = preview_delay_records(scene, roots, records)
                self.assertEqual(sum("previewDelay" in row for row in rows), 2)
                stats = {"attachmentSkins": rows}
                with patch.object(Path, "read_bytes", return_value=wrap(clip(1, track("bind", [1.])))):
                    extras = add_attachment_animation(glb, Path("test.sc2"), stats)
                self.assertEqual(stats["attachment_unbound_skins"], 1)
                self.assertEqual(stats["attachmentSkins"], records)
                for animation in glb.animations:
                    self.assertNotIn("wotbPreviewDelay", animation["extras"])
                schedules = extras.get("wotbAttachmentMotion", {})
                expected = [] if missing == 2 else [[{"at": 0., "repeats": -1}]]
                self.assertEqual(list(schedules.values()), expected)

    def test_single_precision_and_independent_start(self):
        s, roots, records, _ = example()
        a = s["#hierarchy"][0]["components"]["0"]["0000"]
        a.update({"act.delay": float(np.float32(.1)), "act.delayVariation": float(np.float32(.2))})
        r = preview_delay_records(s, roots, records)[0]
        self.assertEqual(r["previewDelay"]["previewFraction"], .75)
        self.assertEqual(r["schedule"], [{"at": .25, "repeats": -1}])

    def test_no_approximation_with_an_unproved_sibling_or_schedule(self):
        for k, v in (("event", 2), ("type", 7), ("delayVariation", -.1), ("delay", True),
                     ("entityName", "same"), ("eventToTrigger", "other"), ("stopAfterNRepeats", 1)):
            s, roots, records, _ = example()
            s["#hierarchy"][1]["components"]["0"]["0000"]["act."+k] = v
            self.assertIsNone(preview_delay_records(s, roots, records))
        for k, v in (("sourceEntity", 0), ("motion", "foreign"), ("skin", 0), ("schedule", [])):
            s, roots, records, _ = example()
            records[1][k] = v
            self.assertIsNone(preview_delay_records(s, roots, records))
        s, roots, records, _ = example()
        self.assertIsNone(preview_delay_records(s, roots[::-1], records))
        s["#sceneComponents"]["count"] = 1
        self.assertIsNone(preview_delay_records(s, roots, records))
        s["#sceneComponents"]["count"] = 0
        s["#hierarchy"][0]["id"] = 7
        self.assertIsNone(preview_delay_records(s, roots, records))


if __name__ == "__main__":
    unittest.main()
