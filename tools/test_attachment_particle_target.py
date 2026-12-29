"""Isolated no-op evidence must not discard another failure with the same pending key."""
from copy import deepcopy
from dataclasses import replace
import unittest

from test_attachment_particle_visibility import node
from attachment_particle_target import ignored_added_particle
from attachment_preview_actions import attachment_actions, apply_attachment_preview


def entity(key, name, *children, **parts):
    obj = node(name, *children, **parts)
    obj.update({"##name": "Entity", "id": key})
    obj["components"]["count"] = len(parts)
    return obj


def fixture():
    row = {"act.event": 1, "act.type": 1, "act.entityName": "Absent", "act.delay": 0.,
           "act.delayVariation": 0., "act.stopAfterNRepeats": -1, "act.stopWhenEmpty": False,
           "act.userEventId": "", "act.eventToTrigger": ""}
    live = entity(3, "dust", ParticleEffectComponent={})
    table = {"ac.actionCount": 2, "0000": row, "0001": {**row, "act.entityName": "dust", "act.event": 2, "act.userEventId": "OnShoot"}}
    owner = entity(2, "part", live, ActionComponent=table)
    root = entity(1, "root", owner)
    return {"#hierarchy": [root], "#sceneComponents": {"count": 0}}, owner, row


def ignored(scene):
    return ignored_added_particle(scene, *attachment_actions(scene, report_unsupported=True))


class MissingTargetTest(unittest.TestCase):
    def test_only_the_absent_self_owned_request_is_ignored(self):
        scene, owner, _ = fixture()
        original = deepcopy(scene)
        actions, pending = attachment_actions(scene, report_unsupported=True)
        self.assertEqual(ignored_added_particle(scene, actions, pending), {
            "owner": 2, "key": "0000", "kind": 1, "event": "Added",
            "target": "Absent", "reason": "missingParticleTarget"})
        self.assertEqual(scene, original)
        self.assertEqual(pending, {""})
        self.assertEqual(len(actions), 2)
        starts, partial = apply_attachment_preview(scene, actions, ("OnShoot",))
        self.assertFalse(partial)
        self.assertEqual(starts[id(owner["#hierarchy"][0])].delay, 0.)

    def test_other_failure_or_changed_commands_survive_the_same_pending_key(self):
        scene, owner, _ = fixture()
        actions, pending = attachment_actions(scene, report_unsupported=True)
        altered = [replace(a, delay=.1) if not a.ambiguous else a for a in actions]
        self.assertIsNone(ignored_added_particle(scene, altered, pending))
        table = owner["components"]["ActionComponent"]
        for change in ({"act.type": 6, "act.entityName": "noClip"}, {"act.type": 99}, {"act.delayVariation": .1}):
            table["0002"] = {**table["0001"], "act.event": 1, "act.userEventId": "", **change}
            table["ac.actionCount"] = 3
            self.assertEqual(attachment_actions(scene, report_unsupported=True)[1], {""})
            self.assertIsNone(ignored(scene))

    def test_reject_delays_paths_known_targets_and_root_context(self):
        for change in ({"act.delay": .01}, {"act.delayVariation": .05}, {"act.entityName": "other->dust"},
                       {"act.entityName": "../root"}, {"act.entityName": "root"}, {"act.entityName": "dust"},
                       {"act.entityName": "part"}, {"act.entityName": "*"}, {"act.entityName": "DUST"},
                       {"act.event": 2, "act.userEventId": "OnShoot"}):
            scene, _, row = fixture()
            row.update(change)
            self.assertIsNone(ignored(scene), change)
        scene, owner, _ = fixture()
        scene["#hierarchy"] = [owner]
        self.assertIsNone(ignored(scene))

    def test_reject_incomplete_ambiguous_or_dynamic_scene(self):
        for extra in (entity(4, "Absent"), entity(4, "dust"), entity(2, "other"),
                      entity(4, "scripted", ScenarioComponent={}), entity(4, "dynamic", UnknownComponent={})):
            scene, owner, _ = fixture()
            owner["#hierarchy"].append(extra)
            self.assertIsNone(ignored(scene))
        scene, _, _ = fixture()
        scene["#sceneComponents"].update({"0": {"ssc.scripts": {"1": {"nodes": {}}}}, "count": 1})
        self.assertIsNone(ignored(scene))


if __name__ == "__main__":
    unittest.main()
