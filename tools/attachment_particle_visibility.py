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
    """Only an explicit empty schedule leaves the joint in its authored bind pose."""
    return _stretch_binding(scene, layer, effect, entry, matrix, pose, binding, joints, schedules,
                            opening_owner=opening_owner, schedule=[])


def _stretch_binding(scene, layer, effect, entry, matrix, pose, binding, joints, schedules, *,
                     opening_owner, schedule):
    """A single top-level switch and an unambiguous, exported socket."""
    # The common sprite decoder samples both lines at t=0. Its scalar
    # output alone cannot prove that subsequent births have the same
    # velocity. Only authored scalar inputs fit the recycled instance ring.
    for key in ("velocity", "velocityVariation"):
        value = layer.get(key, 0.)
        if type(value) not in (float, int) or not isfinite(value):
            return False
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
    if len(owners) != 1 or schedules.get(owners[0]) != schedule:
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


def _uniform_joint_chain(glb, joint):
    """A normalized live basis requires positive uniform scales throughout the clip."""
    chain = set()
    node = joint
    while node is not None:
        if node in chain or not 0 <= node < len(glb.nodes):
            return False
        chain.add(node)
        data = glb.nodes[node]
        x, y, z = data.get("scale", (1., 1., 1.))
        if "matrix" in data or not (isfinite(x) and x > 0 and x == y == z):
            return False
        parents = [i for i, p in enumerate(glb.nodes) if node in p.get("children", ())]
        if len(parents) > 1:
            return False
        node = next(iter(parents), None)
    skin, = [i for i, s in enumerate(glb.skins) if joint in s["joints"]]
    clip, = [c for c in glb.animations if any(ch["target"]["node"] in chain for ch in c["channels"])]
    proof = clip["extras"]["wotbMotionBinding"]
    if proof["schema"] != 2 or proof["owners"] != 1 or proof["unboundOwners"] or proof["skins"] != [skin]:
        return False
    for channel in clip["channels"]:
        target = channel["target"]
        if target["node"] not in chain:
            continue
        if target["node"] not in glb.skins[skin]["joints"]:
            return False
        if target["path"] != "scale":
            continue
        sampler = clip["samplers"][channel["sampler"]]
        acc = glb.accessors[sampler["output"]]
        view = glb.views[acc["bufferView"]]
        if (sampler["interpolation"] != "LINEAR" or acc["type"] != "VEC3" or acc["componentType"] != 5126
                or not acc["count"] or "byteStride" in view or acc.get("byteOffset") or "sparse" in acc
                or view["byteLength"] != acc["count"] * 12):
            return False
        values = np.frombuffer(glb.buf, "<f4", acc["count"] * 3, view.get("byteOffset", 0)).reshape(-1, 3)
        if not (np.isfinite(values).all() and (values > 0).all() and (values == values[:, :1]).all()):
            return False
    return True


def moving_stretch_rate(glb, scene, layer, effect, entry, matrix, pose, binding, joints, schedules):
    """No external force, finite nonzero speed, and one fully bound movement."""
    try:
        if not _stretch_binding(scene, layer, effect, entry, matrix, pose, binding, joints, schedules,
                                opening_owner=None, schedule=[{"at": 0., "repeats": 1}]):
            return False
        # WGC 0x70ead9: update translation and rotation independently; scale
        # stays at unity (pe.inheritScale=false, 0x6fbfcc). The velocity is
        # integrated in particle-local coordinates (0x70f044..0x70f0fd).
        rate = entry["count"]
        stretch, factor = entry["stretchVelocity"]
        if not (type(stretch) in (int, float) and type(factor) in (int, float)
                and isfinite(stretch) and stretch > 0 and isfinite(factor) and factor >= 0):
            return False
        if (layer.get("isLooped") is not False or layer.get("isSingle") is not False
                or entry.get("shape") != "rect" or entry.get("offset") != 0
                or any(key in entry for key in ("spawnWindow", "socketBirthPoses", "socketStepPoses",
                                                "layerLoop", "countSegments", "simpleForce", "constantForces",
                                                "frequencyWinds", "effectCues", "emitterOffset"))
                or type(rate) not in (int, float) or type(entry["speed"]) not in (int, float)
                or effect.get("pe.clearOnRestart") is not True or effect.get("pe.stopWhenEmpty") is not False
                or effect.get("pe.repeatsCount") != 0xffffffff or effect.get("pe.startFromTime") != 0
                or entry.get("velocityOverLife") is not None or layer.get("velocityOverLife") is not None
                or not 2 ** -23 <= entry["speed"] <= np.finfo(np.float32).max
                or stretch + factor * entry["speed"] > np.finfo(np.float32).max
                or not 0 < rate <= 60 or 60 % rate or rate * entry["duration"] < 1
                or not 0 < rate * (entry["life"] + entry["lifeVariation"]) <= 8192):
            return False
        return _uniform_joint_chain(glb, binding[0])
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, OverflowError):
        return False
