"""DVAF rigid-joint animation and authored variants for the Holiday Magic attachment."""
from __future__ import annotations

from functools import cache
from math import isfinite
from pathlib import Path
import struct

import numpy as np

from attachment_motion_cues import cue_key
from export_attachment_effects import animation_clip
from export_tank_camouflage import visit
from export_tank_glb import Glb, decode_bytes, decode_dvpl, nested


HOLIDAY_MAGIC = "~res:/3d/Tanks/Customization/set_dreams_ny24.sc2"
CHANNELS = {0: ("translation", 3, 0), 1: ("rotation", 4, 1), 2: ("scale", 1, 0)}


def _parse_dvaf(path: Path, *, single_rigid: bool = False, joint_uids: frozenset[str] | None = None) -> tuple[float, list[dict]]:
    """Parse a DVAF clip into tracks/channels (dava.engine AnimationBinaryFormat.md)."""
    payload = decode_dvpl(path.read_bytes())
    header = animation_clip(payload)
    version = struct.unpack_from("<I", payload, 4)[0]
    if single_rigid and header["trackCount"] != 1:
        raise ValueError(f"Expected one animated joint: {path.name}")
    offset = 24

    def read_string(pos: int) -> tuple[str, int]:
        end = payload.index(0, pos)
        return payload[pos:end].decode("utf-8"), (end + 4) & ~3

    tracks = []
    for _ in range(header["trackCount"]):
        uid, offset = read_string(offset)
        name, offset = read_string(offset)
        if offset + 8 > len(payload):
            raise ValueError(f"Truncated animation track: {path.name}/{uid}")
        tag, count = struct.unpack_from("<4sI", payload, offset)
        offset += 8
        if tag != b"DVAT" or not 1 <= count <= len(CHANNELS):
            raise ValueError(f"Invalid animation track: {path.name}/{uid}")
        channels = []
        seen: set[str] = set()
        for _ in range(count):
            if offset + 16 > len(payload):
                raise ValueError(f"Truncated animation channel: {path.name}/{uid}")
            target, ctag, dimension, interpolation, compression, keys = struct.unpack_from("<B3x4sBBHI", payload, offset)
            offset += 16
            spec = CHANNELS.get(target)
            if spec is None:
                raise ValueError(f"Unsupported animation channel: {path.name}/{uid}")
            cname, expected_dimension, expected_interpolation = spec
            # DVAC carries an explicit target and element count. DVAF v2
            # encodes a scale as XYZ instead of a uniform scalar.
            if version == 2 and cname == "scale":
                expected_dimension = 3
            if (ctag != b"DVAC" or dimension != expected_dimension or interpolation != expected_interpolation
                    or compression != 0 or keys == 0 or cname in seen):
                raise ValueError(f"Unsupported animation channel: {path.name}/{uid}/{cname}")
            seen.add(cname)
            stride = 4 * (dimension + 1)
            if offset + keys * stride > len(payload):
                raise ValueError(f"Truncated animation keys: {path.name}/{uid}")
            values = np.frombuffer(payload, dtype="<f4", count=keys * (dimension + 1),
                                   offset=offset).reshape(keys, dimension + 1).copy()
            offset += keys * stride
            times, samples = values[:, 0], values[:, 1:]
            if (not np.isfinite(times).all() or times[0] < 0
                    or times[-1] > header["duration"] or np.any(np.diff(times) <= 0)):
                raise ValueError(f"Invalid animation keys: {path.name}/{uid}/{cname}")
            if joint_uids is not None and uid not in joint_uids:
                # No active SimpleMotion owner can sample this track. Keep
                # its identity and diagnose non-finite data, never copy
                # samples (including unused NaNs) to glTF accessors.
                channels.append({"target": cname, "outside": True,
                                 "nonFinite": not np.isfinite(samples).all()})
                continue
            if not np.isfinite(samples).all():
                raise ValueError(f"Invalid animation samples: {path.name}/{uid}/{cname}")
            if target == 1:
                lengths = np.linalg.norm(samples, axis=1, keepdims=True)
                if np.any(lengths == 0) or not np.isfinite(lengths).all():
                    raise ValueError(f"Invalid animation quaternion: {path.name}/{uid}")
                samples = samples / lengths
            channels.append({"target": cname, "interpolation": interpolation, "times": times, "values": samples})
        tracks.append({"uid": uid, "name": name, "channels": channels})
    if payload[offset:] != b"\0" * 4:
        raise ValueError(f"Unexpected animation markers: {path.name}")
    return float(header["duration"]), tracks


@cache
def read_rigid_track(path: Path):
    duration, tracks = _parse_dvaf(path, single_rigid=True)
    track = tracks[0]
    values = {
        ch["target"]: (ch["times"], np.repeat(ch["values"], 3, axis=1)
                       if ch["target"] == "scale" and ch["values"].shape[1] == 1 else ch["values"])
        for ch in track["channels"]
    }
    return track["uid"], duration, values


