"""Read the client's authored battle fog track into scene GLB extras."""

from __future__ import annotations

import math
from pathlib import Path

from wotbtools.wotb_sc2 import decode_dvpl


# Steam 11.22.0 DynamicPropertySystem uses 420 minus the live battle timer.
FOG_COUNTDOWN_START = 420
FOG_PROPERTIES = ("fogStart", "fogEnd")


def decode_dynamic_fog(text: str) -> dict:
    """Translate authored segment delays to elapsed keyframe times."""
    import yaml

    source = yaml.safe_load(text)
    if not isinstance(source, dict) or set(source) != set(FOG_PROPERTIES):
        raise ValueError("Expected fogStart and fogEnd property tracks")

    tracks = {}
    for name in FOG_PROPERTIES:
        keys = source[name]
        if not isinstance(keys, list) or not keys:
            raise ValueError(f"{name}: expected a nonempty keyframe list")
        at = 0
        track = []
        for index, key in enumerate(keys):
            if not isinstance(key, dict) or set(key) != {"delay", "value"}:
                raise ValueError(f"{name}[{index}]: expected delay and value")
            delay, value = key["delay"], key["value"]
            # The native interpolator uses the next entry's signed 32-bit
            # delay as its divisor. The supported format starts at time zero.
            if type(delay) is not int or not 0 <= delay <= 2**31 - 1 or (delay == 0) != (index == 0):
                raise ValueError(f"{name}[{index}]: invalid keyframe delay")
            if type(value) not in (float, int) or not math.isfinite(value):
                raise ValueError(f"{name}[{index}]: invalid fog distance")
            at += delay
            track.append([at, value])
        tracks[name] = track
    return {"countdownStart": FOG_COUNTDOWN_START, **tracks}


def load_dynamic_fog(map_directory: Path) -> dict | None:
    """Load the exact optional map resource named by BattleResources::LoadLevel."""
    source = map_directory / "blitz" / "dynamic_fog.yaml"
    packed = source.with_suffix(".yaml.dvpl")
    if packed.is_file():
        return decode_dynamic_fog(decode_dvpl(packed.read_bytes()).decode("utf-8"))
    if source.is_file():
        return decode_dynamic_fog(source.read_text(encoding="utf-8"))
    return None
