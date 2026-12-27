"""A proven absent target of a particle start has no effect on an isolated preview."""
from copy import deepcopy
from dataclasses import replace
import re

from attachment_preview_actions import attachment_actions
from export_tank_camouflage import visit
from export_tank_glb import entity_components, nested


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
