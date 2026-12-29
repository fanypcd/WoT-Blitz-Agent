"""Bounded emission curves and wind-only rate layers for attachment previews."""

import math

from export_map_ambient_sprites import _birth_tint, _finite, _frequency_winds


def _rate_curve(raw, segments):
    # Only deterministic scalar keys. External property bindings (e.g.
    # vehicle_speed), random segments and equal-time keys need other inputs.
    if not _finite(raw):
        if not (isinstance(raw, list) and len(raw) == 2 and raw[0] == 2
                and isinstance(raw[1], list) and 1 <= len(raw[1]) <= 64
                and all(isinstance(k, list) and k and k[0] in (0, 1, 2)
                        and all(map(_finite, k)) for k in raw[1])):
            return None
    curve = segments(raw)
    if curve is None:
        return None
    keys = curve["keys"]
    if any(key[1] < 0 or not all(map(math.isfinite, key)) for key in keys):
        return None
    # WGC 11.22.0.30 RVA 0x4c8e91: both slopes belong to the left key.
    # The cubic stays in the convex hull of its four control points. A
    # negative intermediate value is meaningful; only the budget uses abs.
    bound = max(key[1] for key in keys)
    for a, b in zip(keys, keys[1:]):
        span = b[0] - a[0]
        if span <= 0:
            return None
        bound = max(bound, abs(a[1] + span * a[2] / 3), abs(b[1] - span * a[3] / 3))
    return bound, curve


def finite_rate(layer, duration, segments, constant_forces):
    """Retain layer-time curves; scalar counts only bound instance allocation."""
    start, end = layer.get("startTime", 0.), layer.get("endTime")
    if (layer.get("layerType") != "particles" or layer.get("isSingle") is not False
            or layer.get("isLooped") is not False or layer.get("numberDistanceVariation")
            or not _finite(start) or start != 0 or not _finite(end) or not _finite(duration)
            or not 1 / 60 <= end <= min(1024, duration)):
        return None
    # The constant-force path bypasses wind decoding. A curve layer may
    # use it only when it represents every active source force, in order.
    active = [f for f in layer.get("forces") or () if f.get("forceIsActive") is not False]
    if (len(active) != len(constant_forces)
            or any(f.get("forceType") not in ("drag", "grav") for f in active)):
        return None
    rate = _rate_curve(layer.get("number"), segments)
    variation = _rate_curve(layer.get("numberVariation", 0.), segments)
    if not rate or not variation or rate[0] <= 0 or end * (rate[0] + variation[0]) > 8192:
        return None
    return {"count": rate[0], "countVariation": variation[0],
            "countSegments": rate[1], "countVariationSegments": variation[1],
            "birthWindow": [0., end], "repeatCount": 1}


def steady_wind(layer, duration, prewarm):
    """Only an explicit, bounded birth window can clear all slots on restart."""
    start, end, count = layer.get("startTime", 0.), layer.get("endTime"), layer.get("number")
    life, spread = layer.get("life"), layer.get("lifeVariation", 0.)
    if (not _finite(duration) or not 0 < duration <= 1024 or not _finite(prewarm) or prewarm != 0
            or not _finite(life) or life <= 0 or not _finite(spread) or spread < 0 or life + spread > 6):
        return None
    if (layer.get("layerType") != "particles" or layer.get("isSingle") is not False
            or layer.get("isLooped") is not False or not _finite(start) or start != 0
            or not _finite(end) or end < 1 / 60 or end >= duration or end + life + spread > duration
            or not _finite(count) or count <= 0 or end * count > 8192 or count * (life + spread) > 8192
            or not _finite(layer.get("numberVariation", 0.)) or layer.get("numberVariation")
            or layer.get("numberDistanceVariation") or layer.get("simplifiedForces")):
        return None
    raw = layer.get("forces")
    if not isinstance(raw, list) or not all(isinstance(f, dict) for f in raw):
        return None
    forces = [f for f in raw if f.get("forceIsActive") is not False]
    # _frequency_winds selects just winds. Reject active siblings instead of
    # masking another force (including an unknown one) by clearing the list.
    if not forces or any(f.get("forceType") != "wind" for f in forces):
        return None
    winds = _frequency_winds(layer)
    if not winds or len(winds) != len(forces):
        return None
    result = {**layer, "forces": []}
    size = layer.get("sizeOverLife3ds")
    if (isinstance(size, list) and len(size) == 3 and size[2] == 0
            and all(_finite(v) and v >= 0 for v in size)):
        # Constant vector, not a keyframe archive. Keep each axis separate.
        result["sizeOverLife3ds"] = [2, *([[1, v, 0.]] for v in size)]
    # forceCycle only wraps force evaluation. Emit one bounded window per
    # cleared effect; no particle survives into the next cycle.
    return result, {"frequencyWinds": winds, "forceCycle": duration, "birthWindow": [0., end],
                    "layerLoop": {"finish": end, "gap": 0., "gapVariation": 0., "activeVariation": 0.}}


def bind_rate_tint(rate, layer):
    if layer.get("colorRandom") is None:
        return True
    if layer.get("colorOverLife") is not None:
        return False
    tint = _birth_tint(layer["colorRandom"])
    if tint is None:
        return False
    if layer.get("alphaOverLife") is not None:
        tint[3] = [[0., 1.]]
    rate["birthTint"] = tint
    return True
