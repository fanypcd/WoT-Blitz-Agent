"""Recognize empty WGC Scenario slots only while loading mounted paint assets.

WGC 11.22.0.30 RVAs: the component starts with id/reference zero
(0x9e7a5f, 0x9e7a69). Deserialize uses an empty default for a missing key
(0xa0ff56, 0x5c6e7e) and skips both id conversion and script binding
(0xa0ffcd -> 0xa10348). The writer omits nonpositive ids (0xa27fe1).
The script visitor skips null references (0x9b1720). This does not prove
anything about an arbitrary trace, explicit malformed id or runtime edit.
"""

from copy import deepcopy
import re

_CLIENT = "11.22.0.30_7407179 release/11.22.0 WOTB_Win7_WGC"
_STATIC = {"DecorItemComponent", "LodComponent", "RenderComponent", "SkeletonComponent",
           "TransformComponent", "MotionComponent", "SkeletonJointBindingComponent",
           "StateSwitcherComponent", "ScenarioComponent", "ActionComponent", "ParticleEffectComponent"}
_FUNCTIONS = {("Entity", "ActivateState"), ("Entity", "FindChildByName"), ("Entity", "StartAnimation"),
              ("Random", "Random"), ("int64", "==")}


def _require(condition):
    if not condition:
        raise ValueError("unverified static Scenario component")


def _slots(archive, count_key="count"):
    count = archive[count_key]
    _require(type(count) is int and 0 <= count <= 10000)
    return {f"{i:04d}" for i in range(count)}


def _catalog(scene):
    components = scene["#sceneComponents"]
    _require(_slots(components) == {"0000"} and len(components) == 2)
    table = components["0000"]
    scripts = table["ssc.scripts"]
    _require(table["comp.typename"] == "ScenarioSingletonComponent" and scripts
             and scripts.keys() == table["ssc.names"].keys())
    for key, script in scripts.items():
        _require(re.fullmatch("[1-9][0-9]*", key) and int(key) <= 0x7fffffff
                 and type(script["version"]) is int and script["version"] == 0 and script["variables"] == {}
                 and isinstance(script["nodes"], dict) and script["nodes"])
        for row in script["nodes"].values():
            kind, node = row["type"], row["node"]
            _require(isinstance(node, dict) and isinstance(row["connections"], dict))
            for link in row["connections"].values():
                _require(link["target"] in script["nodes"] and all(
                    isinstance(link[k], str) and link[k] for k in ("pinIn", "pinOut")))
            if kind == "ScenarioEventNode":
                name = node["ScenarioEventNode.eventName"]
                _require(name in ("Added", "Custom", "Alarm Clock", "State Activated", "Motion Fragment Stop"))
                if name == "Custom":
                    event = node["defaults"]["Event Name"]
                    _require(event["any.type"] == "String" and isinstance(event["any.value"], str)
                             and event["any.value"])
            elif kind == "ScenarioFunctionNode":
                _require((node["scenarioFunctionNode.className"], node["scenarioFunctionNode.functionName"])
                         in _FUNCTIONS)
            elif kind == "ScenarioGetMemberNode":
                _require(node["scenarioGetMemberNode.className"] == "Entity"
                         and node["scenarioGetMemberNode.fieldName"] in ("parent", "stateSwitcherVisibility"))
            else:
                _require(kind in ("ScenarioBranchNode", "ScenarioSceneInfoNode",
                                  "ScenarioSetAlarmClockNode"))
    return scripts


def _empty_slots(scene):
    scripts = _catalog(scene)
    queue = list(scene["#hierarchy"])
    seen, empty = set(), []
    bound = False
    for entity in queue:
        owner = entity["id"]
        _require(entity["##name"] == "Entity" and type(owner) is int and owner not in seen)
        seen.add(owner)
        children = entity.get("#hierarchy", [])
        _require(isinstance(children, list))
        queue.extend(children)
        parts = entity["components"]
        slots = _slots(parts)
        _require(parts.keys() == slots | {"count"})
        kinds = {parts[k]["comp.typename"] for k in slots}
        _require(kinds <= _STATIC and len(kinds) == len(slots))
        for k in slots:
            part = parts[k]
            if part["comp.typename"] == "ActionComponent":
                rows = _slots(part, "ac.actionCount")
                _require(part.keys() == rows | {"ac.actionCount", "comp.typename"}
                         and all(type(part[i]["act.type"]) is int and part[i]["act.type"] in (1, 4) for i in rows))
            elif part["comp.typename"] == "ScenarioComponent":
                if part == {"comp.typename": "ScenarioComponent"}:
                    _require({"DecorItemComponent", "RenderComponent"} <= kinds
                             and not kinds.intersection(("MotionComponent", "StateSwitcherComponent")))
                    empty.append((owner, k, parts))
                else:
                    _require(part.keys() == {"comp.typename", "scenario.scriptId"}
                             and part["scenario.scriptId"] in scripts)
                    bound = True
    _require(bound)
    return empty


def mounted_preview_scene(root, path):
    """Keep the decoded tree intact. Only project absent bindings out of a private copy."""
    from export_tank_camouflage import decoded, scene_at

    scene = scene_at(path)
    try:
        if (not path.name.endswith(".sc2.dvpl")
                or path.resolve().parent != root.resolve() / "3d/Tanks/Customization"):
            return scene, []
        slots = _empty_slots(scene)
        if not slots or decoded(root, "version.txt").decode().strip() != _CLIENT:
            return scene, []
        memo = {}
        preview = deepcopy(scene, memo)
        records = []
        for owner, slot, parts in slots:
            copy = memo[id(parts)]
            del copy[slot]
            copy["count"] -= 1
            records.append({"owner": owner, "component": slot, "reason": "unboundScriptPlaceholder"})
        return preview, records
    except (AttributeError, KeyError, OSError, RecursionError, TypeError, ValueError):
        return scene, []
