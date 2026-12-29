"""Compact birth parameters for seekable inherited mesh and sprite particles.

Each row has at most one live mesh. The consumer samples a deterministic
preview stream, not the client's unobserved global random generator.
"""
from __future__ import annotations

import math
import random

import numpy as np

from export_map_ambient_sprites import ATTACHMENT_BLENDING, _emission_quat


def _number(value):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("Invalid mesh scalar")
    return value


def _vector(value, length):
    if not isinstance(value, (list, tuple)) or len(value) != length:
        raise ValueError("Invalid mesh vector")
    return [_number(v) for v in value]


def _property(layer, key, default, segments, *, scale=1.):
    """Preserve birth variation (one draw per vector) and native over-life keys."""
    n = len(default)
    value = _vector(layer.get(key, default), n)
    row = {"base": [v * scale for v in value]}
    if key + "Variation" in layer:
        delta = _vector(layer[key + "Variation"], n)
        row["spread"] = [v * scale for v in delta]
    raw = layer.get(key + "OverLife")
    if raw is not None:
        if isinstance(raw, list) and len(raw) == n + 1 and raw[0] == 2:
            curves = [segments([2, axis]) for axis in raw[1:]]
        else:
            curves = [segments(v) for v in _vector(raw, n)]
        if not all(curves):
            raise ValueError("Invalid mesh over-life curve")
        row["curves"] = curves
    return row


def _xyz(layer, name, default, segments, *, scale=1.):
    # 3D properties place their suffix *after* Variation / OverLife.
    values = {name + suffix: layer[name + suffix + "3d"] for suffix in ("", "Variation", "OverLife")
              if name + suffix + "3d" in layer}
    curve = name + "OverLife3ds"
    if curve in layer:
        values[name + "OverLife"] = layer[curve]
    return _property(values, name, default, segments, scale=scale)


def _noise(layer, segments):
    keys = ["noiseScale"]
    if layer.get("enableNoiseScroll"):
        keys.extend(("noiseUScrollSpeed", "noiseVScrollSpeed"))
    values = {"base": [0., 0., 0.], "spread": [0., 0., 0.], "curves": [segments(1.)] * 3}
    for i, key in enumerate(keys):
        values["base"][i] = _number(layer.get(key, 0.))
        values["spread"][i] = _number(layer.get(key + "Variation", 0.))
        values["curves"][i] = segments(layer.get(key + "OverLife", 1.))
        if values["curves"][i] is None:
            raise ValueError("Invalid noise curve")
    return values


def _color(layer, segments):
    rgba = layer.get("colorOverLife", layer.get("colorRandom", 0xffffffff))
    if type(rgba) is int and 0 <= rgba <= 0xffffffff:
        channels = [segments(((rgba >> shift) & 255) / 255) for shift in (24, 16, 8, 0)]
    elif isinstance(rgba, list) and len(rgba) == 5 and rgba[0] == 2 and "colorOverLife" in layer:
        channels = [segments([2, axis]) for axis in rgba[1:]]
    else:
        raise ValueError("Invalid mesh color")
    if "alphaOverLife" in layer:
        channels[3] = segments(layer["alphaOverLife"])
    if not all(channels):
        raise ValueError("Unsupported mesh color curve")
    return channels


def first_tick(seconds, *, strict=True):
    # Compare tick / 60 with the source value, just as a per-tick loop
    # would. Multiplication can land on either side of an exact boundary.
    tick = round(seconds * 60)
    advance = tick / 60 <= seconds if strict else tick / 60 < seconds
    return tick + int(advance)


