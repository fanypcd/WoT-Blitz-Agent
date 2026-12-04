"""DVAF rigid-joint animation and authored variants for the Holiday Magic attachment."""
from __future__ import annotations

from functools import cache
from pathlib import Path
import struct

import numpy as np

from export_attachment_effects import animation_clip
from export_tank_camouflage import visit
from export_tank_glb import Glb, decode_bytes, decode_dvpl, nested


HOLIDAY_MAGIC = "~res:/3d/Tanks/Customization/set_dreams_ny24.sc2"
CHANNELS = {0: ("translation", 3, 0), 1: ("rotation", 4, 1), 2: ("scale", 1, 0)}


@cache
def read_rigid_track(path: Path):
    # DAVA AnimationBinaryFormat.md and Animation{Clip,Track,Channel}::Bind.
    payload = decode_dvpl(path.read_bytes())
    header = animation_clip(payload)
    if header["trackCount"] != 1:
        raise ValueError(f"Expected one animated joint: {path.name}")

    def read_string(offset: int) -> tuple[str, int]:
        end = payload.index(0, offset)
        return payload[offset:end].decode("utf-8"), (end + 4) & ~3

    uid, offset = read_string(24)
    _, offset = read_string(offset)
    tag, channels = struct.unpack_from("<4sI", payload, offset)
    offset += 8
    if tag != b"DVAT" or not 1 <= channels <= len(CHANNELS):
        raise ValueError(f"Invalid rigid animation track: {path.name}")
    values = {}
    for _ in range(channels):
        target, tag, dimension, interpolation, compression, count = struct.unpack_from("<B3x4sBBHI", payload, offset)
        offset += 16
        name, expected_dimension, expected_interpolation = CHANNELS[target]
        if (tag != b"DVAC" or name in values or (dimension, interpolation) != (expected_dimension, expected_interpolation)
                or compression or not count or offset + count * (dimension + 1) * 4 > len(payload)):
            raise ValueError(f"Unsupported rigid animation channel: {path.name}/{name}")
        keys = np.frombuffer(payload, dtype="<f4", count=count * (dimension + 1), offset=offset).reshape(count, dimension + 1)
        offset += keys.nbytes
        times, samples = keys[:, 0], keys[:, 1:]
        if (not np.isfinite(keys).all() or times[0] < 0 or times[-1] > header["duration"]
                or np.any(np.diff(times) <= 0)):
            raise ValueError(f"Invalid rigid animation keys: {path.name}/{name}")
        if name == "scale":
            samples = np.repeat(samples, 3, axis=1)
        if name == "rotation":
            lengths = np.linalg.norm(samples, axis=1, keepdims=True)
            if np.any(lengths == 0):
                raise ValueError(f"Invalid joint quaternion: {path.name}")
            samples = samples / lengths
        values[name] = times, samples
    if payload[offset:] != b"\0" * 4:
        raise ValueError(f"Unexpected animation markers: {path.name}")
    return uid, header["duration"], values


