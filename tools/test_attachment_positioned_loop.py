"""The offset of an already-started loop is not its restart frame."""
import unittest

import export_tank_attachments  # Initialize the exporter tool paths.
from attachment_motion_cues import cue_key, motion_time
from attachment_preview_actions import apply_attachment_preview, attachment_actions, component_actions


def scene_for(start=None, seek=None, extra=None):
    common = {"act.event": 1, "act.entityName": "*** Self ***", "act.delay": 0., "act.stopAfterNRepeats": -1}
    raw = {"comp.typename": "ActionComponent", "0000": {**common, "act.type": 6, **(start or {})},
           "0001": {**common, "act.type": 15, "act.motionFrameTime": 3., **(seek or {})}}
    node = {"name": "actor", "components": {"1": {"comp.typename": "MotionComponent", "motion.filepath": "x"},
                                           "2": raw, **(extra or {})}}
    return {"#hierarchy": [node]}, node


class PositionedLoopTest(unittest.TestCase):
    def test_seek_shortens_only_the_first_pass(self):
        scene, actor = scene_for()
        self.assertEqual(component_actions(scene, report_unsupported=True)[1], {""})
        actions, pending = attachment_actions(scene, report_unsupported=True)
        self.assertFalse(pending)
        tracks = {}
        self.assertFalse(apply_attachment_preview(scene, actions, (), motion_starts=tracks)[1])
        cue, = tracks[id(actor)]
        self.assertEqual(cue_key(cue, 7.), (0., 1, 3., 0.))
        for t, frame in [(0., 3.), (1., 5.), (2., 0.), (5., 6.), (5.5, 0.), (2.5, 1.), (0., 3.)]:
            self.assertEqual(motion_time(cue, t, 7., 2., False), frame)
        with self.assertRaisesRegex(ValueError, "frameOffset"):
            cue_key(cue, 3.)

    def test_keep_unsupported_orders_and_other_inputs_pending(self):
        for changes in [dict(start={"act.stopAfterNRepeats": 1}), dict(seek={"act.delay": .1}),
                        dict(seek={"act.motionFrameTime": float("nan")}), dict(start={"act.delayVariation": .1}),
                        dict(start={"act.entityName": "other"}), dict(seek={"act.event": 3}),
                        dict(extra={"3": {"comp.typename": "ScenarioComponent"}})]:
            scene, _ = scene_for(**changes)
            self.assertTrue(attachment_actions(scene, report_unsupported=True)[1])


if __name__ == "__main__":
    unittest.main()
