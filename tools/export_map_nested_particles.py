"""Export finite intermediate particle sources and the child groups they spawn."""

import export_map_ambient_sprites as ambient
from export_map_ambient_sprites import _curve_keys, _finite, _frequency_winds


def constant_over_life_force(layer):
    simple = layer.get("simplifiedForces") or []
    if not simple:
        return None
    if not isinstance(simple, list) or len(simple) != 1 or not isinstance(simple[0], dict):
        raise ValueError("unsupported simplified force list")
    force = simple[0]
    vector, over_life = force.get("force"), force.get("forceOverLife")
    if (not isinstance(vector, list) or len(vector) != 3 or not all(map(_finite, vector))
            or type(force.get("worldAlign")) is not bool):
        raise ValueError("unsupported simplified force vector")
    keys = [[0, 1]]
    if over_life is not None:
        if (not isinstance(over_life, list) or len(over_life) != 2 or over_life[0] != 2
                or not isinstance(over_life[1], list)
                or not all(isinstance(k, list) and len(k) == 3 and k[0] == 1 for k in over_life[1])):
            raise ValueError("unsupported simplified force curve")
        keys = _curve_keys(over_life[1])
        if not keys or len(keys) > 8 or keys[-1][0] > 1:
            raise ValueError("invalid simplified force curve")
    return {"vector": vector, "curve": keys, "world": force["worldAlign"]}


def _source_forces(layer):
    advanced = [f for f in layer.get("forces") or () if f.get("forceIsActive") is not False]
    out = []
    for f in advanced:
        if f.get("forceType") == "wind":
            winds = _frequency_winds({**layer, "forces": [f]})
            if not winds:
                raise ValueError("unsupported intermediate wind")
            out.append({"kind": "wind", **winds[0]})
            continue
        kind = f.get("forceType")
        power = f.get("dragForceLine")
        start, end = f.get("startTime"), f.get("endTime")
        if (kind not in ("drag", "grav") or f.get("forceIsActive") is not True
                or f.get("worldAlign") is not True or f.get("isGlobal") is not False
                or f.get("dragForceInfinityRange") is not True or f.get("killParticles") is not False
                or not isinstance(power, list) or len(power) != 3 or not all(map(_finite, power))
                or not _finite(start) or not _finite(end) or not 0 <= start < end):
            raise ValueError("unsupported intermediate force")
        out.append({"kind": kind, "power": power, "window": [start, end]})
    if len(out) > 4:
        raise ValueError("too many intermediate forces")
    return out


def _source(layer, emitter, duration):
    if (layer.get("inheritPosition") is not False or layer.get("inheritChangesScale")
            or layer.get("inheritChangesRotation") or layer.get("isSingle") or layer.get("isLooped")
            or layer.get("isDisabled") or layer.get("applyGlobalForces") or layer.get("randomOffsetOnStart")
            or layer.get("sizeOverLife3ds") is not None or layer.get("sizeOverLife3d") is not None):
        return None
    start, end = layer.get("startTime"), layer.get("endTime")
    if not (_finite(start) and _finite(end) and 0 <= start < end <= duration):
        return None
    synthetic = {
        **layer, "layerType": "particles", "blending": 1, "particleOrientation": 1,
        "stripeLifetime": 0, "stripeStartSize": 0, "forces": [], "simplifiedForces": [],
    }
    src = ambient._particle_sprite(synthetic, emitter, allow_inherit=True, allow_client_shockwave=True,
                           attachment_curves=True)
    if (src is None or src["shape"] not in ("disc", "point") or src["lifeVariation"]
            or src["countVariation"] or src["life"] > 6 or src.get("velocityDirection")):
        return None
    if (end - start) * src["count"] > 64:
        return None
    simple = constant_over_life_force(layer)
    advanced = _source_forces(layer)
    keys = ("shape", "count", "life", "size", "sizeVariation", "radius", "innerRadius",
            "angleBase", "angleVariation", "range", "speed", "speedVariation", "emissionBasis")
    result = {key: src[key] for key in keys}
    result.update(birthWindow=[start, end], velocity=src.get("velocityOverLife") or [[0, 1]],
                  forces=advanced)
    if simple is not None:
        result["simple"] = simple
    return result


def nested_rate_layers(layer, emitter, duration):
    """Yield ordinary child sprite plans with a finite authored source graph."""
    inner = layer.get("innerEmitter")
    if (not isinstance(inner, dict) or inner.get("type") != 0 or inner.get("shortEffect")
            or inner.get("emissionVelocityVector") is not None):
        return
    try:
        parent = _source(layer, emitter, duration)
    except (TypeError, ValueError):
        return
    if parent is None:
        return
    for child in inner.get("layers", []):
        if (child.get("layerType") != "particles" or child.get("isSingle") or child.get("isLooped")
                or child.get("inheritChangesScale") or child.get("inheritChangesRotation")
                or type(child.get("inheritPosition")) is not bool):
            continue
        try:
            simple = constant_over_life_force(child)
        except (TypeError, ValueError):
            continue
        adapted = {**child, "simplifiedForces": []} if simple is not None else child
        sprite, particles = ambient._battle_one_shot_layer(adapted, inner, duration)
        if not particles or not sprite or sprite.get("stretchVelocity"):
            continue
        variant_lod = layer.get("activeLODS")
        if not isinstance(variant_lod, list) or variant_lod != child.get("activeLODS"):
            continue
        sprite["nestedSource"] = {"source": parent, "inheritPosition": child["inheritPosition"]}
        if simple is not None:
            sprite["overLifeForce"] = simple
        yield child, sprite
