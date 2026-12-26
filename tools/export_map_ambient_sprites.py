"""Export supported scene-add particle sprites from DAVA scene data."""

from __future__ import annotations

import io
import math
from pathlib import Path, PurePosixPath
import struct

from PIL import Image

from wotb_sc2 import decode_bytes, decode_dvpl

# DAVA ActionComponent::{eEvent,eType} and ParticleLayer::eParticleOrientation.
SCENE_ADDED = 1
USER_EVENT = 2
PARTICLE_START = 1
PARTICLE_STOP = 4
ORIENTATION = {1: "camera", 2: "x", 4: "y", 8: "z"}
BLENDING = {1: "alpha", 3: "additive"}
# Shipped blending.slh. Keep the original map subset as its own contract.
ATTACHMENT_BLENDING = {**BLENDING, 2: "rgb-add", 5: "multiply",
                       7: "premultiplied", 8: "fuse-add"}
IDENTITY_QUAT = [0.0, 0.0, 0.0, 1.0]


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


# Scene transforms carry float32 round-off (e.g. 0.99999994); treat values
# within this distance of 1 as unit scale. Anything further from 1 remains
# fail-closed because the layer contract does not apply emitter scaling.
UNIT_SCALE_EPSILON = 1e-6


def _is_unit_scale(scale):
    return (isinstance(scale, list) and len(scale) == 3
            and all(_finite(v) and abs(v - 1.0) <= UNIT_SCALE_EPSILON for v in scale))


def _extr(payload: bytes) -> str:
    if payload[:4] != b"RIFF" or payload[8:12] != b"WEBP" or len(payload) < 12:
        raise ValueError("expected packed WebP")
    if struct.unpack_from("<I", payload, 4)[0] + 8 != len(payload):
        raise ValueError("packed WebP length mismatch")
    offset = 12
    while offset + 8 <= len(payload):
        kind, size = struct.unpack_from("<4sI", payload, offset)
        begin = offset + 8
        if begin + size > len(payload):
            raise ValueError("truncated WebP chunk")
        if kind == b"extr":
            return payload[begin:begin + size].decode("utf-8")
        offset = begin + size + (size & 1)
    raise ValueError("packed WebP lacks sprite descriptor")


def _atlas(game_data: Path, sprite_path: str) -> tuple[bytes, list[list[float]]]:
    relative = sprite_path.removeprefix("~res:/")
    stem = PurePosixPath(relative)
    if not relative.startswith("Gfx/Particles/") or ".." in stem.parts or "\\" in relative:
        raise ValueError("unsupported sprite resource path")
    atlas = game_data / f"{relative}.packed.webp.dvpl"
    descriptor = game_data / f"{relative}.txt.dvpl"
    if atlas.is_file():
        payload = decode_dvpl(atlas.read_bytes())
        lines = _extr(payload).splitlines()
        if len(lines) < 4 or lines[:2] != ["1", ""]:
            raise ValueError("unsupported packed sprite header")
    else:
        lines = decode_dvpl(descriptor.read_bytes()).decode("utf-8").splitlines()
        if len(lines) < 4 or lines[0] != "1":
            raise ValueError("expected a single sprite atlas")
        filename = PurePosixPath(lines[1])
        if filename.name != lines[1] or filename.suffix != ".webp":
            raise ValueError("unsupported sprite atlas reference")
        payload = decode_dvpl((descriptor.parent / f"{filename}.dvpl").read_bytes())
    logical_width, logical_height = map(int, lines[2].split())
    count = int(lines[3])
    if logical_width <= 0 or logical_height <= 0 or not 1 <= count <= 64 or len(lines) != 4 + count:
        raise ValueError("unsupported sprite dimensions")
    with Image.open(io.BytesIO(payload)) as image:
        width, height = image.size
        frames = []
        for line in lines[4:]:
            fields = line.split()
            if len(fields) != 8:
                raise ValueError("expected sprite frame with trim and atlas index")
            x, y, w, h, trim_x, trim_y, atlas_index = map(int, fields[:7])
            if atlas_index != 0 or min(x, y, trim_x, trim_y) < 0 or min(w, h) <= 0 \
                    or x + w > width or y + h > height \
                    or trim_x + w > logical_width or trim_y + h > logical_height:
                raise ValueError("invalid sprite rectangle")
            frames.append([x / width, y / height, w / width, h / height,
                           trim_x / logical_width, trim_y / logical_height,
                           w / logical_width, h / logical_height])
        png = io.BytesIO()
        image.convert("RGBA").save(png, "PNG")
    return png.getvalue(), frames


def _emitter(index, instance):
    rows = instance.get("emitter.data") or []
    for quality in ("Quality: [HIGH,HIGHEST]", "Default"):
        matching = [row for row in rows if row.get("emitter.quality") == quality]
        if len(matching) > 1:
            return None
        if matching:
            node = index.get(matching[0].get("emitter.id"))
            seen = set()
            while node and node.get("clone"):
                ref = node.get("reference.id")
                if ref in seen:
                    return None
                seen.add(ref)
                node = index.get(ref)
            return node
    return None


def _curve_keys(raw_keys):
    """Axis curves inside sizeOverLife3ds are bare key lists ([[interp, value, t], ...])."""
    if not (isinstance(raw_keys, (list, tuple)) and raw_keys):
        return None
    keys = []
    for key in raw_keys:
        if not (isinstance(key, (list, tuple)) and len(key) in (3, 5)
                and key[0] in (1, 2) and _finite(key[1]) and _finite(key[2])):
            return None
        keys.append([float(key[2]), float(key[1])])
    keys.sort()
    if keys[0][0] < 0.0 or any(next[0] <= prev[0] for prev, next in zip(keys, keys[1:])):
        return None
    return keys


def _curve(line):
    """Client particle curves are PropertyLineKeyframes: linear between [t, value]
    keys, clamped outside the key range (Particles/ParticlePropertyLine.h).
    Over-life curves are normalized to 0..1; velocity curves run in layer seconds."""
    if not (isinstance(line, (list, tuple)) and len(line) == 2 and line[0] == 2):
        return None
    return _curve_keys(line[1])


def _velocity_at(line, t=0.0):
    keys = _curve(line)
    if keys is None:
        return None
    if t <= keys[0][0]:
        return keys[0][1]
    for (key_t, key_v), (next_t, next_v) in zip(keys, keys[1:]):
        if t <= next_t:
            share = 0.0 if next_t == key_t else (t - key_t) / (next_t - key_t)
            return key_v + (next_v - key_v) * share
    return keys[-1][1]


def _value_at(value, t=0.0):
    """Scalar constant or PropertyLine evaluated at layer time t."""
    if _finite(value):
        return float(value)
    return _velocity_at(value, t)


def _wind_force(force):
    """One plain world-aligned wind (ParticleForces.cpp ApplyWind).

    ApplyWind adds direction * dt * windMultiplier * forcePower.x * windScale
    (windScale = 100) to speed each update step while the force window covers
    the layer time. Turbulence is a separate position term; it is supported
    only when its authored power (turbulenceLine) is zero. A noise-driven
    windMultiplier (forceWindFreq) or a custom forcePowerLine needs the noise
    runtime and stays unsupported.
    """
    if not isinstance(force, dict):
        return None
    if force.get("forceType") != "wind" or force.get("forceIsActive") is not True \
            or force.get("isGlobal") is not False or force.get("worldAlign") is not True \
            or force.get("killParticles") is not False \
            or force.get("isVelocityTurbulence") is not False:
        return None
    direction = force.get("forceDirection")
    start, end = force.get("startTime"), force.get("endTime")
    if not (isinstance(direction, (list, tuple)) and len(direction) == 3
            and all(_finite(v) for v in direction)
            and _finite(start) and start == 0 and _finite(end) and end > 0):
        return None
    turbulence = force.get("turbulenceLine", 0.0)
    if not (_finite(turbulence) and turbulence == 0):
        return None
    frequency = force.get("forceWindFreq", force.get("windFrequency", 0.0))
    if not (_finite(frequency) and frequency == 0):
        return None
    if force.get("forcePowerLine") is not None:
        return None
    if _finite(force.get("forcePower")) and force.get("forcePower") not in (1, 1.0):
        return None
    if force.get("forceWindBias") not in (None, 1.0, 1):
        return None
    return {"direction": list(map(float, direction)), "power": 1.0, "scale": 100.0,
            "window": float(end), "step": 1 / 60}


def _winds(forces):
    """Supported force stack: zero or more plain winds (summed by the runtime)."""
    if not forces:
        return []
    if not isinstance(forces, list) or len(forces) > 4:
        return None
    out = []
    for force in forces:
        wind = _wind_force(force)
        if wind is None:
            return None
        out.append(wind)
    return out


