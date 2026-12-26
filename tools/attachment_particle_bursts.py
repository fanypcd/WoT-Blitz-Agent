"""Finite sphere parents and their free children, in model space."""
from __future__ import annotations

import math
import random

import numpy as np

from export_map_ambient_sprites import _battle_one_shot_layer, _emission_quat, _rotate_offset
from export_map_nested_particles import _source_forces


def _scalar(value):
    return type(value) in (int, float) and math.isfinite(value)


def _radical(index, base):
    value, factor = 0., 1 / base
    while index:
        index, digit = divmod(index, base)
        value += digit * factor
        factor /= base
    return value


def _direction(z, phi):
    xy = math.sqrt(max(0., 1. - z*z))
    return [xy * math.cos(phi), xy * math.sin(phi), z]


def sphere_flights(layer, emitter, duration, offset, pose):
    """Sample only initial conditions; the viewer owns wind, drag and retirement."""
    from export_attachment_particles import _matrix_quat, _particle_segments

    if (emitter.get("type") != 4 or emitter.get("shortEffect") or emitter.get("shockwaveMode") != 0
            or emitter.get("emissionVelocityVector") is not None or type(emitter.get("generateOnSurface")) is not bool
            or layer.get("inheritPosition") is not False or any(layer.get(k) for k in (
                "inheritChangesRotation", "inheritChangesScale", "isLooped", "isSingle", "numberVariation",
                "velocityOverLife", "sizeOverLife3d", "simplifiedForces", "applyGlobalForces", "randomOffsetOnStart"))):
        raise ValueError("unsupported sphere parent")
    direction = emitter.get("emissionVector")
    basis = _emission_quat(direction)
    cone = emitter.get("emissionRange", 0.)
    inner, radius = emitter.get("innerRadius", 0.), emitter.get("radius")
    rate, start, end = layer["number"], layer["startTime"], layer["endTime"]
    life, variation = layer["life"], layer.get("lifeVariation", 0.)
    speed, speed_delta = layer.get("velocity", 0.), layer.get("velocityVariation", 0.)
    size = layer.get("size3d", [1., 1., 0.])
    size_delta = layer.get("sizeVariation3d", [0., 0., 0.])
    if (not basis or not all(map(_scalar, [inner, radius, rate, start, end, life, variation, speed, speed_delta, cone]))
            or not 0 <= start < end <= duration <= 6 or not 0 <= inner <= radius or not 0 <= cone <= 360
            or not 0 < life <= life + variation <= 6 or rate <= 0 or min(speed, speed_delta) < 0
            or not 1 <= rate * (end-start) < 129 or len(size) != 3 or len(size_delta) != 3
            or not all(_scalar(x) and x >= 0 for x in (*size, *size_delta))):
        raise ValueError("invalid sphere clock or emitter")
    rows = []
    result = {"parents": rows, "forces": _source_forces(layer)}
    curves = layer.get("sizeOverLife3ds")
    if curves is not None:
        if not isinstance(curves, list) or len(curves) != 4 or curves[0] != 2:
            raise ValueError("invalid parent size tracks")
        result["scale"] = [_particle_segments([2, axis]) for axis in curves[1:3]]
        if not all(result["scale"]):
            raise ValueError("unsupported parent size tracks")
    # Stable preview inputs. Each sibling receives exactly the same list.
    rng = random.Random(0)
    for tick in range(1, math.ceil((end-start)*60)+1):
        at = min(end, start + tick/60)
        count = math.floor((at-start)*rate + 1e-9)
        if count <= len(rows):
            continue
        matrix = pose(offset + at)
        rot = matrix[:3, :3]
        if (not np.isfinite(matrix).all() or np.linalg.det(rot) <= 0
                or not np.allclose(rot.T @ rot, np.eye(3), atol=1e-5)):
            raise ValueError("invalid sphere birth pose")
        orientation = _matrix_quat(rot)
        if orientation is None:
            raise ValueError("invalid sphere birth rotation")
        while len(rows) < count:
            index = len(rows)
            radius_at = radius if emitter["generateOnSurface"] else inner + (radius-inner)*math.sqrt(rng.random())
            radial = _direction(2*_radical(index, 5)-1, math.tau*_radical(index, 3))
            position = matrix[:3, 3] + rot @ np.asarray(_rotate_offset(radial, basis)) * radius_at
            angle = math.radians(cone)*.5*_radical(index, 3)
            axis = _direction(math.cos(angle), math.tau*_radical(index, 4))
            velocity = rot @ np.asarray(_rotate_offset(axis, basis)) * (speed + rng.random()*speed_delta)
            velocity *= math.hypot(*direction)
            scale = rng.random()
            rows.append({"at": at, "position": position.tolist(), "basis": orientation,
                         "velocity": velocity.tolist(), "life": life + rng.random()*variation,
                         "size": [size[j] + scale * size_delta[j] for j in (0, 1)]})
    return result


