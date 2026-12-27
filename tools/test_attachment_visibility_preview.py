"""Source and final GLB guards for isolated visibility previews."""
from copy import deepcopy
import unittest

from test_attachment_action_queue import target
from attachment_scenario_trace import ScenarioSession
from attachment_visibility_preview import _branch
from export_tank_glb import entity_components


def graph():
    def actor(key):
        return {**target(f"actor-{key}"), "id": key}

    def switch(key, active, children):
        component = {"comp.typename": "StateSwitcherComponent", "ssc.activeState": active,
                     "ssc.statesCount": len(children)}
        component.update({f"ssc.state{i}": child["name"] for i, child in enumerate(children)})
        return {"id": key, "name": str(key), "components": {"0": component}, "#hierarchy": children}

    root = {"id": 0, "name": "root", "#hierarchy": [switch(1, 0, [actor(2), actor(3)]), switch(4, -1, [actor(5)])]}
    host = ScenarioSession({"#hierarchy": [root], "#sceneComponents": {}}, [])
    initial = [(8, 1, 0), (8, 4, -1), (6, 2, -1)]
    commands = [(8, 1, 1), (8, 4, 0), (6, 3, 1), (6, 5, 1), (7, 2, 0),
                (13, 5, [0., .1, 0.]), (14, 5, [.5, .1, .7])]
    final = [dict(owner=5, at=.75, commands=[(8, 4, -1)]), dict(owner=3, at=1., commands=initial.copy())]
    times = {2: 2., 3: 1., 5: .75}
    clocks = {i: {"duration": duration, "playbackRate": 1., "rewindOnFinish": False}
              for i, duration in times.items()}
    return host, initial, commands, final, times, {}, clocks


class VisibilityPreviewTest(unittest.TestCase):
    def test_conflicting_starts_and_incomplete_return_do_not_replace_direct_preview(self):
        for change in ("added", "duplicate", "fade", "time", "finish", "extra"):
            with self.subTest(change=change):
                args = graph()
                _, initial, commands, final, *_ = args
                if change == "added":
                    initial[0] = (8, 1, 1)
                elif change == "duplicate":
                    commands.append((8, 1, 0))
                elif change == "fade":
                    commands.pop()
                elif change == "time":
                    final[0]["at"] = 1.
                elif change == "finish":
                    final[1]["commands"].pop()
                else:
                    final.append(final[-1])
                with self.assertRaises(ValueError):
                    _branch(*args)

    def test_timeline_is_committed_only_after_matching_added(self):
        args = graph()
        host = args[0]
        plan = _branch(*args)
        motions, timelines, fades = {}, {}, {}
        self.assertFalse(plan.bind(host.scene, {}, motions, timelines, fades))
        primary = entity_components(host.owners[1])["StateSwitcherComponent"]
        self.assertEqual(primary["ssc.activeState"], 0)
        motions[id(host.owners[2])] = [{"at": 0., "repeats": -1}]
        self.assertTrue(plan.bind(host.scene, {}, motions, timelines, fades))
        self.assertEqual(timelines[id(primary)], [(0., 1), (1., 0)])
        self.assertEqual(plan.switches[4], [(0., 0), (.75, -1)])
        self.assertEqual([row[1] for row in fades[id(host.owners[5])]], [13, 14])
        self.assertEqual(motions[id(host.owners[2])], [{"at": 0., "repeats": 0}, {"at": 1., "repeats": -1}])

    def test_recheck_branch_ownership_clip_name_and_material_batches(self):
        args = graph()
        host = args[0]
        plan = _branch(*args)
        nodes = [{"name": e["name"], "children": [child["id"] for child in e.get("#hierarchy", [])]}
                 for i, e in sorted(host.owners.items())]
        records, clips, schedules = [], [], {}
        for i in (2, 3, 5):
            nodes[i].update(skin=i, extras={"wotbAttachmentVisibility": [[0., i != 2], [.75 if i == 5 else 1., i == 2]]})
            records.append({"sourceEntity": id(host.owners[i]), "skin": i, "node": i, "joints": {"joint": i}})
            binding = {"schema": 2, "skins": [i], "owners": 1, "unboundOwners": 0}
            clips.append({"name": str(i), "channels": [{"target": {"node": i}}],
                          "extras": {"wotbMotionBinding": binding, "wotbMotionClock": plan.clocks[i]}})
            schedules[str(i)] = plan.motions[i]
        nodes[5]["extras"]["wotbMaterialFade"] = {"schema": 1, "cues": plan.fades[5]}
        def check():
            return plan.exported(host.scene, records, clips, nodes, [0], {"wotbAttachmentMotion": schedules})
        self.assertTrue(check())
        for mutate in (lambda: nodes[2]["extras"].clear(),
                       lambda: nodes[5]["extras"].pop("wotbMaterialFade"),
                       lambda: clips[0].update(name="5"),
                       lambda: clips[0]["channels"].clear(),
                       lambda: records[0].update(skin=5),
                       lambda: nodes[4]["children"].clear()):
            saved = deepcopy((nodes, clips, records))
            mutate()
            self.assertFalse(check())
            nodes, clips, records = saved


if __name__ == "__main__":
    unittest.main()
