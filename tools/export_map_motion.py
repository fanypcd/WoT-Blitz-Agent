"""Export authored SimpleMotion map entities."""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
import struct

import numpy as np

from attachment_preview_actions import _resolve_targets
from export_attachment_motion import read_attachment_clip
from export_tank_glb import dava_joint_matrix, decode_skin_vertices, matrix_trs, vertex_offsets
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


@dataclass(frozen=True)
class MapSkin:
    poses: list[dict]
    parents: list[int]
    inverses: list[list[float]]
    channels: list[list[dict]]
    bindings: list[tuple[np.ndarray, np.ndarray]]


def _skin_and_clip(skeleton, motion_path, render, batches, groups):
    joints = skeleton.get("joints")
    count = skeleton.get("jointsCount")
    if (not isinstance(joints, dict) or type(count) is not int or not 1 <= count <= 65535
            or list(joints) != [f"{i:04d}" for i in range(count)]):
        raise ValueError("invalid skeleton index table")
    poses, parents, inverses, uids = [], [], [], []
    for index, joint in enumerate(joints.values()):
        parent, uid = joint.get("joint.parentIndex"), joint.get("joint.uid")
        if (parent != 0xffffff and (type(parent) is not int or not 0 <= parent < index)
                or not isinstance(uid, str) or not uid or uid in uids):
            raise ValueError("invalid skeleton parent or UID")
        local = dava_joint_matrix(joint.get("joint.bindPose"), "map joint bind")
        inverse = dava_joint_matrix(joint.get("joint.invBindPose"), "map joint inverse bind")
        translation, rotation, scale = matrix_trs(local, signed_scale=True)
        poses.append({"translation": translation, "rotation": rotation, "scale": scale})
        parents.append(parent)
        inverses.append(inverse.T.ravel().tolist())
        uids.append(uid)
    if parents.count(0xffffff) != 1:
        raise ValueError("expected exactly one root joint")

    duration, tracks = read_attachment_clip(motion_path)
    channels = [[] for _ in joints]
    for track in tracks:
        if track["uid"] not in uids:
            continue
        index = uids.index(track["uid"])
        fields = track["channels"]
        targets = [ch["target"] for ch in fields]
        if (channels[index] or len(set(targets)) != len(targets)
                or any(ch["interpolation"] != (ch["target"] == "rotation") for ch in fields)):
            raise ValueError("ambiguous SimpleMotion track")
        channels[index] = fields
    if not any(channels) or not math.isfinite(duration) or duration <= 0:
        raise ValueError("missing compatible DVAF channels")

    bindings = []
    sources = render.get("ro.batches", {})
    for datasource, material in batches:
        matching = [
            decode_bytes(render.get(f"skinnedObject.batch{int(index)}.targetsData"))
            for index, batch in sources.items()
            if isinstance(batch, dict) and batch.get("rb.datasource") == datasource
            and batch.get("rb.nmatname") == material
        ]
        if (not matching or not matching[0] or len(matching[0]) % 4
                or any(targets != matching[0] for targets in matching)):
            raise ValueError("missing or ambiguous skin target table")
        targets = np.frombuffer(matching[0], dtype="<u4")
        skin = decode_skin_vertices(groups.get(datasource, {}))
        if skin is None or int(skin[0].max()) >= len(targets) or int(targets.max()) >= count:
            raise ValueError("skin vertex index outside the batch or skeleton")
        bindings.append((targets[skin[0]].astype("<u2"), skin[1]))
    return MapSkin(poses, parents, inverses, channels, bindings), duration


def _destructible_branch(path, parents, by_path, component):
    """Identify a child of a two-state owner with a state-activation effect."""
    if len(parents) != 1:
        return None
    owner = by_path[parents[0]]
    switcher = component(owner, "StateSwitcherComponent")
    if (not switcher or switcher.get("ssc.activeState") != 0 or switcher.get("ssc.statesCount") != 2
            or not isinstance(owner.get("id"), int) or owner["id"] <= 0):
        return None
    initial, damaged = switcher.get("ssc.state0"), switcher.get("ssc.state1")
    if not (isinstance(initial, str) and isinstance(damaged, str) and initial != damaged):
        return None
    child = by_path[path]
    peers = owner.get("#hierarchy", [])
    name = child.get("name")
    if (name not in (initial, damaged)
            or sum(peer.get("name") == initial and peer.get("visibility") == 0 for peer in peers) != 1
            or sum(peer.get("name") == damaged and peer.get("visibility") == 2 for peer in peers) != 1
            or child.get("visibility") != (2 if name == damaged else 0)):
        return None
    for action in (component(owner, "ActionComponent") or {}).values():
        if (isinstance(action, dict) and action.get("act.event") == 11
                and action.get("act.stateActivated") == 1 and action.get("act.type") == 1
                and isinstance(target := action.get("act.entityName"), str) and target.startswith(damaged + "->")
                and len(_resolve_targets(owner, target)) == 1):
            return owner["id"], name == damaged
    return None


