"""Export the exact rigid subset of scene-added SimpleMotion map entities."""

from __future__ import annotations

import math
from pathlib import Path
import struct

import numpy as np

from attachment_preview_actions import _resolve_targets
from export_attachment_motion import read_attachment_clip
from export_tank_glb import dava_joint_matrix, matrix_trs, vertex_offsets
from wotb_sc2 import decode_bytes


def uses_rigid_root(render: dict, datasource: int, material: int, polygon_group: dict) -> bool:
    """Accept the client's hard joint channel only when all vertices bind to joint 0."""
    fmt = polygon_group.get("vertexFormat")
    count = polygon_group.get("vertexCount")
    vertices = decode_bytes(polygon_group.get("vertices"))
    if not isinstance(fmt, int) or not isinstance(count, int) or count < 1 or vertices is None:
        return False
    offsets = vertex_offsets(fmt)
    if offsets is None or not fmt & (1 << 9) or fmt & ((1 << 14) | (1 << 15)):
        return False
    stride, remaining = divmod(len(vertices), count)
    offset = offsets[9]
    if remaining or stride < offset + 4:
        return False
    sources = render.get("ro.batches", {})
    targets = [
        decode_bytes(render.get(f"skinnedObject.batch{int(index)}.targetsData"))
        for index, batch in sources.items()
        if isinstance(batch, dict) and batch.get("rb.datasource") == datasource
        and batch.get("rb.nmatname") == material
    ]
    if not targets or any(target != struct.pack("<I", 0) for target in targets):
        return False
    indices = np.ndarray((count,), dtype="<f4", buffer=vertices, offset=offset, strides=(stride,))
    return bool(np.all(indices == 0))


def _pose_and_clip(skeleton: dict, motion_path: Path):
    joints = skeleton.get("joints")
    if not isinstance(joints, dict) or skeleton.get("jointsCount") != 1 or list(joints) != ["0000"]:
        raise ValueError("expected a single joint")
    joint = joints["0000"]
    if joint.get("joint.parentIndex") != 0xffffff or not joint.get("joint.uid"):
        raise ValueError("expected a single root joint with a UID")
    bind = dava_joint_matrix(joint.get("joint.bindPose"), "rigid map joint bind")
    inverse = dava_joint_matrix(joint.get("joint.invBindPose"), "rigid map joint inverse bind")
    translation, rotation, scale = matrix_trs(bind, signed_scale=True)
    pose = {"translation": translation, "rotation": rotation, "scale": scale}
    duration, tracks = read_attachment_clip(motion_path)
    matching = [track for track in tracks if track["uid"] == joint["joint.uid"]]
    if not math.isfinite(duration) or duration <= 0 or len(matching) != 1:
        raise ValueError("expected a positive duration and one matching UID track")
    channels = matching[0]["channels"]
    if (len(channels) != 3 or {c["target"] for c in channels} != set(pose)
            or any(c["interpolation"] != (c["target"] == "rotation") for c in channels)):
        raise ValueError("expected linear translation/scale and spherical rotation channels")
    return pose, inverse.T.ravel().tolist(), channels, duration