def _quat_mul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return [aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx,
            aw * bz + ax * by - ay * bx + az * bw,
            aw * bw - ax * bx - ay * by - az * bz]


def _rotate_offset(offset, quat):
    x, y, z, w = quat
    length_squared = sum(value * value for value in quat)
    if length_squared == 0:
        raise ValueError("Invalid zero-length emitter rotation")
    conjugate = [-x, -y, -z, w]
    rotated = _quat_mul(_quat_mul(quat, [*offset, 0]), conjugate)
    return [value / length_squared for value in rotated[:3]]


def _emission_quat(vector):
    """Quaternion for the client's emitter-space rotation.

    ParticleEffectSystem applies `v * CreateRotation(axis=(y,-x,0), acos(z/|v|))`
    (row-vector matrices), so the column-vector equivalent is the inverse
    rotation. A vector along -Z is the special-case 180-degree X rotation.
    """
    if not (isinstance(vector, (list, tuple)) and len(vector) == 3
            and all(_finite(v) for v in vector)):
        return None
    x, y, z = map(float, vector)
    length = math.hypot(x, y, z)
    if length <= 1e-6:
        return None
    if abs(x) < 1e-6 and abs(y) < 1e-6:
        if z < 0:
            return [1.0, 0.0, 0.0, 0.0]
        return [0.0, 0.0, 0.0, 1.0]
    axis = (y / math.hypot(x, y), -x / math.hypot(x, y), 0.0)
    angle = -math.acos(max(-1.0, min(1.0, z / length)))
    half = angle * 0.5
    sin_half = math.sin(half)
    return [axis[0] * sin_half, axis[1] * sin_half, axis[2] * sin_half, math.cos(half)]


def _is_identity_quat(quat):
    return quat is None or (abs(quat[0]) < 1e-6 and abs(quat[1]) < 1e-6
                            and abs(quat[2]) < 1e-6 and abs(quat[3] - 1.0) < 1e-6)


def _color_curves(value):
    """Layer colorOverLife authored as PropertyLine<Color> [2, rKeys, gKeys, bKeys, aKeys].

    RGB keys are normalized over-life curves; the alpha channel is superseded by
    alphaOverLife whenever that line is present (ParticleRenderObject.cpp).
    """
    if not (isinstance(value, (list, tuple)) and len(value) == 5 and value[0] == 2):
        return None
    out = []
    for raw in value[1:4]:
        keys = _curve_keys(raw)
        if keys is None or len(keys) > 8:
            return None
        out.append(keys)
    return out


