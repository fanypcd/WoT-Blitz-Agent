"""Bounded emission curves and wind force stacks for attachment previews."""

import math

from attachment_particle_timeline import first_tick
from export_map_ambient_sprites import _birth_tint, _finite, _frequency_winds


def _rate_curve(raw, segments, *, signed=False):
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
    if any((not signed and key[1] < 0) or not all(map(math.isfinite, key)) for key in keys):
        return None
    # WGC 11.22.0.30 RVA 0x4c8e91: both slopes belong to the left key.
    # The cubic stays in the convex hull of its four control points. A
    # negative intermediate value is meaningful; only the budget uses abs.
    bound = max(abs(key[1]) for key in keys)
    for a, b in zip(keys, keys[1:]):
        span = b[0] - a[0]
        if span <= 0:
            return None
        bound = max(bound, abs(a[1] + span * a[2] / 3), abs(b[1] - span * a[3] / 3))
    return bound, curve


def finite_rate(layer, duration, segments, constant_forces):
    # The constant-force path bypasses wind decoding. A curve layer may
    # use it only when it represents every active source force, in order.
    active = [f for f in layer.get("forces") or () if f.get("forceIsActive") is not False]
    if (len(active) != len(constant_forces)
            or any(f.get("forceType") not in ("drag", "grav") for f in active)):
        return None
    return _bounded_rate(layer, duration, segments)


def repeating_drag_rate(layer, duration, segments, constants):
    """Reuse one local birth schedule only when no particle crosses the reset."""
    rate = finite_rate(layer, duration, segments, constants)
    if (not rate or len(constants) != 1 or constants[0]["mode"] != 1 or duration > 1024
            or layer.get("simplifiedForces") or layer.get("applyGlobalForces")):
        return None
    drag, = [f for f in layer["forces"] if f.get("forceIsActive") is not False]
    life, spread = layer.get("life"), layer.get("lifeVariation", 0.)
    if (drag.get("forceIsActive") is not True or drag.get("forcePowerLine") is not None
            or not _finite(life) or not _finite(spread) or life <= 0 or spread < 0 or life + spread > 6):
        return None
    start, end = constants[0]["window"]
    if start != 0 or rate["birthWindow"][1] + life + spread > min(end, duration):
        return None
    del rate["repeatCount"]
    return {**rate, "clearOnRestart": True}


def _bounded_rate(layer, duration, segments):
    """Retain layer-time curves; scalar counts only bound instance allocation."""
    start, end = layer.get("startTime", 0.), layer.get("endTime")
    if (layer.get("layerType") != "particles" or layer.get("isSingle") is not False
            or layer.get("isLooped") is not False or layer.get("numberDistanceVariation")
            or not _finite(start) or start != 0 or not _finite(end) or not _finite(duration)
            or not 1 / 60 <= end <= min(1024, duration)):
        return None
    rate = _rate_curve(layer.get("number"), segments)
    variation = _rate_curve(layer.get("numberVariation", 0.), segments)
    if not rate or not variation or rate[0] <= 0 or end * (rate[0] + variation[0]) > 8192:
        return None
    return {"count": rate[0], "countVariation": variation[0],
            "countSegments": rate[1], "countVariationSegments": variation[1],
            "birthWindow": [0., end], "repeatCount": 1}


def _steady_window(layer, duration, prewarm):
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
    return {"forceCycle": duration, "birthWindow": [0., end],
            "layerLoop": {"finish": end, "gap": 0., "gapVariation": 0., "activeVariation": 0.}}


def steady_wind(layer, duration, prewarm):
    clock = _steady_window(layer, duration, prewarm)
    if not clock:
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
    return result, {"frequencyWinds": winds, **clock}


