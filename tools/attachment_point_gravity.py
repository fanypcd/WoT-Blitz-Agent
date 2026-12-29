"""Prove a static, zero-launch billboard with one world-space point attractor."""
from __future__ import annotations

import math

# Initialize the SC2 reader path before the shared map particle decoder.
from export_tank_glb import entity_components, nested
from attachment_particle_rate import _rate_curve
from export_map_ambient_sprites import _finite


def _vector(v):
    return isinstance(v, list) and len(v) == 3 and all(_finite(x) and abs(x) <= 1e6 for x in v)


def _static_leaf(scene, entity, instance):
    # Only a direct leaf on the static scene root. Other branches may play
    # clips, but neither this effect nor its parent can be a bone or switch.
    roots = nested(scene)
    if len(roots) != 1 or nested(entity):
        return False
    root = roots[0]
    if root is not entity and not any(n is entity for n in nested(root)):
        return False
    for node in (root, entity):
        components = entity_components(node)
        allowed = {"TransformComponent", "ActionComponent", "LodComponent"}
        if node is entity:
            allowed.add("ParticleEffectComponent")
        else:
            allowed.add("ScenarioComponent")
        transform = components.get("TransformComponent", {})
        scale = transform.get("tc.localScale", [1., 1., 1.])
        if components.keys() - allowed or not _vector(scale) or scale != [1., 1., 1.]:
            return False
    rotation = instance.get("emitter.rotation", [0., 0., 0., 1.])
    return (_vector(instance.get("emitter.position")) and not any(instance["emitter.position"])
            and _vector(instance.get("emitter.scale")) and instance["emitter.scale"] == [1., 1., 1.]
            and rotation == [0., 0., 0., 1.] and all(map(_finite, rotation)))


def _attractor(forces):
    if not isinstance(forces, list) or len(forces) != 1 or not isinstance(forces[0], dict):
        return None
    force = forces[0]
    center, radius = force.get("dragForcePosition"), force.get("pointGravityRadius")
    if (force.get("forceType") != "pointgr" or force.get("isGlobal") is not False
            or force.get("dragForceTimingType") != "ovr_layer" or force.get("forcePowerLine") is not None
            or not all(force.get(k) is True for k in ("forceIsActive", "worldAlign", "dragForceInfinityRange",
                                                      "killParticles", "pointGravityUseRandomPointsOnSphere"))
            or not _vector(center) or not _finite(radius) or not 0 < radius <= 1e6
            or not _finite(force.get("startTime")) or force["startTime"] != 0
            or not _finite(force.get("endTime")) or force["endTime"] <= 0):
        return None
    power, variation = force.get("dragForceLine"), [0., 0., 0.]
    if isinstance(power, list) and len(power) == 7 and type(power[0]) is int and power[0] == 2:
        # Each axis has exactly one constant key. PropertyLineCurve samples
        # the three signed amplitudes again on every evaluation (0x4c22e4).
        if not all(isinstance(axis, list) and len(axis) == 1 and isinstance(axis[0], list)
                   and len(axis[0]) == 3 and all(map(_finite, axis[0]))
                   and type(axis[0][0]) is int and axis[0][0] == 1 and axis[0][2] == 0 for axis in power[1:4]):
            return None
        variation = power[4:]
        power = [axis[0][1] for axis in power[1:4]]
    if not _vector(power) or not _vector(variation) or min(variation) < 0:
        return None
    return {"center": center, "radius": radius, "power": power, "powerVariation": variation}


def _linear(axis):
    return (isinstance(axis, list) and 1 <= len(axis) <= 8
            and all(isinstance(k, list) and len(k) == 3 and all(map(_finite, k))
                    and k[0] == 1 and 0 <= k[2] <= 1 for k in axis)
            and all(a[2] < b[2] for a, b in zip(axis, axis[1:])))


def _material(layer, frames):
    # Retain each actual atlas rectangle, including gaps. No frame-local
    # tiling or inferred row/column layout; the regular sprite sampler applies.
    size = layer.get("sizeOverLife3ds")
    if size is not None and not (isinstance(size, list) and len(size) == 4 and size[0] == 2
                                 and all(_linear(axis) and all(0 <= k[1] <= 1e6 for k in axis)
                                         for axis in size[1:3])):
        return False
    if (type(layer.get("spriteSampler")) is not int or layer["spriteSampler"] != 0x201155
            or not 1 <= len(frames) <= 64 or any(
                len(frame) != 8 or not all(map(_finite, frame)) or frame[4:] != [0., 0., 1., 1.]
                or min(frame[:2]) < 0 or min(frame[2:4]) <= 0
                or frame[0] + frame[2] > 1 or frame[1] + frame[3] > 1 for frame in frames)
            or type(layer.get("blending")) is not int or layer["blending"] not in (1, 3)
            or layer.get("frameOverLifeEnabled") is not True or layer.get("autoFPS")
            or not _finite(layer.get("frameOverLifeFPS")) or not 0 < layer["frameOverLifeFPS"] <= 60
            or layer.get("randomFrameOnStart") is not False
            or not all(type(layer.get(k)) is bool for k in ("enableFrameBlend", "loopSpriteAnimation"))
            or layer.get("alphaOverLifeBehavior", 0) != 0 or layer.get("colorOverLifeBehavior", 0) != 0):
        return False
    color = layer.get("colorOverLife")
    if type(color) is int:
        return 0 <= color <= 0xffffffff
    return (isinstance(color, list) and len(color) == 5 and color[0] == 2
            and all(_linear(axis) and all(0 <= k[1] <= 16 for k in axis) for axis in color[1:])
            and all(k[1] == 1 for k in color[4]))