def burst_layers(layer, emitter, duration, offset, pose, lod, read_atlas):
    from export_attachment_particles import _child_lod

    source = sphere_flights(layer, emitter, duration, offset, pose)
    inner = layer["innerEmitter"]
    rows = []
    for child in inner.get("layers", []):
        if child.get("isDisabled"):
            continue
        mask = _child_lod(layer, child, lod)
        if (not mask or child.get("layerType") != "particles" or child.get("inheritPosition") is not False
                or child.get("particleOrientation") != 1 or child.get("inheritChangesRotation")
                or child.get("inheritChangesScale") or child.get("enableFog") or child.get("simplifiedForces")
                or child.get("applyGlobalForces") or child.get("numberVariation") or child.get("isLooped")
                or not isinstance(child.get("spritePath"), str)):
            return []
        row, rate = _battle_one_shot_layer(child, inner, duration, simulate_single=True)
        if not rate or not row or row["shape"] != "point" or row.get("stretchVelocity"):
            return []
        active = _source_forces(child)
        if len(active) != sum(len(row.get(k, ())) for k in ("constantForces", "frequencyWinds")):
            return []
        if any(f["window"][0] != 0 or f["window"][1] < duration + row["life"] + row["lifeVariation"]
               for f in active):
            return []
        tex, frames = read_atlas(child["spritePath"])
        if lod is not None:
            row["lod"] = {"distances": lod, "active": mask}
        rows.append({**row, "particles": True, "parentBurst": source, "texture": tex, "frames": frames,
                     "position": source["parents"][0]["position"], "offset": offset, "duration": duration})
    return rows


def stationary_burst(layer, emitter, duration, offset, matrix, position, lod, read_atlas):
    """Single, stationary point parent with point children and inherited birth size.

    ParticleEffectSystem appends the inner groups to the list it is iterating.
    Their first update sees the parent at age zero, including a zero birth size.
    """
    from attachment_particle_timeline import first_tick
    from export_attachment_particles import _child_lod, _matrix_quat, _particle_segments, _uniform_scale

    inner = layer.get("innerEmitter") or {}
    if (emitter.get("type") != 0 or emitter.get("shortEffect") or inner.get("type") != 0
            or inner.get("shortEffect") or inner.get("shockwaveMode") != 0 or inner.get("emissionVelocityVector")
            or layer.get("inheritPosition") is not True or layer.get("isSingle") is not True
            or any(layer.get(k) for k in ("velocity", "velocityVariation", "lifeVariation", "forces",
                                          "simplifiedForces", "applyGlobalForces", "isLooped"))
            or not math.isclose(_uniform_scale(matrix) or 0., 1., abs_tol=1e-6)):
        return []
    start, end, life = layer["startTime"], layer["endTime"], layer["life"]
    if not all(map(_scalar, (start, end, life))) or not 0 <= start < end <= duration or not 0 < life <= 6:
        return []
    tick = first_tick(start)
    at = tick / 60
    if at > end or (tick + first_tick(life, strict=False)) / 60 <= end:
        return []
    size, spread = layer.get("size3d", [1., 1., 0.]), layer.get("sizeVariation3d", [0.] * 3)
    if len(size) != 3 or len(spread) != 3 or not all(_scalar(x) and x >= 0 for x in (*size, *spread)):
        return []
    axes = layer.get("sizeOverLife3ds")
    if not isinstance(axes, list) or len(axes) != 4 or axes[0] != 2:
        return []
    curves = [_particle_segments([2, axis]) for axis in axes[1:3]]
    basis = _matrix_quat(matrix[:3, :3])
    if not all(curves) or basis is None:
        return []
    draw = random.Random(0).random()
    parent = {"at": 0., "position": position.tolist(), "velocity": [0., 0., 0.], "life": life, "basis": basis,
              "size": [size[i] + draw * spread[i] for i in (0, 1)]}
    source = {"parents": [parent], "scale": curves, "forces": [], "sameTick": True}
    rows = []
    for child in inner.get("layers", []):
        if child.get("isDisabled"):
            continue
        mask = _child_lod(layer, child, lod)
        if (not mask or child.get("layerType") != "particles" or child.get("inheritPosition") is not True
                or child.get("startTime") != 0 or child.get("inheritChangesScale") or child.get("enableFog")
                or child.get("applyGlobalForces") or child.get("numberVariation") or child.get("isLooped")
                or child.get("simplifiedForces") or not isinstance(child.get("spritePath"), str)):
            return []
        opacity = _particle_segments(child.get("alphaOverLife", 1.))
        if not opacity:
            return []
        props = {**child, "alphaOverLife": 1.} if "alphaOverLife" in child else child
        row, rate = _battle_one_shot_layer(props, inner, life, simulate_single=True)
        if not rate or not row or row.get("orientation", 1) != 1:
            return []
        if "alphaOverLife" in child:
            row["alphaSegments"] = opacity
        forces = _source_forces(child)
        if (len(forces) != sum(len(row.get(k, ())) for k in ("constantForces", "frequencyWinds"))
                or any(f["window"][0] != 0 or f["window"][1] < life + row["life"] + row["lifeVariation"]
                       for f in forces)):
            return []
        tex, frames = read_atlas(child["spritePath"])
        if lod is not None:
            row["lod"] = {"distances": lod, "active": mask}
        rows.append({**row, "particles": True, "parentBurst": source, "texture": tex, "frames": frames,
                     "position": position.tolist(), "offset": offset + at, "duration": life})
    return rows