def _particle_sprite(layer, emitter, *, allow_inherit=False, allow_spin_curve=False,
                     allow_mesh=False, blend_map=None, allow_client_shockwave=False,
                     attachment_curves=False):
    """Rate-based particle layers, evaluated analytically per particle.

    Spawn follows ParticleEffectSystem.cpp PrepareEmitterParameters:
    point / rect (`size` / Van der Corput 3,2,5), circle volume or edges (sqrt
    radius lerp), sphere (u/v sphere picking with optional surface-only radius),
    then the emissionVector rotation (inverse of the client's row-vector
    rotation). Speed uses the emissionRange cone; the one- or two-wind stacks
    add direction * 100 * dt * dt per fixed 60 Hz step (ApplyWind dt doubling).
    Layer color/frame/spin curves are evaluated per particle at over-life.
    Client global-RNG draws become per-particle seeded hashes in the runtime.

    Attachment sets opt into `allow_inherit` (the emitter is mounted on a joint
    of a static attachment scene, so inherit flags cannot move it), and into
    `allow_spin_curve` (the exported runtime renders the constant spin term
    only; the authored spin-over-life curve is dropped with that opt-in).
    """
    types = ("particles", "mesh") if allow_mesh else ("particles",)
    if layer.get("layerType") not in types or layer.get("isSingle") is not False:
        return None
    # DAVA ParticleEmitter::eType: 0 POINT, 1 RECT, 2 ONCIRCLE_VOLUME,
    # 3 ONCIRCLE_EDGES, 4 SPHERE.
    shape = {0: "point", 1: "rect", 2: "disc", 3: "ring", 4: "sphere"}.get(emitter.get("type"))
    shockwave = emitter.get("shockwaveMode")
    if (shape is None or emitter.get("shortEffect") or shockwave not in (0, 1, 2)
            or (shockwave != 0 and not allow_client_shockwave)):
        return None
    if emitter.get("generateOnSurface") and shape != "sphere":
        return None
    if emitter.get("emissionVelocityVector") is not None:
        # A velocity input may also read a runtime property modulator.
        return None
    emission_vector = emitter.get("emissionVector", [0.0, 0.0, 1.0])
    emission = _emission_quat(emission_vector)
    if allow_client_shockwave and emission_vector == [0.0, 0.0, 0.0]:
        # The engine leaves the rotation unchanged and uses zero emission power.
        emission = [0.0, 0.0, 0.0, 1.0]
    if emission is None:
        return None
    radius = inner_radius = 0.0
    surface = False
    if shape in ("disc", "ring", "sphere"):
        radius, inner_radius = emitter.get("radius"), emitter.get("innerRadius")
        if not (_finite(radius) and radius >= 0 and _finite(inner_radius)
                and 0 <= inner_radius <= radius):
            return None
        surface = shape == "sphere" and emitter.get("generateOnSurface") is True
    rect_size = [0.0, 0.0, 0.0]
    if shape == "rect":
        raw_size = emitter.get("size")
        if not (isinstance(raw_size, (list, tuple)) and len(raw_size) == 3
                and all(_finite(v) for v in raw_size)):
            return None
        rect_size = list(map(float, raw_size))
    angle_base = 0.0
    angle_variation = 360.0 if attachment_curves else 2 * math.pi
    if emitter.get("emissionAngle") is not None:
        angle_base = _value_at(emitter.get("emissionAngle"))
        if angle_base is None:
            return None
    if emitter.get("emissionAngleVariation") is not None:
        angle_variation = _value_at(emitter.get("emissionAngleVariation"))
        if angle_variation is None:
            return None
    angle_range = 0.0
    if emitter.get("emissionRange") is not None:
        angle_range = _value_at(emitter.get("emissionRange"))
        if angle_range is None:
            return None
    if not (angle_base >= 0 and angle_variation >= 0 and angle_range >= 0):
        return None
    if any(layer.get(key) for key in (
        "simplifiedForces", "isLooped", "applyGlobalForces", "randomOffsetOnStart",
        "spinOverLife", "sizeOverLifeXY",
        "enableFlow", "enableMask", "enableNoise", "enableAlphaRemap", "enableVertexAnimation",
        "isDisabled", "useFresToAlpha", "usePerspectiveMapping", "useThreePointGradient",
        "useVertexColor", "waterDeformation", "enableUvScale", "enableUvScroll",
        "enableMaskUvScale", "enableMaskUvScroll", "enableFlowAnimation", "enableNoiseScroll",
        "foregroundEffect", "stripeLifetime", "stripeStartSize",
    )):
        return None
    if not allow_inherit and any(layer.get(key) for key in (
        "inheritChangesScale", "inheritChangesRotation",
    )):
        return None
    if layer.get("spinOverLife3d") and not allow_spin_curve:
        return None
    # isLong / scaleVelocityFactor only affect the client's stretched-quad
    # orientation; the runtime renders camera-facing billboards (documented).
    # inheritPosition only moves when the emitter offset is applied (render vs
    # spawn); houses are static, so both agree. Verified ParticleRenderObject.cpp 383.
    if layer.get("inheritPosition") not in (False, True):
        return None
    forces = layer.get("forces")
    if attachment_curves and isinstance(forces, list):
        # Infinite gravity adds down * forcePower.x. A constant zero vector
        # contributes exactly zero and has no collision or position effect.
        forces = [force for force in forces if not (
            force.get("forceIsActive") is False or
            (force.get("forceType") == "grav" and force.get("dragForceInfinityRange") is True
             and force.get("dragForceLine") == [0, 0, 0]))]
    winds = _winds([] if layer.get("_constantForces") else forces)
    if winds is None:
        return None
    size = layer.get("size3d", ())
    size_variation = layer.get("sizeVariation3d") or (0.0, 0.0, 0.0)
    pivot = layer.get("pivotPoint3d") or (0.0, 0.0, 0.0)
    life = layer.get("life")
    life_variation = layer.get("lifeVariation") if layer.get("lifeVariation") is not None else 0.0
    number, number_variation = layer.get("number"), layer.get("numberVariation")
    if number_variation is None:
        number_variation = 0.0
    start = layer.get("startTime") if layer.get("startTime") is not None else 0.0
    end = layer.get("endTime")
    orient, blend = (layer.get(name) for name in ("particleOrientation", "blending"))
    blend_table = dict(BLENDING)
    if blend_map:
        blend_table.update(blend_map)
    speed = _value_at(layer.get("velocity")) if layer.get("velocity") is not None else 0.0
    speed_variation = _value_at(layer.get("velocityVariation")) \
        if layer.get("velocityVariation") is not None else 0.0
    alpha_line = layer.get("alphaOverLife")
    if alpha_line is None:
        alpha_curve = [[0.0, 1.0]]
    elif _finite(alpha_line):
        alpha_curve = [[0.0, float(alpha_line)]]
    else:
        alpha_curve = _curve(alpha_line)
    size_curves = layer.get("sizeOverLife3ds")
    active = layer.get("activeLODS")
    frame_fps = (layer.get("frameOverLifeFPS", 0.0)
                 if layer.get("frameOverLifeEnabled") else 0.0)
    anim_speed = _curve(layer.get("animSpeedOverLife")) if layer.get("animSpeedOverLife") else None
    velocity_curve = _curve(layer.get("velocityOverLife")) if layer.get("velocityOverLife") else None
    packed = layer.get("colorOverLife")
    color_curves = None
    if isinstance(packed, int):
        color = [((packed >> shift) & 255) / 255 for shift in (24, 16, 8)]
        alpha = (packed & 255) / 255 if alpha_line is None else 1.0
    elif packed is None:
        color, alpha = [1.0, 1.0, 1.0], 1.0
    else:
        color_curves = _color_curves(packed)
        if color_curves is None:
            return None
        color, alpha = [1.0, 1.0, 1.0], 1.0
    if not (len(size) == len(size_variation) == len(pivot) == 3
            and all(_finite(v) for v in (*size, *size_variation, *pivot))
            and all(v >= 0 for v in (*size, *size_variation)) and not any(pivot)
            and _finite(life) and life > 0 and _finite(life_variation) and life_variation >= 0
            and _finite(number) and number > 0 and _finite(number_variation) and number_variation >= 0
            and _finite(start) and start >= 0 and _finite(end) and end > start
            and (orient == 1 or (attachment_curves and isinstance(orient, int) and 1 <= orient <= 15))
            and blend in blend_table
            and speed is not None and speed_variation is not None
            and speed >= 0 and speed_variation >= 0
            and alpha_curve is not None and len(alpha_curve) <= 8
            and all(0 <= v <= 1 for _, v in alpha_curve)
            and (size_curves is None or (isinstance(size_curves, (list, tuple))
                and len(size_curves) == 4 and size_curves[0] == 2))
            and isinstance(active, list) and len(active) == 4 and all(type(v) is bool for v in active)
            and (anim_speed is None or len(anim_speed) <= 8)
            and (velocity_curve is None or len(velocity_curve) <= 8)
            and _finite(frame_fps) and frame_fps >= 0):
        return None
    if size_curves is None:
        xy_curves = [[[0.0, 1.0]], [[0.0, 1.0]]]
    else:
        xy_curves = [_curve_keys(size_curves[1]), _curve_keys(size_curves[2])]
        if (any(curve is None or len(curve) > 8 for curve in xy_curves)
                or (xy_curves[0] != xy_curves[1] and not attachment_curves)):
            # Camera-facing quads need matching x/y size curves (ParticleRenderObject
            # scales left/right/top/bot with currSize.x/.y of the same curve family).
            return None
    angle = layer.get("angle3d") or (0.0, 0.0, 0.0)
    angle_variation3d = layer.get("angleVariation3d") or (0.0, 0.0, 0.0)
    spin = layer.get("spin3d") or (0.0, 0.0, 0.0)
    spin_variation = layer.get("spinVariation3d") or (0.0, 0.0, 0.0)
    if not (len(angle) == len(angle_variation3d) == len(spin) == len(spin_variation) == 3
            and all(_finite(v) for v in (*angle, *angle_variation3d, *spin, *spin_variation))
            and not any(angle[:2]) and not any(angle_variation3d[:2])
            and not any(spin[:2]) and not any(spin_variation[:2])):
        return None
    # Client render reads -angle (clockwise positive, ParticleRenderObject.cpp 324)
    # and advances angle += spin * dt; store radians, flip sign to keep the
    # shader rotation counter-clockwise like three.js.
    result = {
        "shape": shape,
        "count": number, "countVariation": number_variation,
        "life": life, "lifeVariation": life_variation,
        "radius": radius, "innerRadius": inner_radius,
        "angleBase": math.radians(angle_base), "angleVariation": math.radians(angle_variation),
        "range": math.radians(angle_range) * 0.5,
        "speed": speed, "speedVariation": speed_variation,
        "size": size[:2], "sizeVariation": size_variation[:2],
        "rotation": math.radians(angle[2]), "rotationVariation": math.radians(angle_variation3d[2]),
        "spin": -math.radians(spin[2]), "spinVariation": -math.radians(spin_variation[2]),
        "randomSpinDirection": layer.get("randomSpinDirection") is True,
        "blend": blend_table[blend],
        "color": color, "alpha": alpha,
        "alphaOverLife": alpha_curve,
        "sizeOverLife": xy_curves[0],
        "emissionBasis": emission,
    }
    if shape == "rect":
        result["rectSize"] = rect_size
    if shape == "sphere":
        result["sphereSurface"] = surface
    if attachment_curves:
        result["sizeOverLifeY"] = xy_curves[1]
        spin_line = layer.get("spinOverLife3ds", layer.get("spinOverLife3d"))
        if spin_line is not None:
            if (isinstance(spin_line, list) and len(spin_line) == 4 and spin_line[0] == 2
                    and all(key[0] == 1 and len(key) == 3 for key in spin_line[3])):
                spin_curve = _curve_keys(spin_line[3])
            elif isinstance(spin_line, list) and len(spin_line) == 3 and all(_finite(v) for v in spin_line):
                spin_curve = [[0, spin_line[2]]]
            else:
                spin_curve = None
            if spin_curve is None and layer.get("_spinSegments"):
                spin_curve = [[0, 1]]
            if spin_curve is None or len(spin_curve) > 8:
                return None
            result["spinOverLife"] = spin_curve
    if (shape in ("disc", "ring") and shockwave != 0) or (shape == "sphere" and shockwave == 1):
        result["velocityDirection"] = "radial"
    if shape == "sphere" and shockwave == 2:
        result["velocityDirection"] = "horizontal"
    if allow_client_shockwave:
        power = math.hypot(*emission_vector)
        result["speed"] *= power
        result["speedVariation"] *= power
    if len(winds) == 1:
        result["wind"] = winds[0]
    elif len(winds) > 1:
        result["winds"] = winds
    if color_curves is not None:
        result["colorOverLife"] = color_curves
    if frame_fps > 0 or layer.get("randomFrameOnStart") is True:
        result["frameFPS"] = frame_fps
        result["loopFrames"] = layer.get("loopSpriteAnimation") is not False
        result["blendFrames"] = layer.get("enableFrameBlend") is True
        result["randomFrameOnStart"] = layer.get("randomFrameOnStart") is True
    if anim_speed is not None:
        result["animSpeedOverLife"] = anim_speed
    if velocity_curve is not None:
        result["velocityOverLife"] = velocity_curve
    return result


def _soft_depth_slope(layer: dict) -> float | None:
    if layer.get("softParticles") is not True:
        return None
    slope = layer.get("depthDifferenceSlope", 2.0)
    if not _finite(slope) or slope <= 0:
        raise ValueError("Invalid soft-particle depthDifferenceSlope")
    return float(slope)


def _linear_sprite_curves(layer):
    alpha_line = layer.get("alphaOverLife")
    color_line = layer.get("colorOverLife")
    if not (isinstance(alpha_line, list) and len(alpha_line) == 2 and alpha_line[0] == 2
            and isinstance(color_line, list) and len(color_line) == 5 and color_line[0] == 2):
        return None
    # Encoding 1 stores linear keys. Other encodings need their own evaluator.
    if not all(isinstance(keys, list) and keys and all(
        isinstance(key, list) and len(key) == 3 and key[0] == 1 for key in keys
    ) for keys in [alpha_line[1], *color_line[1:]]):
        return None
    alpha = _curve(alpha_line)
    color = _color_curves(color_line)
    if alpha is None or color is None or len(alpha) > 16:
        return None
    if any(not 0 <= time <= 1 or not 0 <= value <= 1 for time, value in alpha):
        return None
    if any(not 0 <= time <= 1 for curve in color for time, _ in curve):
        return None
    times = sorted({time for curve in color for time, _ in curve})
    color_ramp = [[time, *(_velocity_at([2, keys], time) for keys in color_line[1:4])]
                  for time in times]
    # The author's alpha-over-life replaces the packed color alpha.
    return {"alpha": alpha, "colorRamp": color_ramp, "color": [1, 1, 1], "nativeLife": True}


