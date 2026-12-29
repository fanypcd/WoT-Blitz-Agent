"""Single simultaneous one-way particle exchanges keep the original Added clock."""
from copy import deepcopy
import unittest

from test_attachment_particle_visibility import node, switch
from attachment_particle_exchange import particle_exchange
from attachment_particle_visibility import fixed_stretch_rate
from export_attachment_particles import EffectStart, _active_particle_entities
from export_tank_glb import entity_components

import numpy as np


def steady(name):
    return node(name, ParticleEffectComponent={"pe.emitters": [{}], "pe.inheritScale": False},
                ActionComponent={"0": {"act.event": 1, "act.type": 1, "act.entityName": "*** Self ***",
                                       "act.delay": 0., "act.delayVariation": 0., "act.stopAfterNRepeats": -1}})


class ExchangeTest(unittest.TestCase):
    def setUp(self):
        self.ray = steady("ray")
        self.mount = node("socket", self.ray, TransformComponent={})
        self.link = {"entityUid": "socket", "jointUid": "joint"}
        self.rest = node("rest", self.mount, MotionComponent={"motion.filepath": "path"},
                         SkeletonJointBindingComponent={"map": {"0": self.link}})
        self.opening = switch(self.rest)
        entity_components(self.opening)["StateSwitcherComponent"]["ssc.activeState"] = -1
        self.actor = node("display", RenderComponent={}, MotionComponent={})
        self.burst = node("burst", ParticleEffectComponent={"pe.emitters": [{}]})
        self.loop = steady("loop")
        self.group = node("display", self.burst, self.actor, self.loop)
        self.closing = switch(self.group)
        self.scene = node("scene", self.opening, self.closing)
        self.switches = [(self.closing, [(0., 0), (1.25, -1)]), (self.opening, [(0., -1), (1.25, 0)])]
        self.starts = {id(self.ray): EffectStart(0., False), id(self.loop): EffectStart(0., False),
                       id(self.burst): EffectStart(.25, True, 1)}
        self.motion = {id(self.rest): [], id(self.actor): [{"at": 0., "repeats": 1}]}
        self.stats = {"attachmentSkins": [
            {"sourceEntity": id(self.rest), "node": 1, "motion": "path", "joints": {"joint": 0}},
            {"sourceEntity": id(self.actor), "node": 3}]}
        self.nodes = [{}, {"children": [0], "extras": {"wotbAttachmentVisibility": [[0., False], [1.25, True]]}},
                      {"children": [1]}, {}, {"children": [3], "extras": {
                          "wotbAttachmentVisibility": [[0., True], [1.25, False]]}}, {"children": [4]}]

    def bind(self):
        return particle_exchange(self.scene, self.switches, self.starts, self.motion, self.stats, self.nodes, [2, 5])

    def test_both_branches_share_time_origin_and_match_skin_identity(self):
        result = self.bind()
        self.assertEqual(result, ((id(self.rest), 1), (id(self.group), 4)))

        def collect(pair):
            rows = _active_particle_entities(self.scene, preview_starts=self.starts, branch_nodes=dict(result),
                                             opening_branch=pair)
            return [(e["name"], cue.delay, branch) for e, _, _, _, cue, branch in rows]

        closed = [("burst", .25, 4), ("loop", 0., 4)]
        self.assertEqual(collect(None), closed)
        self.assertEqual(collect((id(self.rest), 4)), closed)
        self.assertEqual(collect(result[0]), [("ray", 0., 1), *closed])

    def test_reentry_mismatched_time_or_inferred_delay_are_not_inputs(self):
        for exchange in ([(0., -1), (1.25, 0), (2., -1)], [(0., -1), (1.26, 0)], [(0., -1)]):
            self.switches[1] = self.opening, exchange
            self.assertIsNone(self.bind())
        self.switches[1] = self.opening, [(0., -1), (1.25, 0)]
        self.starts[id(self.ray)] = EffectStart(1.25, False)
        self.assertIsNone(self.bind())

    def test_check_every_descendant_and_source_action(self):
        self.group["#hierarchy"].append(node("unknown"))
        self.assertIsNone(self.bind())
        self.group["#hierarchy"].pop()
        self.mount["#hierarchy"].append(steady("other"))
        self.assertIsNone(self.bind())
        self.mount["#hierarchy"].pop()
        self.rest["#hierarchy"].append(steady("inactive"))
        self.assertIsNone(self.bind())
        self.rest["#hierarchy"].pop()
        entity_components(self.ray)["ActionComponent"]["0"]["act.event"] = 2
        self.assertIsNone(self.bind())

    def test_reject_transform_wrong_uid_shared_skin_and_wrong_visibility(self):
        self.nodes[2]["translation"] = [1., 0., 0.]
        self.assertIsNone(self.bind())
        del self.nodes[2]["translation"]
        self.link["jointUid"] = "foreign"
        self.assertIsNone(self.bind())
        self.link["jointUid"] = "joint"
        self.stats["attachmentSkins"].append(deepcopy(self.stats["attachmentSkins"][0]))
        self.assertIsNone(self.bind())
        self.stats["attachmentSkins"].pop()
        self.nodes[1]["extras"]["wotbAttachmentVisibility"][0][1] = True
        self.assertIsNone(self.bind())

    def test_hidden_pose_only_valid_for_the_resolved_opening_owner(self):
        layer = {"layerType": "particles", "inheritPosition": True, "inheritChangesRotation": True,
                 "inheritChangesScale": False, "particleOrientation": 0, "isLong": True,
                 "startTime": 0., "endTime": 10.}
        args = (self.scene, layer, entity_components(self.ray)["ParticleEffectComponent"],
                {"stretchVelocity": [1., 0.], "duration": 10., "speed": .001}, np.eye(4), lambda _: np.eye(4),
                (0, np.eye(4)), {id(self.rest): {"joint": 0}}, self.motion)
        self.assertFalse(fixed_stretch_rate(*args))
        self.assertFalse(fixed_stretch_rate(*args, opening_owner=id(self.actor)))
        self.assertTrue(fixed_stretch_rate(*args, opening_owner=id(self.rest)))
        self.motion[id(self.rest)] = [{"at": 0., "repeats": 1}]
        self.assertFalse(fixed_stretch_rate(*args, opening_owner=id(self.rest)))
        self.assertIsNone(self.bind())


if __name__ == "__main__":
    unittest.main()
