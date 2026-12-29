"""Bake authored animated-flow particle previews on a fixed inspection clock."""
from __future__ import annotations

import math
import random

import numpy as np

from attachment_particle_timeline import erosion_curve
from export_attachment_particles import _mesh_motion_curve, _native_mesh_sampler, _particle_segments
from export_map_ambient_sprites import _atlas, _emission_quat, _finite
from export_tank_glb import compose_static

STEP = 1 / 60


def curve(layer, key, defaults):
    evaluate = _mesh_motion_curve(layer.get(key), len(defaults), defaults, max_keys=64)
    return evaluate


def scalar(layer, key, default=0):
    evaluate = curve(layer, key, [default])
    return lambda time: float(evaluate(time)[0])


def radical_inverse(index, base):
    result, denominator = 0., base
    while index:
        index, digit = divmod(index, base)
        result += digit / denominator
        denominator *= base
    return result


def births(layer, duration, rng, single):
    start = float(layer["startTime"])
    end = float(layer["endTime"])
    looping = layer.get("isLooped", False)
    stop = min(duration, float(layer["loopEndTime"]) if looping else end)
    loop_start, active_after, loop_duration = 0., start, end
    life = scalar(layer, "life")
    life_variation = scalar(layer, "lifeVariation")
    rate = scalar(layer, "number")
    rate_variation = scalar(layer, "numberVariation")
    accumulator = 0.
    alive_until = 0.
    for tick in range(1, math.floor(stop / STEP) + 1):
        now = tick * STEP
        local = now - loop_start
        if looping and local > loop_duration:
            loop_start = now
            local = 0.
            active_after = float(layer.get("deltaTime", 0)) + rng.random() * float(layer.get("deltaVariation", 0))
            loop_duration = active_after + end - start + rng.random() * float(layer.get("loopVariation", 0))
        if local <= active_after:
            continue
        if single:
            count = int(now >= alive_until)
        else:
            accumulator += max(0., rate(local) + rate_variation(local) * rng.random()) * STEP
            count = math.floor(accumulator)
            accumulator -= count
        for _ in range(count):
            lifetime = life(local) + life_variation(local) * rng.random()
            if not 0 < lifetime <= 12:
                raise ValueError("Unsupported animated flow particle lifetime")
            alive_until = now + lifetime
            yield now, local, lifetime


def rectangle_birth(emitter, emitter_basis, index):
    size = np.asarray(emitter["size"], dtype=float)
    center = size * (np.array([radical_inverse(index, base) for base in (3, 2, 5)]) - .5)
    azimuth = math.tau * radical_inverse(index, 4)
    tilt = math.radians(float(emitter.get("emissionRange", 0))) * radical_inverse(index, 3) * .5
    axis = np.array([math.cos(azimuth) * math.sin(tilt), math.sin(azimuth) * math.sin(tilt), math.cos(tilt)])
    return emitter_basis @ center, emitter_basis @ axis * np.linalg.norm(emitter["emissionVector"])


def material_track(layer, birth_time, life, span, rng, *, mesh, has_mask):
    speed = scalar(layer, "animSpeedOverLife", 1)
    uv_scale = curve(layer, "uvScale", [1, 1])
    uv_over_life = curve(layer, "uvScaleOverLife", [1, 1])
    mask_scale = curve(layer, "maskUvScale", [1, 1])
    mask_over_life = curve(layer, "maskUvScaleOverLife", [1, 1])
    uv_scaled = mesh and layer.get("enableUvScale")
    uv_start = uv_scale(birth_time) if uv_scaled else np.ones(2)
    mask_start = mask_scale(birth_time) if has_mask and layer.get("enableMaskUvScale") else np.ones(2)

    def scrolling(prefix, enabled):
        if not enabled:
            return np.zeros(2), lambda _: np.ones(2)
        base = curve(layer, prefix + "Speed", [0, 0])(birth_time)
        variation = curve(layer, prefix + "SpeedVariation", [0, 0])(birth_time)
        return base + variation * rng.random(), curve(layer, prefix + "SpeedOverLife", [1, 1])

    uv_speed, uv_speed_life = scrolling("uvScroll", mesh and layer.get("enableUvScroll"))
    mask_speed, mask_speed_life = scrolling("maskUvScroll", has_mask and layer.get("enableMaskUvScroll"))
    uv_offset, mask_offset = np.zeros(2), np.zeros(2)
    animation = float(rng.randrange(span)) if layer.get("randomFrameOnStart") else 0.
    fps = float(layer["frameOverLifeFPS"])
    keys = []
    for frame in range(math.ceil(life / STEP) + 1):
        phase = min(1., frame * STEP / life)
        if frame:
            animation += fps * speed(phase) * STEP
            uv_offset += uv_speed * uv_speed_life(phase) * STEP
            mask_offset += mask_speed * mask_speed_life(phase) * STEP
        uv = uv_start * uv_over_life(phase) if uv_scaled else uv_start
        mask = mask_start * mask_over_life(phase) if has_mask and layer.get("enableMaskUvScale") else mask_start
        keys.append([round(float(v), 7) for v in (animation, *uv, *uv_offset, *mask, *mask_offset)])
    return keys