def _fixed_sprite(layer, emitter, *, allow_inherit=False, allow_mesh=False,
                  blend_map=None, orientation_camera=False, allow_soft=False):
    types = ("particles", "mesh") if allow_mesh else ("particles",)
    if layer.get("layerType") not in types or layer.get("isSingle") is not True:
        return None
    if emitter.get("type") != 0 or emitter.get("generateOnSurface") or emitter.get("shortEffect"):
        return None
    if any(layer.get(key) for key in (
        "forces", "simplifiedForces", "isLooped", "inheritPosition", "applyGlobalForces",
        "randomFrameOnStart", "randomOffsetOnStart",
        "velocity", "velocityVariation", "angle", "angleVariation", "spin", "spinVariation",
        "lifeVariation", "sizeVariation3d", "sizeOverLife3d", "sizeOverLifeXY",
        "animSpeedOverLife", "enableFlow", "enableMask", "enableNoise",
        "enableAlphaRemap", "enableVertexAnimation", "isLong", "isDisabled",
    )):
        return None
    if not allow_inherit and any(layer.get(key) for key in (
        "inheritChangesScale", "inheritChangesRotation",
    )):
        return None
    if layer.get("softParticles") and not allow_soft:
        return None
    for key in ("spin3d", "spinVariation3d"):
        if any(layer.get(key, ())):
            return None
    size = layer.get("size3d", ())
    pivot = layer.get("pivotPoint3d", [0, 0, 0])
    life, start, end = (layer.get(name) for name in ("life", "startTime", "endTime"))
    fps = layer.get("frameOverLifeFPS") if layer.get("frameOverLifeEnabled") else 0
    orient, blend = (layer.get(name) for name in ("particleOrientation", "blending"))
    blend_table = dict(BLENDING)
    if blend_map:
        blend_table.update(blend_map)
    if orientation_camera and orient not in ORIENTATION:
        orient = 0
    active = layer.get("activeLODS")
    alpha = layer.get("alphaOverLife", 1)
    packed = layer.get("colorOverLife", 0xFFFFFFFF)
    curved = _linear_sprite_curves(layer) if isinstance(alpha, list) else None
    scalar = (_finite(alpha) and 0 <= alpha <= 1
              and isinstance(packed, int) and 0 <= packed <= 0xFFFFFFFF)
    if not (len(size) == len(pivot) == 3 and all(_finite(v) for v in (*size, *pivot))
            and min(size[:2]) > 0 and orient in ORIENTATION and blend in blend_table
            and all(_finite(v) for v in (life, start, end, fps))
            and life > 0 and 0 <= start < end and fps >= 0
            and (scalar or curved is not None)
            and isinstance(active, list) and len(active) == 4 and all(type(v) is bool for v in active)):
        return None
    return {
        "size": size[:2], "pivot": pivot[:2], "axes": ORIENTATION[orient],
        "blend": blend_table[blend], "life": life, "start": start, "end": end, "fps": fps,
        "loopFrames": bool(layer.get("loopSpriteAnimation")),
        "blendFrames": bool(layer.get("enableFrameBlend")),
        **(curved if curved is not None else {
            "color": [((packed >> shift) & 255) / 255 for shift in (24, 16, 8)],
            "alpha": alpha * ((packed & 255) / 255),
        }),
    }


def _is_battle_start(action):
    return action.get("act.event") == USER_EVENT and action.get("act.userEventId") == "onBattleStart"


def _first_battle_particle_start(actions, external_targets, name):
    """Use one deterministic, uninterrupted start in the first battle epoch."""
    if name in external_targets:
        return None
    controls = [action for action in actions if action.get("act.type") in (PARTICLE_START, PARTICLE_STOP)]
    starts = [action for action in controls if _is_battle_start(action)
              and action.get("act.type") == PARTICLE_START
              and action.get("act.stateActivated") == -1]
    if len(starts) != 1:
        return None
    for action in controls:
        if action is starts[0]:
            continue
        if not (action.get("act.event") == USER_EVENT
                and action.get("act.userEventId") == "onBattleRestart"):
            return None
    return starts[0]


def _particle_gravity(layer):
    forces = [force for force in layer.get("forces") or () if force.get("forceIsActive") is not False]
    if len(forces) != 1:
        return None
    force = forces[0]
    line = force.get("dragForceLine")
    if (force.get("forceType") != "grav" or force.get("worldAlign") is not True
            or force.get("isGlobal") is not False or force.get("dragForceInfinityRange") is not True
            or force.get("killParticles") or force.get("dragForceTimingType") != "ovr_prt"
            or not isinstance(line, list) or len(line) != 4 or line[0] != 2
            or not isinstance(line[1], list) or not all(isinstance(key, list) and len(key) == 3
                                                        and key[0] == 1 for key in line[1])):
        return None
    keys = _curve_keys(line[1])
    life = layer.get("life")
    variation = layer.get("lifeVariation") or 0
    if (not keys or len(keys) > 8 or keys[-1][0] > 1
            or not _finite(life) or not _finite(variation) or life + variation > 6):
        return None
    return keys


def _frequency_winds(layer):
    """Authored world-space wind: constant line plus optional constant turbulence.

    The runtime evaluates `bias + noise(age, frequency)` for the wind gain and
    `turbulence × noise(age, turbulenceFrequency)` as a position/velocity term
    (ParticleForces.cpp ApplyWind, mirrored by the attachment stripe runtime).
    Curves on `turbulenceLine` still need a per-wind curve slot and stay unsupported.
    """
    forces = [force for force in layer.get("forces") or ()
              if force.get("forceIsActive") is not False and force.get("forceType") == "wind"]
    life, variation = layer.get("life"), layer.get("lifeVariation") or 0
    if (not 1 <= len(forces) <= 4 or not _finite(life) or not _finite(variation)
            or not 0 < life + variation <= 6):
        return None
    winds = []
    for force in forces:
        power = force.get("dragForceLine")
        direction = force.get("forceDirection")
        start, end = force.get("startTime"), force.get("endTime")
        frequency, bias = force.get("forceWindFreq"), force.get("forceWindBias", 1)
        turbulence = force.get("turbulenceLine", 0.0)
        turbulence_frequency = force.get("windTurbulenceFrequency", 0.0)
        backward = force.get("backwardTurbulenceProbability", 0)
        if (force.get("forceType") != "wind" or force.get("forceIsActive") is not True
                or force.get("worldAlign") is not True or force.get("isGlobal") is not False
                or force.get("dragForceInfinityRange") is not True or force.get("killParticles") is not False
                or force.get("forcePowerLine") is not None
                or not isinstance(power, list) or len(power) != 3 or not all(map(_finite, power))
                or not isinstance(direction, list) or len(direction) != 3 or not all(map(_finite, direction))
                or not all(map(_finite, (start, end, frequency, bias))) or not 0 <= start < end
                or not all(map(_finite, (turbulence, turbulence_frequency)))
                or not 0 <= turbulence <= 100 or turbulence_frequency < 0
                or type(backward) is not int or not 0 <= backward <= 100
                or (frequency <= 0 and turbulence <= 0)):
            return None
        row = {"window": [start, end], "direction": direction, "power": power[0],
               "frequency": frequency, "bias": bias}
        if turbulence > 0:
            row.update(turbulence=turbulence, turbulenceFrequency=turbulence_frequency,
                       backward=backward, velocityTurbulence=force.get("isVelocityTurbulence") is True)
        winds.append(row)
    return winds


def _birth_tint(raw):
    if isinstance(raw, int):
        return [[[0, ((raw >> shift) & 255) / 255]] for shift in (24, 16, 8, 0)]
    if not isinstance(raw, list) or len(raw) != 5 or raw[0] != 2:
        return None
    curves = []
    for axis in raw[1:]:
        if not isinstance(axis, list) or not all(
                isinstance(key, list) and len(key) == 3 and key[0] == 1 for key in axis):
            return None
        keys = _curve_keys(axis)
        if not keys or len(keys) > 8 or keys[-1][0] > 1 or any(not 0 <= v <= 1 for _, v in keys):
            return None
        curves.append(keys)
    return curves