def read_attachment_clip(path: Path, *, joint_uids: frozenset[str] | None = None) -> tuple[float, list[dict]]:
    """Parse a DVAF clip into tracks/channels (dava.engine AnimationBinaryFormat.md)."""
    return _parse_dvaf(path, joint_uids=joint_uids)


def _motion_visibility(schedule: list[dict], duration: float, rate: float = 1.) -> list[tuple[float, bool]]:
    frames = {0.: False}
    for i, event in enumerate(schedule):
        at, repeats = event["at"], event["repeats"]
        frames[at] = repeats != 0
        if repeats > 0 and "restartFrame" not in event:
            end = at + (repeats * duration - event.get("frameOffset", 0.)) / rate
            if i + 1 == len(schedule) or end < schedule[i + 1]["at"]:
                frames[end] = False
    return sorted(frames.items())


def playback_clock(duration, rate=1., rewind=False):
    if (type(rewind) is not bool or not all(type(v) in (int, float) and isfinite(v) and v > 0
                                          for v in (duration, rate)) or not 0 < duration / rate < float("inf")):
        raise ValueError("Invalid motion clock")
    return {"duration": duration, "playbackRate": rate, "rewindOnFinish": rewind}


def _skin_owner(glb: Glb, record: dict) -> int | None:
    """Only a complete ordered SC2 joint inventory proves a track is outside this skin."""
    if "skin" not in record:
        return None
    index = record["skin"]
    if type(index) is not int or not 0 <= index < len(glb.skins):
        raise ValueError("Invalid motion skin index")
    skin = glb.skins[index]
    uids = skin.get("extras", {}).get("wotbJointUids")
    if uids is None:
        return None
    nodes = skin["joints"]
    if (not uids or len(uids) != len(nodes) or not all(isinstance(u, str) and u for u in uids)
            or len(set(uids)) != len(uids) or len(set(nodes)) != len(nodes)
            or dict(zip(uids, nodes)) != record["joints"]):
        raise ValueError("Inconsistent motion skin inventory")
    return index


def _motion_data(glb, source, record, decoded):
    motion = record["motion"]
    path = (source.parent / (motion + ".dvpl")).resolve()
    skin = _skin_owner(glb, record)
    scope = frozenset(record["joints"]) if skin is not None else None
    decode_key = (path, scope)
    if decode_key not in decoded:
        decoded[decode_key] = read_attachment_clip(path, joint_uids=scope)
        uids = [track["uid"] for track in decoded[decode_key][1]]
        if not all(isinstance(uid, str) and uid for uid in uids) or len(set(uids)) != len(uids):
            raise ValueError(f"Missing or duplicate DVAF track UID: {path.name}")
    duration, tracks = decoded[decode_key]
    return path, skin, duration, tracks


def _delay_group_bound(glb, source, records, decoded):
    # Even a fixed sibling must animate. A non-empty UID inventory alone
    # does not imply that a single channel in the actual DVAF binds to it.
    for record in records:
        _, skin, _, tracks = _motion_data(glb, source, record, decoded)
        if skin is None or not any(t["channels"] and record["joints"].get(t["uid"]) is not None for t in tracks):
            return False
    return True


