"""Validated three-point material for a fixed pair of native sprite planes."""
from pathlib import PurePosixPath

import numpy as np

import attachment_particle_sockets as sockets
from export_map_ambient_sprites import UNIT_SCALE_EPSILON, _finite
from export_tank_glb import compose_static, entity_components, nested


def _vec(raw, n=3):
    return isinstance(raw, list) and len(raw) == n and all(_finite(x) and abs(x) <= 1e6 for x in raw)


def _material(layer):
    # WGC particle-materials-fp.sl:213-219 evaluates the gradient *after*
    # filtering. Each archive color is RGBA from high byte to low byte.
    point = layer.get("gradientMiddlePoint")
    if not _finite(point) or not .001 <= point <= .999:
        return None
    gradient = {"midpoint": point}
    for channel in ("Black", "Middle", "White"):
        raw = layer.get("gradientColorFor" + channel)
        if type(raw) is not int or not 0 <= raw <= 0xffffffff:
            return None
        gradient[channel.lower()] = [((raw >> shift) & 255) / 255 for shift in (24, 16, 8, 0)]
    return gradient


def fixed_gradient(layer, emitter, effect, instance, preview, frames, lod):
    if (not preview or type(preview.once) is not bool or preview.cues or not _finite(preview.delay)
            or preview.delay != 0 or (preview.once and (type(preview.repeats) is not int or preview.repeats != 1))
            or (not preview.once and preview.repeats is not None)
            or effect.get("pe.attachementToJoint") or effect.get("pe.inheritScale") is not False
            or effect.get("pe.clearOnRestart") is not True or effect.get("pe.stopWhenEmpty") is not False
            or type(effect.get("pe.repeatsCount")) is not int or effect["pe.repeatsCount"] != 0xffffffff
            or type(emitter.get("type")) is not int or emitter["type"] != 0
            or type(emitter.get("shockwaveMode")) is not int or emitter["shockwaveMode"] != 0
            or emitter.get("shortEffect") is not False or emitter.get("generateOnSurface") is not False
            or not _finite(emitter.get("emissionRange")) or emitter["emissionRange"] != 0
            or not _vec(emitter.get("emissionVector"))
            or any(emitter.get(k) is not None for k in (
                "emissionAngle", "emissionAngleVariation", "emissionVelocityVector", "colorOverLife"))
            or not _vec(instance.get("emitter.position")) or not _vec(instance.get("emitter.scale"))
            or instance["emitter.scale"] != [1., 1., 1.] or not _vec(instance.get("emitter.rotation"), 4)
            or instance["emitter.rotation"] != [0., 0., 0., 1.]):
        return None
    # Noise curves and scroll switches can be present with enableNoise=false.
    # The active noise, mask, flow and animated texture paths remain separate.
    if (layer.get("layerType") != "particles" or layer.get("isLooped") is not False
            or layer.get("loopSpriteAnimation") is not False
            or any(layer.get(k) is not True for k in (
                "useThreePointGradient", "isSingle", "inheritPosition", "inheritChangesRotation",
                "inheritChangesScale", "useFresToAlpha", "softParticles"))
            or any(type(layer.get(k)) is not int or layer[k] != value for k, value in (
                ("blending", 3), ("particleOrientation", 10), ("spriteSampler", 0x201155), ("cullMode", 0)))
            or any(layer.get(k) for k in (
                "enableAlphaRemap", "enableFlow", "enableFrameBlend", "enableNoise", "enableMask", "enableFog",
                "enableVertexAnimation", "enableUvScroll", "enableUvScale", "useVertexColor", "foregroundEffect",
                "waterDeformation", "isLong", "frameOverLifeEnabled", "randomFrameOnStart",
                "randomOffsetOnStart", "randomSpinDirection", "usePerspectiveMapping", "applyGlobalForces",
                "forces", "simplifiedForces", "sortingFudge", "alphaOverLifeBehavior", "colorOverLifeBehavior"))
            or any(layer.get(k) is not None for k in (
                "colorOverLife", "colorOverLifeVariation", "colorRandom", "alphaErosionOverLife", "alphaOverLifeVariation",
                "sizeOverLife3ds", "velocityOverLife", "spinOverLife3d", "spinOverLife3ds", "angleOverLife3d",
                "animSpeedOverLife", "alphaRemapOverLife"))
            or any(not _finite(layer.get(k, 0.)) or layer.get(k, 0.) != 0 for k in (
                "lifeVariation", "velocity", "velocityVariation", "numberVariation", "deltaVariation", "loopVariation"))
            or any(not _vec(layer[k]) or any(layer[k]) for k in (
                "angleVariation3d", "spin3d", "spinVariation3d", "sizeVariation3d") if k in layer)):
        return None
    duration = effect.get("pe.effectDuration")
    prewarm = effect.get("pe.startFromTime")
    size, angle, pivot = (layer.get(k) for k in ("size3d", "angle3d", "pivotPoint3d"))
    life, start, end = (layer.get(k) for k in ("life", "startTime", "endTime"))
    slope, bias, power, alpha = (layer.get(k) for k in (
        "depthDifferenceSlope", "fresToAlphaBias", "fresToAlphaPower", "alphaOverLife"))
    if (not all(map(_finite, (life, start, end, duration, prewarm, slope, bias, power, alpha)))
            or not (start == 0 and 0 < life <= prewarm < duration <= 10000 and duration <= end <= 1e6)
            or not (0 <= alpha <= 1 and 0 < slope <= 1e6 and 0 <= bias <= 1 and 0 < power <= 1e6)
            or not _vec(size) or size[2] or min(size[:2]) <= 0 or not _vec(angle) or any(angle[:2])
            or not _vec(pivot) or pivot[2] or max(map(abs, pivot)) > 1
            or not _vec(lod, 4) or min(lod) < 0 or not isinstance(layer.get("activeLODS"), list)
            or len(layer["activeLODS"]) != 4 or not all(type(x) is bool for x in layer["activeLODS"])
            or len(frames) != 1 or not _vec(frames[0], 8) or frames[0][4:] != [0., 0., 1., 1.]):
        return None
    x, y, width, height = frames[0][:4]
    if not (0 <= x < x + width <= 1 and 0 <= y < y + height <= 1):
        return None
    return _material(layer)


