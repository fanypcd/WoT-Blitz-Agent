"""Only the audited static reader can omit explicit empty Scenario slots."""
from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

import export_tank_camouflage as paint
from attachment_preview_actions import attachment_actions
from attachment_scenario_trace import ScenarioSession
from camouflage_static_scenario import mounted_preview_scene


VERSION = b"11.22.0.30_7407179 release/11.22.0 WOTB_Win7_WGC"
ROOT = Path("Data")
PATH = ROOT / "3d/Tanks/Customization/prop.sc2.dvpl"


def entity(identity, *parts):
    table = {f"{i:04d}": part for i, part in enumerate(parts)}
    return {"##name": "Entity", "id": identity, "name": f"entity_{identity}",
            "components": {"count": len(table), **table}}


def source():
    empty = entity(10, {"comp.typename": "DecorItemComponent"}, {"comp.typename": "RenderComponent"},
                   {"comp.typename": "ScenarioComponent"})
    actor = entity(11, {"comp.typename": "ScenarioComponent", "scenario.scriptId": "1"})
    events = {"on": {"type": "ScenarioEventNode", "node": {"ScenarioEventNode.eventName": "Added"},
                     "connections": {}}}
    script = {"nodes": events, "variables": {}, "version": 0}
    registry = {"comp.typename": "ScenarioSingletonComponent", "ssc.names": {"1": "test"},
                "ssc.scripts": {"1": script}}
    return {"#sceneComponents": {"0000": registry, "count": 1}, "#hierarchy": [empty, actor]}


def read(scene, version=VERSION, path=PATH):
    with patch.object(paint, "scene_at", return_value=scene), patch.object(paint, "decoded", return_value=version):
        return mounted_preview_scene(ROOT, path)


class StaticScenarioTest(unittest.TestCase):
    def test_noop_is_local_to_the_mounted_copy(self):
        scene = source()
        before = deepcopy(scene)
        with self.assertRaises(KeyError):
            ScenarioSession(scene, ())
        preview, records = read(scene)
        self.assertEqual(records, [{"reason": "unboundScriptPlaceholder", "owner": 10, "component": "0002"}])
        self.assertEqual(scene, before)
        self.assertEqual(preview["#hierarchy"][0]["components"]["count"], 2)
        self.assertEqual(preview["#hierarchy"][1], before["#hierarchy"][1])
        self.assertEqual(set(ScenarioSession(preview, ()).bindings), {11})
        self.assertEqual(attachment_actions(scene, report_unsupported=True)[1], {""})
        self.assertEqual(attachment_actions(preview, report_unsupported=True)[1], set())

    def test_separate_unresolved_added_event_survives(self):
        scene = source()
        nodes = scene["#sceneComponents"]["0000"]["ssc.scripts"]["1"]["nodes"]
        nodes["on"]["connections"] = {"0": {"pinIn": "event", "pinOut": "exec", "target": "gate"}}
        nodes["gate"] = {"type": "ScenarioBranchNode", "node": {"defaults": {}}, "connections": {
            "0": {"pinIn": "condition", "pinOut": "result", "target": "random"}}}
        nodes["random"] = {"type": "ScenarioFunctionNode", "connections": {}, "node": {
            "scenarioFunctionNode.className": "Random", "scenarioFunctionNode.functionName": "Random",
            "defaults": {"n": {"any.type": "int64", "any.value": 3}}}}
        preview, records = read(scene)
        self.assertEqual(len(records), 1)
        self.assertEqual(attachment_actions(preview, report_unsupported=True)[1], {""})

    def test_explicit_unknown_and_noncanonical_bindings_do_not_get_repaired(self):
        for identity in (None, "", "0", "01", 0, 1, "2", "broken"):
            scene = source()
            scene["#hierarchy"][0]["components"]["0002"]["scenario.scriptId"] = identity
            self.assertEqual(read(scene), (scene, []))
        for version in (b"", VERSION.replace(b"WGC", b"Steam"), VERSION.replace(b"11.22", b"12.0")):
            scene = source()
            self.assertEqual(read(scene, version), (scene, []))
        self.assertEqual(read(scene, path=ROOT / "3d/Tanks/vehicle.sc2.dvpl"), (scene, []))

    def test_malformed_sibling_cannot_hide_behind_an_empty_slot(self):
        for change in ({"version": False}, {"variables": None}, {"nodes": {"init": {
                "type": "ScenarioEventNode", "node": {}, "connections": {}}}}):
            scene = source()
            scene["#sceneComponents"]["0000"]["ssc.scripts"]["1"].update(change)
            self.assertEqual(read(scene), (scene, []))
        for action in (True, 1.0):
            scene = source()
            parts = scene["#hierarchy"][0]["components"]
            parts.update({"count": 4, "0003": {"comp.typename": "ActionComponent", "ac.actionCount": 1,
                          "0000": {"act.type": action, "act.event": 1, "act.entityName": "*** Self ***"}}})
            self.assertEqual(read(scene), (scene, []))

    def test_conflicting_or_dynamic_scene_remains_unchanged(self):
        for condition in ("duplicate", "unknown", "writer", "count", "same-id", "unresolved",
                          "extra-field", "missing-script", "dynamic-script"):
            scene = source()
            owner, actor = scene["#hierarchy"]
            parts = owner["components"]
            registry = scene["#sceneComponents"]["0000"]
            script = registry["ssc.scripts"]["1"]
            if condition in ("duplicate", "unknown"):
                parts.update({"0003": {"comp.typename": "ScenarioComponent" if condition == "duplicate"
                                       else "DynamicComponent"}, "count": 4})
            elif condition == "writer":
                script["nodes"]["write"] = {"type": "ScenarioSetMemberNode", "node": {}}
            elif condition == "count":
                parts["count"] += 1
            elif condition == "same-id":
                actor["id"] = owner["id"]
            elif condition == "unresolved":
                actor["components"]["0000"]["scenario.scriptId"] = "9"
            elif condition == "extra-field":
                parts["0002"]["other"] = 0
            elif condition == "missing-script":
                del registry["ssc.scripts"]["1"]
            elif condition == "dynamic-script":
                script["nodes"]["change"] = {"type": "ScenarioFunctionNode", "node": {
                    "scenarioFunctionNode.className": "Entity", "scenarioFunctionNode.functionName": "SetScript"}}
            before = deepcopy(scene)
            self.assertEqual(read(scene), (before, []))
            self.assertEqual(scene, before)


if __name__ == "__main__":
    unittest.main()
