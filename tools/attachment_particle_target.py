"""Prove missing and equivalent particle targets in isolated Added previews."""
from copy import deepcopy
from dataclasses import replace
import json
import re

from attachment_preview_actions import Action, attachment_actions
from export_tank_camouflage import visit
from export_tank_glb import entity_components, ka_id, nested


# A closed tree: neither scripts nor components that can add/reparent entities.
_COMPONENTS = {"ActionComponent", "TransformComponent", "LodComponent", "RenderComponent",
               "MotionComponent", "SkeletonComponent", "SkeletonJointBindingComponent", "ParticleEffectComponent"}


def _absent(scene, actions):
    missing, = [a for a in actions if a.ambiguous]
    if (missing.kind != 1 or missing.event or missing.targets or missing.delay != 0 or missing.repeats != -1
            or missing.start_owner or missing.finish_owner or missing.activation or missing.relay):
        return None
    if scene["#sceneComponents"] != {"count": 0} or len(nested(scene)) != 1 or len(scene["#hierarchy"]) != 1:
        return None
    names, ids, candidates = set(), set(), []
    for entity, parts, _ in visit(scene):
        name, key = entity["name"], entity["id"]
        if (entity["##name"] != "Entity" or not name or name.casefold() in names
                or type(key) is not int or key in ids or parts.keys() - _COMPONENTS
                or len(parts) != entity["components"]["count"] or len(entity["components"]) != len(parts) + 1
                or len(nested(entity)) != len(entity.get("#hierarchy", ()))):
            return None
        names.add(name.casefold())
        ids.add(key)
        if "ActionComponent" not in parts:
            continue
        table = parts["ActionComponent"]
        rows = [(k, row) for k, row in table.items() if isinstance(row, dict)]
        if len(rows) != table["ac.actionCount"]:
            return None
        for slot, row in rows:
            # Only plain starts are admitted. Unsupported actions sharing
            # the Added pending key cannot be dismissed by this proof.
            if (type(row["act.type"]) is not int or row["act.type"] not in (1, 6)
                    or type(row["act.event"]) is not int or row["act.event"] not in (1, 2)):
                return None
            if id(entity) == missing.owner and row["act.type"] == row["act.event"] == 1:
                candidates.append((entity, slot, row))

    (owner, slot, row), = candidates
    target = row["act.entityName"]
    # WGC 11.22.0.30, 0x77faa0: self, immediate parent, children and relative
    # path. A root's parent can be supplied by the host. Exclude all path
    # operators and require a missing literal throughout this complete tree.
    # 0x77b490..0x77b497 exits on null before changing any particle state.
    if (owner is nested(scene)[0] or not re.fullmatch(r"[0-9]{4}", slot)
            or not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", target)
            or target.casefold() in names or type(row["act.delay"]) not in (float, int)
            or type(row["act.delayVariation"]) not in (float, int)
            or row["act.delay"] != 0 or row["act.delayVariation"] != 0
            or row["act.stopAfterNRepeats"] != -1 or row["act.stopWhenEmpty"] is not False
            or row["act.userEventId"] or row["act.eventToTrigger"]):
        return None

    # The pending set coalesces failures. Remove exactly this record in a
    # probe and require identical remaining commands in their original order.
    memo = {}
    probe = deepcopy(scene, memo)
    table = entity_components(memo[id(owner)])["ActionComponent"]
    del table[slot]
    table["ac.actionCount"] -= 1
    remaining, errors = attachment_actions(probe, report_unsupported=True)
    expected = [replace(a, owner=id(memo[a.owner]), targets=tuple(memo[id(t)] for t in a.targets))
                for a in actions if a is not missing]
    if errors or remaining != expected:
        return None
    return {"owner": owner["id"], "key": slot, "kind": 1, "event": "Added",
            "target": target, "reason": "missingParticleTarget"}


def ignored_added_particle(scene, actions, pending):
    if pending == {""}:
        try:
            return _absent(scene, actions)
        except (KeyError, TypeError, IndexError, ValueError, AttributeError, RecursionError):
            return None
    return None


