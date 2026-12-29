"""Only a one-way visible branch with a proven skin can own its retiring particles."""
import unittest

import numpy as np

import export_tank_attachments  # Initialize the exporter tool paths.
from attachment_particle_visibility import fixed_stretch_rate, retiring_branch, static_preview
from export_attachment_particles import EffectStart, _active_particle_entities


def node(name, *children, **components):
    return {"name": name, "#hierarchy": list(children),
            "components": {k: {"comp.typename": k, **v} for k, v in components.items()}}


def switch(child):
    return node("switch", child, StateSwitcherComponent={
        "ssc.statesCount": 1, "ssc.state0": child["name"], "ssc.activeState": 0})


class RetiringBranchTest(unittest.TestCase):
    def setUp(self):
        self.dust = node("dust", ParticleEffectComponent={})
        self.spark = node("spark", ParticleEffectComponent={})
        self.child = node("skin", self.dust, self.spark)
        self.parent = switch(self.child)
        self.timeline = [(0., 0), (2.5, -1)]
        self.starts = {id(self.dust): EffectStart(.1, True, 1), id(self.spark): EffectStart(.4, True, 1)}
        self.records = [{"sourceEntity": id(self.child), "node": 0}]
        self.nodes = [{"extras": {"wotbAttachmentVisibility": [[0., True], [2.5, False]]}}, {"children": [0]}]

    def bind(self):
        return retiring_branch(self.parent, self.timeline, self.starts, {"attachmentSkins": self.records}, self.nodes)

    def test_every_emitter_belongs_to_the_existing_visibility_node(self):
        binding = self.bind()
        self.assertEqual(binding, (id(self.child), 0))
        scene = node("scene", self.parent)
        rows = _active_particle_entities(scene, None, preview_starts=self.starts, branch_nodes=dict([binding]))
        self.assertEqual([(e["name"], cue.delay, branch) for e, _, _, _, cue, branch in rows],
                         [("dust", .1, 0), ("spark", .4, 0)])

    def test_never_promote_hidden_start_reentry_or_non_terminal_timeline(self):
        for self.timeline in ([(0., -1), (2.5, 0)], [(0., 0), (2.5, -1), (5., 0)],
                              [(0., 0), (0., -1)], [(0., 0), (2.5, 1)], [(0., 0), (float("inf"), -1)]):
            self.assertIsNone(self.bind())

    def test_missing_ambiguous_or_mismatched_skin_rejected(self):
        record, = self.records
        for self.records in ([], [record, record], [{**record, "sourceEntity": 99}], [{**record, "node": 3}],
                             [record, {**record, "sourceEntity": 99}]):
            self.assertIsNone(self.bind())
        self.records = [record]
        self.nodes[0]["extras"]["wotbAttachmentVisibility"][1][0] = 3.
        self.assertIsNone(self.bind())

    def test_reject_double_transforms_and_wrong_exported_parent(self):
        for entity in (self.parent, self.child):
            entity["components"]["t"] = {"comp.typename": "TransformComponent", "tc.localTranslation": [0., 1., 2.]}
            self.assertIsNone(self.bind())
            del entity["components"]["t"]
        for n in self.nodes:
            n["scale"] = [1., 1., 2.]
            self.assertIsNone(self.bind())
            del n["scale"]
        self.nodes[1]["children"].append(3)
        self.assertIsNone(self.bind())

    def test_check_all_children_clocks_and_reject_extra_topology(self):
        for cue in (None, EffectStart(2.5, True, 1), EffectStart(.2, False),
                    EffectStart(.2, True, 1, ((.2, True), (.4, False)))):
            self.starts[id(self.spark)] = cue
            self.assertIsNone(self.bind())
        self.starts[id(self.spark)] = EffectStart(.1, True, 1)
        self.spark["#hierarchy"].append(node("unexpected"))
        self.assertIsNone(self.bind())
        self.spark["#hierarchy"].clear()
        self.parent["#hierarchy"].append(node("sibling"))
        self.assertIsNone(self.bind())


class FixedSocketTest(unittest.TestCase):
    def setUp(self):
        effect = node("ray", ParticleEffectComponent={"pe.inheritScale": False})
        self.effect = effect["components"]["ParticleEffectComponent"]
        socket = node("mount", effect)
        self.links = {"0": {"entityUid": "mount", "jointUid": "joint"}}
        self.owner = node("rest", socket, SkeletonJointBindingComponent={"map": self.links})
        self.parent = switch(self.owner)
        self.scene = node("scene", self.parent)
        self.schedules = {id(self.owner): []}
        self.layer = {"layerType": "particles", "inheritPosition": True, "inheritChangesRotation": True,
                      "inheritChangesScale": False, "particleOrientation": 0, "isLong": True,
                      "startTime": 0., "endTime": 10.}
        self.entry = {"stretchVelocity": [1., 0.], "duration": 10., "speed": .0001}
        self.binding = (3, np.eye(4))
        self.joints = {id(self.owner): {"joint": 3}}
        self.matrix = np.eye(4)

    def accepts(self):
        return fixed_stretch_rate(self.scene, self.layer, self.effect, self.entry, self.matrix,
                                  lambda _: np.eye(4), self.binding, self.joints, self.schedules)

    def test_static_preview_requires_explicit_schedules_for_all_owners(self):
        actor = node("joint", MotionComponent={})
        sibling = node("second", MotionComponent={})
        scene = node("scene", switch(actor), sibling)
        schedules = {id(actor): [], id(sibling): []}
        self.assertTrue(static_preview(scene, schedules))
        for other in ({}, {id(actor): []}, {**schedules, id(sibling): None},
                      {**schedules, id(actor): [{"at": 3., "repeats": 1}]}, {**schedules, 0: []}):
            self.assertFalse(static_preview(scene, other))
        actor["components"]["second"] = dict(actor["components"]["MotionComponent"])
        self.assertFalse(static_preview(scene, schedules))

    def test_unplayed_pose_only_keeps_velocity(self):
        self.assertTrue(self.accepts())
        self.assertEqual(self.entry["speed"], .0001)
        for schedule in (None, [{"at": 0., "repeats": 1}], [{"at": 3., "repeats": -1}]):
            self.schedules[id(self.owner)] = schedule
            self.assertFalse(self.accepts())

    def test_reject_missing_foreign_and_ambiguous_socket(self):
        for self.binding in (None, (4, np.eye(4))):
            self.assertFalse(self.accepts())
        self.binding = (3, np.eye(4))
        self.joints[9] = {"other": 3}
        self.assertFalse(self.accepts())
        del self.joints[9]
        self.links["1"] = dict(self.links["0"])
        self.assertFalse(self.accepts())
        self.links.clear()
        self.assertFalse(self.accepts())

    def test_pose_visibility_and_layer_evidence_are_required(self):
        self.matrix[0, 3] = .01
        self.assertFalse(self.accepts())
        self.matrix[0, 3] = 0.
        self.parent["components"]["StateSwitcherComponent"]["ssc.activeState"] = -1
        self.assertFalse(self.accepts())
        self.parent["components"]["StateSwitcherComponent"]["ssc.activeState"] = 0
        original = self.layer
        for change in ({"isLong": False}, {"forces": [{}]}, {"endTime": 8.}, {"inheritChangesRotation": False}):
            self.layer = {**original, **change}
            self.assertFalse(self.accepts())


if __name__ == "__main__":
    unittest.main()