def _width_samples(value, life, rng):
    """WGC 11.22.0.30 scalar type 4: interpolated centre and bounded normal width."""
    if not (isinstance(value, list) and len(value) == 2 and value[0] == 2 and len(value[1]) == 2):
        return None
    left, right = value[1]
    if not (len(left) == 5 and left[0] == 4 and len(right) == 3 and right[0] == 1
            and all(map(_scalar, (*left, *right))) and left[2] == 0 and right[2] >= life
            and min(left[1], right[1], *left[3:]) >= 0):
        return None
    samples = []
    for step in range(math.ceil(life*60)):
        t = step / 60 / right[2]
        center = left[1] + (right[1] - left[1]) * t
        width = left[3] + (left[4] - left[3]) * t
        sample = max(center-width*.5, min(center+width*.5, rng.gauss(center, width/6)))
        if not math.isfinite(sample) or sample <= 0:
            return None
        samples.append(sample)
    return samples


def flight_stripes(layer, emitter, duration, offset, pose, lod, atlas):
    from export_attachment_particles import _path_stripe, _particle_segments

    source = sphere_flights(layer, emitter, duration, offset, pose)
    inner = layer["innerEmitter"]
    rows = []
    rng = random.Random(0)
    for child in inner.get("layers", []):
        if child.get("isDisabled"):
            continue
        if (child.get("layerType") != "particlesStripe" or child.get("velocity")
                or not 0 < child["endTime"] <= duration or child.get("stripeUScrollSpeed")):
            return []
        scroll = _particle_segments(child.get("stripeVScrollSpeed", 0))
        if not scroll:
            return []
        for index, parent in enumerate(source["parents"]):
            life = parent["life"]
            width = _width_samples(child.get("stripeStartSize"), life, rng)
            if not width:
                return []
            normalized = {**child, "stripeStartSize": width[0], "stripeVScrollSpeed": 0.,
                          "endTime": min(life, child["endTime"])}
            row = _path_stripe(normalized, inner, layer, life, atlas, lod)
            if not row:
                return []
            row["matrix"][12:15] = parent["position"]
            row.update(flight={"parents": [parent], "forces": source["forces"]}, flightIndex=index,
                       opacityDuration=child["life"], widthSamples=width, scrollCurve=scroll,
                       offset=offset + parent["at"])
            rows.append(row)
    return rows
