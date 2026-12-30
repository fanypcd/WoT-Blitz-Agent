"""One-shot, pivoted long particles which continue to follow an animated socket."""
from __future__ import annotations

import math

from attachment_particle_rate import _rate_curve
from export_map_ambient_sprites import _finite


def _vec(v, n=3):
    return isinstance(v, list) and len(v) == n and all(_finite(x) and abs(x) <= 1e6 for x in v)


def _source(emitter, effect, instance, preview):
    direction = emitter.get("emissionVector")
    rotation = instance.get("emitter.rotation")
    return (preview.once is True and type(preview.repeats) is int and preview.repeats == 1
            and not preview.cues and _finite(preview.delay) and preview.delay == 0
            and not effect.get("pe.attachementToJoint") and effect.get("pe.inheritScale") is False
            and effect.get("pe.clearOnRestart") is True and effect.get("pe.stopWhenEmpty") is False
            and type(effect.get("pe.repeatsCount")) is int and effect["pe.repeatsCount"] == 0xffffffff
            and _finite(effect.get("pe.startFromTime")) and effect["pe.startFromTime"] == 0
            and type(emitter.get("type")) is int and emitter["type"] == 0
            and type(emitter.get("shockwaveMode")) is int and emitter["shockwaveMode"] == 0
            and emitter.get("shortEffect") is False and emitter.get("generateOnSurface") is False
            and _vec(direction) and math.hypot(*direction) == 1
            and all(emitter.get(k) is None for k in (
                "emissionAngle", "emissionAngleVariation", "emissionVelocityVector", "colorOverLife"))
            and _finite(emitter.get("emissionRange")) and 0 <= emitter["emissionRange"] <= 360
            and _vec(instance.get("emitter.position")) and not any(instance["emitter.position"])
            and _vec(instance.get("emitter.scale")) and instance["emitter.scale"] == [1., 1., 1.]
            and _vec(rotation, 4) and rotation == [0., 0., 0., 1.])


def _material(layer, frames):
    if (layer.get("layerType") != "particles" or layer.get("isLong") is not True
            or layer.get("isSingle") is not False or layer.get("isLooped") is not False
            or layer.get("inheritChangesScale") is not False or layer.get("inheritPosition") is not True
            or layer.get("inheritChangesRotation") is not True or layer.get("softParticles") is not True
            or any(type(layer.get(k)) is not int or layer[k] != value for k, value in (
                ("particleOrientation", 0), ("spriteSampler", 0x201155), ("blending", 3), ("colorRandom", 0xffffffff)))
            or any(layer.get(k) for k in (
                "randomSpinDirection", "forces", "simplifiedForces", "applyGlobalForces", "enableFog",
                "enableMask", "enableUvScale", "enableUvScroll", "enableFlow", "enableNoise", "enableAlphaRemap",
                "frameOverLifeEnabled", "randomFrameOnStart", "enableFrameBlend", "randomOffsetOnStart",
                "useFresToAlpha", "enableVertexAnimation", "useThreePointGradient", "usePerspectiveMapping",
                "waterDeformation", "foregroundEffect", "useVertexColor", "alphaOverLifeBehavior"))
            or any(layer.get(k) is not None for k in (
                "colorOverLife", "colorOverLifeVariation", "alphaErosionOverLife", "animSpeedOverLife",
                "spinOverLife3d", "spinOverLife3ds", "angleOverLife3d", "velocityOverLife",
                "sizeOverLifeXY", "sizeOverLife3d", "sizeOverLife3ds"))
            or len(frames) != 1 or not _vec(frames[0], 8) or frames[0][4:] != [0., 0., 1., 1.]):
        return False
    x, y, w, h = frames[0][:4]
    return 0 <= x < x+w <= 1 and 0 <= y < y+h <= 1


def joint_burst(layer, emitter, effect, instance, preview, frames, lod, segments):
    if not _source(emitter, effect, instance, preview) or not _material(layer, frames):
        return None
    start, end, duration = layer.get("startTime"), layer.get("endTime"), effect.get("pe.effectDuration")
    count, speed = layer.get("number"), layer.get("velocity")
    life, spread = layer.get("life"), layer.get("lifeVariation", 0.)
    stretch = [layer.get("scaleVelocityBase"), layer.get("scaleVelocityFactor")]
    slope = layer.get("depthDifferenceSlope")
    if (not all(map(_finite, (start, end, duration, count, speed, life, spread, slope)))
            or not 0 < start < end <= 60 or not 0 < count <= 60 or count % 1
            or not 0 < life <= life + spread <= 3 or not end + life + spread <= duration <= 10000
            or not 2**-23 <= speed <= 1e6 or not 0 < slope <= 1e6
            or not _vec(stretch, 2) or stretch[0] <= 0 or stretch[1] < 0
            or any(not _finite(layer.get(k, 0.)) or layer.get(k, 0.) != 0 for k in (
                "numberVariation", "numberDistanceVariation", "velocityVariation"))
            or not _vec(lod, 4) or min(lod) < 0 or not isinstance(layer.get("activeLODS"), list) or len(layer["activeLODS"]) != 4
            or not all(type(x) is bool for x in layer["activeLODS"])):
        return None
    if sum(start < i / 60 <= end for i in range(1, 1 + math.ceil(end * 60))) * count < 60:
        return None
    for k in ("angle3d", "angleVariation3d"):
        if k in layer and (not _vec(layer[k]) or any(layer[k])):
            return None
    size, variation = layer.get("size3d"), layer.get("sizeVariation3d")
    pivot = layer.get("pivotPoint3d")
    spin, jitter = layer.get("spin3d"), layer.get("spinVariation3d")
    alpha = _rate_curve(layer.get("alphaOverLife"), segments, signed=True)
    if (not all(map(_vec, (size, variation, pivot, spin, jitter)))
            or size[2] or variation[2] or min(size[:2]) <= 0 or min(variation) < 0
            or pivot[2] or max(map(abs, pivot)) > 1 or spin[0] or jitter[0]
            or not alpha or alpha[1]["keys"][0][0] != 0 or alpha[1]["keys"][-1][0] > 1
            or not all(_vec(key, 4) for key in alpha[1]["keys"])):
        return None
    return dict(frames=frames, count=count, life=life, lifeVariation=spread, speed=speed,
                direction=emitter["emissionVector"], range=math.radians(emitter["emissionRange"] / 2),
                size=size[:2], sizeVariation=variation[:2], pivot=pivot[:2], stretchVelocity=stretch,
                spinYZ=list(map(math.radians, spin[1:])), variationYZ=list(map(math.radians, jitter[1:])),
                softDepthSlope=slope, alphaSegments=alpha[1], birthWindow=[start, end], duration=duration,
                lod={"distances": lod, "active": layer["activeLODS"]})
