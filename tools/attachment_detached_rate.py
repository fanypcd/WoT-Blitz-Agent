"""Single-shot, looped point emission from a sampled socket. No replay RNG is inferred."""
from __future__ import annotations

import math

import numpy as np

from export_tank_glb import entity_components, matrix_trs
from attachment_particle_rate import _rate_curve, detached_effect
from attachment_preview_scenario import scenario_parents
from export_map_ambient_sprites import ATTACHMENT_BLENDING, UNIT_SCALE_EPSILON, _finite, _particle_sprite


def _vector(value, length=3):
    return isinstance(value, list) and len(value) == length and all(
        _finite(v) and abs(v) <= 1e6 for v in value)


def _line(axis, segments, *, linear=False):
    if not isinstance(axis, list) or not 1 <= len(axis) <= 8:
        return None
    for k in axis:
        if (not _vector(k) or type(k[0]) is not int or k[0] not in (0, 1)
                or (linear and k[0] != 1)):
            return None
    value = _rate_curve([2, axis], segments, signed=True)
    if not value or axis[0][2] != 0 or any(not _vector(key, 4) for key in value[1]["keys"]):
        return None
    return value[1]


def _direction(raw, segments):
    if (not isinstance(raw, list) or len(raw) != 7 or type(raw[0]) is not int or raw[0] != 2
            or not _vector(raw[4:]) or min(raw[4:]) < 0):
        return None
    axes = [_line(axis, segments) for axis in raw[1:4]]
    if not all(axes):
        return None
    # A hold may jump across zero. A linear interpolation crossing it
    # cannot prove a unique cone axis for every draw in the interval.

    def stable(axis, spread):
        keys = axis["keys"]
        return all(abs(k[1]) > spread + 1e-6 for k in keys) and all(
            axis["hold"][i] or a[1] * b[1] > 0 for i, (a, b) in enumerate(zip(keys, keys[1:])))

    if not any(stable(axis, spread) for axis, spread in zip(axes, raw[4:], strict=True)):
        return None
    return axes


def burst_window(layer, effect):
    finish, end = effect.get("pe.effectDuration"), layer.get("endTime")
    gap, loop_end = layer.get("deltaTime"), layer.get("loopEndTime")
    count, variation = layer.get("number"), layer.get("numberVariation", 0.)
    life, spread = layer.get("life"), layer.get("lifeVariation", 0.)
    if (not all(map(_finite, (finish, end, gap, loop_end, count, variation, life, spread)))
            or not 1 / 60 <= end < finish <= min(loop_end, 10.) or round(60 * finish) / 60 != finish
            or not _finite(layer.get("startTime")) or layer["startTime"] != 0
            or gap < 0 or gap > 1e6 or count % 1 or variation % 1 or not 0 < count <= count + variation <= 240
            or not 0 < life <= life + spread <= 3 or layer.get("isLooped") is not True
            or any(not _finite(layer.get(k, 0.)) or layer.get(k, 0.) != 0
                   for k in ("deltaVariation", "loopVariation", "numberDistanceVariation"))
            or type(effect.get("pe.repeatsCount")) is not int or effect["pe.repeatsCount"] != 1
            or effect.get("pe.attachementToJoint") or not detached_effect(layer, effect)):
        return None
    # At least one birth must be guaranteed even with zero variation draws.
    # A restart occupies the first tick past the end and leaves the carry intact.
    active = epoch = 0
    for step in range(1, round(finish * 60) + 1):
        local = (step - epoch) / 60
        start = gap if epoch else 0.
        if local > start + end:
            epoch = step
        elif local > start:
            active += 1
    if active * count < 60:
        return None
    return {"schema": 1, "finish": finish, "gap": gap, "end": end}


def _gravity(forces):
    if not isinstance(forces, list) or len(forces) != 1 or not isinstance(forces[0], dict):
        return False
    f = forces[0]
    power = f.get("dragForceLine")
    return (f.get("forceType") == "grav" and f.get("forceIsActive") is True and f.get("isGlobal") is False
            and f.get("worldAlign") is True and f.get("dragForceInfinityRange") is True
            and f.get("killParticles") is False and f.get("dragForceTimingType") == "ovr_layer"
            and f.get("forcePowerLine") is None and _finite(f.get("startTime")) and f["startTime"] == 0
            and _finite(f.get("endTime")) and f["endTime"] > 0
            and _vector(power) and power[0] > 0 and power[1:] == [0., 0.])