def collect_rigid_map_motion(directory, entities, instances, groups, component, variant_labels, battle_paths=()):
    """Collect independently schedulable rigid entities without changing renderability."""
    by_path = dict(entities)
    batches = {}
    for _, _, datasource, material, path, cls, *_ in instances:
        if cls == "SkinnedMesh":
            batches.setdefault(path, []).append((datasource, material))
    candidates = {
        id(by_path[path]): path for path in batches if component(by_path[path], "MotionComponent")
    }
    controls = {}
    for owner in by_path.values() if candidates else ():
        for action in (component(owner, "ActionComponent") or {}).values():
            if not isinstance(action, dict) or action.get("act.type") not in (6, 7, 8):
                continue
            path = action.get("act.entityName")
            if not isinstance(path, str):
                continue
            targets = _resolve_targets(owner, path)
            for target in targets:
                key = candidates.get(id(target))
                if key is not None:
                    controls.setdefault(key, []).append((owner, action))

    motions, skipped = {}, {}
    for path, owned_actions in controls.items():
        entity = by_path[path]
        battle = path in battle_paths
        enter = [(owner, action) for owner, action in owned_actions
                 if action.get("act.type") == 6 and (
                     (battle and action.get("act.event") == 2 and action.get("act.userEventId") == "onBattleStart")
                     or (not battle and action.get("act.event") == 1))]
        if not enter:
            continue
        try:
            if len(owned_actions) != 1 or enter[0][0] is not entity:
                raise ValueError("motion is shared or also controlled by another action")
            action = enter[0][1]
            if (action.get("act.entityName") != "*** Self ***" or action.get("act.delayVariation") != 0
                    or action.get("act.stateActivated") != -1 or action.get("act.switchIndex") != -1
                    or action.get("act.motionFrameTime") != 0 or action.get("act.motionSpeed") != 1):
                raise ValueError("unsupported scene-added motion action")
            motion = component(entity, "MotionComponent")
            delay, rate = action.get("act.delay"), motion.get("motion.playbackRate")
            repeats, rewind = action.get("act.stopAfterNRepeats"), motion.get("simpleMotion.rewindOnFinish")
            if (type(delay) not in (float, int) or not 0 <= delay < math.inf
                    or type(rate) not in (float, int) or not 0 < rate < math.inf
                    or type(repeats) is not int or repeats == 0 or repeats < -1
                    or type(rewind) is not bool):
                raise ValueError("invalid motion timing")
            parents = path.split(".#hierarchy")[:-1]
            ancestors = [".#hierarchy".join(parents[:end]) for end in range(2, len(parents) + 1)]
            if any(component(by_path[key], "StateSwitcherComponent") for key in [*ancestors, path]):
                raise ValueError("motion is under a state switch")
            render = component(entity, "RenderComponent")["rc.renderObj"]
            if not all(uses_rigid_root(render, ds, mid, groups.get(ds, {})) for ds, mid in batches[path]):
                raise ValueError("one or more selected batches lack a complete rigid root binding")
            clipfile = motion.get("motion.filepath")
            if not isinstance(clipfile, str) or Path(clipfile).suffix.lower() != ".anim":
                raise ValueError("unsupported motion descriptor")
            packed = directory / (clipfile + ".dvpl")
            if not packed.resolve().is_relative_to(directory.resolve()):
                raise ValueError("motion path leaves the scene directory")
            pose, inverse, channels, duration = _pose_and_clip(component(entity, "SkeletonComponent") or {}, packed)
        except (ValueError, OSError, KeyError, struct.error) as error:
            skipped[path] = f"{entity.get('name')}: {error}"
            continue
        label = next((variant_labels[key] for key in reversed([*ancestors, path]) if key in variant_labels), None)
        schedule = {
            "delay": delay, "playbackRate": rate, "duration": duration,
            "repeats": 0 if repeats == -1 else repeats, "rewindOnFinish": rewind,
        }
        if battle:
            schedule["startEvent"] = "battleStart"
        motions[path] = (pose, inverse, channels, schedule, label, len(batches[path]))
    return motions, skipped


def _animation_accessor(glb, values, kind):
    view = glb.add_view(np.ascontiguousarray(values, dtype="<f4").tobytes())
    accessor = {"bufferView": view, "componentType": 5126, "count": len(values), "type": kind}
    if kind == "SCALAR":
        accessor.update(min=[float(values[0])], max=[float(values[-1])])
    glb.accessors.append(accessor)
    return len(glb.accessors) - 1


def write_rigid_map_motion(glb, motions, node_ids, skipped, schedules_by_path=None):
    """Wrap existing meshes with their authored root joint and standard glTF channels."""
    schedules = []
    for path, (pose, inv, channels, schedule, variant, expected) in motions.items():
        children = node_ids.get(path, [])
        if len(children) != expected:
            skipped[path] = "one or more rigid render batches were not exported"
            continue
        first = glb.nodes[children[0]]
        world = {key: first[key] for key in ("translation", "rotation", "scale")}
        joint_index = len(glb.nodes)
        clip_name = f"wotb-map-motion-{joint_index}"
        glb.nodes.append({
            "name": clip_name, **pose, "children": children, "extras": {"mapMotionJoint": True},
        })
        mount = {"name": clip_name + "-mount", **world, "children": [joint_index]}
        if variant is not None:
            mount["extras"] = {"mdVariant": variant}
        glb.nodes.append(mount)
        for index in children:
            child = glb.nodes[index]
            for key in world:
                del child[key]
            child["matrix"] = inv
            child.setdefault("extras", {})["mapMotion"] = True
        animation = {"name": clip_name, "channels": [], "samplers": []}
        for channel in channels:
            values, target = channel["values"], channel["target"]
            if target == "scale":
                values = np.repeat(values, 3, axis=1)
            animation["channels"].append({
                "sampler": len(animation["samplers"]),
                "target": {"node": joint_index, "path": target},
            })
            animation["samplers"].append({
                "input": _animation_accessor(glb, channel["times"], "SCALAR"),
                "output": _animation_accessor(glb, values, "VEC4" if target == "rotation" else "VEC3"),
                "interpolation": "LINEAR",
            })
        glb.animations.append(animation)
        schedules.append({"clip": clip_name, **schedule})
        if schedules_by_path is not None:
            schedules_by_path[path] = schedules[-1]
    return schedules
