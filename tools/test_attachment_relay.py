"""Finite relay preview closure and the authored empty selection."""
from dataclasses import replace
import unittest

from attachment_preview_actions import apply_attachment_preview, attachment_actions
from attachment_relay import motion_relay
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