def _material(layer, frames, segments):
    if (type(layer.get("spriteSampler")) is not int or layer["spriteSampler"] != 0x201155
            or len(frames) != 1 or not _vector(frames[0], 8) or frames[0][4:] != [0., 0., 1., 1.]
            or not all(0 <= frames[0][i] < frames[0][i] + frames[0][i + 2] <= 1 for i in (0, 1))
            or layer.get("isLong") is not True or type(layer.get("particleOrientation")) is not int
            or type(layer.get("blending")) is not int or layer["blending"] != 3
            or layer.get("isSingle") is not False or any(layer.get(k) for k in ("softParticles", "enableFog", "frameOverLifeEnabled",
                    "randomFrameOnStart", "enableFrameBlend", "autoFPS", "randomSpinDirection", "useFresToAlpha",
                    "simplifiedForces", "applyGlobalForces"))
            or any(layer.get(k) is not None for k in ("colorRandom", "colorOverLifeVariation",
                    "alphaErosionOverLife", "spinOverLife3d", "spinOverLife3ds", "animSpeedOverLife", "angleOverLife3d"))
            or layer.get("alphaOverLifeBehavior", 0) != 0 or layer.get("colorOverLifeBehavior", 0) != 0
            or not _vector(layer.get("size3d")) or not _vector(layer.get("sizeVariation3d", [0., 0., 0.]))
            or any(not _vector(layer[k]) or any(layer[k]) for k in (
                "angle3d", "angleVariation3d", "spin3d", "spinVariation3d", "pivotPoint3d") if k in layer)):
        return False
    color = layer.get("colorOverLife")
    if not (type(color) is int and 0 <= color <= 0xffffffff):
        if (not isinstance(color, list) or len(color) != 5 or color[0] != 2
                or not all(_line(axis, segments, linear=True) and axis[-1][2] <= 1 for axis in color[1:])
                or not all(0 <= k[1] <= 1 for axis in color[1:4] for k in axis)
                or not all(k[1] == 1 for k in color[4])):
            return False
    velocity = layer.get("velocityOverLife")
    if (not isinstance(velocity, list) or len(velocity) != 2 or velocity[0] != 2
            or not _line(velocity[1], segments, linear=True) or velocity[1][-1][2] > 1
            or any(k[1] < 0 for k in velocity[1])):
        return False
    size = layer.get("sizeOverLife3ds")
    return (isinstance(size, list) and len(size) == 4 and size[0] == 2 and all(
        _rate_curve([2, axis], segments, signed=True) and len(axis) <= 8
        and axis[0][2] == 0 and axis[-1][2] <= 1 for axis in size[1:]))


def burst_socket(scene, entity, schedules):
    """Require one unambiguous animated socket on the path to the effect."""
    parents = scenario_parents(scene)
    found = False
    while entity is not scene:
        descriptions = [c["comp.typename"] for c in entity.get("components", {}).values() if isinstance(c, dict)]
        if len(descriptions) != len(set(descriptions)) or "StateSwitcherComponent" in descriptions:
            return False
        parent = parents.get(id(entity))
        if parent is None:
            return False
        bindings = entity_components(parent).get("SkeletonJointBindingComponent", {}).get("map", {})
        for binding in bindings.values():
            if isinstance(binding, dict) and binding.get("entityUid") == entity.get("name"):
                if found or not schedules or not schedules.get(id(parent)):
                    return False
                found = True
        entity = parent
    return found


def burst_poses(sample, offset, steps):
    rows = []
    try:
        for step in range(1, steps + 1):
            pose = sample(offset + step / 60)
            if (not isinstance(pose, np.ndarray) or pose.shape != (4, 4) or not np.isfinite(pose).all()
                    or not np.array_equal(pose[3], [0., 0., 0., 1.]) or not np.allclose(
                    pose[:3, :3].T @ pose[:3, :3], np.eye(3), atol=UNIT_SCALE_EPSILON, rtol=0.)):
                return None
            position, rotation, _ = matrix_trs(pose)
            if not _vector(position) or not _vector(rotation, 4):
                return None
            rows.append([*position, *rotation])
    except (ValueError, IndexError, TypeError, OverflowError):
        return None
    return rows