def read_attachment_clip(path: Path) -> tuple[float, list[dict]]:
    """Parse a DVAF clip into tracks/channels (dava.engine AnimationBinaryFormat.md)."""
    payload = decode_dvpl(path.read_bytes())
    header = animation_clip(payload)
    offset = 24

    def read_string(pos: int) -> tuple[str, int]:
        end = payload.index(0, pos)
        return payload[pos:end].decode("utf-8"), (end + 4) & ~3

    tracks = []
    for _ in range(header["trackCount"]):
        uid, offset = read_string(offset)
        name, offset = read_string(offset)
        tag, count = struct.unpack_from("<4sI", payload, offset)
        offset += 8
        if tag != b"DVAT" or not 1 <= count <= 3:
            raise ValueError(f"Invalid animation track: {path.name}/{uid}")
        channels = []
        for _ in range(count):
            target = payload[offset]
            offset += 4
            ctag, dimension, interpolation, compression, keys = struct.unpack_from("<4sBBHI", payload, offset)
            offset += 12
            expected = {0: 3, 1: 4, 2: 1}.get(target)
            if (ctag != b"DVAC" or expected is None or dimension != expected
                    or interpolation not in (0, 1) or keys == 0):
                raise ValueError(f"Unsupported animation channel: {path.name}/{uid}")
            stride = 4 * (dimension + 1) + (16 if interpolation == 2 else 0)
            if offset + keys * stride > len(payload):
                raise ValueError(f"Truncated animation keys: {path.name}/{uid}")
            values = np.frombuffer(payload, dtype="<f4", count=keys * (dimension + 1),
                                   offset=offset).reshape(keys, dimension + 1).copy()
            offset += keys * stride
            times = values[:, 0]
            if (not np.isfinite(values).all() or times[0] < 0
                    or times[-1] > header["duration"] or np.any(np.diff(times) <= 0)):
                raise ValueError(f"Invalid animation keys: {path.name}/{uid}")
            samples = values[:, 1:]
            if target == 1:
                lengths = np.linalg.norm(samples, axis=1, keepdims=True)
                if np.any(lengths == 0):
                    raise ValueError(f"Invalid animation quaternion: {path.name}/{uid}")
                samples = samples / lengths
            channels.append({"target": {0: "translation", 1: "rotation", 2: "scale"}[target],
                             "interpolation": interpolation, "times": times, "values": samples})
        tracks.append({"uid": uid, "name": name, "channels": channels})
    return float(header["duration"]), tracks


def _motion_visibility(schedule: list[dict], duration: float) -> list[tuple[float, bool]]:
    frames = {0.: False}
    for i, event in enumerate(schedule):
        at, repeats = event["at"], event["repeats"]
        frames[at] = repeats != 0
        if repeats > 0:
            end = at + repeats * duration
            if i + 1 == len(schedule) or end < schedule[i + 1]["at"]:
                frames[end] = False
    return sorted(frames.items())


