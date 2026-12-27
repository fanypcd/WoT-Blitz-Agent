"""Prove a single exchange between a temporary display and an idle socket."""
from __future__ import annotations

from math import isfinite

from export_tank_glb import entity_components, local_trs, nested


def _require(ok):
    if not ok:
        raise ValueError("unproven particle handoff")


def _added(entity, cue):
    # WGC 11.22.0.30: action 1 starts the effect and clears pause (+0xc7)
    # at 0x77b4dc / 0xa2fcd3. 0x9ced00 -> 0x7969ab -> 0xa2a4f0 toggles
    # render visibility, not pause. The update list tests pause (0x70a4b2)
    # and advances the layer clock (0x70e37c) while the branch is hidden.
    actions = entity_components(entity)["ActionComponent"]
    start, = [a for a in actions.values() if isinstance(a, dict) and a["act.event"] == 1]
    _require(start["act.type"] == 1 and start["act.entityName"] == "*** Self ***"
             and start["act.delay"] == start["act.delayVariation"] == 0 and start["act.stopAfterNRepeats"] == -1
             and not cue.once and cue.repeats is None and cue.delay == 0 and not cue.cues)


def _leaf(entity, starts):
    parts = entity_components(entity)
    effect = parts["ParticleEffectComponent"]
    _require(not nested(entity) and effect["pe.emitters"] and not effect.get("pe.attachementToJoint")
             and not {"StateSwitcherComponent", "SkeletonJointBindingComponent", "MotionComponent"} & parts.keys())
    return starts[id(entity)]


def _opening(actor, record, starts, schedules):
    parts = entity_components(actor)
    _require(schedules[id(actor)] == [] and record["motion"] == parts["MotionComponent"]["motion.filepath"])
    mapping = parts["SkeletonJointBindingComponent"]["map"]
    link, = [row for row in mapping.values() if isinstance(row, dict)]
    _require(link["jointUid"] in record["joints"])
    socket, = [c for c in nested(actor) if c["name"] == link["entityUid"]]
    _require(set(entity_components(socket)) == {"TransformComponent"})
    leaf, = nested(socket)
    _added(leaf, _leaf(leaf, starts))
    for sibling in nested(actor):
        if sibling is not socket:
            _require(_leaf(sibling, starts) is None)


def _closing(group, actor, starts, schedules, at):
    _require(schedules[id(actor)] == [{"at": 0., "repeats": 1}])
    _require("SkeletonJointBindingComponent" not in entity_components(group))
    count = 0
    for child in nested(group):
        parts = entity_components(child)
        if "ParticleEffectComponent" in parts:
            cue = _leaf(child, starts)
            if cue.once:
                _require(cue.repeats == 1 and not cue.cues and 0 <= cue.delay < at)
            else:
                _added(child, cue)
            count += 1
        else:
            _require(not nested(child) and "RenderComponent" in parts
                     and not {"StateSwitcherComponent", "SkeletonJointBindingComponent"} & parts.keys()
                     and ("MotionComponent" not in parts or child is actor))
    _require(count > 0)


def particle_exchange(scene, switches, starts, schedules, stats, nodes, roots):
    """Return both source→GLB bindings together or leave the original diagnostic."""
    try:
        _require(len(switches) == 2)
        at = switches[0][1][1][0]
        _require(isfinite(at) and at > 0)
        result = []
        for initial, final in ((-1, 0), (0, -1)):
            parent, = [e for e, keys in switches if keys == [(0., initial), (at, final)]]
            child, = nested(parent)
            _require(any(parent is root for root in nested(scene)))
            switch = entity_components(parent)["StateSwitcherComponent"]
            _require(switch["ssc.statesCount"] == 1 and switch["ssc.state0"] == child["name"]
                     and switch["ssc.activeState"] == initial and "StateSwitcherComponent" not in entity_components(child))
            for entity in (parent, child):
                components = entity_components(entity)
                _require("ParticleEffectComponent" not in components
                         and local_trs(components.get("TransformComponent")) is None)
            _require(not {"MotionComponent", "SkeletonJointBindingComponent"} & entity_components(parent).keys())

            # One exported skin establishes identity. The outgoing group can
            # share its name with the animated child, so never search by name.
            opening = initial == -1
            actors = [child] if opening else nested(child)
            actor, = [e for e in actors if "MotionComponent" in entity_components(e)]
            record, = [r for r in stats["attachmentSkins"] if r["sourceEntity"] == id(actor)]
            index = record["node"]
            _require(type(index) is int and 0 <= index < len(nodes)
                     and sum(r.get("node") == index for r in stats["attachmentSkins"]) == 1)
            if opening:
                _opening(actor, record, starts, schedules)
            else:
                _require("MotionComponent" not in entity_components(child))
                _closing(child, actor, starts, schedules, at)
                index, = [i for i, n in enumerate(nodes) if index in n.get("children", ())]
            root, = [i for i in roots if nodes[i].get("children") == [index]]
            _require(not any(key in nodes[i] for i in (root, index)
                             for key in ("matrix", "scale", "rotation", "translation")))
            _require(nodes[index]["extras"]["wotbAttachmentVisibility"] == [[0., not opening], [at, opening]])
            result.append((id(child), index))
        _require(result[0][1] != result[1][1])
        return tuple(result)
    except (KeyError, TypeError, IndexError, ValueError, AttributeError):
        return None