def collect_motion_wreck_paths(entities, component):
    by_path = dict(entities)
    wrecks = set()
    for path, child in by_path.items():
        if child.get("visibility") != 2 or not component(child, "MotionComponent"):
            continue
        parent = path.rpartition(".#hierarchy[")[0]
        if parent not in by_path or not component(by_path[parent], "StateSwitcherComponent"):
            continue
        branch = _destructible_branch(path, [parent], by_path, component)
        if branch and branch[1]:
            wrecks.add(path)
    return wrecks


def collect_map_motion(directory, entities, instances, groups, component, variant_labels, active_state_paths=()):
    """Collect uniquely controlled SimpleMotion entities without changing renderability."""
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
        enter = [(owner, action) for owner, action in owned_actions
                 if action.get("act.type") == 6 and (action.get("act.event") == 1
                     or (action.get("act.event") == 2 and action.get("act.userEventId") == "onBattleStart"))]
        if not enter:
            continue
        try:
            if len(owned_actions) != 1 or (enter[0][0] is not entity and path not in active_state_paths):
                raise ValueError("motion is shared or also controlled by another action")
            action = enter[0][1]
            if ((enter[0][0] is entity and action.get("act.entityName") != "*** Self ***")
                    or action.get("act.delayVariation") != 0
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
            destructible_branch = None
            if path not in active_state_paths:
                state_owners = [key for key in [*ancestors, path] if component(by_path[key], "StateSwitcherComponent")]
                if state_owners:
                    if action.get("act.event") == 1 and state_owners == ancestors[-1:]:
                        destructible_branch = _destructible_branch(path, state_owners, by_path, component)
                    if destructible_branch is None:
                        raise ValueError("motion is under an unsupported state switch")
            render = component(entity, "RenderComponent")["rc.renderObj"]
            clipfile = motion.get("motion.filepath")
            if not isinstance(clipfile, str) or Path(clipfile).suffix.lower() != ".anim":
                raise ValueError("unsupported motion descriptor")
            packed = directory / (clipfile + ".dvpl")
            resolved = packed.resolve()
            shared = (directory.parent / "00_global_content").resolve()
            if not (resolved.is_relative_to(directory.resolve()) or resolved.is_relative_to(shared)):
                raise ValueError("motion path leaves the scene and its shared resources")
            skeleton = component(entity, "SkeletonComponent") or {}
            if skeleton.get("jointsCount") == 1 and all(
                    uses_rigid_root(render, ds, mid, groups.get(ds, {})) for ds, mid in batches[path]):
                pose, inverse, channels, duration = _pose_and_clip(skeleton, packed)
            else:
                pose, duration = _skin_and_clip(skeleton, packed, render, batches[path], groups)
                inverse, channels = None, None
        except (ValueError, OSError, KeyError, struct.error) as error:
            skipped[path] = f"{entity.get('name')}: {error}"
            continue
        label = next((variant_labels[key] for key in reversed([*ancestors, path]) if key in variant_labels), None)
        schedule = {
            "delay": delay, "playbackRate": rate, "duration": duration,
            "repeats": 0 if repeats == -1 else repeats, "rewindOnFinish": rewind,
        }
        if action.get("act.event") == 2:
            schedule["startEvent"] = "battleStart"
        if destructible_branch is not None:
            schedule["destructibleId"], damaged = destructible_branch
            if damaged:
                schedule["showAfterDestruction"] = True
        motions[path] = (pose, inverse, channels, schedule, label, len(batches[path]))
    return motions, skipped


def _animation_accessor(glb, values, kind):
    view = glb.add_view(np.ascontiguousarray(values, dtype="<f4").tobytes())
    accessor = {"bufferView": view, "componentType": 5126, "count": len(values), "type": kind}
    if kind == "SCALAR":
        accessor.update(min=[float(values[0])], max=[float(values[-1])])
    glb.accessors.append(accessor)
    return len(glb.accessors) - 1


def _append_animation_channels(glb, animation, index, channels):
    for channel in channels:
        values, target = channel["values"], channel["target"]
        if target == "scale":
            values = np.repeat(values, 3, axis=1)
        animation["channels"].append({
            "sampler": len(animation["samplers"]), "target": {"node": index, "path": target},
        })
        animation["samplers"].append({
            "input": _animation_accessor(glb, channel["times"], "SCALAR"),
            "output": _animation_accessor(glb, values, "VEC4" if target == "rotation" else "VEC3"),
            "interpolation": "LINEAR",
        })


def _write_skin(glb, skin, children, world, variant):
    first_joint = len(glb.nodes)
    clip_name = f"wotb-map-motion-{first_joint}"
    joints = list(range(first_joint, first_joint + len(skin.poses)))
    animation = {"name": clip_name, "channels": [], "samplers": []}
    for index, pose, channels in zip(joints, skin.poses, skin.channels):
        glb.nodes.append({"name": f"{clip_name}-joint-{index}", **pose, "extras": {"mapMotionJoint": True}})
        _append_animation_channels(glb, animation, index, channels)
    for index, parent in zip(joints, skin.parents):
        if parent != 0xffffff:
            glb.nodes[joints[parent]].setdefault("children", []).append(index)

    root = clip_name + "-mount"
    mount = {"name": root, **world, "children": [first_joint, *children]}
    if variant is not None:
        mount["extras"] = {"mdVariant": variant}
    mount_index = len(glb.nodes)
    glb.nodes.append(mount)
    skin_index = len(glb.skins)
    glb.skins.append({
        "joints": joints, "skeleton": first_joint,
        "inverseBindMatrices": _animation_accessor(glb, skin.inverses, "MAT4"),
    })
    for index, (indices, weights) in zip(children, skin.bindings):
        child = glb.nodes[index]
        for key in world:
            del child[key]
        primitive, = glb.meshes[child["mesh"]]["primitives"]
        attrs = dict(primitive["attributes"])
        for key, values, component_type in (("JOINTS_0", indices, 5123), ("WEIGHTS_0", weights, 5126)):
            view = glb.add_view(np.ascontiguousarray(values).tobytes())
            attrs[key] = len(glb.accessors)
            glb.accessors.append({
                "bufferView": view, "componentType": component_type, "count": len(values), "type": "VEC4",
            })
        child.update({"mesh": len(glb.meshes), "skin": skin_index})
        child.setdefault("extras", {})["mapMotion"] = True
        glb.meshes.append({"primitives": [{**primitive, "attributes": attrs}]})
    glb.animations.append(animation)
    return {"clip": clip_name, "root": root}, mount_index


def write_map_motion(glb, motions, node_ids, skipped, schedules_by_path=None, mounts_by_path=None):
    """Attach the authored joints, bind data and standard glTF channels."""
    schedules = []
    for path, (pose, inv, channels, schedule, variant, expected) in motions.items():
        children = node_ids.get(path, [])
        if len(children) != expected:
            skipped[path] = "one or more rigid render batches were not exported"
            continue
        first = glb.nodes[children[0]]
        world = {key: first[key] for key in ("translation", "rotation", "scale")}
        if isinstance(pose, MapSkin):
            identifiers, mount_index = _write_skin(glb, pose, children, world, variant)
            if schedule.get("showAfterDestruction"):
                glb.nodes[mount_index].setdefault("extras", {})["mapInitiallyHidden"] = True
            schedules.append({**identifiers, **schedule})
            if schedules_by_path is not None:
                schedules_by_path[path] = schedules[-1]
            if mounts_by_path is not None:
                mounts_by_path[path] = mount_index
            continue
        joint_index = len(glb.nodes)
        clip_name = f"wotb-map-motion-{joint_index}"
        glb.nodes.append({
            "name": clip_name, **pose, "children": children, "extras": {"mapMotionJoint": True},
        })
        mount = {"name": clip_name + "-mount", **world, "children": [joint_index]}
        if variant is not None:
            mount["extras"] = {"mdVariant": variant}
        if schedule.get("showAfterDestruction"):
            mount.setdefault("extras", {})["mapInitiallyHidden"] = True
        if mounts_by_path is not None:
            mounts_by_path[path] = len(glb.nodes)
        glb.nodes.append(mount)
        for index in children:
            child = glb.nodes[index]
            for key in world:
                del child[key]
            child["matrix"] = inv
            child.setdefault("extras", {})["mapMotion"] = True
        animation = {"name": clip_name, "channels": [], "samplers": []}
        _append_animation_channels(glb, animation, joint_index, channels)
        glb.animations.append(animation)
        schedules.append({"clip": clip_name, **schedule})
        if schedules_by_path is not None:
            schedules_by_path[path] = schedules[-1]
    return schedules