def _ordered_wind(force, segments):
    """WGC ApplyWind (0xb68d90). The direction keeps its authored magnitude."""
    direction = force.get("forceDirection")
    frequency, bias = force.get("forceWindFreq"), force.get("forceWindBias")
    strength, noise_rate = force.get("turbulenceLine"), force.get("windTurbulenceFrequency")
    backward, velocity = force.get("backwardTurbulenceProbability"), force.get("isVelocityTurbulence")
    if (not isinstance(direction, list) or len(direction) != 3 or not all(map(_finite, direction))
            or not all(map(_finite, (frequency, bias, noise_rate))) or frequency < 0 or noise_rate < 0
            or type(backward) is not int or not 0 <= backward <= 100 or type(velocity) is not bool):
        return None
    # A frequency of zero selects unity gain. A zero base wind can still
    # perturb speed and position, independently of this gain.
    row = {"window": [force["startTime"], force["endTime"]], "direction": direction,
           "power": force["dragForceLine"][0], "frequency": frequency, "bias": bias,
           "turbulenceFrequency": noise_rate, "backward": backward, "velocityTurbulence": velocity}
    if _finite(strength):
        return {**row, "turbulence": strength} if 0 <= strength <= 100 else None
    # WGC 11.22.0.30 0xb7e376, 0xb68e6c: timing=1 samples the
    # turbulence strength at normalized particle age, not at layer time.
    curve = _rate_curve(strength, segments)
    if not curve or force["dragForceTimingType"] != "ovr_prt" or curve[0] > 100:
        return None
    keys = curve[1]["keys"]
    if len(keys) > 16 or keys[-1][0] > 1:
        return None
    for a, b in zip(keys, keys[1:]):
        span = b[0] - a[0]
        if a[1] + span * a[2] / 3 < 0 or b[1] - span * a[3] / 3 < 0:
            return None
    return {**row, "turbulence": 0., "turbulenceSegments": curve[1]}


def _life_segments(value, segments):
    data = _rate_curve(value, segments, signed=True)
    if not data or data[0] > 1e6 or len(data[1]["keys"]) > 8 or data[1]["keys"][-1][0] > 1:
        return None
    return data[1]


def _ordered_stack(layer, last_death, segments, *, detached=False):
    """Represent every active sibling, or leave the legacy diagnostics intact."""
    winds, constants = [], []
    for force in layer["forces"]:
        if force.get("forceIsActive") is False:
            continue
        kind, power = force.get("forceType"), force.get("dragForceLine")
        start, end = force.get("startTime"), force.get("endTime")
        if (force.get("forceIsActive") is not True or force.get("worldAlign") is not True
                or force.get("isGlobal") is not False or force.get("dragForceInfinityRange") is not True
                or force.get("killParticles") is not False or force.get("forcePowerLine") is not None
                or force.get("dragForceTimingType") not in ("ovr_layer", "ovr_prt")
                or not isinstance(power, list)
                or not _finite(start) or start != 0 or not _finite(end) or end < last_death):
            return None
        if kind == "grav" and len(power) == 4 and power[0] == 2:
            # WGC 0xb67ded–0xb67e7d evaluates X at normalized particle
            # age (timing=1) and adds down * X * dt after the wind stack.
            if (force["dragForceTimingType"] != "ovr_prt"
                    or not all(axis == [[1, 0., 0.]] and all(map(_finite, axis[0])) for axis in power[2:])):
                return None
            gravity = _life_segments([2, power[1]], segments)
            if not gravity:
                return None
            constants.append({"mode": 2, "power": [0., 0., 0.], "window": [start, end],
                              "gravitySegments": gravity})
        elif len(power) != 3 or not all(map(_finite, power)):
            return None
        elif kind in ("drag", "grav") and any(power):
            constants.append({"mode": 1 if kind == "drag" else 2, "power": power, "window": [start, end]})
        elif kind == "wind" and len(winds) < 4 and (wind := _ordered_wind(force, segments)):
            winds.append(wind)
        else:
            return None
    if len(constants) > 4 or not winds or sum("turbulenceSegments" in w for w in winds) > 1:
        return None
    # Legacy plain winds already have their own clock. A moving emitter
    # may also carry turbulence alone, even with zero base wind power.
    if not constants:
        if (not detached or len(winds) != 1 or not winds[0]["velocityTurbulence"]
                or not (winds[0]["turbulence"] or "turbulenceSegments" in winds[0])):
            return None
        return {"orderedWorldForces": 1, "frequencyWinds": winds}
    if any("gravitySegments" in f for f in constants) and sum(f["mode"] == 2 for f in constants) != 1:
        return None
    # WGC 0xb64484 -> 0xb5a340 inserts in stable type order. The consumer
    # evaluates drag (0), wind (1), gravity (3) in world space, in that order.
    return {"orderedWorldForces": 1, "frequencyWinds": winds,
            "constantForces": sorted(constants, key=lambda f: f["mode"])}