def _steady_rate(layer, emitter, effect, kind):
    """A clearing, prewarmed billboard with exactly one constant world force."""
    if (layer.get("colorRandom") is not None or emitter.get("colorOverLife") is not None
            or any(not _finite(emitter.get(k, 0.)) for k in (
                "emissionAngle", "emissionAngleVariation", "emissionRange"))):
        return False
    if (type(layer.get("spriteSampler")) is not int or layer["spriteSampler"] != 0x201155
            or type(layer.get("particleOrientation")) is not int or layer["particleOrientation"] != 1
            or type(layer.get("blending")) is not int or layer["blending"] not in (1, 3)
            or layer.get("animSpeedOverLife") is not None or not _finite(layer.get("velocity", 0.))
            or layer.get("colorOverLifeVariation") is not None
            or layer.get("velocityOverLife") is not None
            or layer.get("layerType") != "particles" or layer.get("isSingle") is not False
            or layer.get("isLooped") is not False or layer.get("inheritPosition") is not True
            or any(layer.get(k) for k in (
                "enableFlowAnimation", "enableFrameBlend", "frameOverLifeEnabled", "enableMask",
                "enableVertexAnimation", "enableAlphaRemap", "enableUvScale", "enableUvScroll",
                "useFresToAlpha", "isLong", "simplifiedForces",
                "applyGlobalForces", "numberDistanceVariation"))):
        return False
    count, end = layer.get("number"), layer.get("endTime")
    life, spread = layer.get("life"), layer.get("lifeVariation", 0.)
    duration, warm = effect.get("pe.effectDuration"), effect.get("pe.startFromTime")
    if (effect.get("pe.clearOnRestart") is not True or effect.get("pe.stopWhenEmpty") is not False
            or effect.get("pe.inheritScale") is not False
            or not all(_finite(v) for v in (count, end, life, spread, duration, warm))
            or not _finite(layer.get("startTime")) or layer["startTime"] != 0
            or not _finite(layer.get("numberVariation", 0.)) or layer.get("numberVariation", 0.) != 0
            or life <= 0 or spread < 0 or life + spread > min(6., warm)
            or not warm < duration <= min(10000., end) or warm * 30 % 1 or duration * 60 % 1
            or not 0 < count <= 30 or count % 1 or warm * count % 1):
        return False
    forces = layer.get("forces")
    if not isinstance(forces, list) or len(forces) != 1 or not isinstance(forces[0], dict):
        return False
    force = forces[0]
    power = force.get("dragForceLine")
    if (force.get("forceType") != kind or force.get("forceIsActive") is not True
            or force.get("isGlobal") is not False or force.get("worldAlign") is not True
            or force.get("dragForceInfinityRange") is not True or force.get("killParticles") is not False
            or force.get("forcePowerLine") is not None or force.get("dragForceTimingType") != "ovr_layer"
            or not isinstance(power, list) or len(power) != 3 or not all(map(_finite, power))
            or not _finite(force.get("startTime")) or force["startTime"] != 0
            or not _finite(force.get("endTime")) or force["endTime"] <= 0):
        return False
    if kind == "grav":
        return power[0] != 0 and power[1:] == [0., 0.] and 30 % count == 0
    return (kind == "drag" and warm % 1 == duration % 1 == 0 and any(power)
            and all(0 <= v <= np.finfo(np.float32).max for v in power))