def _births(layer, clock, start, end, duration, life):
    """Single layers refill only after death. Bind finite rate bursts one row per birth."""
    first = first_tick(start)
    last = first_tick(min(end, duration)) - 1
    if first > last:
        return None
    if layer.get("isSingle") is True:
        finish = min(end, duration)
        if layer.get("isLooped"):
            gap = _number(layer.get("deltaTime", 0.))
            finish = min(_number(layer.get("loopEndTime")), duration)
            if gap < 0 or finish < first / 60 or gap > 1e6:
                return None
            loop = {"gap": gap, "finish": finish}
            if layer.get("deltaVariation") or layer.get("loopVariation"):
                gap_spread = _number(layer.get("deltaVariation", 0.))
                active_spread = _number(layer.get("loopVariation", 0.))
                shortest = first_tick(gap + (end - start))
                if (finish * 60 / shortest >= 65536 or not 0 <= gap_spread <= 1e6
                        or not 0 <= active_spread <= 1e6):
                    return None
                loop.update(gapSpread=gap_spread, activeSpread=active_spread)
            clock["loop"] = loop
        # Bound the number of births even under the shortest possible life.
        # A steady window with constant lifetime is random-access.
        direct = not clock["lifeSpread"] and finish <= end
        if not direct and (finish - start) * 60 / first_tick(life, strict=False) >= 65536:
            return None
        return [None]
    if layer.get("isSingle") is not False or layer.get("isLooped") or last - first >= 60 * 1024:
        return None
    rate = _number(layer.get("number"))
    variation = _number(layer.get("numberVariation", 0.))
    if rate < 0 or variation < 0 or not math.isfinite(rate + variation):
        return None
    rng, pending, result = random.Random(clock["seed"]), 0., []
    for tick in range(first, last + 1):
        pending += (rate + variation * rng.random()) / 60
        count = math.floor(pending + 1e-9)
        if len(result) + count > 64:
            return None
        result.extend([tick] * count)
        pending -= count
    return result or None


def _spin(layer, clock, segments):
    clock["angle"] = _xyz(layer, "angle", [0.] * 3, segments, scale=math.pi / 180)
    clock["spin"] = _xyz(layer, "spin", [0.] * 3, segments, scale=math.pi / 180)
    clock["randomSpin"] = bool(layer.get("randomSpinDirection"))


def _erosion(layer, emitter, transform, scale, duration, segments):
    """Detached, stationary Y-facing point bursts with an authored erosion line."""
    # WGC 0xb82851 and 0x6f328e enable ALPHA_EROSION by the presence
    # of the property line, not by a separate enableAlphaErosion flag.
    last_death = _number(layer["endTime"]) + _number(layer["life"]) + _number(layer.get("lifeVariation", 0.))
    if (emitter.get("type") != 0 or emitter.get("shockwaveMode") != 0
            or layer.get("layerType") != "mesh" or layer.get("particleOrientation") != 4
            or layer.get("blending") != 1 or layer.get("cullMode") != 0
            or not np.array_equal(transform[:3, :3], np.eye(3)) or scale != 1
            or any(layer.get(k) is not False for k in (
                "inheritPosition", "inheritChangesRotation", "inheritChangesScale", "isSingle", "isLooped",
                "enableFog", "softParticles", "enableFlow", "enableMask", "enableNoise", "enableFrameBlend",
                "enableUvScroll", "enableUvScale", "useFresToAlpha", "useVertexColor"))
            or any(layer.get(k) for k in ("numberVariation", "autoFPS", "animSpeedOverLife", "colorRandom"))
            or _number(layer["startTime"]) != 0 or last_death > duration):
        raise ValueError("Unbound mesh erosion")
    # Use only integral birth ticks and a constant acceleration. The client
    # samples acceleration at zero (0xb9df73) and erosion at age/life
    # (0xb69ff9). Preserve signed keys; clamp and pack *after* interpolation.
    rate = _number(layer["number"])
    acceleration = _number(layer["alphaErosionAcceleration"])
    if not 0 < rate <= 60 or 60 % rate or not 0 <= acceleration <= float(np.finfo(np.float32).max):
        raise ValueError("Invalid mesh erosion parameters")
    return erosion_curve(layer["alphaErosionOverLife"], segments), acceleration


def erosion_curve(raw, segments):
    """Keep the signed curve intact until sampling, before packing vertex alpha."""
    limit = float(np.finfo(np.float32).max)
    if (not isinstance(raw, list) or len(raw) != 2 or type(raw[0]) is not int or raw[0] != 2
            or not isinstance(raw[1], list) or not 1 <= len(raw[1]) <= 64
            or not all(isinstance(key, list) and key and type(key[0]) is int and key[0] in (0, 1, 2)
                       and all(type(v) in (int, float) and math.isfinite(v) for v in key) for key in raw[1])):
        raise ValueError("Invalid erosion parameters")
    curve = segments(raw)
    if (not curve or curve["keys"][0][0] != 0 or curve["keys"][-1][0] > 1
            or any(not abs(v) <= limit for key in curve["keys"] for v in key)):
        raise ValueError("Invalid erosion curve")
    return curve