def _number_average(layer):
    """Collapse an authored rate curve to the scalar rate the shader exposes.

    `number` is a particles-per-second rate evaluated at layer time
    (ParticleEffectSystem.cpp :692). A keyframe line (ParticlePropertyLine.h
    PropertyLineKeyframes) interpolates linearly between keys, so the exact
    steady-state density is the curve's time average; keys carrying the extra
    tangent pair still interpolate linearly in the engine.
    """
    number = layer.get("number")
    if _finite(number):
        return layer
    if not (isinstance(number, list) and len(number) == 2 and number[0] == 2):
        return layer
    keys = []
    for key in number[1]:
        if (isinstance(key, (list, tuple)) and len(key) in (3, 5)
                and key[0] in (1, 2) and _finite(key[1]) and _finite(key[2])):
            keys.append([float(key[2]), float(key[1])])
    keys.sort()
    if len(keys) < 2 or keys[-1][0] <= keys[0][0]:
        return layer
    area = 0.0
    for (ta, va), (tb, vb) in zip(keys, keys[1:]):
        area += (tb - ta) * (va + vb) * 0.5
    average = area / (keys[-1][0] - keys[0][0])
    if not _finite(average) or average <= 0:
        return layer
    return {**layer, "number": average}


def _gravity_simple_force(layer):
    """World gravity curves as the runtime's shared simpleForce payload.

    Native gravity ignores the authored vector direction: acceleration is
    `down * value.x` with down = world (0, 0, -1) (ParticleForces.cpp
    ApplyGravity :111-114), so it maps to the DAVA-space Z axis only.
    `ovr_prt` evaluates the line at particle over-life, exactly the scalar
    `simpleForce.overLife` multiplier; `ovr_layer` evaluates it at normalized
    layer time, which maps onto the axis curve in seconds. Drag is velocity
    damping (`velocity *= 1 - strength`, ApplyDragForce :91-96), not an
    acceleration, so it is never folded into this payload.
    """
    forces = [force for force in layer.get("forces") or ()
              if force.get("forceIsActive") is not False]
    if not forces or any(force.get("forceType") != "grav" for force in forces):
        return None
    timing = {force.get("dragForceTimingType") for force in forces}
    if len(timing) != 1:
        return None
    timing = timing.pop()
    if timing not in ("ovr_prt", "ovr_layer"):
        return None
    if any(force.get("isGlobal") or not force.get("worldAlign")
           or not force.get("dragForceInfinityRange") or force.get("killParticles")
           for force in forces):
        return None
    curves = []
    for force in forces:
        line = force.get("dragForceLine")
        if not (isinstance(line, list) and len(line) == 4 and line[0] == 2):
            return None
        curve = _curve_keys(line[1])
        if curve is None or len(curve) > 8 or curve[-1][0] > 1:
            return None
        curves.append(curve)
    times = sorted({time for curve in curves for time, _ in curve})
    if len(times) > 8:
        return None
    if timing == "ovr_layer":
        start, end = layer.get("startTime"), layer.get("endTime")
        if not (_finite(start) and _finite(end) and 0 <= start < end):
            return None
        length = end - start
        times = sorted({max(0.0, (time - start / length) * length) for time in times})
        if len(times) < 1 or any(next <= prev for prev, next in zip(times, times[1:])):
            return None

    def evaluate(curve, at):
        for (ta, va), (tb, vb) in zip(curve, curve[1:]):
            if at <= tb:
                return va + (vb - va) * (at - ta) / (tb - ta) if tb > ta else vb
        return curve[-1][1]

    total = [sum(evaluate(curve, time) for curve in curves) for time in times]
    if not all(_finite(value) for value in total):
        return None
    if timing == "ovr_prt":
        return {
            "axes": [[[0.0, 0.0]], [[0.0, 0.0]], [[0.0, -1.0]]],
            "world": True,
            "overLife": [[time, value] for time, value in zip(times, total)],
        }
    return {
        "axes": [[[0.0, 0.0]], [[0.0, 0.0]],
                 [[time, -value] for time, value in zip(times, total)]],
        "world": True,
    }


def _simplified_simple_force(layer):
    """Map the client's simplified-force contract to the shared over-life force.

    SimplifiedForce evaluates its constant 3-component `force` at the current
    layer time and multiplies it by the optional `forceOverLife` scalar curve
    evaluated at particle over-life (ParticleEffectSystem.cpp 563-572 and
    786/979). A constant force vector with an over-life multiplier is exactly
    the runtime `simpleForce` contract (three axes + overLife). Layer-time force
    curves and multiple simultaneous simplified forces need a different
    uniform and are left fail-closed here.
    """
    active = [force for force in layer.get("simplifiedForces") or ()
              if force.get("forceIsActive", True) is not False]
    if len(active) != 1:
        return None
    force = active[0]
    raw = force.get("force")
    if not (isinstance(raw, list) and len(raw) == 3 and all(_finite(value) for value in raw)):
        return None
    multiplier = None
    over_life = force.get("forceOverLife")
    if over_life is not None:
        if not (isinstance(over_life, list) and len(over_life) == 2 and over_life[0] == 2):
            return None
        multiplier = _curve_keys(over_life[1])
        if multiplier is None or len(multiplier) > 8 \
                or any(time < 0 or time > 1 for time, _ in multiplier):
            return None
    result = {
        "axes": [[[0.0, float(value)]] for value in raw],
        "world": force.get("worldAlign") is True,
    }
    if multiplier is not None:
        result["overLife"] = multiplier
    return result