def point_gravity(scene, entity, instance, layer, emitter, effect, frames, segments):
    """Extract only the point-specific terms. The shared sprite decoder still validates the rest."""
    settings = _attractor(layer.get("forces"))
    if not settings or not _static_leaf(scene, entity, instance):
        return None
    duration, warm = effect.get("pe.effectDuration"), effect.get("pe.startFromTime")
    count, life, spread = layer.get("number"), layer.get("life"), layer.get("lifeVariation", 0.)
    if (not all(map(_finite, (count, life, spread, duration, warm, layer.get("startTime"), layer.get("endTime"))))
            or not 0 < count <= 120 or count % 1 or not 0 < life <= life + spread <= 3
            or not 0 <= warm < duration <= 10000 or warm % 1 or duration % 1
            or layer["startTime"] != 0 or layer["endTime"] < duration
            or not _finite(layer.get("numberVariation", 0.)) or layer.get("numberVariation", 0.) != 0
            or type(effect.get("pe.repeatsCount")) is not int or effect["pe.repeatsCount"] != 0xffffffff
            or effect.get("pe.clearOnRestart") is not True or effect.get("pe.inheritScale") is not False
            or effect.get("pe.stopWhenEmpty") is not False or effect.get("pe.attachementToJoint")
            or len(effect["pe.emitters"]) != 1):
        return None
    if (type(emitter.get("type")) is not int or emitter["type"] != 1
            or type(emitter.get("shockwaveMode")) is not int or emitter["shockwaveMode"] != 0
            or not _vector(emitter.get("size")) or min(emitter["size"]) < 0
            or not _vector(emitter.get("emissionVector")) or any(emitter["emissionVector"])
            or not _finite(emitter.get("emissionRange")) or emitter["emissionRange"] != 0
            or any(emitter.get(k) is not None for k in ("colorOverLife", "emissionVelocityVector",
                                                       "emissionAngle", "emissionAngleVariation"))
            or not all(_finite(layer.get(k, 0.)) for k in ("velocity", "velocityVariation"))
            or layer.get("layerType") != "particles" or type(layer.get("particleOrientation")) is not int
            or layer["particleOrientation"] != 1 or layer.get("isSingle") is not False
            or layer.get("isLooped") is not False or layer.get("inheritPosition") is not True
            or layer.get("inheritChangesRotation") is not True or layer.get("inheritChangesScale") is not False
            or any(layer.get(k) for k in ("isLong", "simplifiedForces", "applyGlobalForces", "useFresToAlpha",
                                         "enableFlow", "enableNoise", "numberDistanceVariation", "softParticles"))
            or any(layer.get(k) is not None for k in ("colorRandom", "velocityOverLife", "colorOverLifeVariation",
                                                       "alphaErosionOverLife", "spinOverLife3d", "spinOverLife3ds"))
            or type(layer.get("randomSpinDirection", False)) is not bool
            or not _material(layer, frames)):
        return None
    for field in ("spin", "spinVariation"):
        xyz = layer.get(field + "3d", [0., 0., 0.])
        if not isinstance(xyz, list) or len(xyz) != 3 or not all(map(_finite, xyz)):
            return None
        angles = list(map(math.radians, xyz))
        if not _vector(angles) or (field == "spinVariation" and min(angles) < 0):
            return None
        settings[field] = angles
    if layer.get("animSpeedOverLife") is not None:
        animation = _rate_curve(layer["animSpeedOverLife"], segments)
        if not animation or animation[0] > 1e6:
            return None
        keys = animation[1]["keys"]
        if len(keys) > 8 or keys[0][0] != 0 or keys[-1][0] > 1:
            return None
        for a, b in zip(keys, keys[1:]):
            span = b[0] - a[0]
            if a[1] + span * a[2] / 3 < 0 or b[1] - span * a[3] / 3 < 0:
                return None
        settings["animation"] = animation[1]
    return settings