def _original_schedule(record):
    if "previewDelay" not in record:
        return record
    # Only an unscheduled owner was eligible for a display delay.
    original = dict(record, schedule=None)
    del original["previewDelay"]
    return original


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
    empty_skins = 0
    if any("previewDelay" in r for r in records) and not _delay_group_bound(glb, source, records, decoded):
        records = [_original_schedule(r) for r in records]
        stats["attachmentSkins"] = records
    for record in records:
        motion = record.get("motion")
        if not isinstance(motion, str) or not motion:
            continue
        schedule = record.get("schedule")
        path, skin, duration, tracks = _motion_data(glb, source, record, decoded)
        clock = playback_clock(duration, record.get("playbackRate", 1.), record.get("rewindOnFinish", False))
        period = duration / clock["playbackRate"]
        if initial_clip_pose:
            # EmoBox's bind pose is the skinning reference. Its untriggered
            # props are retracted in the first pose of their MotionComponent.
            for track in tracks:
                node = record["joints"].get(track["uid"])
                if node is None:
                    continue
                for channel in track["channels"]:
                    sample = channel["values"][0].tolist()
                    if channel["target"] == "scale" and len(sample) == 1:
                        sample *= 3
                    glb.nodes[node][channel["target"]] = sample
        if record.get("showDuringMotion"):
            # A popup is visible only during its authored Start/Stop cue,
            # even while the shared lid is open for a different figure.
            node = glb.nodes[record["node"]]
            node.setdefault("extras", {})["wotbAttachmentVisibility"] = _motion_visibility(
                schedule or [], duration, clock["playbackRate"])
        if schedule == []:
            continue
        preview_delay = record.get("previewDelay")
        key = (path, clock["playbackRate"], clock["rewindOnFinish"],
               preview_delay["owner"] if preview_delay else None,
               None if schedule is None else tuple(cue_key(e, duration) for e in schedule))
        if key not in clips:
            name = path.stem
            suffix = 2
            while name in names:
                name = f"{path.stem}-{suffix}"
                suffix += 1
            names.add(name)
            bindings = [{"uid": t["uid"], "paths": [c["target"] for c in t["channels"]], "targets": []}
                        for t in tracks]
            clips[key] = {"name": name, "channels": [], "samplers": [], "schedule": schedule,
                          "binding": {"schema": 1, "owners": 0, "unboundOwners": 0, "tracks": bindings}}
            clips[key]["clock"] = clock
            clips[key]["previewDelay"] = preview_delay
            durations[key] = period
        clip = clips[key]
        binding = clip["binding"]
        binding["owners"] += 1
        if skin is not None:
            owners = binding.setdefault("skins", [])
            if skin in owners:
                raise ValueError("Duplicate motion skin owner")
            owners.append(skin)
        before = len(clip["channels"])
        for track, record_track in zip(tracks, binding["tracks"], strict=True):
            non_finite = [c["target"] for c in track["channels"] if c.get("nonFinite")]
            if non_finite:
                record_track["nonFiniteOutside"] = non_finite
            node = record["joints"].get(track["uid"])
            if node is None:
                continue
            record_track["targets"].append(node)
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
        if len(clip["channels"]) == before:
            binding["unboundOwners"] += 1
            empty_skins += 1
    out = []
    for key, clip in clips.items():
        # A DVAF can distribute tracks across several skeletons. Only
        # combine coverage for one file with the exact same cue schedule.
        binding = clip["binding"]
        unused = sum(len(t["paths"]) for t in binding["tracks"] if not t["targets"])
        # SimpleMotion binds *from* each skeleton by exact joint UID. Shared
        # clips may contain other props, LODs or inactive state branches.
        # Do not claim coverage for an empty owner or an unproven inventory.
        if len(binding.get("skins", ())) == binding["owners"] and not binding["unboundOwners"]:
            binding["schema"] = 2
            if unused:
                stats["attachment_animation_outside_skin"] = stats.get("attachment_animation_outside_skin", 0) + unused
        else:
            if any(t.get("nonFiniteOutside") for t in binding["tracks"]):
                raise ValueError("Cannot exclude invalid samples without motion ownership")
            binding.pop("skins", None)
            missing += unused
        if not clip["channels"]:
            continue
        extras = {"wotbMotionBinding": binding, "wotbMotionClock": clip["clock"]}
        if delay := clip["previewDelay"]:
            if binding["schema"] != 2 or binding["skins"] != [delay["skin"]]:
                raise ValueError("Unverified delay binding")
            extras["wotbPreviewDelay"] = delay
        glb.animations.append({"name": clip["name"], "channels": clip["channels"],
                               "samplers": clip["samplers"], "extras": extras})
        out.append({"name": clip["name"], "schedule": clip["schedule"],
                    "duration": durations[key], "channels": len(clip["channels"])})
    if missing:
        stats["attachment_animation_unbound"] = stats.get("attachment_animation_unbound", 0) + missing
    if empty_skins:
        stats["attachment_unbound_skins"] = stats.get("attachment_unbound_skins", 0) + empty_skins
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
    from attachment_scenario_trace import ScenarioSession

    nodes = {node["name"]: i for i, node in enumerate(glb.nodes[first_node:], first_node) if "mesh" not in node}
    clip = {"name": "Holiday Magic", "channels": [], "samplers": []}
    inputs = {}
    loop_starts = set()
    durations = set()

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
        # Both ActionComponent and Scenario must actually start the selected
        # actor, then set its frame and restart it at the end of the DVAF.
        owner = entity["id"]
        host = ScenarioSession(scene, [], clips={motion["motion.filepath"]: duration})
        report = host.run([{"owner": owner, "added": True, "at": 0.}], duration)
        events = report["events"]
        if (report["status"] != "ok" or len(events) != 2 or events[0]["commands"] != [(6, owner, 1)]
                or events[1]["at"] != duration or len(events[1]["commands"]) != 2
                or events[1]["commands"][0][:2] != ("MotionSetFrame", owner)
                or events[1]["commands"][1] != (6, owner, 1)):
            raise ValueError("Unresolved motion restart on " + name)
        loop_starts.add(events[1]["commands"][0][2])
    if not clip["channels"] or len(loop_starts) != 1 or len(durations) != 1:
        raise ValueError("Holiday Magic animation or loop boundary missing")
    loop_start = loop_starts.pop()
    duration = durations.pop()
    if not 0 <= loop_start < duration:
        raise ValueError("Invalid Holiday Magic loop boundary")
    glb.animations.append(clip)
    return {"wotbAttachmentLoopStart": loop_start, "wotbAttachmentDuration": duration}