def _battle_one_shot_layer(layer, emitter, duration, *, simulate_single=False, replenish_single=False):
    # Import only on the map path. Attachment normalization imports the core
    # particle decoder above and also owns the fully decoded curve/force types.
    from export_attachment_particles import (
        _alpha_segments, _fuse_blend_edges, _rate_sprite_layer, _sprite_entry,
    )

    # `shortEffect` only scales the emitter clock for performance and bypasses
    # LOD visibility (dava.engine ParticleEffectSystem.cpp 0x1a6..0x1b3); it is
    # not a different particle contract.
    emitter = {**emitter, "shortEffect": False}
    start, end = layer.get("startTime"), layer.get("endTime")
    if not (_finite(start) and _finite(end) and 0 <= start < end <= duration):
        return None, False
    if layer.get("isLooped"):
        return None, False
    try:
        fuse_edges = _fuse_blend_edges(layer)
    except ValueError:
        return None, False
    single = layer.get("isSingle") is True
    if single and simulate_single:
        life = layer.get("life")
        replenishes = replenish_single and not layer.get("lifeVariation")
        # A one-shot single particle may outlive the emission window; the
        # client stops spawning but keeps the live particle until its life ends.
        if not _finite(life) or life <= 0:
            return None, False
        # TYPE_SINGLE_PARTICLE emits on the first eligible update and cannot
        # replenish before this emission window ends.
        layer = {**layer, "isSingle": False, "number": 1.0, "numberVariation": 0.0}
        velocity = emitter.get("emissionVelocityVector")
        if (emitter.get("type") == 0 and emitter.get("shockwaveMode") == 0
                and layer.get("particleOrientation") == 1 and _emission_quat(velocity) is not None):
            # Rotating a point spawn does not move it. Its independent
            # velocity remains the authored input, even with a position modulator.
            emitter = {**emitter, "emissionVector": velocity, "emissionVelocityVector": None}
    elif single:
        if layer.get("isLong") or any(layer.get(key) not in (None, [0, 0, 0], (0, 0, 0))
                                      for key in ("angleVariation3d", "spin3d", "spinVariation3d")):
            return None, False
        fixed = _sprite_entry(layer, emitter, [0, 0, 0], None, 0, [], duration, 0, native_life=True)
        if fixed is None or fixed.get("randomFrameOnStart"):
            return None, False
        fixed.pop("position")
        fixed.pop("texture")
        fixed.pop("frames")
        fixed["playOnce"] = True
        if fuse_edges is not None:
            fixed["fuseBlendEdges"] = fuse_edges
        return fixed, False
    alpha_segments = _alpha_segments(layer.get("alphaOverLife"))
    if layer.get("isLong") is True and layer.get("particleOrientation") == 0:
        # ParticleRenderObject.cpp replaces a long particle's facing basis with
        # velocity × camera; the orientation bitmask does not select that basis.
        # A zero mask therefore still means one stretched quad, not "no basis".
        layer = {**layer, "particleOrientation": 1}
    layer = _number_average(layer)
    rate = _rate_sprite_layer(layer)
    life_value, variation_value = layer.get("life"), layer.get("lifeVariation")
    life_total = ((life_value if _finite(life_value) else 0.0)
                  + (variation_value if _finite(variation_value) else 0.0))
    force_life = 30 if single else 8
    gravity = _particle_gravity(layer)
    frequency_winds = _frequency_winds(layer)
    if life_total > 6:
        # The shared force/wind racks are bounded to a six-second particle
        # life; longer smoke layers keep velocity/size/alpha without them.
        gravity = None
        frequency_winds = None
    if rate.get("simplifiedForces") and life_total <= force_life:
        simple = _simplified_simple_force(rate)
        if simple is not None:
            rate["_simpleForce"] = simple
        rate["simplifiedForces"] = []
    if (not rate.get("_simpleForce") and gravity is None and not rate.get("_constantForces")
            and rate.get("forces") and life_total <= force_life):
        simple = _gravity_simple_force(layer)
        if simple is not None:
            rate["_simpleForce"] = simple
            rate["forces"] = [force for force in rate["forces"]
                              if force.get("forceType") != "grav"]
    # The shared shader bounds force integration by particle life; very long
    # smoke/leaf layers keep their velocity/size/alpha curves but drop the
    # buoyancy/drag/wind term instead of spending thousands of steps per vertex.
    if life_total > force_life:
        rate["simplifiedForces"] = []
        rate["forces"] = []
    elif rate.get("simplifiedForces"):
        rate["simplifiedForces"] = []
    elif rate.get("forces"):
        # Only winds are read from the force list by _particle_sprite; drag and
        # gravity are either represented by _constantForces/_simpleForce or are
        # unsupported and dropped instead of being mistaken for winds.
        rate["forces"] = [force for force in rate["forces"]
                          if force.get("forceType") == "wind"]
    pivot = layer.get("pivotPoint3d") or [0, 0, 0]
    if (not isinstance(pivot, (list, tuple)) or len(pivot) != 3
            or not all(_finite(value) for value in pivot) or pivot[2] != 0):
        return None, False
    rate["pivotPoint3d"] = [0, 0, 0]
    if frequency_winds is not None:
        # Drag/gravity curves have no runtime payload yet: keep the exact wind
        # and drop those terms instead of misreading them as acceleration.
        # Other force types stay fail-closed because dropping them would hide
        # an unmodelled positional effect.
        remaining = [force for force in layer.get("forces") or ()
                     if force.get("forceIsActive") is not False and force.get("forceType") != "wind"]
        unsupported = [force for force in remaining if force.get("forceType") not in ("drag", "grav")]
        if unsupported and not (rate.get("_constantForces") or rate.get("_simpleForce")):
            return None, False
    if gravity is not None or frequency_winds is not None:
        rate["forces"] = []
    if alpha_segments is not None:
        rate["alphaOverLife"] = None
    sprite = _particle_sprite(rate, emitter, allow_inherit=True, allow_spin_curve=True,
                             blend_map=ATTACHMENT_BLENDING, allow_client_shockwave=True,
                             attachment_curves=True)
    if sprite is None:
        return None, False
    if "velocityOverLife" in sprite:
        # Bezier/float undershoot can dip a speed multiplier below zero; the
        # runtime curve contract is nonnegative (the native particle advances
        # along its motion vector and never reverses).
        sprite["velocityOverLife"] = [[time, max(0.0, value)]
                                      for time, value in sprite["velocityOverLife"]]
    if alpha_segments is not None:
        sprite["alphaSegments"] = alpha_segments
        sprite["alpha"] = 1.0
    if any(pivot[:2]):
        sprite["pivot"] = pivot[:2]
    if gravity is not None:
        sprite["particleGravity"] = gravity
    if frequency_winds is not None:
        sprite["frequencyWinds"] = frequency_winds
    if layer.get("colorRandom") is not None and layer.get("colorOverLife") is None:
        tint = _birth_tint(layer["colorRandom"])
        if tint is None:
            return None, False
        if layer.get("alphaOverLife") is not None:
            tint[3] = [[0, 1]]
        sprite["birthTint"] = tint
    orientation = layer.get("particleOrientation", 1)
    if orientation != 1:
        sprite["orientation"] = orientation
    for source, output in (("_constantForces", "constantForces"), ("_simpleForce", "simpleForce"),
                           ("_fresnel", "fresnel"), ("_sizeXSegments", "sizeXSegments"),
                           ("_sizeYSegments", "sizeYSegments"), ("_spinSegments", "spinSegments")):
        if source in rate:
            sprite[output] = rate[source]
    if layer.get("isLong"):
        stretch = [layer.get("scaleVelocityBase"), layer.get("scaleVelocityFactor")]
        if not all(_finite(value) for value in stretch):
            return None, False
        # The vertex shader integrates the stretched quad along the same
        # force/wind result it already applies to the center; keeping the
        # authored stretch together with those forces is the native behavior
        # (ParticleRenderObject.cpp 0x1d3).
        sprite["stretchVelocity"] = stretch
    if fuse_edges is not None:
        sprite["fuseBlendEdges"] = fuse_edges
    sprite.update(mapSingleCycle=True, birthWindow=[start, end])
    if single:
        sprite["singleParticle"] = True
        if replenishes and life < end - start:
            sprite["singleReplenish"] = True
    return sprite, True


def _rate_loop(layer, duration, *, clear_on_restart=False):
    """Return the local emission clock. Only a cleared group can truncate a longer loop."""
    if layer.get("isLooped") is not True or layer.get("isSingle") is not False:
        return None
    finish = layer.get("loopEndTime")
    gap = layer.get("deltaTime")
    gap_variation = layer.get("deltaVariation")
    active_variation = layer.get("loopVariation")
    start, end = layer.get("startTime"), layer.get("endTime")
    if (not all(_finite(v) and v >= 0 for v in (start, end, finish, gap, gap_variation, active_variation))
            or not start < end <= duration <= 1024 or finish <= start
            or (finish > duration and not clear_on_restart)):
        return None
    return {"finish": min(finish, duration), "gap": gap, "gapVariation": gap_variation,
            "activeVariation": active_variation}


def _scene_loop_layer(layer, emitter, duration):
    """A scene effect clears its groups each time the complete effect restarts."""
    loop = _rate_loop(layer, duration)
    if loop is None:
        return None
    sprite, rate = _battle_one_shot_layer({**layer, "isLooped": False}, emitter, duration)
    if not rate:
        return None
    # `layerLoop` reuses the one-shot particle payload per loop. Forces and
    # over-life curves, pivot and velocity-aligned facing stay valid. Birth
    # tint still requires the native one-shot birth sequence.
    sprite.pop("mapSingleCycle")
    sprite.pop("birthTint", None)
    sprite["layerLoop"] = loop
    return sprite


def _rate_window(entry, layer, repeats, segmented, *, clear=False):
    """A short emission period can be independent of a long effect or particle life."""
    if repeats is None and not segmented and (layer.get("isLooped") is not False or "endTime" not in layer):
        return
    start = layer.get("startTime", 0.)
    finish = layer.get("endTime", entry["duration"])
    if not _finite(start) or not _finite(finish):
        return
    end = min(finish, entry["duration"])
    life = entry["life"] + entry["lifeVariation"]
    if repeats is not None:
        entry["repeatCount"] = repeats
    elif not segmented:
        # An indefinitely repeating effect can still have a non-looping
        # layer. Reuse its slots only if they expire before their next birth.
        if (entry.get("countVariation")
                or not 0 <= start < end < entry["duration"] or life > entry["duration"]
                or (end - start) * entry["count"] < 1):
            return
    if 0 < end - start <= life:
        entry["spawnWindow"] = [float(start), float(end)]
        if repeats is None and clear is True:
            entry["clearOnRestart"] = True
    elif repeats is not None and end > start:
        entry["birthWindow"] = [float(start), float(end)]


def _scene_rate_layer(layer, emitter, duration, *, looping):
    """Scene-start layer as an authored finite burst or a steady rate.

    A finite layer window that fits the runtime birth cap keeps the exact
    mapSingleCycle/birthWindow contract. Looping or long-lived scene effects
    become the steady-state rate window: the client has been running the layer
    since scene load, so the analytic rolling window is the same phase state
    without a 10000-second birth span (the consumer caps a finite burst at
    1024 synchronous seconds). Single-particle layers are converted to the
    equivalent one-instance rate (count = 1/life), which keeps one live sprite
    and its authored velocity/curves.
    """
    work = {**layer, "isLooped": False}
    single = work.get("isSingle") is True
    start, end = work.get("startTime"), work.get("endTime")
    finite = (not looping and _finite(start) and _finite(end)
              and 0 <= start < end <= duration and duration <= 1024
              and end - start >= 1.0 / 60.0)
    if finite:
        sprite, particles = _battle_one_shot_layer(
            work, emitter, duration, simulate_single=single, replenish_single=True)
        if sprite is not None:
            return sprite, particles
    work["startTime"] = 0.0
    work["endTime"] = duration
    if single and (work.get("life") or 0) > 30:
        # A single-particle layer may use a battle-long sentinel life (950 s).
        # Recycle it every 30 s so the authored force window stays inside the
        # shader's bounded acceleration integration.
        work["life"] = 30.0
        work["lifeVariation"] = 0.0
    sprite, particles = _battle_one_shot_layer(
        work, emitter, duration, simulate_single=single, replenish_single=True)
    if sprite is None:
        return None, False
    for key in ("mapSingleCycle", "birthWindow", "singleParticle", "singleReplenish", "birthTint"):
        sprite.pop(key, None)
    if single:
        life = sprite.get("life")
        if not _finite(life) or life <= 0:
            return None, False
        sprite["count"] = 1.0 / max(life, 1.0 / 60.0)
        sprite["countVariation"] = 0.0
    if any(sprite.get(key) for key in ("frequencyWinds", "constantForces", "simpleForce")):
        # Steady rows have no birth/loop clock; make the effect cycle explicit
        # so the runtime repeats the authored force/wind windows after the
        # effect restarts (consumer schema `forceCycle`).
        sprite["forceCycle"] = duration
    return sprite, True


