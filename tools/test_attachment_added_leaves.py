"""An Added start may select one of several otherwise unobservable particle leaves."""
from copy import deepcopy
from dataclasses import replace
import unittest

from test_attachment_particle_target import entity
from attachment_particle_target import ignored_added_particle, resolve_added_leaves
from attachment_preview_actions import attachment_actions, apply_attachment_preview


def start(name, delay=2.):
    return {"act.event": 1, "act.type": 1, "act.entityName": name, "act.delay": delay,
            "act.delayVariation": 0., "act.stateActivated": -1, "act.stopAfterNRepeats": 1,
            "act.stopWhenEmpty": False, "act.userEventId": "", "act.eventToTrigger": ""}


def leaf(key, name, emitter):
    return entity(key, name, TransformComponent={"tc.localTranslation": [1., 2., 3.]},
                  ParticleEffectComponent={"pe.emitters": [{"emitter.data": [
                      {"emitter.id": emitter, "emitter.quality": "Default"}]}]})


def example():
    data = [{"##name": "ParticleEmitterNode", "#id": {"$bytes": "0700000000000000"}, "layers": [{}]},
            {"##name": "ParticleEmitterNode", "#id": 8, "clone": True, "reference.id": 7},
            {"##name": "ParticleEmitterNode", "#id": 9, "clone": True, "reference.id": 8}]
    table = {"ac.actionCount": 4, "0000": start("fog"), "0001": start("left", 3.),
             "0002": start("other", 4.), "0003": start("right", 5.)}
    owner = entity(2, "fixture", leaf(11, "fog", 9), leaf(3, "other", 7),
                   leaf(5, "fog", 7), leaf(8, "fog", 8), ActionComponent=table)
    return {"#hierarchy": [entity(1, "root", owner)], "#dataNodes": data, "#sceneComponents": {"count": 0}}, owner


def resolve(scene):
    return resolve_added_leaves(scene, *attachment_actions(scene, report_unsupported=True))


class EquivalentLeafTest(unittest.TestCase):
    def test_single_dispatch_keeps_every_candidate_controlled(self):
        scene, owner = example()
        original = deepcopy(scene)
        actions, pending = attachment_actions(scene, report_unsupported=True)
        self.assertEqual(pending, {""})
        self.assertIsNone(ignored_added_particle(scene, actions, pending))
        resolved, proof = resolve_added_leaves(scene, actions, pending)
        self.assertEqual(proof, {"schema": 1, "owner": 2, "starts": [
            {"key": "0000", "target": "fog", "delay": 2., "candidates": [11, 5, 8], "selected": 11},
            {"key": "0001", "target": "left", "delay": 3., "candidates": [], "selected": None},
            {"key": "0003", "target": "right", "delay": 5., "candidates": [], "selected": None}]})
        starts, partial = apply_attachment_preview(scene, resolved, ())
        self.assertFalse(partial)
        result = [starts[id(obj)] for obj in owner["#hierarchy"]]
        self.assertEqual([(r.delay, r.repeats) if r else None for r in result], [(2., 1), (4., 1), None, None])
        self.assertEqual(scene, original)
        self.assertEqual(pending, {""})
        self.assertTrue(actions[0].ambiguous)

    def test_multiple_disjoint_groups_need_no_absent_target_or_specific_order(self):
        scene, owner = example()
        table = owner["components"]["ActionComponent"]
        del table["0001"], table["0003"]
        table["ac.actionCount"] = 2
        owner["#hierarchy"].insert(0, leaf(20, "other", 7))
        actions, proof = resolve(scene)
        self.assertEqual([s["selected"] for s in proof["starts"]], [11, 20])
        starts, partial = apply_attachment_preview(scene, actions, ())
        self.assertFalse(partial)
        self.assertEqual([n["id"] for n in owner["#hierarchy"] if starts[id(n)]], [20, 11])

    def test_reject_overrides_different_poses_and_invalid_clones(self):
        for change in (
            lambda refs, obj: refs[-1].update(extra=True),
            lambda refs, obj: refs[-1].update({"reference.id": 9}),
            lambda refs, obj: refs[-1].update({"reference.id": 99}),
            lambda refs, obj: refs.append(deepcopy(refs[0])),
            lambda refs, obj: refs[-1].update({"##name": "Other"}),
            lambda refs, obj: refs[0].update(layers=[]),
            lambda refs, obj: refs[-1].update({"##name": "ParticleEmitterNode", "clone": False}),
            lambda refs, obj: obj.update(flags=3),
            lambda refs, obj: obj["components"]["TransformComponent"].update(scale=2.),
            lambda refs, obj: obj["components"]["ParticleEffectComponent"].update(extra=7),
            lambda refs, obj: obj["#hierarchy"].append(entity(66, "extra")),
        ):
            scene, owner = example()
            change(scene["#dataNodes"], owner["#hierarchy"][0])
            self.assertIsNone(resolve(scene)[1], change)

    def test_reject_observers_shadowing_and_other_unsupported_actions(self):
        for extra in (entity(17, "left"), entity(17, "RIGHT"), entity(17, "fog"),
                      entity(17, "script", ScenarioComponent={}), entity(17, "late", SlotComponent={}),
                      entity(11, "other_id"), entity(17, "observer", ActionComponent={
                          "ac.actionCount": 1, "0000": start("missing")})):
            scene, owner = example()
            scene["#hierarchy"][0]["#hierarchy"].append(extra)
            self.assertIsNone(resolve(scene)[1], extra)
        for change in ({"act.entityName": "fog"}, {"act.entityName": "missing->leaf"},
                       {"act.entityName": "fixture"}, {"act.entityName": "root"}, {"act.stopWhenEmpty": True},
                       {"act.type": 7}, {"act.event": 2}, {"act.delayVariation": .1}, {"act.stopAfterNRepeats": 2},
                       {"act.delay": 0}, {"act.delay": float("nan")}, {"act.type": 6}):
            scene, owner = example()
            owner["components"]["ActionComponent"]["0001"].update(change)
            self.assertIsNone(resolve(scene)[1], change)
        scene, owner = example()
        table = owner["components"]["ActionComponent"]
        table["0004"] = start("*** Self ***")
        table["ac.actionCount"] += 1
        self.assertIsNone(resolve(scene)[1])

    def test_reject_incomplete_inventory_or_changed_queue(self):
        scene, owner = example()
        actions, pending = attachment_actions(scene, report_unsupported=True)
        self.assertIsNone(resolve_added_leaves(scene, actions, {"", "Custom"})[1])
        for i in range(len(actions)):
            changed = list(actions)
            changed[i] = replace(changed[i], delay=12.)
            self.assertIsNone(resolve_added_leaves(scene, changed, pending)[1])
        self.assertIsNone(resolve_added_leaves(scene, actions[:-1], pending)[1])
        owner["components"]["count"] += 1
        self.assertIsNone(resolve(scene)[1])


if __name__ == "__main__":
    unittest.main()
