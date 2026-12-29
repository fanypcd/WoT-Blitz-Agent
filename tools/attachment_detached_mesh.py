"""One-shot sphere bursts with detached motion and a live local mesh basis."""
from __future__ import annotations

import math

from attachment_detached_rate import _line, _vector, burst_poses, burst_window
from attachment_particle_rate import _rate_curve
from attachment_particle_timeline import first_tick
from export_map_ambient_sprites import _emission_quat, _finite

_FULL = [[0., 0., 1., 1., 0., 0., 1., 1.]]


def _sphere(emitter, instance):
    direction = emitter.get("emissionVector")
    inner, outer = emitter.get("innerRadius"), emitter.get("radius")
    rotation = instance.get("emitter.rotation", [0., 0., 0., 1.])
    scale = instance.get("emitter.scale")
    if (type(emitter.get("type")) is not int or emitter["type"] != 4
            or type(emitter.get("shockwaveMode")) is not int or emitter["shockwaveMode"] != 1
            or emitter.get("shortEffect") is not False or emitter.get("generateOnSurface") is not False
            or not _finite(inner) or not _finite(outer) or not 0 <= inner < outer <= 1e6
            or not _finite(emitter.get("emissionRange")) or emitter["emissionRange"] != 0
            or any(emitter.get(k) is not None for k in (
                "emissionAngle", "emissionAngleVariation", "emissionVelocityVector", "colorOverLife"))
            or not _vector(direction) or math.hypot(*direction) != 1.
            or not _vector(instance.get("emitter.position")) or not _vector(scale) or scale != [1., 1., 1.]
            or not _vector(rotation, 4) or rotation != [0., 0., 0., 1.]):
        return None
    return _emission_quat(direction)


def _material(layer, frames):
    if (frames != _FULL or type(layer.get("cullMode")) is not int or layer["cullMode"] != 0
            or type(layer.get("blending")) is not int or layer["blending"] != 3
            or not all(layer.get(k) is True for k in (
                "enableMask", "enableMaskUvScale", "enableMaskUvScroll", "enableUvScale", "enableUvScroll",
                "enableVertexAnimation", "softParticles", "enableFog"))
            or any(layer.get(k) for k in (
                "enableFlow", "enableFlowAnimation", "enableFrameBlend", "enableNoise", "enableAlphaRemap",
                "enableVertexAnimationMask", "useVertexColor", "frameOverLifeEnabled", "randomFrameOnStart",
                "useFresToAlpha", "usePerspectiveMapping", "useThreePointGradient", "foregroundEffect",
                "waterDeformation", "autoFPS", "randomOffsetOnStart"))
            or any(layer.get(k) is not None for k in (
                "colorRandom", "colorOverLifeVariation", "alphaErosionOverLife", "animSpeedOverLife",
                "vertexAnimationAmplitudeVariation", "vertexAnimationAmplitudeOverLife"))
            or layer.get("alphaOverLifeBehavior", 0) != 0 or layer.get("colorOverLifeBehavior", 0) != 0):
        return False
    paths = [layer.get(k + "Path") for k in ("sprite", "maskSprite", "vertexAnimation")]
    if (not all(isinstance(p, str) and p for p in paths) or len(set(paths)) != 3
            or any(type(layer.get(k)) is not int or layer[k] != 0x201150
                   for k in ("spriteSampler", "maskSampler", "vertexAnimationSampler"))):
        return False
    for prefix in ("uv", "maskUv", "vertexAnimationUv"):
        scale = layer.get(prefix + "Scale", [1., 1.])
        speed = layer.get(prefix + "ScrollSpeed")
        if (not _vector(scale, 2) or min(scale) <= 0 or (prefix != "maskUv" and scale != [1., 1.])
                or not _vector(speed, 2) or any(v % 1 for v in speed)):
            return False
        # REPEAT makes the initial integral translation invisible. A
        # varying speed/scale would require its own integration clock.
        for key in (prefix + "ScrollSpeed", prefix + "Scale"):
            curve = layer.get(key + "OverLife", [1., 1.])
            if layer.get(key + "Variation") is not None or not _vector(curve, 2) or curve != [1., 1.]:
                return False
    return all(_finite(layer.get(k)) and 0 < layer[k] <= 1e6
               for k in ("vertexAnimationAmplitude", "depthDifferenceSlope"))


