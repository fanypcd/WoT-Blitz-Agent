"""Check that the last explicit particle start wins before the first emit."""
import unittest

import export_tank_attachments  # Initialize the exporter tool paths.
from attachment_preview_actions import Action, apply_attachment_preview, attachment_actions
from export_attachment_particles import EffectStart


def play(*starts, clear=True, limit=0xFFFFFFFF, scripted=False):
    component = {"comp.typename": "ParticleEffectComponent", "pe.clearOnRestart": clear,
                 "pe.repeatsCount": limit}
    commands = {"comp.typename": "ActionComponent"}
    for index, (event, delay, repeats) in enumerate(starts):
        commands[str(index)] = {"act.entityName": "*** Self ***", "act.event": 2 if event else 1,
                                "act.userEventId": event, "act.type": 1, "act.delay": delay,
                                "act.stopAfterNRepeats": repeats}
    target = {"components": {"0": component, "1": commands}}
    scene = {"#hierarchy": [target]}
    actions, pending = attachment_actions(scene, report_unsupported=True)
    if pending:
        raise AssertionError(pending)
    if scripted:
        actions.append(Action((target,), 1, "OnShoot", 0., 1))
    result, partial = apply_attachment_preview(scene, actions, ("OnShoot",))
    return result[id(target)], partial


class EffectRestartTests(unittest.TestCase):
    def test_last_same_time_start_owns_the_repeat_count(self):
        # Two Added commands, as on the TOG II arrows.
        self.assertEqual(play(("", 0., 1), ("", 0., -1)), (EffectStart(0., False), False))
        self.assertEqual(play(("", .25, -1), ("", .25, 1)), (EffectStart(.25, True, 1), False))

    def test_preview_event_order_wins_over_declaration_order(self):
        # Like the AMX 50 100 sparks, natural repeats do not clear, but
        # the explicit OnShoot command still stops the old effect first.
        result = play(("OnShoot", 0., 1), ("", 0., -1), clear=False)
        self.assertEqual(result, (EffectStart(0., True, 1), False))
        result = play(("OnShoot", 0., 2), ("", 0., -1), ("OnShoot", .5, 2))
        self.assertEqual(result, (EffectStart(0., False, 2, ((0., True), (.5, True))), False))

    def test_rejects_unproven_start_or_authored_repeat_limit(self):
        self.assertEqual(play(("", 0., -1), scripted=True), (EffectStart(0., False), True))
        self.assertEqual(play(("", 0., 1), ("", 0., -1), limit=1), (EffectStart(0., True, 1), True))

    def test_preserves_history_when_a_later_window_needs_a_different_count(self):
        self.assertEqual(play(("", 0., 1), ("", .5, -1)), (EffectStart(0., True, 1), True))
        self.assertEqual(play(("", 0., 1), ("", .5, 1), ("", .5, -1)),
                         (EffectStart(0., True, 1, ((0., True), (.5, True))), True))


if __name__ == "__main__":
    unittest.main()