def _stationary(layer, emitter, *, detached=False):
    return (emitter.get("type") in (0, 1) and not emitter.get("shortEffect")
            and not emitter.get("generateOnSurface") and not emitter.get("emissionVelocityVector")
            and (detached or layer.get("particleOrientation") in (1, 8, 24)) and layer.get("cullMode") in (0, 1, 2)
            and layer.get("blending") in (1, 2, 3, 7)
            and layer.get("inheritPosition") is (not detached) and layer.get("inheritChangesRotation") is (not detached)
            and not any(layer.get("pivotPoint3d") or ())
            and not any(layer.get(k) for k in (
                "velocity", "velocityVariation", "velocityOverLife", "forces", "simplifiedForces", "applyGlobalForces",
                "isLong", "useThreePointGradient", "enableAlphaRemap", "enableFlowAnimation", "enableNoiseAnimation",
                "enableVertexAnimation", "foregroundEffect", "waterDeformation", "angleOverLife3d",
                "usePerspectiveMapping", "enableAlphaErosion"))
            and not (layer.get("enableFlow") and any(layer.get(k) for k in (
                "flowSpeedVariation", "flowOffsetVariation", "flowSpeedOverLife", "flowOffsetOverLife"))))


def timed_mesh_entries(layer, emitter, transform, position, scale, duration, offset, segments, *, detached=False):
    """Fallback for combinations not representable by a short baked pose."""
    if not _stationary(layer, emitter, detached=detached):
        return None
    try:
        start, end, life = (_number(layer.get(k)) for k in ("startTime", "endTime", "life"))
        spread = _number(layer.get("lifeVariation", 0.))
        if not (0 <= start < end <= 1e6 and 0 < life <= life + spread <= 1e6
                and spread >= 0 and start < duration <= 1e6):
            return None
        orient = layer["particleOrientation"]
        basis = transform[:3, :3] / scale
        seed = random.Random(str(layer.get("name", ""))).randrange(1 << 20)
        clock = {"schema": 2, "seed": seed, "lifeSpread": spread,
                 "facing": None if orient == 1 else basis.T.ravel().tolist()}
        if detached:
            clock["erosion"], clock["erosionAcceleration"] = _erosion(
                layer, emitter, transform, scale, duration, segments)
            # 0xb935ca selects index 2. The mesh iterator (0xb64629,
            # 0xb6949d) reads Z, X, then Z cross X as its column basis.
            clock["facing"] = basis[:, [2, 0, 1]].T.ravel().tolist()
        ticks = _births(layer, clock, start, end, duration, life)
        if not ticks:
            return None
        if emitter["type"] == 1:
            if emitter.get("emissionVector", [0., 0., 1.]) != [0., 0., 1.]:
                return None
            size = _vector(emitter.get("size"), 3)
            clock["box"] = (basis * np.array(size)).T.ravel().tolist()
        clock["size"] = _xyz(layer, "size", [1.] * 3, segments)
        _spin(layer, clock, segments)
        clock["randomFrame"] = bool(layer.get("randomFrameOnStart"))
        if layer.get("frameOverLifeEnabled") and layer.get("animSpeedOverLife") is not None:
            clock["frameSpeed"] = segments(layer["animSpeedOverLife"])
            if not clock["frameSpeed"]:
                return None
        for name, flag, default in (("uvScrollSpeed", "enableUvScroll", 0.), ("uvScale", "enableUvScale", 1.),
                                    ("maskUvScrollSpeed", "enableMaskUvScroll", 0.),
                                    ("maskUvScale", "enableMaskUvScale", 1.)):
            if layer.get(flag) and (not name.startswith("mask") or layer.get("enableMask")):
                clock[name] = _property(layer, name, [default, default], segments)
        if layer.get("enableNoise"):
            clock["noise"] = _noise(layer, segments)
        rgba = _color(layer, segments)
    except (KeyError, ValueError, TypeError, OverflowError):
        return None
    clock["color"] = rgba[:3]
    matrix = np.eye(4)
    matrix[:3, 3] = position
    row = {"matrix": matrix.T.ravel().tolist(), "sortOrigin": position.tolist(),
           "blend": ATTACHMENT_BLENDING[layer["blending"]], "doubleSided": layer["cullMode"] == 0,
           "backSide": layer["cullMode"] == 1, "ignoreWorldScale": True, "worldFacing": orient == 24,
           "color": [1., 1., 1.], "alphaRamp": [[0, 1, 0, 0]], "alphaSteps": 0, "alphaSegments": rgba[3],
           "single": True, "rate": 1, "life": life, "start": start, "end": end,
           "duration": duration, "offset": offset}
    if ticks == [None]:
        return [{**row, "motion": clock}]
    return [{**row, "motion": {**clock, "birthTick": tick, "seed": (seed + i) % (1 << 20)}}
            for i, tick in enumerate(ticks)]