def detached_rate(layer, emitter, effect, instance, frames, sample, offset):
    """A separate envelope prevents a legacy viewer from emitting from the origin."""
    from export_attachment_particles import _particle_segments, _rate_sprite_layer

    if (layer.get("layerType") != "particles" or type(emitter.get("type")) is not int or emitter["type"] != 0
            or type(emitter.get("shockwaveMode")) is not int or emitter["shockwaveMode"] != 0
            or emitter.get("shortEffect") is not False or emitter.get("colorOverLife") is not None
            or any(emitter.get(k) is not None for k in ("emissionAngle", "emissionAngleVariation", "emissionVelocityVector"))
            or not _finite(emitter.get("emissionRange")) or not 0 <= emitter["emissionRange"] <= 360
            or not _vector(instance.get("emitter.position")) or not _vector(instance.get("emitter.scale"))
            or instance["emitter.scale"] != [1., 1., 1.]
            or not _finite(offset) or offset < 0 or not _gravity(layer.get("forces"))):
        return None
    rotation = instance.get("emitter.rotation", [0., 0., 0., 1.])
    if not _vector(rotation, 4) or abs(math.hypot(*rotation) - 1.) > UNIT_SCALE_EPSILON:
        return None
    stretch = [layer.get("scaleVelocityBase"), layer.get("scaleVelocityFactor")]
    window = burst_window(layer, effect)
    if (not window or layer.get("particleOrientation") != 0 or not _vector(stretch, 2) or stretch[0] <= 0 or stretch[1] < 0
            or any(not _finite(layer.get(k, 0.)) or not 0 <= layer.get(k, 0.) <= 1e6
                   for k in ("velocity", "velocityVariation"))
            or not _material(layer, frames, _particle_segments)):
        return None
    vector = emitter.get("emissionVector")
    direction = _direction(vector, _particle_segments)
    alpha = _rate_curve(layer.get("alphaOverLife"), _particle_segments, signed=True)
    if not direction or not alpha or alpha[1]["keys"][0][0] != 0 or alpha[1]["keys"][-1][0] > 1:
        return None
    # Decode only the billboard's scalar properties. Direction, magnitude
    # and loop timing are applied at the actual group tick by the consumer.
    raw = _rate_sprite_layer(layer)
    raw.update(isLooped=False, particleOrientation=1, alphaOverLife=None)
    static = emitter.copy()
    del static["emissionVector"]
    row = _particle_sprite(raw, static, allow_inherit=True, allow_spin_curve=False, allow_mesh=False,
                           blend_map=ATTACHMENT_BLENDING, attachment_curves=True)
    if not row or not raw.get("_constantForces"):
        return None
    # Validate the final compact X/Y curves. Segmented axes write an
    # identity placeholder here and keep their signed tangents separately.
    if any(not 0 <= value <= 1e6 for name in ("sizeOverLife", "sizeOverLifeY")
           for _, value in row.get(name, ())):
        return None
    poses = burst_poses(sample, offset, round(window["finish"] * 60))
    if not poses:
        return None
    duration = window["finish"] + row["life"] + row["lifeVariation"]
    row.pop("emissionBasis")
    for field in ("sizeXSegments", "sizeYSegments"):
        if "_" + field in raw:
            row[field] = raw["_" + field]
    # WGC 0xb67ded applies this constant gravity throughout the terminal tail.
    gravity, = raw["_constantForces"]
    gravity["window"] = [0., duration]
    window.update(poses=poses, direction=direction, variation=vector[4:])
    row.update(detachedBurst=window, duration=duration, birthWindow=[0., window["finish"]], repeatCount=1,
               alpha=1., alphaSegments=alpha[1], position=[0., 0., 0.], offset=offset,
               particles=True, frames=frames, stretchVelocity=stretch, constantForces=[gravity])
    return row
