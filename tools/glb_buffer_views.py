"""Intern identically encoded glTF buffer views within one asset."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import struct


def append_view(buffer: bytearray, views: list[dict], payload: bytes, *,
                cache: dict | None, role: str) -> int:
    key = None
    if cache is not None:
        key = (role, hashlib.sha256(payload).digest())
        for index in cache.get(key, ()):
            view = views[index]
            start = view["byteOffset"]
            if memoryview(buffer)[start:start + view["byteLength"]] == payload:
                return index
    buffer.extend(b"\x00" * (-len(buffer) % 4))
    offset = len(buffer)
    buffer.extend(payload)
    index = len(views)
    views.append({"buffer": 0, "byteOffset": offset, "byteLength": len(payload)})
    if cache is not None:
        cache.setdefault(key, []).append(index)
    return index


def track_scene(path: Path) -> tuple[bool, int | None]:
    """Read only the GLB JSON declaration of the embedded track scene."""
    with path.open("rb") as file:
        header = file.read(20)
        if len(header) < 20 or header[:4] != b"glTF":
            return False, None
        _, version, _, size, kind = struct.unpack("<4sIII4s", header)
        if version != 2 or kind != b"JSON":
            raise ValueError(f"Invalid GLB JSON header: {path}")
        doc = json.loads(file.read(size))
    scenes = doc.get("scenes", [])
    default = doc.get("scene", 0)
    if not scenes or type(default) is not int or not 0 <= default < len(scenes):
        raise ValueError(f"Invalid default GLB scene: {path}")
    extras = scenes[default].get("extras", {})
    if "wotbTrackDamageScene" not in extras:
        return False, None
    track = extras["wotbTrackDamageScene"]
    if track is not None and (type(track) is not int or not 0 < track < len(scenes)
                              or not scenes[track].get("nodes")):
        raise ValueError(f"Invalid embedded track scene: {path}")
    return True, track