def steady_flow(layer, emitter, effect, frames, load_atlas):
    """Single-frame camera-facing flow with a clearing, prewarmed rate clock."""
    if not _steady_rate(layer, emitter, effect, "grav"):
        return None
    # The common color decoder keeps three linear channels. Preserve the
    # independent fourth channel unless a separate opacity line replaces it.
    alpha = None
    color = layer.get("colorOverLife")
    if color is not None and not (type(color) is int and 0 <= color <= 0xffffffff):
        if (not isinstance(color, (list, tuple)) or len(color) != 5 or color[0] != 2
                or not all(isinstance(axis, list) and axis and all(
                    isinstance(k, list) and len(k) == 3 and k[0] == 1 for k in axis) for axis in color[1:4])):
            return None
        if layer.get("alphaOverLife") is None:
            alpha = _particle_segments([2, color[4]])
            if not alpha:
                return None
    full = [[0., 0., 1., 1., 0., 0., 1., 1.]]
    path = layer.get("flowmapPath")
    if (frames != full or not isinstance(path, str) or type(layer.get("flowmapSampler")) is not int
            or layer["flowmapSampler"] != 0x201150 or layer.get("enableFlow") is not True
            or layer.get("alphaErosionOverLife") is not None
            or any(not _finite(layer.get(k)) or abs(layer[k]) > np.finfo(np.float32).max / 6.
                   for k in ("flowSpeed", "flowOffset"))
            or any(layer.get(k) for k in (
                "flowSpeedVariation", "flowOffsetVariation", "flowSpeedOverLife", "flowOffsetOverLife",
                "randomFrameOnStart", "enableNoise", "velocityVariation", "spinOverLife3d", "spinOverLife3ds"))):
        return None
    atlas = load_atlas(path)
    if atlas and atlas[1] == full:
        return atlas[0], alpha
    return None


def _steady_spin(line):
    # With zero X/Y spin only the Z multiplier participates in the rotation.
    if line is None:
        return True
    if isinstance(line, list) and len(line) == 3:
        return all(map(_finite, line)) and abs(line[2]) <= 1e6
    if (not isinstance(line, list) or len(line) != 4 or type(line[0]) is not int or line[0] != 2
            or not isinstance(line[3], list) or len(line[3]) != 1):
        return False
    key = line[3][0]
    return (isinstance(key, list) and len(key) == 3 and all(map(_finite, key))
            and key[0] == 1 and key[2] == 0 and abs(key[1]) <= 1e6)


def _steady_noise(layer, emitter, effect, frames, load_atlas):
    """Paired random start frames, constant scrolling noise and vertex-alpha erosion."""
    path = layer.get("noisePath")
    scroll = [layer.get(k) for k in ("noiseUScrollSpeed", "noiseVScrollSpeed")]
    color = layer.get("colorOverLife", 0xffffffff)
    if (not isinstance(path, str) or type(layer.get("noiseSampler")) is not int
            or layer["noiseSampler"] != 0x201150 or layer.get("enableNoise") is not True
            or layer.get("enableNoiseScroll") is not True or layer.get("randomFrameOnStart") is not True
            or layer.get("blending") != 1 or layer.get("alphaOverLife") is not None
            or type(color) is not int or not 0 <= color <= 0xffffffff or color & 255 != 255
            or any(k in layer for k in (
                "alphaErosionAcceleration", "noiseScaleVariation", "noiseUScrollSpeedVariation",
                "noiseVScrollSpeedVariation", "noiseUScrollSpeedOverLife", "noiseVScrollSpeedOverLife",
                "noiseScaleOverLife", "spinOverLife3ds"))
            or layer.get("enableFlow") or layer.get("autoFPS") or layer.get("loopSpriteAnimation") is not False
            or not _steady_spin(layer.get("spinOverLife3d"))
            or any(not _finite(v) or abs(v) > np.finfo(np.float32).max / 8.
                   for v in (*scroll, layer.get("noiseScale")))
            or not _finite(layer.get("velocityVariation", 0.)) or not _steady_rate(layer, emitter, effect, "drag")):
        return None
    # WGC 0x6f4a36 uses the radial birth coordinate. With both radii
    # zero and no emission power the velocity scale cannot introduce motion.
    if (type(emitter.get("type")) is not int or emitter["type"] != 2
            or type(emitter.get("shockwaveMode")) is not int or emitter["shockwaveMode"] != 1
            or emitter.get("emissionVector") != [0., 0., 0.] or not all(map(_finite, emitter["emissionVector"]))
            or any(not _finite(emitter.get(k)) or emitter[k] != 0 for k in ("radius", "innerRadius"))):
        return None
    n = len(frames)
    if not 1 <= n <= 64 or any(
            frame != [i / n, 0., 1. / n, 1., 0., 0., 1., 1.] for i, frame in enumerate(frames)):
        return None
    try:
        erosion = erosion_curve(layer.get("alphaErosionOverLife"), _particle_segments)
    except ValueError:
        return None
    atlas = load_atlas(path)
    if atlas and atlas[1] == frames:
        return atlas[0], {"scale": layer["noiseScale"], "scroll": scroll, "erosion": erosion}
    return None