def _ramp(source, segments, dimensions):
    if (not isinstance(source, list) or len(source) != dimensions + 1 or type(source[0]) is not int
            or source[0] != 2 or any(axis != source[1] for axis in source[2:])):
        return None
    axis = source[1]
    if not _line(axis, segments, linear=True) or axis[-1][2] > 1 or any(k[1] < 0 for k in axis):
        return None
    return [[time, value] for _, value, time in axis]


def detached_mesh(layer, emitter, effect, instance, frames, sample, offset, lod):
    """Keep the spawn transform and the current facing transform independently sampleable."""
    from export_attachment_particles import _particle_segments

    if (layer.get("layerType") != "mesh" or type(layer.get("meshGeometryId")) is not int
            or layer["meshGeometryId"] < 0 or layer.get("isSingle") is not False
            or type(layer.get("particleOrientation")) is not int or layer["particleOrientation"] != 8
            or not _finite(offset) or not 0 <= offset <= 1e6
            or (lod is not None and (not _vector(lod, 4) or min(lod) < 0
                                     or not all(type(flag) is bool for flag in layer["activeLODS"])))
            or any(layer.get(k) for k in ("isLong", "forces", "simplifiedForces", "applyGlobalForces",
                                           "randomSpinDirection", "sortingFudge"))
            or any(layer.get(k) is not None for k in ("spinOverLife3d", "spinOverLife3ds", "angleOverLife3d"))
            or any(not _vector(layer[k]) or any(layer[k]) for k in (
                "angle3d", "pivotPoint3d", "spin3d", "spinVariation3d") if k in layer)
            or any(not _vector(layer.get(k)) or layer[k][0] < 0 or len(set(layer[k])) != 1
                   for k in ("size3d", "sizeVariation3d"))
            or min(layer["size3d"]) <= 0 or not _vector(layer.get("angleVariation3d"))
            or any(not _finite(layer.get(k)) or not 0 <= layer[k] <= 1e6 for k in ("velocity", "velocityVariation"))
            or not _material(layer, frames)):
        return None
    window = burst_window(layer, effect)
    basis = _sphere(emitter, instance)
    if not window or not basis:
        return None
    count, variation = layer["number"], layer.get("numberVariation", 0.)
    life, spread = layer["life"], layer.get("lifeVariation", 0.)
    duration = window["finish"] + life + spread
    # Compare grid seconds exactly, including a lifetime one ULP above
    # an integral step. Rounding the product with 60 can change capacity.
    if math.ceil(first_tick(life + spread, strict=False) * (count + variation) / 60) > 64:
        return None
    color = layer.get("colorOverLife")
    raw_alpha = layer.get("alphaOverLife")
    alpha = _rate_curve(raw_alpha, _particle_segments, signed=True)
    size = _ramp(layer.get("sizeOverLife3ds"), _particle_segments, 3)
    speed = _ramp(layer.get("velocityOverLife"), _particle_segments, 1)
    if (type(color) is not int or not 0 <= color <= 0xffffffff or color & 255 != 255
            or not alpha or alpha[1]["keys"][0][0] != 0 or alpha[1]["keys"][-1][0] > 1
            or (isinstance(raw_alpha, list) and any(type(k[0]) is not int for k in raw_alpha[1]))
            or not all(_vector(key, 4) for key in alpha[1]["keys"]) or not size or not speed):
        return None
    poses = burst_poses(sample, offset, first_tick(duration, strict=False))
    if not poses:
        return None
    # In WGC 0xb935e3 and 0xb69489 the mesh's orientation 8 selects
    # the current normalized Y and X, then Y cross X. Only the sphere
    # position and radial velocity use the frozen birth transform.
    return {
        "detachedBurst": {**window, "poses": poses}, "offset": offset, "duration": duration, "repeatCount": 1,
        "count": count, "countVariation": variation, "life": life, "lifeVariation": spread,
        "radius": emitter["radius"], "innerRadius": emitter["innerRadius"], "emissionBasis": basis,
        "position": [0., 0., 0.], "speed": layer["velocity"], "speedVariation": layer["velocityVariation"],
        "velocityOverLife": speed, "size": layer["size3d"], "sizeVariation": layer["sizeVariation3d"],
        "sizeOverLife": size, "angleVariation": list(map(math.radians, layer["angleVariation3d"])),
        "orientation": 8, "blend": "additive", "doubleSided": True, "backSide": False,
        "environmentFog": True, "color": [((color >> i) & 255) / 255 for i in (24, 16, 8)],
        "alphaSegments": alpha[1], "uvSpeed": layer["uvScrollSpeed"], "rect": frames[0][:4],
    }
