"""Export authored SimpleMotion map entities."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
from pathlib import Path, PureWindowsPath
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
            if (not isinstance(clipfile, str) or PureWindowsPath(clipfile).anchor
                    or Path(clipfile).suffix.lower() != ".anim"):
                raise ValueError("unsupported motion descriptor")
            packed = (directory / (clipfile + ".dvpl")).resolve()
            # Resolve the file, not a shared-directory symlink as its own
            # trust root. Only authored relative references can select it.
            maps = directory.parent.resolve()
            roots = (directory.resolve(), maps / "00_global_content", maps / "00_shared_content")
            if not any(packed.is_relative_to(root) for root in roots):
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


def _phase_fraction(path: str) -> float:
    """Stable 0..1 phase for an authored random delay (no process-hash salt)."""
    digest = hashlib.sha256(path.encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "little") / 2 ** 64


def _inline_channels(data: dict):
    """Decode a DAVA AnimationComponent's inline AnimationData into linear tracks.

    AnimationData stores the entity-local translation/rotation/scale of each
    keyframe directly in the scene; unlike `.anim` SimpleMotion clips there is
    no external file. The keys are local offsets relative to the entity's
    TransformComponent, so the writer mounts them at the entity world transform.
    """
    duration = data.get("duration")
    count = data.get("keyCount")
    if not (isinstance(duration, (int, float)) and math.isfinite(duration) and duration > 0
            and type(count) is int and count >= 1):
        raise ValueError("invalid AnimationData duration/keyCount")
    times, translations, rotations, scales = [], [], [], []
    for index in range(count):
        prefix = f"key_{index}_"
        time = data.get(prefix + "time")
        translation = data.get(prefix + "translation")
        rotation = data.get(prefix + "rotation")
        scale = data.get(prefix + "scale")
        if not (isinstance(time, (int, float)) and math.isfinite(time)
                and isinstance(translation, list) and len(translation) == 3
                and all(isinstance(v, (int, float)) and math.isfinite(v) for v in translation)
                and isinstance(rotation, list) and len(rotation) == 4
                and all(isinstance(v, (int, float)) and math.isfinite(v) for v in rotation)
                and isinstance(scale, list) and len(scale) == 3
                and all(isinstance(v, (int, float)) and math.isfinite(v) for v in scale)):
            raise ValueError(f"invalid AnimationData key {index}")
        if times and time <= times[-1]:
            raise ValueError("AnimationData keys must be strictly increasing")
        quaternion = np.asarray(rotation, dtype=np.float64)
        length = float(np.linalg.norm(quaternion))
        if not math.isfinite(length) or length <= 0:
            raise ValueError(f"invalid AnimationData rotation {index}")
        quaternion /= length
        if rotations and float(np.dot(rotations[-1], quaternion)) < 0:
            quaternion = -quaternion
        times.append(float(time))
        translations.append([float(v) for v in translation])
        rotations.append(quaternion.tolist())
        scales.append([float(v) for v in scale])
    if times[0] < 0 or times[-1] > duration + 1e-4:
        raise ValueError("AnimationData key outside duration")
    if times[-1] < duration - 1e-6:
        # Native playback holds the final key until the clip duration ends.
        times.append(float(duration))
        translations.append(translations[-1])
        rotations.append(rotations[-1])
        scales.append(scales[-1])
    return duration, [
        {"times": times, "values": translations, "target": "translation"},
        {"times": times, "values": rotations, "target": "rotation"},
        {"times": times, "values": scales, "target": "scale"},
    ]


def collect_inline_animations(entities, component, data_nodes, variant_labels):
    """Collect uniquely controlled AnimationComponent entities.

    Returns {path: (channels, schedule, variant)} with scene-start delays and
    repeat counts copied from the authoring action. Unsupported/ambiguous
    controllers stay fail-closed and are reported in `skipped`.
    """
    entities = list(entities)
    data_by_id = {}
    for node in data_nodes:
        raw = decode_bytes(node.get("#id"))
        if raw is not None and len(raw) == 8:
            data_by_id[int.from_bytes(raw, "little")] = node
    candidates = {
        id(entity): path for path, entity in entities
        if component(entity, "AnimationComponent") and component(entity, "RenderComponent")
    }
    controls = {}
    if candidates:
        for _, owner in entities:
            for action in (component(owner, "ActionComponent") or {}).values():
                if not isinstance(action, dict) or action.get("act.type") != 6:
                    continue
                target = action.get("act.entityName")
                if not isinstance(target, str):
                    continue
                try:
                    matches = _resolve_targets(owner, target)
                except (KeyError, ValueError):
                    continue
                for match in matches:
                    key = candidates.get(id(match))
                    if key is not None:
                        controls.setdefault(key, []).append((owner, action))

    animations, skipped = {}, {}
    for path, entity in entities:
        animation = component(entity, "AnimationComponent")
        if not animation or not component(entity, "RenderComponent"):
            continue
        try:
            owned_actions = controls.get(path, [])
            enter = [(owner, action) for owner, action in owned_actions
                     if action.get("act.type") == 6
                     and (action.get("act.event") == 1
                          or (action.get("act.event") == 2
                              and action.get("act.userEventId") == "onBattleStart"))]
            if len(owned_actions) != 1 or len(enter) != 1:
                raise ValueError("animation is shared or has an unsupported trigger")
            owner, action = enter[0]
            delay_variation = action.get("act.delayVariation")
            if ((owner is not entity and action.get("act.entityName") != entity.get("name"))
                    or not isinstance(delay_variation, (int, float))
                    or not math.isfinite(delay_variation) or delay_variation < 0
                    or action.get("act.stateActivated") != -1
                    or action.get("act.switchIndex") != -1
                    or action.get("act.motionFrameTime") != 0
                    or action.get("act.stopWhenEmpty") is not False):
                raise ValueError("unsupported scene-added animation action")
            delay = action.get("act.delay")
            motion_speed = action.get("act.motionSpeed")
            repeats = action.get("act.stopAfterNRepeats")
            if (not isinstance(delay, (int, float)) or not math.isfinite(delay) or delay < 0
                    or not isinstance(motion_speed, (int, float))
                    or not math.isfinite(motion_speed) or motion_speed <= 0
                    or type(repeats) is not int or repeats == 0 or repeats < -1):
                raise ValueError("invalid animation timing")
            time_scale = animation.get("animationTimeScale")
            if (not isinstance(time_scale, (int, float)) or not math.isfinite(time_scale)
                    or time_scale <= 0):
                raise ValueError("invalid animationTimeScale")
            animation_id = animation.get("animation")
            data = data_by_id.get(animation_id) if type(animation_id) is int else None
            if data is None:
                raise ValueError("missing AnimationData")
            duration, channels = _inline_channels(data)
            schedule = {
                "delay": float(delay + _phase_fraction(path) * delay_variation),
                "playbackRate": float(time_scale * motion_speed),
                "duration": float(duration),
                "repeats": 0 if repeats == -1 else repeats,
                "rewindOnFinish": False,
            }
            if action.get("act.event") == 2:
                schedule["startEvent"] = "battleStart"
            ancestors = path.split(".#hierarchy")[:-1]
            label = next((variant_labels[key]
                          for key in reversed([*ancestors, path]) if key in variant_labels), None)
            animations[path] = (channels, schedule, label)
        except (ValueError, KeyError, TypeError) as error:
            skipped[path] = f"{entity.get('name')}: {error}"
    return animations, skipped


_IDENTITY_POSE = {
    "translation": [0.0, 0.0, 0.0],
    "rotation": [0.0, 0.0, 0.0, 1.0],
    "scale": [1.0, 1.0, 1.0],
}


def _trs_matrix(translation, rotation, scale):
    x, y, z, w = [float(value) for value in rotation]
    length = math.sqrt(x * x + y * y + z * z + w * w)
    if not math.isfinite(length) or length <= 0:
        raise ValueError("invalid node rotation")
    x, y, z, w = x / length, y / length, z / length, w / length
    matrix = np.eye(4)
    matrix[:3, :3] = np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ]) * np.asarray([float(value) for value in scale], dtype=np.float64)[None, :]
    matrix[:3, 3] = [float(value) for value in translation]
    return matrix


def _node_trs(node):
    return (
        node.get("translation", [0.0, 0.0, 0.0]),
        node.get("rotation", [0.0, 0.0, 0.0, 1.0]),
        node.get("scale", [1.0, 1.0, 1.0]),
    )


def write_inline_animations(glb, animations, node_ids, skipped):
    """Write inline AnimationComponent clips as rigid glTF map motions."""
    schedules = []
    for path, (channels, schedule, variant) in animations.items():
        children = node_ids.get(path, [])
        if not children:
            skipped[path] = "no rigid render batch was exported"
            continue
        try:
            world_values = _node_trs(glb.nodes[children[0]])
            world = dict(zip(("translation", "rotation", "scale"), world_values))
            world_matrix = _trs_matrix(*world_values)
            locals_ = [_trs_matrix(*_node_trs(glb.nodes[index])) for index in children]
            local_matrices = [np.linalg.inv(world_matrix) @ matrix for matrix in locals_]
        except (ValueError, np.linalg.LinAlgError):
            skipped[path] = "unsupported render-node transform"
            continue
        joint_index = len(glb.nodes)
        clip_name = f"wotb-map-inline-{joint_index}"
        glb.nodes.append({
            "name": clip_name, **_IDENTITY_POSE, "children": children,
            "extras": {"mapMotionJoint": True},
        })
        mount = {"name": clip_name + "-mount", **world, "children": [joint_index]}
        if variant is not None:
            mount["extras"] = {"mdVariant": variant}
        glb.nodes.append(mount)
        for index, matrix in zip(children, local_matrices):
            child = glb.nodes[index]
            for key in ("translation", "rotation", "scale"):
                child.pop(key, None)
            child["matrix"] = np.asarray(matrix).T.ravel().tolist()
            child.setdefault("extras", {})["mapMotion"] = True
        animation = {"name": clip_name, "channels": [], "samplers": []}
        try:
            _append_animation_channels(glb, animation, joint_index, channels)
        except ValueError:
            skipped[path] = "unsupported inline animation channel"
            continue
        glb.animations.append(animation)
        schedules.append({"clip": clip_name, "root": mount["name"], **schedule})
    return schedules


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
        values = np.asarray(values, dtype=np.float64)
        if target == "scale":
            if values.ndim == 1:
                values = values[:, None]
            if values.shape[1] == 1:
                values = np.repeat(values, 3, axis=1)
            elif values.shape[1] != 3:
                raise ValueError("Scale channel must be scalar or three-component")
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