# An isolated Added queue with neither a receiver that can change parents nor
# a subscriber that can observe which of several identical leaves was chosen.
_ISOLATED = _COMPONENTS | {"FadeInComponent", "FadeOutComponent", "StateSwitcherComponent"}
_SELF = "*** Self ***"


def _target_tree(scene):
    root, = scene["#hierarchy"]
    singletons = scene["#sceneComponents"]
    if (type(singletons["count"]) is not int or len(singletons) != singletons["count"] + 1
            or singletons["count"] > 1 or any(c["comp.typename"] != "ScenarioSingletonComponent"
                                             for k, c in singletons.items() if k != "count")):
        raise ValueError("unknown scene controller")
    ids = set()
    items = list(visit(scene))
    for node, parts, _ in items:
        key, table = node["id"], node["components"]
        if (node["##name"] != "Entity" or type(key) is not int or not 0 < key < 2**53 or key in ids
                or not isinstance(node["name"], str) or not node["name"]
                or not isinstance(node.get("#hierarchy", []), list)
                or len(nested(node)) != len(node.get("#hierarchy", []))
                or type(table["count"]) is not int or len(table) != table["count"] + 1
                or len(parts) != table["count"] or parts.keys() - _ISOLATED):
            raise ValueError("incomplete or dynamic entity")
        ids.add(key)
        if "StateSwitcherComponent" in parts:
            switch = parts["StateSwitcherComponent"]
            child, = nested(node)
            if (node is not root or type(switch["ssc.activeState"]) is not int or switch["ssc.activeState"] != 0
                    or type(switch["ssc.statesCount"]) is not int or switch["ssc.statesCount"] != 1
                    or switch["ssc.state0"] != child["name"]):
                raise ValueError("dynamic target branch")
    return root, items


def _data_index(scene):
    index = {}
    for data in scene["#dataNodes"]:
        raw = data["#id"]
        if type(raw) is not int and not (isinstance(raw, dict) and raw.keys() == {"$bytes"}
                                        and re.fullmatch(r"[0-9a-fA-F]{16}", raw["$bytes"])):
            raise ValueError("invalid data id")
        key = ka_id(raw)
        if not 0 < key < 2**53 or key in index:
            raise ValueError("ambiguous data id")
        index[key] = data
    return index


def _leaf_signature(node, data):
    parts = entity_components(node)
    if (nested(node) or parts.keys() - {"TransformComponent", "LodComponent", "ParticleEffectComponent"}
            or "TransformComponent" not in parts):
        raise ValueError("observable or non-leaf target")
    leaf = deepcopy(node)
    del leaf["id"]
    emitter, = entity_components(leaf)["ParticleEffectComponent"]["pe.emitters"]
    slot, = emitter["emitter.data"]
    if slot["emitter.quality"] != "Default":
        raise ValueError("unproved quality branch")
    key = slot["emitter.id"]
    seen = set()
    while type(key) is int and key not in seen:
        seen.add(key)
        data_node = data[key]
        if data_node["##name"] != "ParticleEmitterNode":
            break
        if data_node.keys() == {"##name", "#id", "clone", "reference.id"} and data_node["clone"] is True:
            key = data_node["reference.id"]
            continue
        if ("clone" not in data_node and "reference.id" not in data_node
                and isinstance(data_node.get("layers"), list) and data_node["layers"]):
            slot["emitter.id"] = key
            return json.dumps(leaf, sort_keys=True, allow_nan=False)
        break
    raise ValueError("invalid or overridden emitter clone")


def _added_rows(items, root):
    for node, parts, _ in items:
        if "ActionComponent" not in parts:
            continue
        table = parts["ActionComponent"]
        rows = [(k, v) for k, v in table.items() if k not in ("comp.typename", "ac.actionCount")]
        if type(table["ac.actionCount"]) is not int or table["ac.actionCount"] != len(rows):
            raise ValueError("unaccounted action")
        for slot, row in rows:
            kind, delay = row["act.type"], row["act.delay"]
            repeats, name = row["act.stopAfterNRepeats"], row["act.entityName"]
            if (not re.fullmatch(r"[0-9]{4}", slot) or type(kind) is not int or kind not in (1, 6, 8, 13, 14)
                    or type(row["act.event"]) is not int or row["act.event"] != 1
                    or row["act.eventToTrigger"] != "" or row["act.userEventId"] != ""
                    or row["act.stateActivated"] != -1 or row["act.stopWhenEmpty"] is not False
                    or type(delay) not in (int, float) or not 0 <= delay < float("inf")
                    or type(row["act.delayVariation"]) not in (int, float) or row["act.delayVariation"] != 0
                    or type(repeats) is not int or repeats < -1 or repeats == 0
                    or (kind != 1 and name != _SELF)
                    or (kind == 8 and (node is not root or delay <= 0 or row["act.switchIndex"] != -1))):
                raise ValueError("unsupported Added queue")
            yield node, slot, row