def add_attachment_animation(glb: Glb, source: Path, stats: dict, *, initial_clip_pose: bool = False) -> dict | None:
    """Export active MotionComponent clips and optionally apply the authored resting pose."""
    records = stats.get("attachmentSkins", [])
    if not records:
        return None
    clips = {}
    durations = {}
    decoded = {}
    names = set()
    missing = 0
    for record in records:
        motion = record.get("motion")
        if not isinstance(motion, str) or not motion:
            continue
        path = (source.parent / (motion + ".dvpl")).resolve()
        schedule = record.get("schedule")
        if path not in decoded:
            decoded[path] = read_attachment_clip(path)
        duration, tracks = decoded[path]
        if initial_clip_pose:
            # EmoBox's bind pose is the skinning reference. Its untriggered
            # props are retracted in the first pose of their MotionComponent.
            for track in tracks:
                node = record["joints"].get(track["uid"])
                if node is None:
                    continue
                for channel in track["channels"]:
                    sample = channel["values"][0].tolist()
                    if channel["target"] == "scale":
                        sample *= 3
                    glb.nodes[node][channel["target"]] = sample
        if record.get("showDuringMotion"):
            # A popup is visible only during its authored Start/Stop cue,
            # even while the shared lid is open for a different figure.
            node = glb.nodes[record["node"]]
            node.setdefault("extras", {})["wotbAttachmentVisibility"] = _motion_visibility(schedule or [], duration)
        if schedule == []:
            continue
        key = (path, None if schedule is None else tuple((e["at"], e["repeats"]) for e in schedule))
        if key not in clips:
            name = path.stem
            suffix = 2
            while name in names:
                name = f"{path.stem}-{suffix}"
                suffix += 1
            names.add(name)
            clips[key] = {"name": name, "channels": [], "samplers": [], "tracks": tracks, "schedule": schedule}
            durations[key] = duration
        clip = clips[key]
        for track in clip["tracks"]:
            node = record["joints"].get(track["uid"])
            if node is None:
                missing += 1
                continue
            for channel in track["channels"]:
                samples = channel["values"]
                if channel["target"] == "scale" and samples.shape[1] == 1:
                    samples = np.repeat(samples, 3, axis=1)
                times = channel["times"]
                start = glb._view(times.astype("<f4").tobytes())
                start_index = glb.add_resource(glb.accessors, {"bufferView": start, "componentType": 5126,
                                      "type": "SCALAR", "count": len(times),
                                      "min": [float(times[0])], "max": [float(times[-1])]})
                values = glb._view(samples.astype("<f4").tobytes())
                value_index = glb.add_resource(glb.accessors, {"bufferView": values, "componentType": 5126,
                                      "type": "VEC4" if channel["target"] == "rotation" else "VEC3",
                                      "count": len(samples)})
                clip["channels"].append({"sampler": len(clip["samplers"]),
                                         "target": {"node": node, "path": channel["target"]}})
                clip["samplers"].append({"input": start_index, "output": value_index,
                                         "interpolation": "LINEAR"})
    out = []
    for key, clip in clips.items():
        if not clip["channels"]:
            continue
        glb.animations.append({"name": clip["name"], "channels": clip["channels"],
                               "samplers": clip["samplers"]})
        out.append({"name": clip["name"], "schedule": clip["schedule"],
                    "duration": durations[key], "channels": len(clip["channels"])})
    if missing:
        stats["attachment_animation_unbound"] = stats.get("attachment_animation_unbound", 0) + missing
    if not out:
        return None
    extras = {"wotbAttachmentDuration": max(item["duration"] for item in out)}
    schedules = {item["name"]: item["schedule"] for item in out if item["schedule"] is not None}
    if schedules:
        extras["wotbAttachmentMotion"] = schedules
    return extras


def holiday_magic_states(scene: dict) -> tuple[dict, tuple[int, ...]]:
    scripts = scene["#sceneComponents"]["0000"]["ssc.scripts"]
    matches = []
    for entity, components, _ in visit(scene):
        switch = components.get("StateSwitcherComponent")
        scenario = components.get("ScenarioComponent")
        if not switch or switch.get("ssc.activeState") != -1 or not scenario:
            continue
        nodes = scripts[scenario["scenario.scriptId"]]["nodes"]
        for node in nodes.values():
            if node["node"].get("scenarioFunctionNode.functionName") != "ActivateState":
                continue
            by_pin = {link["pinIn"]: nodes[link["target"]]["node"] for link in node["connections"].values()}
            if (by_pin["exec"].get("ScenarioEventNode.eventName") == "Added"
                    and by_pin["state"].get("scenarioFunctionNode.functionName") == "Random"
                    and by_pin["entity"].get("scenarioSceneInfoNode.infoKind") == "GetCurrentEntity"):
                states = tuple(range(switch["ssc.statesCount"]))
                children = {child.get("name") for child in nested(entity)}
                state_names = {switch[f"ssc.state{i}"] for i in states}
                if states and len(state_names) == len(states) and state_names <= children:
                    matches.append((switch, states))
    if len(matches) != 1:
        raise ValueError("Expected one Holiday Magic Added/Random/ActivateState scenario")
    return matches[0]