def _socket(scene, entity):
    parents = {}
    todo = [scene]
    for parent in todo:
        for child in nested(parent):
            parents[id(child)] = parent
            todo.append(child)
    socket = parents[id(entity)]
    owner = parents[id(socket)]
    parts = entity_components(owner)
    binding, = [row for row in parts["SkeletonJointBindingComponent"]["map"].values()
                if row["entityUid"] == socket["name"]]
    match, = [child for child in nested(owner) if child["name"] == socket["name"]]
    if match is not socket:
        raise ValueError("Ambiguous particle socket")
    return owner, parts, socket, binding["jointUid"]


def _unit(matrix):
    axes = matrix[:3, :3]
    return (np.isfinite(matrix).all() and np.max(np.abs(matrix)) <= 1e6 and np.linalg.det(axes) > 0
            and np.allclose(axes.T @ axes, np.eye(3), atol=UNIT_SCALE_EPSILON, rtol=0.))


def gradient_frame(scene, entity, matrix, socket, live, schedules, source, clips):
    """Use the actual live joint, or a proved static socket's authored transform."""
    if not _unit(matrix):
        return None
    try:
        owner, parts, mount, uid = _socket(scene, entity)
        if "MotionComponent" in parts:
            if (live is None or socket is None or schedules.get(id(owner)) != [{"at": 0., "repeats": 1}]
                    or not _unit(socket(0.))):
                return None
            # DVAF scale channels are scalar. A zero or reflected key later
            # in the clip would invalidate normalization even if t=0 passes.
            ref = parts["MotionComponent"]["motion.filepath"]
            if (not isinstance(ref, str) or not ref.endswith(".anim") or ":" in ref or "\\" in ref
                    or PurePosixPath(ref).is_absolute() or ".." in PurePosixPath(ref).parts[1:]):
                return None
            directory = source.parent.resolve()
            path = (directory / (ref + ".dvpl")).resolve()
            if not path.is_relative_to(directory.parent):
                return None
            # Check the same decoded data that supplied the live sampler.
            _, tracks = clips[path]
            positive = all(np.all(channel["values"] > 0) for track in tracks
                           for channel in track["channels"] if channel["target"] == "scale")
            return live if positive else None
        # The motionless branch lacks a skinned draw. Check its authored
        # socket against the complete bind chain before baking that pose.
        if live is not None or socket is not None:
            return None
        bind = sockets._joint_pose(parts["SkeletonComponent"], uid, (1., []), [])(None)
        mount_trs = compose_static(None, entity_components(mount).get("TransformComponent"))
        if not np.allclose(bind, np.eye(4) if mount_trs is None else mount_trs, rtol=0., atol=UNIT_SCALE_EPSILON):
            return None
        return None, matrix
    except (AttributeError, KeyError, TypeError, ValueError, IndexError, OSError):
        return None
