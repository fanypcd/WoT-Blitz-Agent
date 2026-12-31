"""Sample a particle socket's authored joint pose at a projectile's birth."""
from __future__ import annotations

from functools import cache
import math

import numpy as np

from attachment_motion_cues import motion_time
from export_attachment_motion import playback_clock, read_attachment_clip
from export_tank_glb import compose_static, dava_joint_matrix, entity_components, is_pose_node, matrix_trs, nested, quat_mat


def _settled_after(schedule, duration, rate):
    """A finite cue ends in a held pose, or releases the binding on stop."""
    if not schedule:
        return 0.
    last = schedule[-1]
    if last["repeats"] < 0 or "restartFrame" in last:
        return None
    return last["at"] + (duration * last["repeats"] - last.get("frameOffset", 0.)) / rate


class SocketPoses(dict):
    def __init__(self):
        super().__init__()
        self.settled = {}
        self.clips = {}


def _sample_channel(channel, time):
    times, values = channel["times"], channel["values"]
    high = int(np.searchsorted(times, time, side="right"))
    if high == 0:
        return values[0]
    if high == len(times):
        return values[-1]
    a, b = values[high - 1].astype(float), values[high].astype(float)
    fraction = float((time - times[high - 1]) / (times[high] - times[high - 1]))
    if channel["target"] != "rotation":
        return a + fraction * (b - a)
    a /= np.linalg.norm(a)
    b /= np.linalg.norm(b)
    cosine = float(np.dot(a, b))
    if cosine < 0:
        b, cosine = -b, -cosine
    if cosine >= 1:
        return a
    angle = math.acos(cosine)
    return (math.sin((1 - fraction) * angle) * a + math.sin(fraction * angle) * b) / math.sin(angle)


def _joint_pose(skeleton, uid, clip, schedule, rate=1., rewind=False):
    joints = [joint for _, joint in sorted(skeleton["joints"].items(), key=lambda pair: int(pair[0]))]
    matches = [i for i, joint in enumerate(joints) if joint.get("joint.uid") == uid]
    if len(matches) != 1:
        raise ValueError(f"Missing or ambiguous particle socket joint {uid}")
    chain = []
    index = matches[0]
    while True:
        joint = joints[index]
        chain.append((joint["joint.uid"], dava_joint_matrix(joint["joint.bindPose"], uid)))
        parent = joint["joint.parentIndex"]
        if parent == 0xffffff:
            break
        if not 0 <= parent < index:
            raise ValueError(f"Invalid particle socket joint parent {uid}")
        index = parent
    duration, tracks = clip
    channels = {track["uid"]: track["channels"] for track in tracks}
    playback_clock(duration, rate, rewind)
    chain.reverse()

    @cache
    def pose(time):
        cue = next((cue for cue in reversed(schedule) if time is not None and time >= cue["at"]), None)
        clock = motion_time(cue, time, duration, rate, rewind) if cue else None
        result = np.eye(4)
        for name, bind in chain:
            joint_channels = channels.get(name) if clock is not None else None
            if not joint_channels:
                result = result @ bind
                continue
            translation, rotation, scale = matrix_trs(bind, signed_scale=True)
            trs = {"translation": translation, "rotation": rotation, "scale": scale}
            for channel in joint_channels:
                trs[channel["target"]] = _sample_channel(channel, clock)
            local = np.eye(4)
            local[:3, :3] = quat_mat(trs["rotation"]) * np.asarray(trs["scale"])[None, :]
            local[:3, 3] = trs["translation"]
            result = result @ local
        return result

    return pose


def particle_socket_poses(scene, source, motion_starts, initial_transform, *, joint_nodes=None, live=None):
    """Map effects under explicitly bound sockets to object-space pose samplers."""
    if motion_starts is None:
        return {}
    bindings = SocketPoses()
    clips = bindings.clips

    def collect(socket, base, relative=None, joint=None):
        for child in nested(socket):
            components = entity_components(child)
            local = compose_static(relative, components.get("TransformComponent"))
            if "ParticleEffectComponent" in components:
                bindings.settled[id(child)] = None if base is None else base.settled_after
                bindings[id(child)] = (None if base is None else
                                       lambda at, base=base, local=local: base(at) if local is None else base(at) @ local)
                if live is not None:
                    live.pop(id(child), None)
                    if base is not None and joint is not None:
                        live[id(child)] = (joint, np.eye(4) if local is None else local)
            collect(child, base, local, joint)

    def walk(parent, transform):
        for entity in nested(parent):
            comps = entity_components(entity)
            base = (transform if is_pose_node(entity.get("name", ""))
                    else compose_static(transform, comps.get("TransformComponent")))
            table = comps.get("SkeletonJointBindingComponent", {}).get("map", {})
            children = list(nested(entity))
            for row in table.values():
                if not isinstance(row, dict):
                    continue
                matches = [child for child in children if child.get("name") == row.get("entityUid")]
                if len(matches) != 1:
                    for child in matches:
                        collect(child, None)
                    continue
                socket, = matches
                sampler = None
                try:
                    motion = comps["MotionComponent"]
                    schedule = motion_starts.get(id(entity), [{"at": 0., "repeats": -1}])
                    path = (source.parent / (motion["motion.filepath"] + ".dvpl")).resolve()
                    if path not in clips:
                        clips[path] = read_attachment_clip(path)
                    pose = _joint_pose(comps["SkeletonComponent"], row["jointUid"], clips[path], schedule,
                                       motion.get("motion.playbackRate", 1.),
                                       motion.get("simpleMotion.rewindOnFinish", False))
                    sampler = lambda at, pose=pose, base=base: pose(at) if base is None else base @ pose(at)
                    sampler.settled_after = _settled_after(schedule, clips[path][0], motion.get("motion.playbackRate", 1.))
                except (KeyError, OSError, TypeError, ValueError):
                    pass
                # Only bind to the actual exported joint of this skeleton instance.
                # A duplicate row cannot choose which joint owns the socket.
                uid = row.get("jointUid")
                owners = sum(isinstance(item, dict) and item.get("entityUid") == row.get("entityUid")
                             for item in table.values())
                joint = (joint_nodes or {}).get(id(entity), {}).get(uid) if isinstance(uid, str) else None
                collect(socket, sampler if owners == 1 else None, joint=joint)  # no last-row wins
            walk(entity, base)

    walk(scene, initial_transform)
    return bindings