def _uniform_drag(layer, last):
    """Isotropic infinite drag commutes with the emitter basis."""
    drag = []
    for force in layer.get("forces") or ():
        if force.get("forceIsActive") is False:
            continue
        x, y, z = _vector(force.get("dragForceLine"), 3)
        if (force.get("forceType") != "drag" or not force.get("dragForceInfinityRange")
                or force.get("killParticles") or force.get("isGlobal") or x != y or y != z or x < 0
                or _number(force.get("startTime")) != 0 or _number(force.get("endTime")) < last):
            raise ValueError("Unsupported sprite force")
        drag.append(x)
    if len(drag) > 4:
        raise ValueError("Too many sprite forces")
    return drag


def single_sprite_motion(layer, emitter, scale, duration, segments):
    """Motion for an inherited point quad with a local velocity and bounded lifetime."""
    if (emitter.get("type") != 0 or emitter.get("emissionVelocityVector") or emitter.get("shockwaveMode", 0) != 0
            or not layer.get("inheritPosition") or not layer.get("inheritChangesRotation")
            or layer.get("isSingle") is not True or layer.get("isLong") or layer.get("applyGlobalForces")
            or layer.get("simplifiedForces") or layer.get("angleOverLife3d")):
        return None
    try:
        start, end, life = (_number(layer.get(k)) for k in ("startTime", "endTime", "life"))
        spread = _number(layer.get("lifeVariation", 0.))
        if not (0 <= start < end <= 1e6 and 0 < life <= life + spread <= 6 and start < duration <= 1e6):
            return None
        seed = random.Random(str(layer.get("name", ""))).randrange(1 << 20)
        clock = {"schema": 2, "seed": seed, "lifeSpread": spread}
        if not _births(layer, clock, start, end, duration, life):
            return None
        last = clock.get("loop", {}).get("finish", end) + life + spread
        clock["drag"] = _uniform_drag(layer, last)
        _spin(layer, clock, segments)
        clock["sizeSpread"] = [v * scale for v in _vector(layer.get("sizeVariation3d", [0.] * 3), 3)[:2]]
        if any(layer["size3d"][i] * scale + x <= 0 for i, x in enumerate(clock["sizeSpread"])):
            return None
        direction = _emission_quat(emitter.get("emissionVector", [0., 0., 1.]))
        angle = _number(emitter.get("emissionRange", 0.))
        if direction is None or not 0 <= angle <= 360:
            return None
        clock["emission"] = direction
        clock["cone"] = math.radians(angle / 2)
        clock["speed"] = _number(layer.get("velocity", 0.)) * scale
        clock["speedSpread"] = _number(layer.get("velocityVariation", 0.)) * scale
        clock["velocity"] = segments(layer.get("velocityOverLife", 1.))
        if not clock["velocity"]:
            return None
        if layer.get("colorRandom") is not None and layer.get("colorOverLife") is None:
            tint = _color({**layer, "colorOverLife": layer["colorRandom"]}, segments)
            if "alphaOverLife" not in layer and tint[3] != segments(1.):
                return None
            clock["tint"] = tint[:3]
    except (KeyError, ValueError, TypeError, OverflowError, IndexError):
        return None
    return clock