def _scene_start_starts(entities, component):
    """Resolve scene-start actions that target a child effect entity by name.

    Authored map scenes frequently put the ActionComponent on the prop and the
    ParticleEffectComponent on a child (e.g. each Lagoon bonfire). The client
    resolves `act.entityName` through the action target path; mirror that and
    fail closed on ambiguous or multiply-controlled targets.
    """
    from attachment_preview_actions import _resolve_targets

    starts = {}
    blocked = set()
    for path, entity in entities:
        for action in (component(entity, "ActionComponent") or {}).values():
            if (not isinstance(action, dict) or action.get("act.event") != SCENE_ADDED
                    or action.get("act.type") != PARTICLE_START):
                continue
            target = action.get("act.entityName")
            if not isinstance(target, str) or target in ("*** Self ***", entity.get("name")):
                continue
            matches = _resolve_targets(entity, target)
            if len(matches) != 1:
                blocked.update(id(match) for match in matches)
                continue
            target_id = id(matches[0])
            delay = action.get("act.delay")
            if (not _finite(delay) or delay < 0 or action.get("act.delayVariation") != 0
                    or action.get("act.stopAfterNRepeats") != -1
                    or action.get("act.stopWhenEmpty") is not False
                    or action.get("act.stateActivated") != -1
                    or action.get("act.switchIndex") != -1
                    or target_id in starts):
                blocked.add(target_id)
                continue
            starts[target_id] = (delay, action)
    return {target: row for target, row in starts.items() if target not in blocked}


def _battle_burst_starts(entities, component, fragment_times):
    from attachment_preview_actions import _resolve_targets

    starts = {}
    blocked = set()
    for path, entity in entities:
        for action in (component(entity, "ActionComponent") or {}).values():
            if not isinstance(action, dict) or action.get("act.type") not in (PARTICLE_START, PARTICLE_STOP):
                continue
            target = action.get("act.entityName")
            if not isinstance(target, str):
                continue
            matches = _resolve_targets(entity, target)
            if not matches and target == entity.get("name"):
                matches = [entity]
            if action.get("act.event") == USER_EVENT and action.get("act.userEventId") == "onBattleRestart":
                continue
            event_time = 0.0 if _is_battle_start(action) else (
                fragment_times.get(path) if action.get("act.event") == 3 else None
            )
            delay = action.get("act.delay")
            if (len(matches) != 1 or event_time is None or not _finite(delay) or delay < 0
                    or action.get("act.type") != PARTICLE_START or action.get("act.delayVariation") != 0
                    or action.get("act.stopAfterNRepeats") != 1 or action.get("act.stopWhenEmpty") is not False
                    or action.get("act.stateActivated") != -1):
                blocked.update(id(match) for match in matches)
                continue
            starts.setdefault(id(matches[0]), set()).add(event_time + delay)
    return {target: sorted(times) for target, times in starts.items() if target not in blocked}


def _destruction_particle_starts(entities, component):
    from attachment_preview_actions import _resolve_targets
    from export_map_motion import collect_motion_wreck_paths

    parents = {wreck.rpartition(".#hierarchy[")[0]: wreck
               for wreck in collect_motion_wreck_paths(entities, component)}
    starts, blocked = {}, set()
    paths = {id(entity): path for path, entity in entities}
    for path, entity in entities:
        wreck = parents.get(path)
        if wreck is None:
            continue
        for action in (component(entity, "ActionComponent") or {}).values():
            if (not isinstance(action, dict) or action.get("act.type") != PARTICLE_START
                    or not isinstance(target := action.get("act.entityName"), str)):
                continue
            matches = _resolve_targets(entity, target)
            if len(matches) != 1 or not paths[id(matches[0])].startswith(wreck + ".#hierarchy["):
                continue
            target_id = id(matches[0])
            delay = action.get("act.delay")
            if (action.get("act.event") != 11 or action.get("act.stateActivated") != 1
                    or action.get("act.delayVariation") != 0 or action.get("act.stopAfterNRepeats") != 1
                    or action.get("act.stopWhenEmpty") is not False or action.get("act.switchIndex") != -1
                    or not _finite(delay) or delay < 0 or target_id in starts):
                blocked.add(target_id)
            else:
                starts[target_id] = (entity["id"], delay)
    return {target: row for target, row in starts.items() if target not in blocked}


def _append_scheduled(sprites, layer, delays):
    for index, delay in enumerate(delays):
        entry = {**layer, "offset": delay}
        if index + 1 < len(delays):
            # The native start action calls Stop(true) before restarting.
            entry["stopAt"] = delays[index + 1]
        sprites.append(entry)


def _map_effect_layers(emitter, one_shot, duration):
    from export_map_nested_particles import nested_rate_layers

    for layer in emitter.get("layers", []):
        if layer.get("layerType") == "superEmitter":
            if one_shot:
                yield from nested_rate_layers(layer, emitter, duration)
        else:
            yield layer, None