def steady_rate_map(layer, emitter, effect, frames, load_atlas):
    """Resolve the extra atlas only after proving its complete rate material."""
    if layer.get("enableFlow") and emitter.get("type") in (0, 1):
        flow = steady_flow(layer, emitter, effect, frames, load_atlas)
        if flow:
            image, alpha = flow
            return "flow", image, {"speed": layer["flowSpeed"], "strength": layer["flowOffset"]}, alpha
    elif layer.get("enableNoise"):
        noise = _steady_noise(layer, emitter, effect, frames, load_atlas)
        if noise:
            return "noise", *noise, None
    return None


def native_flow_rows(layer, emitter, glb, game_data, transform, origin, duration, offset, seed, base_frames):
    """Return rows for a point mesh or camera-facing rectangular-emitter burst."""
    if not (layer.get("enableFlow") and layer.get("enableFlowAnimation")
            and layer.get("frameOverLifeEnabled") and layer.get("blending") == 1
            and not emitter.get("shortEffect") and not emitter.get("colorOverLife")
            and not any(layer.get(k) for k in (
                "enableNoise", "enableVertexAnimation", "enableAlphaRemap", "enableFrameBlend",
                "useThreePointGradient", "useFresToAlpha", "useVertexColor", "isLong", "forces",
                "simplifiedForces", "applyGlobalForces", "usePerspectiveMapping", "waterDeformation",
                "colorOverLifeVariation", "deltaTimeForce", "foregroundEffect",
                "flowOffsetOverLife",
                "randomSpinDirection", "softParticles", "enableMaskUvScaleVariation",
            )) and not any(component for key in ("pivotPoint3d", "angle3d", "angleVariation3d", "spin3d", "spinVariation3d")
                           for component in layer.get(key) or ())):
        return None
    mesh = layer["layerType"] == "mesh"
    if mesh:
        if (emitter.get("type") != 0 or layer.get("particleOrientation") != 8 or layer.get("cullMode") != 2
                or layer.get("isSingle") is not True or not layer.get("inheritPosition")
                or not layer.get("inheritChangesRotation") or layer.get("velocity") or layer.get("velocityVariation")):
            return None
    elif (layer["layerType"] != "particles" or layer.get("particleOrientation") != 1 or layer.get("isSingle")
          or layer.get("inheritPosition") or emitter.get("type") != 1 or emitter.get("emissionVelocityVector")):
        return None
    if not layer.get("loopSpriteAnimation"):
        return None

    def texture(path_key, sampler_key):
        path = layer.get(path_key)
        if not isinstance(path, str):
            raise ValueError("Missing animated flow atlas")
        image, rectangles = _atlas(game_data, path)
        sampler = layer.get(sampler_key)
        tex = glb.image(("nativeFlow", path, sampler), image, "image/png")
        return _native_mesh_sampler(glb, tex, sampler), [r[:4] for r in rectangles]

    flow, flow_frames = texture("flowmapPath", "flowmapSampler")
    mask, mask_frames = None, []
    if mesh and layer.get("enableMask"):
        mask, mask_frames = texture("maskSpritePath", "maskSampler")
    # Steam 11.22.0.1379 at 0xb0e309 advances the frame using the albedo
    # sprite's count; the renderer resolves the next flow rectangle separately.
    span = len(base_frames)
    if not span or len(flow_frames) < span or (mask is not None and len(mask_frames) < span):
        return None
    size = curve(layer, "size3d", [1, 1, 1])
    size_variation = curve(layer, "sizeVariation3d", [0, 0, 0])
    size_life = curve(layer, "sizeOverLife3ds", [1, 1, 1])
    velocity = scalar(layer, "velocity")
    velocity_variation = scalar(layer, "velocityVariation")
    velocity_life = scalar(layer, "velocityOverLife", 1)
    flow_offset = scalar(layer, "flowOffset")
    flow_variation = scalar(layer, "flowOffsetVariation")
    tint = layer.get("colorOverLife", 0xffffffff)
    if not isinstance(tint, int) or not 0 <= tint <= 0xffffffff:
        return None
    rgba = np.array([(tint >> shift & 255) / 255 for shift in (24, 16, 8, 0)])
    color = curve(layer, "colorRandom", [1, 1, 1, 1])
    alpha = _particle_segments(layer.get("alphaOverLife", 1.))
    if alpha is None:
        return None
    rng = random.Random(seed)
    pick_offset = rng.getrandbits(32)
    basis = transform[:3, :3] / np.linalg.norm(transform[:3, :3], axis=0)
    emitter_basis = basis
    if not mesh:
        quat = _emission_quat(emitter.get("emissionVector", [0, 0, 1]))
        if quat is not None:
            rotation = compose_static(None, {'tc.localRotation': quat})
            if rotation is not None:
                emitter_basis = basis @ rotation[:3, :3]
    matrix = np.eye(4)
    matrix[:3, 3] = origin
    rows = []
    for index, (birth, local, life) in enumerate(births(layer, duration, rng, mesh)):
        tint = color(rng.random()) * rgba
        scale = size(local) + size_variation(local) * rng.random()
        center, speed = np.zeros(3), np.zeros(3)
        if not mesh:
            center, speed = rectangle_birth(emitter, emitter_basis, index + pick_offset)
            speed *= velocity(local) + velocity_variation(local) * rng.random()
            scale[2] = 1
        keys = []
        for frame in range(math.ceil(life / STEP) + 1):
            phase = min(1., frame * STEP / life)
            if frame:
                center += speed * velocity_life(phase) * STEP
            pose = [*center, 0, 0, 0, *(scale * size_life(phase))]
            keys.append([round(float(v), 7) for v in pose])
        atlas = {"flowTexture": flow, "flowFrames": flow_frames, "flowOffset": flow_offset(local)
                 + flow_variation(local) * rng.random(), "step": STEP,
                 "keys": material_track(layer, local, life, span, rng, mesh=mesh, has_mask=mask is not None)}
        if mask is not None:
            atlas.update(maskTexture=mask, maskFrames=mask_frames)
        rows.append({"matrix": matrix.T.ravel().tolist(), "sortOrigin": origin.tolist(), "blend": "alpha",
                     "color": tint[:3].tolist(), "alphaRamp": [[0., float(tint[3]), 0., 0.]],
                     "alphaSteps": 0, "alphaSegments": {
                         "hold": alpha["hold"],
                         "keys": [[t, y * tint[3], left * tint[3], right * tint[3]]
                                  for t, y, left, right in alpha["keys"]],
                     }, "single": True, "rate": 1.,
                     "life": life, "start": birth, "end": birth + life, "duration": duration, "offset": offset,
                     "doubleSided": not mesh, "ignoreWorldScale": True,
                     "frames": [r[:4] for r in base_frames], "loopFrames": True, "nativeAtlas": atlas,
                     "motion": {"step": STEP, "keys": keys, "facing": basis.T.ravel().tolist() if mesh else None}})
    return rows

