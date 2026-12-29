"""Evidence for terminal particle switches and unplayed, stationary sockets."""
from __future__ import annotations

from math import isfinite

import numpy as np

from export_tank_glb import entity_components, local_trs, nested


def retiring_branch(entity, timeline, starts, stats, nodes):
    """One visible skin retires once. Its effects never need a hidden or restarted clock."""
    switch = entity_components(entity)["StateSwitcherComponent"]
    children = nested(entity)
    if (len(children) != 1 or switch.get("ssc.statesCount") != 1 or switch.get("ssc.activeState") != 0
            or not switch.get("ssc.state0") or switch["ssc.state0"] != children[0].get("name")
            or "SkeletonJointBindingComponent" in entity_components(entity)
            or len(timeline) != 2 or timeline[0] != (0., 0) or timeline[1][1] != -1
            or not isfinite(timeline[1][0]) or timeline[1][0] <= 0
            or "ParticleEffectComponent" in entity_components(entity)):
        return None
    child, = children
    # Particle centers already include the SC2 hierarchy. Require an identity
    # basis up to the attachment node so parenting never applies it twice.
    if any(local_trs(entity_components(n).get("TransformComponent")) is not None for n in (entity, child)):
        return None
    components = entity_components(child)
    if any(k in components for k in ("ParticleEffectComponent", "StateSwitcherComponent",
                                     "SkeletonJointBindingComponent")):
        return None
    # Do not claim nested switches, unknown clocks, or bindings outside this branch.
    effects = nested(child)
    if not effects:
        return None
    for leaf in effects:
        parts = entity_components(leaf)
        effect = parts.get("ParticleEffectComponent")
        cue = starts.get(id(leaf))
        if (not effect or nested(leaf) or effect.get("pe.attachementToJoint")
                or "StateSwitcherComponent" in parts or "SkeletonJointBindingComponent" in parts
                or getattr(cue, "cues", None) != () or not cue.once or cue.repeats != 1
                or not 0 <= cue.delay < timeline[1][0]):
            return None
    records = [r for r in stats.get("attachmentSkins", ()) if r["sourceEntity"] == id(child)]
    if len(records) != 1:
        return None
    index = records[0].get("node")
    if (type(index) is not int or not 0 <= index < len(nodes)
            or sum(r.get("node") == index for r in stats["attachmentSkins"]) != 1):
        return None
    parents = [i for i, node in enumerate(nodes) if index in node.get("children", ())]
    if (len(parents) != 1 or nodes[parents[0]]["children"] != [index]
            or any(parents[0] in node.get("children", ()) for node in nodes)
            or any(key in nodes[i] for i in (parents[0], index) for key in ("matrix", "scale", "rotation", "translation"))):
        return None
    visibility = nodes[index].get("extras", {}).get("wotbAttachmentVisibility")
    if visibility != [[0., True], [timeline[1][0], False]]:
        return None
    return id(child), index


def static_preview(scene, schedules):
    """Every motion owner must have a deliberate empty playback schedule."""
    if not schedules or any(track != [] for track in schedules.values()):
        return False
    actors = set()
    queue = list(nested(scene))
    while queue:
        entity = queue.pop()
        motions = [part for part in entity.get("components", {}).values()
                   if isinstance(part, dict) and part.get("comp.typename") == "MotionComponent"]
        if len(motions) > 1:
            return False
        if motions:
            actors.add(id(entity))
        queue.extend(nested(entity))
    return schedules.keys() == actors


def fixed_stretch_rate(scene, layer, effect, entry, matrix, pose, binding, joints, schedules, *, opening_owner=None):
    """An explicit empty clip schedule leaves the joint in its authored bind pose.

    A full-window stretched quad still uses its actual velocity. A moving
    socket, including one that eventually settles, cannot use this path.
    """
    if (binding is None or pose is None or not joints or not schedules
            or effect.get("pe.inheritScale") is not False or layer.get("layerType") != "particles"
            or layer.get("inheritPosition") is not True or layer.get("inheritChangesRotation") is not True
            or layer.get("inheritChangesScale") is not False or layer.get("particleOrientation") != 0
            or layer.get("isLong") is not True or not entry.get("stretchVelocity")
            or layer.get("startTime") != 0 or layer.get("endTime") != entry["duration"]
            or any(layer.get(k) for k in ("isLooped", "forces", "simplifiedForces", "applyGlobalForces"))
            or any(entry.get(k) for k in ("prewarm", "repeatCount", "countVariation", "speedVariation"))):
        return False
    owners = [owner for owner, group in joints.items() for node in group.values() if node == binding[0]]
    if len(owners) != 1 or schedules.get(owners[0]) != []:
        return False
    # The resolved joint belongs to the only child of a top-level switch.
    # Avoid treating motion in an outer binding as part of a static pose.
    owners_in_scene = [parent for parent in nested(scene)
                       if len(nested(parent)) == 1 and id(nested(parent)[0]) == owners[0]]
    if len(owners_in_scene) != 1:
        return False
    parent = owners_in_scene[0]
    components = entity_components(parent)
    switch = components.get("StateSwitcherComponent", {})
    if opening_owner is not None and owners[0] != opening_owner:
        return False
    initial = -1 if opening_owner is not None else 0
    if (switch.get("ssc.activeState") != initial or switch.get("ssc.statesCount") != 1
            or switch.get("ssc.state0") != nested(parent)[0].get("name")
            or "SkeletonJointBindingComponent" in components or "MotionComponent" in components):
        return False
    owner, = nested(parent)
    rows = entity_components(owner).get("SkeletonJointBindingComponent", {}).get("map", {})
    sockets = [node for node in nested(owner) if len(nested(node)) == 1
               and entity_components(nested(node)[0]).get("ParticleEffectComponent") is effect]
    if len(sockets) != 1 or "MotionComponent" in entity_components(sockets[0]):
        return False
    links = [row for row in rows.values() if isinstance(row, dict) and row.get("entityUid") == sockets[0]["name"]]
    if len(links) != 1 or joints[id(owner)].get(links[0].get("jointUid")) != binding[0]:
        return False
    # No live transform is needed only when both the basis and center agree
    # with the source's resolved bind pose, within SC2 float precision.
    return bool(np.allclose(matrix, pose(0.), rtol=0., atol=1e-7))