def ordered_world_rate(layer, duration, segments, emitter, scale, *, once, detached=False):
    """Mixed world forces with a fixed birth schedule and no previous-cycle particles."""
    life, spread = layer.get("life"), layer.get("lifeVariation", 0.)
    end = layer.get("endTime")
    if (not _finite(life) or life <= 0 or not _finite(spread) or spread < 0 or life + spread > 6
            or not _finite(end) or layer.get("simplifiedForces") or layer.get("applyGlobalForces")
            or not _finite(layer.get("velocityVariation", 0.))
            or any(not _finite(emitter.get(k, 0.)) for k in (
                "emissionAngle", "emissionAngleVariation", "emissionRange"))):
        return None
    stack = _ordered_stack(layer, end + life + spread, segments, detached=once and detached)
    if not stack:
        return None
    rate = _bounded_rate(layer, duration, segments) if once else _steady_window(layer, duration, 0.)
    if not rate:
        return None
    # The old sprite decoder flattens cubic velocity to its endpoints. Keep
    # both derivatives and the sign when integrating an ordered force stack.
    over_life = layer.get("velocityOverLife")
    if over_life is not None:
        speed = _life_segments(over_life, segments)
        if not speed:
            return None
        if _finite(over_life) or any(k[0] != 1 for k in over_life[1]):
            rate["velocitySegments"] = speed
    velocity = layer.get("velocity", 0.)
    if not _finite(velocity):
        # The single explicit schedule supplies local layer seconds at each
        # birth. A recycled slot would need its own per-cycle speed evaluation.
        value = _rate_curve(velocity, segments)
        vector = emitter.get("emissionVector", [0., 0., 1.])
        if (not once or not value or len(value[1]["keys"]) > 8 or value[1]["keys"][0][0] != 0
                or value[1]["keys"][-1][0] > end or any(k[0] != 1 for k in velocity[1])
                or not isinstance(vector, list) or len(vector) != 3 or not all(map(_finite, vector))):
            return None
        magnitude = math.hypot(*vector)
        rate["birthSpeed"] = [[t, v * magnitude * scale] for t, v, *_ in value[1]["keys"]]
    return {**rate, **stack} if bind_rate_tint(rate, layer) else None


def detached_effect(layer, effect):
    """No transform inheritance after birth and no prewarm or clearing restart."""
    return (effect.get("pe.clearOnRestart") is False and effect.get("pe.stopWhenEmpty") is False
            and effect.get("pe.inheritScale") is False and _finite(effect.get("pe.startFromTime"))
            and effect["pe.startFromTime"] == 0
            and all(layer.get(k) is False for k in (
                "inheritPosition", "inheritChangesRotation", "inheritChangesScale")))


def detached_billboard(layer, effect):
    return detached_effect(layer, effect) and layer.get("particleOrientation") == (0 if layer.get("isLong") else 1)


def ordered_socket_rate(layer, effect, repeats, segments, emitter, scale):
    """Finite world-space bursts whose particles detach at the birth tick."""
    if (type(repeats) is not int or not 1 <= repeats <= 64 or not detached_billboard(layer, effect)
            or not _finite(layer.get("number")) or layer.get("numberVariation", 0.) != 0
            or not _finite(layer.get("velocity", 0.))):
        return None
    rate = ordered_world_rate(layer, effect.get("pe.effectDuration"), segments, emitter, scale,
                              once=True, detached=True)
    if not rate:
        return None
    end = rate["birthWindow"][1]
    ticks = first_tick(end) - 1
    steps = first_tick(end, strict=False)
    births = math.floor(ticks * rate["count"] / 60)
    # Keep the per-birth budget as well as bounding the pose archive.
    # Never emit an extra particle from an incomplete trailing tick.
    if (not 1 <= births <= 8192 or steps > 8192 or max(births, steps) * repeats > 65536
            or (births + 1) / rate["count"] <= end):
        return None
    # The renderer already records the step at which each constant-rate
    # particle is born. Curved birth schedules have a separate clock.
    del rate["countSegments"], rate["countVariationSegments"]
    rate["repeatCount"] = repeats
    return rate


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
