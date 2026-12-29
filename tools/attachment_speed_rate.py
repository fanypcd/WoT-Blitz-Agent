"""Archive bounded speed-modulated emitters without choosing a vehicle history."""

from attachment_particle_rate import _rate_curve
from attachment_preview_scenario import scenario_parents
from export_map_ambient_sprites import _finite


def _binding(value, segments):
    # DAVA ModifiablePropertyLine<float>: the modifier is evaluated at
    # the external value and multiplies the underlying layer-time curve
    # (WGC 11.22.0.30, 0x4ca5c0, 0x4ca280). Missing is not stationary.
    if (not isinstance(value, list) or len(value) != 4 or type(value[0]) is not int
            or value[:2] != [0, "vehicle_speed"]):
        return None
    modifier, base = value[2:]
    if (not isinstance(modifier, list) or len(modifier) != 2 or modifier[0] != 2
            or not isinstance(modifier[1], list) or not 2 <= len(modifier[1]) <= 8
            or not all(isinstance(k, list) and len(k) == 3 and type(k[0]) is int and k[0] == 1
                       and all(map(_finite, k)) for k in modifier[1])):
        return None
    scale = _rate_curve(modifier, segments)
    rate = _rate_curve(base, segments)
    if not scale or not rate or scale[0] > 1:
        return None
    keys = scale[1]["keys"]
    if (keys[0][:2] != [0, 0] or keys[-1][1] != 1 or keys[-1][0] > 1
            or any(b[1] < a[1] for a, b in zip(keys, keys[1:]))):
        return None
    return scale[1], rate


def _fixed_owner(scene, entity):
    parents = scenario_parents(scene)
    while entity is not scene:
        if entity is None or any(c.get("comp.typename") in (
                "MotionComponent", "SkeletonJointBindingComponent", "StateSwitcherComponent")
                for c in entity.get("components", {}).values() if isinstance(c, dict)):
            return False
        entity = parents.get(id(entity))
    return True


def archive_speed_rate(row, entries, stats):
    """Keep the group atomic. The consumer accepts at most sixteen source layers."""
    if len(entries) >= 16 or stats.get("unsupported_speed_budget"):
        stats["unsupported_speed_budget"] += 1 + stats.pop("requires_vehicle_speed", 0)
        entries.clear()
        return
    entries.append(row)
    stats["requires_vehicle_speed"] += 1


def speed_rate(scene, entity, effect, emitter, layer, segments):
    """Only stationary rectangular emitters with one shared scalar modifier."""
    rate = _binding(layer.get("number"), segments)
    if not rate:
        return None
    variation = _binding(layer.get("numberVariation"), segments)
    if not variation or rate[0] != variation[0]:
        return None
    duration = effect.get("pe.effectDuration")
    prewarm = effect.get("pe.startFromTime")
    if (not _finite(duration) or not 0 < duration <= 1024 or not _finite(prewarm) or prewarm != 0
            or effect.get("pe.clearOnRestart") is not True or effect.get("pe.stopWhenEmpty") is not False
            or effect.get("pe.inheritScale") is not False or effect.get("pe.repeatsCount") != 0xffffffff
            or not _fixed_owner(scene, entity)):
        return None
    if (emitter.get("type") != 1 or emitter.get("shockwaveMode") != 0
            or layer.get("layerType") != "particles" or layer.get("isSingle") is not False
            or layer.get("isLong") is not False or layer.get("isLooped") is not False
            or layer.get("inheritPosition") is not True or layer.get("inheritChangesRotation") is not False
            or layer.get("inheritChangesScale") is not False or layer.get("enableFog") is not False
            or layer.get("blending") != 3 or type(layer.get("particleOrientation")) is not int
            or not 1 <= layer["particleOrientation"] <= 15
            or any(layer.get(k) for k in ("numberDistanceVariation", "forces", "simplifiedForces",
                                           "applyGlobalForces", "velocity", "velocityVariation", "velocityOverLife"))):
        return None
    start, end = layer.get("startTime"), layer.get("endTime")
    life, spread = layer.get("life"), layer.get("lifeVariation", 0.)
    if (not all(map(_finite, (start, end, life, spread))) or not 0 <= start < end <= duration
            or end - start < 1 / 60 or not 0 < life <= life + spread <= 6):
        return None
    count, count_curve = rate[1]
    delta, delta_curve = variation[1]
    if not 0 < count <= count + delta <= 60:
        return None
    # Nonzero starts use the component's original tick grid. Only constant
    # base rates are proven here; never shift a curve to a fresh local origin.
    for keys in (count_curve["keys"], delta_curve["keys"]):
        if keys[0][0] != 0 or keys[-1][0] > end or (start and len(keys) != 1):
            return None
    return {"speedModifier": rate[0], "count": count, "countVariation": delta,
            "countSegments": count_curve, "countVariationSegments": delta_curve,
            "orientation": layer["particleOrientation"], "birthWindow": [start, end], "clearOnRestart": True}