def export_scene_ambient_sprites(
    game_data, scene, entities, component_by_type, world_transform, glb, *, variant_label,
    fragment_times=None, mesh_particles=None,
):
    """Emit supported scene-start particle layers with their inherited map variant."""
    emitters = {}
    for node in scene.get("#dataNodes", []):
        if node.get("##name") == "ParticleEmitterNode":
            raw = decode_bytes(node.get("#id"))
            if raw is not None and len(raw) == 8:
                emitters[int.from_bytes(raw, "little")] = node
    atlases = {}
    sprites = []
    entities = list(entities)
    scene_starts = _scene_start_starts(entities, component_by_type)
    burst_starts = _battle_burst_starts(entities, component_by_type, fragment_times or {})
    destruction_starts = _destruction_particle_starts(entities, component_by_type)
    external_targets = set()
    for _, owner in entities:
        for item in (component_by_type(owner, "ActionComponent") or {}).values():
            if (isinstance(item, dict) and item.get("act.type") in (PARTICLE_START, PARTICLE_STOP)
                    and isinstance(target := item.get("act.entityName"), str)
                    and target not in ("*** Self ***", owner.get("name"))):
                # Fail closed if another entity may control this target. DAVA
                # action references use names or an explicit -> path.
                external_targets.add(target.rsplit("->", 1)[-1])
    variants = {}
    for path, entity in entities:
        parent = path.rpartition(".#hierarchy[")[0]
        variant = variant_label(entity) or variants.get(parent)
        if variant is not None:
            variants[path] = variant
        action = component_by_type(entity, "ActionComponent") or {}
        effect = component_by_type(entity, "ParticleEffectComponent")
        lod = component_by_type(entity, "LodComponent")
        destruction = destruction_starts.get(id(entity))
        if not effect or not lod or (entity.get("visibility", 0) & 3 and destruction is None):
            continue
        controls = [item for item in action.values() if isinstance(item, dict)
                    and item.get("act.entityName") in ("*** Self ***", entity.get("name"))]
        own_starts = [item for item in controls if item.get("act.event") == SCENE_ADDED
                      and item.get("act.type") == PARTICLE_START]
        external_start = scene_starts.get(id(entity))
        battle_start = not own_starts and destruction is None and external_start is None
        duration = effect.get("pe.effectDuration")
        if not (_finite(duration) and duration > 0 and effect.get("pe.startFromTime") == 0):
            continue
        effect_repeats = effect.get("pe.repeatsCount")
        delays = burst_starts.get(id(entity))
        external_once = external_start is not None and effect_repeats == 1
        one_shot = ((battle_start and delays is not None) or destruction is not None
                    or external_once) and effect_repeats in (1, 0xFFFFFFFF)
        if destruction is not None:
            if not one_shot or controls or effect.get("pe.clearOnRestart") is not True:
                continue
            delays = [destruction[1]]
        elif external_once:
            # A scene-start action on a one-shot child effect plays exactly one
            # authored effect window; the action delay is its scene-time start.
            delays = [external_start[0]]
        looping = False
        delay_variation = 0.0
        if not one_shot:
            if battle_start:
                start = _first_battle_particle_start(controls, external_targets, entity.get("name"))
                delay = start.get("act.delay") if start is not None else None
                delay_variation = start.get("act.delayVariation") if start is not None else None
                looping = (len(controls) == len(own_starts) == 1
                           and entity.get("name") not in external_targets
                           and start is not None
                           and start.get("act.stateActivated") == -1 and start.get("act.switchIndex") == -1
                           and effect.get("pe.clearOnRestart") is True)
            elif external_start is not None:
                delay, start = external_start
                delay_variation = 0.0
                looping = effect.get("pe.clearOnRestart") is True
            else:
                start = own_starts[0] if len(own_starts) == 1 else None
                delay = start.get("act.delay") if start is not None else None
                delay_variation = start.get("act.delayVariation") if start is not None else None
                looping = (len(controls) == len(own_starts) == 1
                           and entity.get("name") not in external_targets
                           and start is not None
                           and start.get("act.stateActivated") == -1 and start.get("act.switchIndex") == -1
                           and effect.get("pe.clearOnRestart") is True)
            if start is None:
                continue
            if not (_finite(delay) and delay >= 0 and _finite(delay_variation) and delay_variation >= 0
                    and (delay_variation == 0 or (looping and type(entity.get("id")) is int and entity["id"] > 0))
                    and start.get("act.stopWhenEmpty") is False and start.get("act.stopAfterNRepeats") == -1
                    and effect_repeats == 0xFFFFFFFF):
                continue
            delays = [delay]
        transform = world_transform(entity)
        scale = transform["scale"]
        if not _is_unit_scale(scale):
            # GenerateNewParticle applies TransformPerserveLength to the spawn
            # offset and velocity (ParticleEffectSystem.cpp :1264-1265), so the
            # world scale does not scale particle positions or sizes. A uniform
            # positive entity scale is therefore still exact; non-uniform
            # scales would shear the preserved-length direction and stay
            # fail-closed.
            if (len(scale) != 3 or not all(_finite(value) and value > 0 for value in scale)
                    or max(scale) - min(scale) > max(scale) * 1e-6):
                continue
        rotation = transform["rotation"]
        rotated = rotation != IDENTITY_QUAT
        if rotated and not (len(rotation) == 4 and all(_finite(v) for v in rotation)):
            continue
        distances = [(lod.get("lc.loddist") or {}).get(f"distance{i}") for i in range(4)]
        if not all(_finite(value) for value in distances) or sorted(distances) != distances:
            continue
        for instance in effect.get("pe.emitters", []):
            emitter = _emitter(emitters, instance)
            if not emitter or instance.get("emitter.rotation") != IDENTITY_QUAT \
                    or not _is_unit_scale(instance.get("emitter.scale")):
                continue
            local = instance.get("emitter.position", [])
            if len(local) != 3 or not all(map(_finite, local)):
                continue
            # GenerateParticle adds the authored spawn offset before applying
            # the entity's length-preserving world transform.
            if rotated:
                try:
                    local = _rotate_offset(local, rotation)
                except ValueError:
                    continue
            position = [a + b for a, b in zip(transform["translation"], local)]
            for layer, nested in _map_effect_layers(emitter, one_shot, duration):
                if mesh_particles is not None and layer.get("layerType") == "mesh":
                    if (not battle_start and delay_variation == 0
                            and mesh_particles.add(layer, emitter, position, duration, delays[0],
                                                   distances, variant, transform)):
                        continue
                    # Unsupported mesh-particle subclasses fall back to the
                    # authored sprite atlas as a camera-facing billboard. The
                    # texture, animation, size/alpha curves and LOD stay exact;
                    # only the mesh silhouette and out-of-plane rotation are
                    # approximated.
                    from export_attachment_particles import _relaxed_layer
                    layer = _relaxed_layer({**layer, "layerType": "particles"})
                    for key in ("angle3d", "angleVariation3d"):
                        value = layer.get(key)
                        if isinstance(value, list) and len(value) == 3:
                            layer[key] = [0.0, 0.0, value[2]]
                    for key in ("spin3d", "spinVariation3d"):
                        value = layer.get(key)
                        if isinstance(value, list) and len(value) == 3:
                            layer[key] = [0.0, 0.0, value[2]]
                if nested is not None:
                    sprite, particles = nested, True
                elif one_shot:
                    sprite, particles = _battle_one_shot_layer(layer, emitter, duration, simulate_single=destruction is not None)
                else:
                    if looping:
                        sprite = _scene_loop_layer(layer, emitter, duration)
                        particles = sprite is not None
                        if sprite is None:
                            # A looping effect may still be a constant sprite
                            # (animated atlas but no per-frame position change).
                            sprite = _fixed_sprite(layer, emitter, allow_soft=True)
                            particles = False
                        if sprite is None:
                            sprite, particles = _scene_rate_layer(
                                layer, emitter, duration, looping=True)
                    else:
                        sprite = _fixed_sprite(layer, emitter, allow_soft=True)
                        particles = False
                        if sprite is None:
                            sprite, particles = _scene_rate_layer(
                                layer, emitter, duration, looping=False)
                    if delay_variation:
                        if sprite is None or "layerLoop" not in sprite:
                            continue
                        sprite["layerLoop"]["startJitter"] = [entity["id"], delay_variation]
                    if sprite is None:
                        sprite = _particle_sprite(layer, emitter)
                        particles = sprite is not None
                source = layer.get("spritePath")
                if sprite is None or not isinstance(source, str):
                    continue
                if destruction is not None:
                    if not particles:
                        continue
                    sprite["destructibleId"] = destruction[0]
                if battle_start:
                    # The steady rate renderer can represent an uninterrupted
                    # full effect window; finite or intermittent actions need
                    # their own native birth and completion semantics.
                    if not one_shot and (layer.get("startTime") != 0 or layer.get("endTime") != duration):
                        continue
                    sprite["startEvent"] = "battleStart"
                try:
                    soft_depth = _soft_depth_slope(layer)
                except ValueError:
                    continue
                if soft_depth is not None:
                    sprite["softDepthSlope"] = soft_depth
                if type(layer.get("enableFog")) is bool:
                    sprite["mapFog"] = layer["enableFog"]
                # A stationary, constant sprite is identical across effect restarts.
                if not particles and not one_shot and effect.get("pe.clearOnRestart") is not True:
                    if sprite["fps"]:
                        continue
                    if sprite.get("nativeLife") and not (
                        sprite["start"] == 0 and sprite["end"] == duration and duration % sprite["life"] == 0
                    ):
                        continue
                # Camera quads retain the view basis. Keep directed fixed
                # quads on the existing supported unrotated path.
                if not particles and rotated and sprite.get("axes") != "camera":
                    continue
                if source not in atlases:
                    try:
                        image, frames = _atlas(game_data, source)
                    except (OSError, ValueError, UnicodeError):
                        atlases[source] = None
                    else:
                        texture = glb.add_texture(("ambientSprite", source), image, "image/png")
                        atlases[source] = (texture, frames)
                if atlases[source] is None:
                    continue
                texture, frames = atlases[source]
                if particles:
                    # Rate-based layers evaluate analytically; ship every atlas
                    # frame only when the layer animates over life.
                    emission = sprite.pop("emissionBasis", None)
                    basis = rotation if rotated else None
                    if emission is not None and not _is_identity_quat(emission):
                        basis = _quat_mul(rotation if rotated else IDENTITY_QUAT, emission)
                        if sprite.get("nestedSource") is not None:
                            sprite["nestedSource"]["basis"] = rotation
                    animated = (sprite.get("frameFPS") or 0) > 0 or sprite.get("randomFrameOnStart") is True
                    entry = {
                        **sprite, "particles": True, "position": position, "texture": texture,
                        "frames": frames if animated else frames[:1],
                        "duration": duration,
                        "lod": {"distances": distances, "active": layer["activeLODS"]},
                    }
                    if (not battle_start and not one_shot and not layer.get("isSingle")
                            and "birthWindow" not in entry and "layerLoop" not in entry):
                        _rate_window(entry, layer, None, False, clear=effect.get("pe.clearOnRestart"))
                    if basis is not None and not _is_identity_quat(basis):
                        entry["basis"] = basis
                    if variant is not None:
                        entry["mdVariant"] = variant
                    _append_scheduled(sprites, entry, delays)
                    continue
                _append_scheduled(sprites, {
                    **sprite, "position": position, "texture": texture,
                    "frames": frames if sprite["fps"] else frames[:1],
                    "duration": duration,
                    "lod": {"distances": distances, "active": layer["activeLODS"]},
                    **({"mdVariant": variant} if variant is not None else {}),
                }, delays)
    return sprites