def _resolve_leaves(scene, actions):
    root, items = _target_tree(scene)
    data = _data_index(scene)
    owner = None
    starts = {}
    result = []
    for (node, key, row), action in zip(_added_rows(items, root), actions, strict=True):
        name = row["act.entityName"]
        if row["act.type"] != 1 or name == _SELF:
            # The generic queue also collects a target's descendant effects.
            # A parent must never start the suppressed leaves through Self.
            if (action.ambiguous or (row["act.type"] == 1 and
                    (nested(node) or "ParticleEffectComponent" not in entity_components(node)))):
                raise ValueError("unresolved or overlapping self command")
            result.append(action)
            continue
        # WGC 11.22.0.30 0x77faa0 checks self/parent first. Ordinary
        # children are searched at 0x9afbb0, returning one match at
        # 0x9afc12. A null particle target exits immediately at 0x77b497.
        if not re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]*", name):
            raise ValueError("relative or external lookup")
        targets = [child for child in nested(node) if child["name"] == name]
        matches = [e for e, _, _ in items if e["name"].casefold() == name.casefold()]
        if list(map(id, matches)) != list(map(id, targets)):
            raise ValueError("shadowed or external child")
        if len(targets) == 1:
            if action.ambiguous or nested(targets[0]) or "ParticleEffectComponent" not in entity_components(targets[0]):
                raise ValueError("unsupported particle start")
            result.append(action)
            continue
        if (node is root or (owner is not None and owner is not node) or name.casefold() in starts
                or row["act.delay"] <= 0 or row["act.stopAfterNRepeats"] != 1
                or action != Action(tuple(targets), 1, "", row["act.delay"], 1, owner=id(node), ambiguous=True)
                or list(map(id, targets)) != list(map(id, action.targets))):
            raise ValueError("unproved or overlapping requests")
        owner = node
        ids = [t["id"] for t in targets]
        starts[name.casefold()] = dict(key=key, target=name, candidates=ids,
                                       selected=ids[0] if ids else None, delay=row["act.delay"])
        if targets:
            if len({_leaf_signature(t, data) for t in targets}) != 1:
                raise ValueError("different candidate effects")
            # Keep every candidate controlled (no default auto-start).
            # Only the selected leaf enters the scheduling queue.
            result.append(replace(action, targets=action.targets[:1], ambiguous=False))
        result.append(action)

    if owner is None or not any(s["candidates"] for s in starts.values()):
        raise ValueError("no equivalent leaves")
    memo = {}
    probe = deepcopy(scene, memo)
    table = entity_components(memo[id(owner)])["ActionComponent"]
    for start in starts.values():
        del table[start["key"]]
        table["ac.actionCount"] -= 1
    remaining, failures = attachment_actions(probe, report_unsupported=True)
    expected = [replace(a, owner=id(memo[a.owner]), targets=tuple(memo[id(t)] for t in a.targets))
                for a in actions if not a.ambiguous]
    if failures or remaining != expected:
        raise ValueError("other pending commands")
    return result, dict(schema=1, owner=owner["id"], starts=sorted(starts.values(), key=lambda s: s["key"]))


def resolve_added_leaves(scene, actions, pending):
    """Resolve a closed set of equivalent leaves without changing the source actions."""
    if pending == {""} and any(a.ambiguous and len(a.targets) > 1 for a in actions):
        try:
            return _resolve_leaves(scene, actions)
        except (KeyError, TypeError, IndexError, ValueError, AttributeError, RecursionError, OverflowError):
            pass
    return actions, None