def add_holiday_magic_motion(glb: Glb, scene: dict, source: Path, *, first_node: int = 0) -> dict:
    nodes = {node["name"]: i for i, node in enumerate(glb.nodes[first_node:], first_node) if "mesh" not in node}
    clip = {"name": "Holiday Magic", "channels": [], "samplers": []}
    inputs = {}
    loop_starts = set()
    durations = set()
    scripts = scene["#sceneComponents"]["0000"]["ssc.scripts"]

    def accessor(samples: np.ndarray, kind: str, *, times: bool = False) -> int:
        view = glb._view(samples.astype("<f4").tobytes())
        entry = {"bufferView": view, "componentType": 5126, "type": kind, "count": len(samples)}
        if times:
            entry.update(min=[float(samples[0])], max=[float(samples[-1])])
        return glb.add_resource(glb.accessors, entry)

    for entity, comps, transform in visit(scene):
        name = entity.get("name")
        motion = comps.get("MotionComponent")
        if name not in nodes or not motion:
            continue
        path = (source.parent / (motion["motion.filepath"] + ".dvpl")).resolve()
        uid, duration, channels = read_rigid_track(path)
        durations.add(duration)
        joints = comps["SkeletonComponent"]["joints"]
        parent, joint = joints["0000"], joints["0001"]
        ro = comps["RenderComponent"]["rc.renderObj"]
        lod = [i for i in range(ro["ro.batchCount"]) if ro[f"rb{i}.lodIndex"] in (0, -1)]
        if (len(joints) != 2 or joint["joint.uid"] != uid or joint["joint.parentIndex"] != 0
                or parent["joint.parentIndex"] != 0xffffff or ro["##name"] != "SkinnedMesh"
                or any(decode_bytes(ro.get(f"skinnedObject.batch{i}.targetsData")) != b"\x01\0\0\0" for i in lod)):
            raise ValueError(f"Unsupported rigid joint binding: {name}")
        m = np.eye(4) if transform is None else transform
        bind = np.asarray(joint["joint.bindPose"], dtype=float).T
        if not np.allclose(bind[:3, :3], np.eye(3), rtol=0, atol=1e-6):
            raise ValueError(f"Unexpected animated joint bind basis: {name}")
        # export_visual bakes entity transforms into mesh vertices. Conjugate the native
        # parent * animated joint * inverse bind by that same entity transform.
        root = glb.nodes[nodes[name]]
        tail = glb.node(name + "_inverse_bind", children=root["children"])
        glb.nodes[tail]["matrix"] = (np.asarray(joint["joint.invBindPose"], dtype=float).T @ np.linalg.inv(m)).T.ravel().tolist()
        animated = glb.node(name + "_joint", children=[tail])
        glb.nodes[animated]["translation"] = bind[:3, 3].tolist()
        head = glb.node(name + "_bind_parent", children=[animated])
        glb.nodes[head]["matrix"] = (m @ np.asarray(parent["joint.bindPose"], dtype=float).T).T.ravel().tolist()
        root["children"] = [head]
        for channel, (times, values) in channels.items():
            key = (path, channel)
            if key not in inputs:
                inputs[key] = (accessor(times, "SCALAR", times=True), accessor(values, "VEC4" if channel == "rotation" else "VEC3"))
            start, end = inputs[key]
            clip["channels"].append({"sampler": len(clip["samplers"]), "target": {"node": animated, "path": channel}})
            clip["samplers"].append({"input": start, "output": end, "interpolation": "LINEAR"})
        script = scripts[comps["ScenarioComponent"]["scenario.scriptId"]]["nodes"] if "ScenarioComponent" in comps else None
        # The body carries its Motion component while the enclosing attachment's script
        # starts it. The magic actors declare the same loop boundary in their own script.
        if script:
            for node in script.values():
                if node["node"].get("scenarioFunctionNode.functionName") == "MotionSetFrame":
                    loop_starts.add(node["node"]["defaults"]["timeElapsed"]["any.value"])
    if not clip["channels"] or len(loop_starts) != 1 or len(durations) != 1:
        raise ValueError("Holiday Magic animation or loop boundary missing")
    loop_start = loop_starts.pop()
    duration = durations.pop()
    if not 0 <= loop_start < duration:
        raise ValueError("Invalid Holiday Magic loop boundary")
    glb.animations.append(clip)
    return {"wotbAttachmentLoopStart": loop_start, "wotbAttachmentDuration": duration}
