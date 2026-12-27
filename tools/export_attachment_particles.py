"""Normalize attachment SC2 particle components into GLB `ambientParticles` extras.

The client stores particle instances per entity, with emitter nodes in the SC2
data-node table. The map exporter already has the authoritative curve/shape
semantics for rate layers; this module reuses those helpers and adds a
single-quad path for `isSingle` layers (the client's fixed sprite layers) so a
viewer can render them with the same analytic particle shader.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import math
from pathlib import Path
import random
from typing import Iterator

import numpy as np

from export_map_ambient_sprites import ATTACHMENT_BLENDING, _atlas, _curve_keys, _emission_quat, _emitter, _particle_sprite, _soft_depth_slope
from attachment_particle_sockets import particle_socket_poses
from export_tank_glb import (
    Geometry, compose_static, decode_bytes, entity_components, is_pose_node, matrix_trs, nested,
    state_keep_children,
)


@dataclass(frozen=True)
class EffectStart:
    delay: float
    once: bool
    repeats: int | None = None


def _uniform_scale(m: np.ndarray) -> float | None:
    scale = np.linalg.norm(m[:3, :3], axis=0)
    if not np.allclose(scale, scale[0], atol=1e-5) or scale[0] <= 0:
        return None
    return float(scale[0])


def _preview_particle_starts(scene: dict) -> dict[int, float | None]:
    """Find a single self-targeted entry point for the garage appearance screen."""
    starts = {}

    def visit(node):
        components = entity_components(node)
        children = nested(node)
        active, names = state_keep_children(components.get("StateSwitcherComponent"),
                                            [child.get("name") for child in children])
        if not active:
            return
        actions = components.get("ActionComponent") or {}
        preview = [action for action in actions.values() if isinstance(action, dict)
                   and action.get("act.type") == 1 and action.get("act.event") == 2
                   and action.get("act.userEventId") == "TankIsShownInNewScreen"]
        if preview:
            action = preview[0]
            delay = action.get("act.delay")
            starts[id(node)] = delay if (
                len(preview) == 1 and action.get("act.entityName") == "*** Self ***"
                and action.get("act.delayVariation", 0) == 0 and isinstance(delay, (int, float))
                and np.isfinite(delay) and delay >= 0
            ) else None
        for child in children:
            if names is None or child.get("name") in names:
                visit(child)

    visit(scene)
    # Named targets and multi-action scenes require their full action routing.
    # The isolated preview subtree is valid only for a single self start.
    return starts if len(starts) == 1 and None not in starts.values() else {}


def _active_particle_entities(
    scene: dict, initial_transform=None, *, preview_starts: dict[int, float | EffectStart | None] | None = None,
    branch_nodes: dict[int, int] | None = None,
) -> Iterator[tuple[dict, dict, np.ndarray, str | None, float | EffectStart, int | None]]:
    """Yield active effects and effects in future, exported switch branches."""
    branches = branch_nodes or {}

    def walk(node: dict, acc, is_root: bool = False, anchor=None, preview_delay=None, branch=None):
        comps = entity_components(node)
        name = node.get("name") or node.get("##name") or ""
        if is_pose_node(name):
            anchor = name
        m = (acc if is_root or is_pose_node(name)
             else compose_static(acc, comps.get("TransformComponent")))
        if preview_starts and id(node) in preview_starts:
            preview_delay = preview_starts[id(node)]
        sw = comps.get("StateSwitcherComponent")
        children = list(nested(node))
        keep_container, keep_names = state_keep_children(sw, [c.get("name") for c in children])
        if not keep_container:
            return
        if comps.get("ParticleEffectComponent") and (preview_starts is None or preview_delay is not None):
            yield node, comps, np.eye(4) if m is None else m, anchor, preview_delay if preview_delay is not None else 0.0, branch
        for child in children:
            child_branch = branches.get(id(child))
            if child_branch is None and keep_names is not None and child.get("name") not in keep_names:
                continue
            yield from walk(child, m, False, anchor, preview_delay, branch if child_branch is None else child_branch)

    yield from walk(scene, initial_transform, True)


def _curve(value, default):
    if value is None:
        return default
    if isinstance(value, (int, float)) and np.isfinite(value):
        return [[0.0, float(value)]]
    if isinstance(value, (list, tuple)) and len(value) == 2 and value[0] == 2:
        keys = []
        for key in value[1]:
            if not (isinstance(key, (list, tuple)) and len(key) in (3, 5)
                    and key[0] in (0, 1, 2)):
                return None
            if not (np.isfinite(key[1]) and np.isfinite(key[2])):
                return None
            keys.append([float(key[2]), float(key[1])])
        keys.sort()
        if not keys or keys[0][0] < 0 or any(b[0] <= a[0] for a, b in zip(keys, keys[1:])):
            return None
        return keys
    return None


def _color(value):
    if value is None:
        return [1.0, 1.0, 1.0], None
    if isinstance(value, int):
        return [((value >> shift) & 255) / 255 for shift in (24, 16, 8)], None
    if isinstance(value, (list, tuple)) and len(value) == 5 and value[0] == 2:
        curves = []
        for raw in value[1:4]:
            curve = _curve([2, raw], None)
            if curve is None or len(curve) > 24:
                return None, None
            curves.append(curve)
        return [1.0, 1.0, 1.0], curves
    return None, None


def _fuse_blend_edges(layer: dict) -> list[float] | None:
    if layer.get("blending") != 8 or "fuseBlendAddEdges" not in layer:
        return None
    edges = layer["fuseBlendAddEdges"]
    if not (isinstance(edges, (list, tuple)) and len(edges) == 2
            and all(type(v) in (int, float) and np.isfinite(v) for v in edges)
            and edges[0] < edges[1]):
        raise ValueError("Invalid fuseBlendAddEdges")
    return [float(v) for v in edges]


def _matrix_quat(matrix: np.ndarray) -> list[float] | None:
    """Canonical [x, y, z, w] quaternion for a proper 3x3 rotation."""
    m = np.asarray(matrix, dtype=np.float64)
    trace = float(m[0, 0] + m[1, 1] + m[2, 2])
    if trace > 0:
        s = np.sqrt(trace + 1.0) * 2.0
        quat = [(m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s,
                (m[1, 0] - m[0, 1]) / s, 0.25 * s]
    elif m[0, 0] > m[1, 1] and m[0, 0] > m[2, 2]:
        s = np.sqrt(1.0 + m[0, 0] - m[1, 1] - m[2, 2]) * 2.0
        quat = [0.25 * s, (m[0, 1] + m[1, 0]) / s,
                (m[0, 2] + m[2, 0]) / s, (m[2, 1] - m[1, 2]) / s]
    elif m[1, 1] > m[2, 2]:
        s = np.sqrt(1.0 + m[1, 1] - m[0, 0] - m[2, 2]) * 2.0
        quat = [(m[0, 1] + m[1, 0]) / s, 0.25 * s,
                (m[1, 2] + m[2, 1]) / s, (m[0, 2] - m[2, 0]) / s]
    else:
        s = np.sqrt(1.0 + m[2, 2] - m[0, 0] - m[1, 1]) * 2.0
        quat = [(m[0, 2] + m[2, 0]) / s, (m[1, 2] + m[2, 1]) / s,
                0.25 * s, (m[1, 0] - m[0, 1]) / s]
    norm = float(np.linalg.norm(quat))
    if not np.isfinite(norm) or norm < 1e-8:
        return None
    quat = [float(v / norm) for v in quat]
    if quat[3] < 0 or (quat[3] == 0 and max(quat[:3]) < 0):
        quat = [-v for v in quat]
    return quat


# Fixed basis for axes="z" in the sprite runtime (columns: local x -> Y,
# local y -> X, local z -> -Z).  See nativeSpriteBasis in WotbTools.
_STRETCH_BASE = np.array([[0.0, 1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, -1.0]])


def _stretch_orientation(direction) -> list[float] | None:
    """Mesh basis for the client's isLong velocity-stretched quad.

    ParticleRenderObject::AppendParticleGroup (isLong branch) stretches the
    quad along the particle velocity and derives its width from
    ``velocity x cameraDirection``.  The direction is constant for the
    supported layers (no forces), so the quad is baked with its long axis
    along the velocity and a stable width axis perpendicular to world up.
    The camera-dependent roll about that axis remains an approximation.
    """
    if not (isinstance(direction, (list, tuple, np.ndarray)) and len(direction) == 3
            and all(isinstance(v, (int, float)) and np.isfinite(v) for v in direction)):
        return None
    velocity = np.asarray(direction, dtype=np.float64)
    magnitude = float(np.linalg.norm(velocity))
    if not np.isfinite(magnitude) or magnitude < 1e-8:
        return None
    ey = velocity / magnitude
    ex = None
    for up in ((0.0, 0.0, 1.0), (0.0, 1.0, 0.0), (1.0, 0.0, 0.0)):
        candidate = np.cross(ey, up)
        if np.linalg.norm(candidate) > 1e-6:
            ex = candidate / np.linalg.norm(candidate)
            break
    if ex is None:
        return None
    ez = np.cross(ex, ey)
    if np.linalg.norm(ez) < 1e-8:
        return None
    ez /= np.linalg.norm(ez)
    target = np.column_stack([ex, ey, ez])
    return _matrix_quat(target @ _STRETCH_BASE.T)


def _emitted_direction(emitter: dict, matrix: np.ndarray):
    """World-space emission direction used by the client's isLong stretch."""
    value = emitter.get("emissionVector")
    if not (isinstance(value, (list, tuple)) and len(value) == 3
            and all(isinstance(v, (int, float)) and np.isfinite(v) for v in value)):
        return None
    direction = np.asarray(matrix, dtype=np.float64)[:3, :3] @ np.asarray(value, dtype=np.float64)
    magnitude = float(np.linalg.norm(direction))
    if not np.isfinite(magnitude) or magnitude < 1e-8:
        return None
    return direction / magnitude


def _sprite_entry(layer: dict, emitter: dict, position, basis, texture, frames,
                  duration: float, offset: float, scale: float = 1.0, *, native_life=False,
                  stretch_direction=None):
    """A fixed (`isSingle`) client sprite as one oriented scene-add quad."""
    if layer.get("layerType") != "particles" or layer.get("isSingle") is not True:
        return None
    if emitter.get("type") != 0 or emitter.get("generateOnSurface") or emitter.get("shortEffect"):
        return None
    if any(layer.get(key) for key in (
        "forces", "simplifiedForces",
        "enableAlphaRemap",
        "enableVertexAnimation", "isDisabled",
        "waterDeformation",
        "foregroundEffect", "useThreePointGradient",
    )):
        return None
    # The client's random start offset modifies longitudinal stripe UVs
    # (ParticleEffectSystem at 0xb10bc2, stripeTextureTileOverLife). Point
    # quads use the separate randomFrameOnStart field for atlas animation.
    if not native_life and any(layer.get(key) for key in (
        "stripeLifetime", "stripeStartSize", "randomOffsetOnStart",
    )):
        return None
    fresnel = None
    if layer.get("useFresToAlpha"):
        bias, power = layer.get("fresToAlphaBias"), layer.get("fresToAlphaPower")
        if not (native_life and isinstance(bias, (int, float)) and 0 <= bias <= 1
                and isinstance(power, (int, float)) and np.isfinite(power) and power > 0):
            return None
        fresnel = [float(bias), float(power)]
    is_long = layer.get("isLong") is True
    if is_long and (layer.get("particleOrientation") != 0 or layer.get("applyGlobalForces") is True):
        return None
    axes = "z" if is_long else {0: "camera", 1: "camera", 2: "x", 4: "y", 8: "z"}.get(
        layer.get("particleOrientation"))
    size = layer.get("size3d")
    life = layer.get("life")
    start = layer.get("startTime", 0.0)
    end = layer.get("endTime")
    blend = layer.get("blending")
    raw_color = layer.get("colorOverLife")
    authored_alpha = layer.get("alphaOverLife")
    alpha = _curve(authored_alpha, 1.0)
    alpha_segments = _alpha_segments(authored_alpha)
    if alpha_segments is not None:
        alpha = 1.0  # Native segments carry alpha, including coincident jump keys.
    color, color_curves = _color(raw_color)
    if native_life and layer.get("alphaOverLife") is None:
        if color_curves is not None:
            alpha = _curve([2, raw_color[4]], None)
        elif isinstance(raw_color, int):
            alpha = _curve((raw_color & 255) / 255, 1.0)
    if not (axes and isinstance(size, (list, tuple)) and len(size) == 3
            and all(np.isfinite(v) and v >= 0 for v in size) and min(size[:2]) > 0
            and np.isfinite(life) and life > 0
            and np.isfinite(start) and start >= 0 and np.isfinite(end) and end > start
            and blend in ATTACHMENT_BLENDING and alpha is not None and color is not None):
        return None
    stretch_quat = None
    stretch_angle = None
    if is_long:
        stretch_quat = _stretch_orientation(stretch_direction)
        if stretch_quat is None:
            return None
        velocity = layer.get("velocity")
        base = layer.get("scaleVelocityBase", 1.0)
        factor = layer.get("scaleVelocityFactor", 0.0)
        variation = layer.get("velocityVariation")
        if not (isinstance(velocity, (int, float)) and np.isfinite(velocity) and velocity > 0
                and isinstance(base, (int, float)) and np.isfinite(base) and base >= 0
                and isinstance(factor, (int, float)) and np.isfinite(factor) and factor >= 0
                and (variation is None or (isinstance(variation, (int, float))
                                           and np.isfinite(variation) and variation >= 0))):
            return None
        # AppendParticleGroup normalizes the velocity into the quad's long axis
        # and stretches it by scaleVelocityBase + scaleVelocityFactor * speed.
        length = float(base) + float(factor) * float(velocity)
        if not np.isfinite(length) or length <= 0:
            return None
        angle = layer.get("angle3d")
        if angle is not None and not (isinstance(angle, list) and len(angle) == 3
                                      and all(isinstance(v, (int, float)) and np.isfinite(v) for v in angle)):
            return None
        # isLong has one scalar roll; there is no three-axis variant.
        if angle is not None and (angle[0] or angle[1]):
            return None
        turn = (angle[2] % 360.0) if angle is not None else 0.0
        if factor and layer.get("velocityOverLife") is not None:
            # The speed, and with it the stretched length, changes over life.
            return None
        if length != 1.0:
            # The runtime sizes the unrotated quad; the roll swaps which side
            # carries the velocity-aligned length.
            if turn in (0.0, 180.0):
                size = [size[0], size[1] * length, size[2]]
            elif turn in (90.0, 270.0):
                size = [size[0] * length, size[1], size[2]]
            else:
                return None
        stretch_angle = float(np.radians(angle[2])) if angle is not None else 0.0
    if layer.get("enableFlow") is True:
        if (not isinstance(layer.get("flowmapPath"), str)
                or not isinstance(layer.get("flowSpeed"), (int, float))
                or not np.isfinite(layer.get("flowSpeed"))
                or not isinstance(layer.get("flowOffset"), (int, float))
                or not np.isfinite(layer.get("flowOffset"))
                or any(layer.get(k) for k in (
                    "enableFlowAnimation", "flowSpeedVariation", "flowOffsetVariation",
                    "flowSpeedOverLife", "flowOffsetOverLife"))):
            return None
    if any(layer.get(k) for k in ("enableUvScale", "enableUvScroll")):
        if not layer.get("enableFlow"):
            return None
        for key in ("uvScale", "uvScrollSpeed"):
            value = layer.get(key)
            if value is not None and not (
                    isinstance(value, list) and len(value) == 2
                    and all(isinstance(v, (int, float)) and np.isfinite(v) for v in value)):
                return None
    if layer.get("enableMask") is True:
        if (not isinstance(layer.get("maskSpritePath"), str)
                or any(layer.get(k) for k in (
                    "enableMaskUvScale", "enableMaskUvScroll",
                    "maskUvScaleVariation", "maskUvScrollSpeedVariation",
                    "maskUvScaleOverLife", "maskUvScrollSpeedOverLife"))):
            return None
    if layer.get("enableNoise") is True:
        if (not isinstance(layer.get("noisePath"), str)
                or not isinstance(layer.get("noiseScale"), (int, float))
                or not np.isfinite(layer.get("noiseScale"))
                or any(layer.get(k) is not None and not isinstance(layer.get(k), (int, float))
                       for k in ("noiseScaleVariation", "noiseUScrollSpeedVariation",
                                 "noiseVScrollSpeedVariation"))
                or any(layer.get(k) for k in (
                    "noiseScaleOverLife", "noiseUScrollSpeedOverLife",
                    "noiseVScrollSpeedOverLife"))):
            return None
    effect_duration = float(duration)
    if layer.get("isLooped") is True:
        loop_end = layer.get("loopEndTime")
        if (not isinstance(loop_end, (int, float)) or not np.isfinite(loop_end) or loop_end <= start
                or any(layer.get(k) for k in
                       ("deltaTime", "deltaVariation", "loopVariation"))):
            return None
        end = loop_end
        effect_duration = float(loop_end)
    pivot = layer.get("pivotPoint3d") or (0.0, 0.0, 0.0)
    if not (len(pivot) == 3 and all(np.isfinite(v) for v in pivot)):
        return None
    fps = layer.get("frameOverLifeFPS", 0.0) if layer.get("frameOverLifeEnabled") else 0.0
    if not (np.isfinite(fps) and fps >= 0):
        return None
    random_frame = native_life and layer.get("randomFrameOnStart") is True
    entry = {
        "texture": texture, "frames": frames if fps > 0 or random_frame else frames[:1],
        "position": [float(v) for v in position],
        "size": [float(size[0]) * scale, float(size[1]) * scale],
        "axes": axes, "blend": ATTACHMENT_BLENDING[blend],
        "duration": effect_duration, "life": float(life),
        "start": float(start), "end": float(end), "fps": float(fps),
        "loopFrames": layer.get("loopSpriteAnimation") is not False,
        "blendFrames": layer.get("enableFrameBlend") is True,
        "color": color,
        "alpha": alpha if isinstance(alpha, list) else float(alpha),
        "pivot": [float(pivot[0]), float(pivot[1])],
        "offset": float(offset),
    }
    if stretch_quat is not None:
        entry["basis"] = stretch_quat
        entry["nativeRotation"] = [0.0, 0.0, stretch_angle]
    elif basis is not None:
        entry["basis"] = basis
    if alpha_segments is not None:
        entry["alphaSegments"] = alpha_segments
    if native_life:
        entry["nativeLife"] = True
        if fps and (speed := layer.get("animSpeedOverLife")) is not None:
            segments = _particle_segments(speed)
            if segments is None:
                return None
            entry["frameSpeed"] = segments
        if fresnel is not None:
            entry["fresnel"] = fresnel
        if random_frame:
            entry["randomFrameOnStart"] = True
        if "nativeRotation" not in entry:
            angle = layer.get("angle3d")
            if angle is not None and not (isinstance(angle, list) and len(angle) == 3
                                          and all(isinstance(v, (int, float)) and np.isfinite(v) for v in angle)):
                return None
            # GenerateParticle writes XYZ in radians. AppendSimpleParticles
            # (0xf65150..0xf652f4) composes its sprite basis using Y, X, Z.
            entry["nativeRotation"] = np.radians(angle if angle is not None else [0, 0, 0]).tolist()
        alpha_ramp = _sprite_alpha_ramp(authored_alpha) if alpha_segments is None else None
        if alpha_ramp is not None:
            entry["alphaRamp"], entry["alphaSteps"] = alpha_ramp
        size_curve = _sprite_size_curve(layer.get("sizeOverLife3ds"))
        if size_curve is not None:
            entry["sizeRamp"] = size_curve
        if color_curves is not None:
            times = sorted({time for curve in color_curves for time, _ in curve})
            components = [np.interp(times, *np.array(curve).T).tolist() for curve in color_curves]
            entry["colorRamp"] = [list(key) for key in zip(times, *components, strict=True)]
    return entry


def _native_curve(axis, *, allow_steps=False, max_keys=8, coincident=False):
    if not isinstance(axis, list) or not 1 <= len(axis) <= max_keys:
        return None
    keys, modes = [], []
    for key in axis:
        if not (isinstance(key, list) and key and ((key[0] == 1 and len(key) == 3)
                or (key[0] == 2 and len(key) == 5) or (allow_steps and key[0] == 0 and len(key) == 3)
                or (key[0] == 3 and len(key) == 5 and key[3:] == [0, 0]))
                and all(isinstance(v, (int, float)) and np.isfinite(v) for v in key)):
            return None
        mode, value, time, *tangents = key
        if time < 0 or (keys and (time < keys[-1][0] or (not coincident and time == keys[-1][0]))):
            return None
        # A uniform random segment with both widths zero has exactly the
        # linearly interpolated center, independently of the random draw.
        modes.append(1 if mode == 3 else mode)
        if mode == 3:
            tangents = []
        keys.append([float(time), float(value), *map(float, tangents)])
    # The client scalar evaluator uses a cubic Bezier with controls
    # y0 + dt*m0/3 and y1 - dt*m1/3. Both slopes belong to the left
    # key. Linear segments can use the same evaluator with secant slopes.
    for i, (a, b) in enumerate(zip(keys, keys[1:])):
        if modes[i] == 1:
            slope = (b[1] - a[1]) / (b[0] - a[0]) if b[0] > a[0] else 0.0
            a.extend([slope, slope])
        elif modes[i] == 0:
            a.extend([0.0, 0.0])
    keys[-1][2:] = [0.0, 0.0]
    return keys, sum(1 << i for i, mode in enumerate(modes[:-1]) if mode == 0)


def _alpha_segments(value):
    """Retain the order of multiple authored keys at the same time."""
    if not (isinstance(value, list) and len(value) == 2 and value[0] == 2
            and isinstance(value[1], list)):
        return None
    axis = value[1]
    if len(axis) <= 8 and _curve(value, None) is not None:
        return None  # Keep the compact existing contract when it can represent the source.
    return _particle_segments(value)


def _particle_segments(value):
    if isinstance(value, (int, float)) and np.isfinite(value):
        return {"keys": [[0., float(value), 0., 0.]], "hold": [0]}
    if not (isinstance(value, list) and len(value) == 2 and value[0] == 2):
        return None
    curve = _native_curve(value[1], allow_steps=True, max_keys=64, coincident=True)
    if curve is None:
        return None
    keys, steps = curve
    return {"keys": keys, "hold": [int(bool(steps & (1 << i))) for i in range(len(keys))]}


def _sprite_alpha_ramp(value):
    if not (isinstance(value, list) and len(value) == 2 and value[0] == 2):
        return None
    if all(isinstance(key, list) and key and key[0] == 1 for key in value[1]):
        return None  # The existing linear ramp already represents these keys exactly.
    return _native_curve(value[1], allow_steps=True)


def _sprite_size_curve(value):
    if not (isinstance(value, list) and len(value) == 4 and value[0] == 2):
        return None
    ramps = [_native_curve(axis, max_keys=64) for axis in value[1:3]]
    return [ramp[0] for ramp in ramps] if all(ramp is not None for ramp in ramps) else None


def _mesh_particle_entry(layer, emitter, transform, position, scale, duration, offset):
    """Stationary point-emitted, inherited meshes from the client mesh-particle path."""
    if (emitter.get("type") != 0 or emitter.get("generateOnSurface") or emitter.get("shortEffect")
            or layer.get("particleOrientation") != 4 or layer.get("cullMode") != 2
            or not all(layer.get(key) is True for key in (
                "inheritPosition", "inheritChangesRotation", "inheritChangesScale"))
            or any(layer.get(key) for key in (
                "isSingle", "isLooped", "isLong", "forces", "simplifiedForces", "applyGlobalForces",
                "lifeVariation", "numberVariation", "velocity", "velocityVariation", "velocityOverLife",
                "sizeVariation3d", "angleVariation3d", "spin3d", "spinVariation3d", "spinOverLife3ds",
                "randomSpinDirection", "enableFrameBlend", "frameOverLifeEnabled", "randomFrameOnStart",
                "enableFlow", "enableMask", "enableNoise", "enableAlphaRemap", "enableVertexAnimation",
                "enableUvScale", "enableUvScroll", "useVertexColor", "useFresToAlpha", "useThreePointGradient",
                "softParticles", "enableFog", "foregroundEffect", "waterDeformation",
            )) or layer.get("scaleVelocityFactor", 0) != 0):
        return None
    rate, life, start, end = (layer.get(key) for key in ("number", "life", "startTime", "endTime"))
    if not (all(isinstance(v, (int, float)) and np.isfinite(v) for v in (rate, life, start, end))
            and rate > 0 and life > 0 and 0 <= start < end):
        return None
    blend = {3: "additive", 8: "premultiplied"}.get(layer.get("blending"))
    color = layer.get("colorOverLife")
    if not (blend and isinstance(color, list) and len(color) == 5 and color[0] == 2):
        return None
    tint = [_native_curve(axis) for axis in color[1:]]
    if any(axis is None or len(axis[0]) != 1 for axis in tint):
        return None
    alpha = layer.get("alphaOverLife")
    if alpha is None:
        ramp, steps = [[0., tint[3][0][0][1], 0., 0.]], 0
    elif (isinstance(alpha, list) and len(alpha) == 2 and alpha[0] == 2
          and (curve := _native_curve(alpha[1], allow_steps=True, max_keys=64)) is not None):
        ramp, steps = curve
    else:
        return None
    # Coincident constant-color births can be composited analytically. A
    # varying curve is currently supported only with at most one birth.
    if len(ramp) > 1 and int((min(end, duration) - start) * rate) > 1:
        return None
    size = layer.get("size3d")
    multiplier = layer.get("sizeOverLife3ds", [1, 1, 1])
    pivot = layer.get("pivotPoint3d", [0, 0, 0])
    angle = layer.get("angle3d", [0, 0, 0])
    if (not all(isinstance(v, list) and len(v) == 3 and all(
            isinstance(i, (int, float)) and np.isfinite(i) for i in v)
            for v in (size, multiplier, pivot, angle)) or min(size) <= 0 or min(multiplier) <= 0
            or angle[0] != 0 or angle[2] != 0 or angle[1] not in (0, 180)):
        return None
    # GetCurrentTransform (11.22 Steam 0xf79600): Y-facing uses Z, X,
    # Y as its basis. The authored pivot uses facing and size before the
    # particle angle. A point emitter has zero spawn displacement here.
    facing = np.array([[0., 1., 0.], [0., 0., 1.], [1., 0., 0.]])
    size_basis = transform[:3, :3] / scale @ facing @ np.diag(np.asarray(size) * multiplier)
    particle = np.eye(4)
    particle[:3, :3] = size_basis @ np.diag([-1, 1, -1]) if angle[1] else size_basis
    particle[:3, 3] = position + size_basis @ pivot
    return {"matrix": particle.T.ravel().tolist(), "sortOrigin": position.tolist(), "blend": blend,
            "color": [axis[0][0][1] for axis in tint[:3]], "alphaRamp": ramp, "alphaSteps": steps,
            "rate": rate, "life": life, "start": start, "end": end, "duration": duration, "offset": offset}


def _stationary_mesh_entry(layer, emitter, transform, position, scale, duration, offset, *, allow_overlap=False):
    """Stationary, Z-facing meshes with a single particle or nonoverlapping births."""
    if (emitter.get("type") != 0 or emitter.get("shortEffect") or emitter.get("generateOnSurface")
            or layer.get("particleOrientation") != 8 or layer.get("cullMode") != 2
            or not all(layer.get(k) is True for k in ("inheritPosition", "inheritChangesRotation"))
            or any(layer.get(k) for k in (
                "velocity", "velocityVariation", "velocityOverLife", "lifeVariation", "forces",
                "simplifiedForces", "applyGlobalForces", "isLong", "sizeVariation3d", "angleVariation3d",
                "spin3d", "spinVariation3d", "spinOverLife3d", "randomFrameOnStart", "enableFlow",
                "enableNoise", "enableAlphaRemap", "enableVertexAnimation", "useFresToAlpha",
                "useThreePointGradient", "useVertexColor", "softParticles", "enableFog", "foregroundEffect",
                "enableMaskUvScale", "enableMaskUvScroll", "waterDeformation",
            )) or layer.get("blending") != 3):
        return None
    single = layer.get("isSingle") is True
    start, end, life = (layer.get(k) for k in ("startTime", "endTime", "life"))
    if not (all(isinstance(v, (int, float)) and np.isfinite(v) for v in (start, end, life))
            and 0 <= start < end and life > 0):
        return None
    if layer.get("isLooped"):
        if any(layer.get(k) for k in ("deltaTime", "deltaVariation", "loopVariation")):
            return None
        end = layer.get("loopEndTime")
        if not isinstance(end, (int, float)) or not np.isfinite(end) or end <= start:
            return None
    rate = 1.0 if single else layer.get("number")
    if not (isinstance(rate, (int, float)) and np.isfinite(rate) and rate > 0
            and (single or (not layer.get("numberVariation") and (allow_overlap or rate * life <= 1)))):
        return None
    packed = layer.get("colorOverLife", layer.get("colorRandom"))
    color, channels = _color(packed)
    if color is None or (channels and any(len(axis) != 1 for axis in channels)):
        return None
    if channels:
        color = [axis[0][1] for axis in channels]
    alpha = layer.get("alphaOverLife")
    if alpha is None:
        alpha = (packed & 255) / 255 if isinstance(packed, int) else 1.0
        if channels:
            native = _native_curve(packed[4], max_keys=64)
            if not native or len(native[0]) != 1:
                return None
            alpha = native[0][0][1]
    if isinstance(alpha, (int, float)) and np.isfinite(alpha):
        ramp, steps = [[0., alpha, 0., 0.]], 0
    elif (isinstance(alpha, list) and len(alpha) == 2 and alpha[0] == 2
          and (curve := _native_curve(alpha[1], allow_steps=True, max_keys=64)) is not None):
        ramp, steps = curve
    else:
        return None
    size = layer.get("size3d", [1, 1, 1])
    raw_multiplier = layer.get("sizeOverLife3ds", [1, 1, 1])
    size_curve = None
    multiplier = raw_multiplier
    if isinstance(raw_multiplier, list) and len(raw_multiplier) == 4 and raw_multiplier[0] == 2:
        try:
            size_curve = _mesh_motion_curve(raw_multiplier, 3, [1, 1, 1])
        except (TypeError, ValueError):
            return None
        multiplier = [1, 1, 1]
    if (not all(isinstance(v, list) and len(v) == 3 and all(
            isinstance(x, (int, float)) and np.isfinite(x) and x > 0 for x in v)
                for v in (size, multiplier))
            or any(layer.get("pivotPoint3d", ())) or any(layer.get("angle3d", ()))):
        return None
    uv_scale = layer.get("uvScale") if layer.get("enableUvScale") else [1, 1]
    uv_speed = layer.get("uvScrollSpeed") if layer.get("enableUvScroll") else [0, 0]
    if not all(isinstance(v, list) and len(v) == 2 and all(
            isinstance(x, (int, float)) and np.isfinite(x) for x in v) for v in (uv_scale, uv_speed)):
        return None
    # Scrolling needs the native sampler wrapping and per-frame rectangle order.
    if uv_scale != [1, 1] or any(uv_speed):
        return None
    fps = layer.get("frameOverLifeFPS", 0.0) if layer.get("frameOverLifeEnabled") else 0.0
    if not (isinstance(fps, (int, float)) and np.isfinite(fps) and fps >= 0):
        return None
    particle = np.eye(4)
    # GetBasis with the mesh flag enabled uses (X,Y,Z) for Z orientation.
    basis = transform[:3, :3] / scale
    particle[:3, :3] = basis @ np.diag(np.asarray(size) * multiplier)
    particle[:3, 3] = position
    row = {"matrix": particle.T.ravel().tolist(), "sortOrigin": position.tolist(), "blend": "additive",
           "color": color, "alphaRamp": ramp, "alphaSteps": steps, "single": single,
           "rate": rate, "life": life, "start": start, "end": end, "duration": duration, "offset": offset,
           "fps": fps, "loopFrames": layer.get("loopSpriteAnimation") is not False,
           "blendFrames": layer.get("enableFrameBlend") is True}
    if size_curve is not None:
        step = 1 / 60
        keys = []
        for index in range(math.ceil(life / step) + 1):
            phase = min(index * step / life, 1.0)
            keys.append([0.0, 0.0, 0.0, 0.0, 0.0, 0.0,
                         *[round(float(v), 7) for v in np.asarray(size) * size_curve(phase)]])
        # The motion scale carries the authored size; the static matrix keeps
        # only the scene basis so the two scales are not applied twice.
        particle[:3, :3] = basis
        row["matrix"] = particle.T.ravel().tolist()
        row["motion"] = {"step": step, "keys": keys, "facing": basis.T.ravel().tolist()}
    return row


def _flow_mesh_entry(layer, emitter, transform, position, scale, duration, offset):
    """Constant-flow point mesh with a fixed rotation about the local Y axis."""
    if (layer.get("enableFlow") is not True or layer.get("spriteSampler") != 0x201150
            or layer.get("flowmapSampler") != 0x201150 or layer.get("enableMask")
            or any(layer.get(k) for k in ("enableFlowAnimation", "flowSpeedVariation", "flowOffsetVariation",
                                         "flowSpeedOverLife", "flowOffsetOverLife", "uvScrollSpeedOverLife",
                                         "uvScaleOverLife"))):
        return None
    speed, strength = layer.get("flowSpeed"), layer.get("flowOffset")
    angle = layer.get("angle3d") or [0, 0, 0]
    if not (all(isinstance(v, (int, float)) and np.isfinite(v) for v in (*angle, speed, strength))
            and len(angle) == 3 and not angle[0] and not angle[2]):
        return None
    plain = {**layer, "enableFlow": False, "enableUvScale": False, "enableUvScroll": False,
             "angle3d": [0, 0, 0]}
    entry = _stationary_mesh_entry(plain, emitter, transform, position, scale, duration, offset)
    if entry is None:
        return None
    step = math.radians(-angle[1])
    sin, cos = math.sin(step), math.cos(step)
    matrix = np.asarray(entry["matrix"]).reshape(4, 4).T.copy()
    matrix[:3, :3] = matrix[:3, :3] @ np.array([[cos, 0, sin], [0, 1, 0], [-sin, 0, cos]])
    entry["fixedBasis"] = matrix[:3, :3].T.ravel().tolist()
    matrix[:3, :3] = np.eye(3)
    entry["matrix"] = matrix.T.ravel().tolist()
    uv_scale = layer.get("uvScale") if layer.get("enableUvScale") else [1, 1]
    uv_speed = layer.get("uvScrollSpeed") if layer.get("enableUvScroll") else [0, 0]
    if not all(isinstance(v, list) and len(v) == 2 and all(
            isinstance(x, (int, float)) and np.isfinite(x) for x in v) for v in (uv_scale, uv_speed)):
        return None
    entry["flow"] = {"speed": speed, "strength": strength, "uvScale": uv_scale, "uvSpeed": uv_speed}
    return entry


def _mesh_particle_geometry(geometry, glb, source_id):
    group = geometry.groups.get(source_id)
    # EVF_POSITION | EVF_NORMAL | EVF_TEXCOORD0 with optional packed RGBA8.
    if not group or group.get("vertexFormat") not in (0x0B, 0x0F) or group.get("indexFormat") not in (0, 1):
        return None
    vertices, indices = geometry.verts(source_id), geometry.indices(source_id)
    colors = group["vertexFormat"] == 0x0F
    uv = vertices[:, -2:]
    if (not len(vertices) or vertices.shape[1] != (9 if colors else 8)
            or not np.isfinite(vertices[:, :6]).all() or not np.isfinite(uv).all()
            or not indices or len(indices) % 3 or max(indices) >= len(vertices)):
        return None
    extra_attrs = None
    if colors:
        rgba = vertices.view(np.uint8)[:, 24:28]
        extra_attrs = {"COLOR_0": (rgba.tobytes(), 5121, "VEC4", True)}
    return glb.mesh(vertices[:, :3], vertices[:, 3:6], [uv], indices, None, extra_attrs=extra_attrs)


def _mesh_motion_curve(value, n, default, *, max_keys=8):
    """Read constant or authored Hermite/step properties without flattening the ramp."""
    if value is None:
        value = default
    if n == 1 and isinstance(value, (int, float)):
        value = [value]
    if (isinstance(value, (list, tuple)) and len(value) == n
            and all(isinstance(x, (int, float)) and np.isfinite(x) for x in value)):
        constants = np.array(value, dtype=float)
        return lambda _: constants
    if not (isinstance(value, list) and len(value) == n + 1 and value[0] == 2):
        raise ValueError("Unsupported mesh motion property")
    axes = [_native_curve(keys, allow_steps=True, max_keys=max_keys) for keys in value[1:]]
    if any(axis is None for axis in axes):
        raise ValueError("Unsupported mesh motion curve")

    def evaluate(time):
        result = []
        for keys, steps in axes:
            if time < keys[0][0]:
                result.append(keys[0][1])
                continue
            for i, (a, b) in enumerate(zip(keys, keys[1:])):
                if time >= b[0]:
                    continue
                d = b[0] - a[0]
                u = (time - a[0]) / d
                if steps & (1 << i):
                    result.append(a[1])
                else:
                    result.append((2*u**3 - 3*u**2 + 1)*a[1] + (u**3 - 2*u**2 + u)*d*a[2]
                                  + (-2*u**3 + 3*u**2)*b[1] + (u**3 - u**2)*d*b[3])
                break
            else:
                result.append(keys[-1][1])
        return np.array(result)
    return evaluate


def _mesh_motion_forces(layer):
    forces = []
    for force in layer.get("forces", ()):
        if not force["forceIsActive"]:
            continue
        kind, timing = force["forceType"], force["dragForceTimingType"]
        if (kind not in ("drag", "grav") or timing not in ("ovr_layer", "ovr_prt", "const", "seconds")
                or force["isGlobal"] or not force["dragForceInfinityRange"] or not force["worldAlign"]):
            raise ValueError("Unsupported mesh force")
        curve = _mesh_motion_curve(force["dragForceLine"], 3, [0, 0, 0])
        forces.append((kind, timing, float(force["startTime"]), float(force["endTime"]), curve))
    return forces


def _sample_mesh_birth_scalar(value, time, rng):
    """Evaluate a scalar at birth, including the client's uniform-random segment."""
    if isinstance(value, (int, float)) and np.isfinite(value):
        return float(value)
    if not (isinstance(value, list) and len(value) == 2 and value[0] == 2
            and isinstance(value[1], list) and value[1]):
        raise ValueError("Unsupported mesh birth property")
    axis = value[1]
    if any(not isinstance(key, list) or not key or key[0] not in (0, 1, 2, 3)
           or len(key) != (5 if key[0] in (2, 3) else 3)
           or not all(isinstance(v, (int, float)) and np.isfinite(v) for v in key) for key in axis):
        raise ValueError("Invalid mesh birth keys")
    if any(a[2] >= b[2] for a, b in zip(axis, axis[1:])):
        raise ValueError("Unordered mesh birth keys")
    if time < axis[0][2]:
        return axis[0][1]
    for a, b in zip(axis, axis[1:]):
        if time >= b[2]:
            continue
        if a[0] == 3:
            # Steam 11.22.0 scalar evaluator 0x8c92bf and Random 0x9064f0.
            # These are the widths at the two ends of the segment, not slopes.
            phase = (time - a[2]) / (b[2] - a[2])
            center = a[1] + (b[1] - a[1]) * phase
            width = a[3] + (a[4] - a[3]) * phase
            return center + (0.5 - rng.random()) * width
        return float(_mesh_motion_curve([2, [a, [1, b[1], b[2]]]], 1, [0])(time)[0])
    return axis[-1][1]


def _styled_mesh_entries(layer, emitter, transform, position, scale, duration, offset):
    """Point-born meshes with native material channels and a sampled local pose."""
    orient = layer.get("particleOrientation")
    single = layer.get("isSingle") is True
    if (emitter.get("type") != 0 or emitter.get("shortEffect") or orient not in (1, 8, 24)
            or layer.get("cullMode") not in (0, 2) or layer.get("blending") not in (1, 3)
            or layer.get("inheritPosition") is not True or layer.get("inheritChangesRotation") is not True
            or not any(layer.get(k) for k in ("enableFlow", "enableNoise", "enableMask", "enableUvScale", "enableUvScroll"))
            or any(layer.get(k) for k in (
                "velocity", "velocityVariation", "velocityOverLife", "forces", "simplifiedForces", "applyGlobalForces",
                "sizeVariation3d", "lifeVariation", "isLong", "useThreePointGradient",
                "enableAlphaRemap", "enableFlowAnimation", "enableNoiseAnimation",
                "flowSpeedVariation", "flowOffsetVariation", "flowSpeedOverLife", "flowOffsetOverLife",
                "noiseScaleVariation", "noiseUScrollSpeedVariation", "noiseVScrollSpeedVariation",
                "noiseScaleOverLife", "noiseUScrollSpeedOverLife", "noiseVScrollSpeedOverLife",
                "foregroundEffect", "waterDeformation",
            )) or (not single and layer.get("numberVariation")) or any(layer.get("pivotPoint3d") or ())):
        return None
    deform = layer.get("enableVertexAnimation") is True
    rate = 1 if single else layer.get("number")
    start, end, life = (layer.get(k) for k in ("startTime", "endTime", "life"))
    if not (all(isinstance(v, (int, float)) and np.isfinite(v) for v in (rate, start, end, life))
            and rate > 0 and 0 <= start < end and start < duration and 0 < life <= 6):
        return None
    if layer.get("isLooped"):
        if not single or life < duration or (not deform and any(
                layer.get(k) for k in ("deltaTime", "deltaVariation", "loopVariation"))):
            return None
    count = 1 if single else math.floor((min(end, duration) - start) * rate)
    if not 0 < count <= 64:
        return None
    try:
        size = _mesh_motion_curve(layer.get("size3d"), 3, [1, 1, 1])(0)
        size_curve = _mesh_motion_curve(layer.get("sizeOverLife3ds"), 3, [1, 1, 1])
        rot = _mesh_motion_curve(layer.get("angle3d"), 3, [0, 0, 0])(0)
        rot_variation = _mesh_motion_curve(layer.get("angleVariation3d"), 3, [0, 0, 0])(0)
        spin = _mesh_motion_curve(layer.get("spin3d"), 3, [0, 0, 0])(0)
        spin_variation = _mesh_motion_curve(layer.get("spinVariation3d"), 3, [0, 0, 0])(0)
        spin_curve = _mesh_motion_curve(layer.get("spinOverLife3ds", layer.get("spinOverLife3d")), 3, [1, 1, 1])
        uses_uv_speed = layer.get("enableUvScroll")
        uses_mask_speed = layer.get("enableMask") and layer.get("enableMaskUvScroll")
        uv_speed = _mesh_motion_curve(layer.get("uvScrollSpeed") if uses_uv_speed else None, 2, [0, 0])(0)
        mask_speed = _mesh_motion_curve(layer.get("maskUvScrollSpeed") if uses_mask_speed else None, 2, [0, 0])(0)
        uv_curve = _mesh_motion_curve(layer.get("uvScrollSpeedOverLife") if uses_uv_speed else None, 2, [1, 1])
        mask_curve = _mesh_motion_curve(layer.get("maskUvScrollSpeedOverLife") if uses_mask_speed else None, 2, [1, 1])
        mask_variation = _mesh_motion_curve(layer.get("maskUvScaleVariation") if deform and layer.get("enableMaskUvScale")
                                            else None, 2, [0, 0])(0)
    except (TypeError, ValueError):
        return None
    rgba = layer.get("colorOverLife", layer.get("colorRandom"))
    color, channels = _color(rgba)
    alpha = (rgba & 255) / 255 if isinstance(rgba, int) else 1.0
    if color is None:
        return None
    if channels is not None:
        if any(len(axis) != 1 for axis in channels):
            return None
        color = [axis[0][1] for axis in channels]
        alpha_curve = _native_curve(rgba[4], max_keys=64)
        if alpha_curve is None or len(alpha_curve[0]) != 1:
            return None
        alpha = alpha_curve[0][0][1]
    alpha_over_life = layer.get("alphaOverLife")
    alpha_segments = _particle_segments(alpha if alpha_over_life is None else alpha_over_life)
    if alpha_segments is None:
        return None
    basis = transform[:3, :3] / scale
    matrix = np.eye(4)
    matrix[:3, 3] = position
    rows = []
    rng = random.Random(layer.get("name", "")) if deform else random.Random(0)
    step = 1 / 60
    for i in range(count):
        birth = start if single else start + (i + 1) / rate
        vertex_birth = None
        if deform:
            # Generation is allowed strictly after start; a single particle
            # lives through the full effect, including later layer-loop windows.
            if single:
                birth = (math.floor(start / step) + 1) * step
                if not start < birth <= min(end, duration):
                    return None
            try:
                amplitude = _sample_mesh_birth_scalar(layer.get("vertexAnimationAmplitude", 0), birth, rng)
            except ValueError:
                return None
            vertex_birth = {"amplitude": amplitude, "maskScaleVariation": (mask_variation * rng.random()).tolist(),
                            "frameSeed": rng.getrandbits(32)}
        angle = np.radians(rot + rot_variation * rng.random())
        spin_step = np.radians(spin + spin_variation * rng.random())
        if layer.get("randomSpinDirection") and rng.random() < 0.5:
            spin_step *= -1
        texture_offset, mask_offset = np.zeros(2), np.zeros(2)
        keys = []
        for j in range(math.ceil(life / step) + 1):
            phase = min(1., j * step / life)
            if j:
                angle += spin_step * spin_curve(phase) * step
                texture_offset += uv_speed * uv_curve(phase) * step
                mask_offset += mask_speed * mask_curve(phase) * step
            keys.append([round(float(v), 7) for v in
                         (0, 0, 0, *angle, *(size * size_curve(phase)), *texture_offset, *mask_offset)])
        row = {"matrix": matrix.T.ravel().tolist(), "sortOrigin": position.tolist(),
                     "blend": "alpha" if layer["blending"] == 1 else "additive",
                     "doubleSided": layer["cullMode"] == 0, "ignoreWorldScale": True, "worldFacing": orient == 24,
                     "color": color, "alphaRamp": [[0, 1, 0, 0]], "alphaSteps": 0, "alphaSegments": alpha_segments,
                     "single": True, "rate": rate, "life": life, "start": birth, "end": birth + life,
                     "duration": duration, "offset": offset,
               "motion": {"step": step, "keys": keys, "facing": None if orient == 1 else basis.T.ravel().tolist()}}
        if vertex_birth is not None:
            row["vertexBirth"] = vertex_birth
        rows.append(row)
    return rows


def _native_mesh_sampler(glb, texture, sampler):
    # The client uses repeat (0x201150) or clamp in both axes (0x201155).
    if sampler not in (0x201150, 0x201155):
        raise ValueError("Unsupported native particle sampler")
    if sampler == 0x201155:
        clamp = {**glb.samplers[0], "wrapS": 33071, "wrapT": 33071}
        if clamp not in glb.samplers:
            glb.samplers.append(clamp)
        glb.textures[texture]["sampler"] = glb.samplers.index(clamp)
    return texture


def _styled_mesh_material(glb, game_data, layer, path, image, frames):
    deform = layer.get("enableVertexAnimation") is True

    def atlas_channel(path_key, sampler_key, animated=False):
        reference = layer.get(path_key)
        if not isinstance(reference, str):
            raise ValueError(f"Missing particle channel: {path_key}")
        image, rects = _atlas(game_data, reference)
        if len(rects) not in (1, len(frames) if animated else 1):
            raise ValueError("Mesh channel atlas must match the color animation")
        sampler = layer.get(sampler_key)
        texture = glb.image(("styledParticle", reference, sampler), image, "image/png")
        return _native_mesh_sampler(glb, texture, sampler), [rect[:4] for rect in rects]

    def vec2(key, enabled, fallback):
        value = layer.get(key, fallback) if layer.get(enabled) else fallback
        if not (isinstance(value, list) and len(value) == 2 and all(
                isinstance(v, (int, float)) and np.isfinite(v) for v in value)):
            raise ValueError(f"Invalid particle field {key}")
        return value

    if len(frames) != 1 and not deform:
        raise ValueError("Unsupported multi-frame styled mesh")
    sampler = layer.get("spriteSampler")
    texture = glb.image(("styledParticle", path, sampler), image, "image/png")
    material = {"texture": _native_mesh_sampler(glb, texture, sampler),
                "uvScale": vec2("uvScale", "enableUvScale", [1, 1])}
    if layer.get("enableFlow"):
        flow_texture, rects = atlas_channel("flowmapPath", "flowmapSampler")
        speed, strength = layer.get("flowSpeed"), layer.get("flowOffset")
        if not all(isinstance(v, (int, float)) and np.isfinite(v) for v in (speed, strength)):
            raise ValueError("Invalid mesh flow")
        material["flow"] = {"texture": flow_texture, "rect": rects[0], "speed": speed, "strength": strength,
                            "uvScale": [1, 1], "uvSpeed": [0, 0]}
    if layer.get("enableMask"):
        mask_texture, rects = atlas_channel("maskSpritePath", "maskSampler", deform)
        material["mask"] = {"texture": mask_texture, "frames": rects,
                            "scale": vec2("maskUvScale", "enableMaskUvScale", [1, 1])}
    if layer.get("enableNoise"):
        noise_texture, rects = atlas_channel("noisePath", "noiseSampler", deform)
        strength = layer.get("noiseScale", 1)
        speed = [layer.get(k, 0) for k in ("noiseUScrollSpeed", "noiseVScrollSpeed")] if layer.get("enableNoiseScroll") else [0, 0]
        if not all(isinstance(v, (int, float)) and np.isfinite(v) for v in (strength, *speed)):
            raise ValueError("Invalid mesh noise")
        material["noise"] = {"texture": noise_texture, "rect": rects[0], "strength": strength, "speed": speed}
        if len(rects) > 1:
            material["noise"]["frames"] = rects
    if deform:
        vertex_texture, rects = atlas_channel("vertexAnimationPath", "vertexAnimationSampler", True)
        amplitude = _particle_segments(layer.get("vertexAnimationAmplitudeOverLife", 1))
        fps = layer.get("frameOverLifeFPS", 0) if layer.get("frameOverLifeEnabled") else 0
        if (amplitude is None or not isinstance(fps, (int, float)) or not np.isfinite(fps) or fps < 0
                or layer.get("animSpeedOverLife") is not None or layer.get("enableFrameBlend")):
            raise ValueError("Unsupported vertex animation timing")
        material.update(fps=fps, frames=[rect[:4] for rect in frames], loopFrames=bool(layer.get("loopSpriteAnimation")))
        material["vertexAnimation"] = {"texture": vertex_texture, "frames": rects, "overLife": amplitude,
            "masked": bool(layer.get("enableVertexAnimationMask")),
            "scale": vec2("vertexAnimationUvScale", "enableVertexAnimation", [1, 1]),
            "speed": vec2("vertexAnimationUvScrollSpeed", "enableVertexAnimation", [0, 0]),
            "randomFrameOnStart": bool(layer.get("randomFrameOnStart"))}
    if slope := _soft_depth_slope(layer):
        material["softDepthSlope"] = slope
    if layer.get("useVertexColor"):
        material["vertexColors"] = True
    if layer.get("useFresToAlpha"):
        bias, power = layer.get("fresToAlphaBias", 0), layer.get("fresToAlphaPower")
        if not (isinstance(bias, (int, float)) and 0 <= bias <= 1
                and isinstance(power, (int, float)) and np.isfinite(power) and power > 0):
            raise ValueError("Invalid mesh Fresnel")
        material["fresnel"] = [bias, power]
    return material


def _constant_particle_forces(layer, life):
    """World-aligned, infinite-range forces with constant properties."""
    result = []
    for force in layer.get("forces") or ():
        if force.get("forceIsActive") is False:
            continue
        kind, power = force.get("forceType"), force.get("dragForceLine")
        if kind not in ("drag", "grav"):
            # Wind forces are handled by the separate wind stack. An unsupported
            # wind must not hide a supported drag/gravity entry in the same layer.
            continue
        start, end = force.get("startTime"), force.get("endTime")
        if (force.get("isGlobal") or not force.get("worldAlign")
                or not force.get("dragForceInfinityRange") or force.get("killParticles")
                or not isinstance(power, list) or len(power) != 3
                or not all(isinstance(v, (int, float)) and np.isfinite(v) for v in (*power, start, end))
                or not 0 <= start <= end or not isinstance(life, (int, float)) or life > 6):
            return []
        if any(power):
            result.append({"mode": 1 if kind == "drag" else 2, "power": power, "window": [start, end]})
    return result if len(result) <= 4 else []


def _rate_sprite_layer(layer):
    """Adapt the exact curve payload for the shared analytical sprite renderer."""
    result = layer.copy()
    # Stripe parameters are retained in SC2 defaults even for ordinary quads.
    # Their use is selected by layerType, never by the numerical field value.
    if layer.get("layerType") == "particles":
        result["stripeLifetime"] = 0
        result["stripeStartSize"] = 0
    life = (layer.get("life") or 0) + (layer.get("lifeVariation") or 0) if all(
        isinstance(layer.get(key, 0) or 0, (int, float)) for key in ("life", "lifeVariation")) else None
    if forces := _constant_particle_forces(layer, life):
        result["_constantForces"] = forces
    simple = layer.get("simplifiedForces")
    if isinstance(simple, list) and len(simple) == 1 and life is not None and life <= 6:
        force = simple[0]
        line = force.get("force")
        if (isinstance(line, list) and len(line) == 4 and line[0] == 2
                and not force.get("forceOverLife") and isinstance(force.get("worldAlign"), bool)):
            axes = [_curve_keys(axis) for axis in line[1:]]
            if all(axis and len(axis) <= 8 for axis in axes):
                result["_simpleForce"] = {"axes": axes, "world": force["worldAlign"]}
                result["simplifiedForces"] = []
    if layer.get("useFresToAlpha"):
        bias, power = layer.get("fresToAlphaBias"), layer.get("fresToAlphaPower")
        if (isinstance(bias, (int, float)) and 0 <= bias <= 1
                and isinstance(power, (int, float)) and np.isfinite(power) and power > 0):
            result["_fresnel"] = [bias, power]
            result["useFresToAlpha"] = False
    for field, index, target in (("sizeOverLife3ds", 1, "_sizeXSegments"),
                                 ("sizeOverLife3ds", 2, "_sizeYSegments"),
                                 ("spinOverLife3d", 3, "_spinSegments")):
        curve = layer.get(field)
        if isinstance(curve, list) and len(curve) == 4 and curve[0] == 2:
            axis = curve[index]
            if any(key[0] != 1 for key in axis if key) and (segments := _particle_segments([2, axis])):
                result[target] = segments
    if size := result.get("sizeOverLife3ds"):
        if result.get("_sizeXSegments") or result.get("_sizeYSegments"):
            size = list(size)
            for index, key in ((1, "_sizeXSegments"), (2, "_sizeYSegments")):
                if result.get(key):
                    size[index] = [[1, 1., 0.]]
            result["sizeOverLife3ds"] = size
    return result


def _stripe_row(layer, emitter, effect, matrix, texture_atlas, offset, lod, parent=None):
    """Export an authored stripe material and its emitter contract together."""
    if (layer.get("layerType") != "particlesStripe" or emitter.get("type") != 0
            or emitter.get("shortEffect") or layer.get("particleOrientation") not in (1, 17, 32, 48)
            or layer.get("blending") != 1 or layer.get("spriteSampler") != 0x201150
            or any(layer.get(k) for k in ("forces", "simplifiedForces", "isLooped", "enableFlow", "enableMask",
                   "enableNoise", "enableAlphaRemap", "enableVertexAnimation", "useThreePointGradient",
                   "useFresToAlpha", "frameOverLifeEnabled", "inheritPosition", "velocityOverLife", "velocityVariation"))):
        return None
    speed = layer.get("velocity", 0)
    direction = emitter.get("emissionVector", [0, 0, 1])
    if not isinstance(speed, (int, float)) or not np.isfinite(speed):
        return None
    if speed and (emitter.get("emissionRange") or emitter.get("emissionVelocityVector") is not None
            or not isinstance(direction, list) or len(direction) != 3
            or not all(isinstance(v, (int, float)) and np.isfinite(v) for v in direction)):
        return None
    path = layer.get("spritePath")
    if not isinstance(path, str):
        return None
    texture, frames = texture_atlas(path, layer["spriteSampler"])
    if len(frames) != 1 or frames[0][1] != 0 or frames[0][3] != 1:
        # Along the length, the shipped texture repeats with the sprite sampler.
        return None

    def color_keys(value):
        if isinstance(value, int):
            return [_particle_segments(((value >> shift) & 255) / 255) for shift in (24, 16, 8, 0)]
        if value is None:
            return [_particle_segments(1)] * 4
        if not isinstance(value, list) or len(value) != 5 or value[0] != 2:
            raise ValueError("Invalid stripe color")
        return [_particle_segments([2, keys]) for keys in value[1:]]

    width = _particle_segments(layer.get("stripeSizeOverLifeProp", 1))
    color = color_keys(layer.get("stripeColorOverLife"))
    tint = color_keys(layer.get("colorRandom"))
    if width is None or not all((*color, *tint)) or layer.get("colorOverLife") is not None:
        return None
    scalars = {k: layer.get(source, default) for k, source, default in (
        ("life", "stripeLifetime", None), ("width", "stripeStartSize", None), ("step", "stripeVertexSpawnStep", None),
        ("tile", "stripeTextureTileOverLife", 1), ("scrollU", "stripeUScrollSpeed", 0),
        ("scrollV", "stripeVScrollSpeed", 0), ("fadeFront", "stripeFadeDistanceFromFront", 0),
        ("fadeBack", "stripeFadeDistanceFromBack", 0), ("alpha", "alphaOverLife", 1),
        ("start", "startTime", 0), ("end", "endTime", None))}
    if not (all(isinstance(v, (int, float)) and np.isfinite(v) for v in scalars.values())
            and 0 < scalars["life"] <= 6 and scalars["width"] > 0 and scalars["step"] > 0
            and 0 <= scalars["start"] < scalars["end"]):
        return None
    active = layer.get("activeLODS")
    if not isinstance(active, list) or len(active) != 4 or not all(type(v) is bool for v in active):
        return None
    if parent is not None:
        active = [a and b for a, b in zip(active, parent["lodMask"], strict=True)]
        parent = {k: v for k, v in parent.items() if k != "lodMask"}
    row = {**scalars, "texture": texture, "rect": frames[0][:4], "matrix": matrix.T.ravel().tolist(),
           "widthCurve": width, "color": color, "tint": tint, "basis": layer["particleOrientation"],
           "blend": ATTACHMENT_BLENDING[layer["blending"]], "perspective": bool(layer.get("usePerspectiveMapping")),
           "randomOffset": bool(layer.get("randomOffsetOnStart")), "offset": offset,
           "prewarm": effect["pe.startFromTime"], "duration": effect["pe.effectDuration"],
           "softDepthSlope": _soft_depth_slope(layer), "parent": parent,
           "nodeVelocity": [v * speed for v in direction] if speed else [0, 0, 0]}
    if lod is not None:
        row["lod"] = {"distances": lod, "active": active}
    return row


def _stripe_parent(layer, emitter):
    """Normalize radial sphere parents with the explicit infinite local forces."""
    if (layer.get("layerType") != "superEmitter" or layer.get("isSingle") or layer.get("isLooped")
            or layer.get("inheritPosition") is not True or emitter.get("type") != 4
            or emitter.get("shortEffect") or emitter.get("generateOnSurface") is not True
            or emitter.get("shockwaveMode") != 1 or emitter.get("emissionVelocityVector") is not None
            or any(layer.get(k) for k in ("velocityOverLife", "simplifiedForces", "applyGlobalForces"))):
        return None
    direction = emitter.get("emissionVector")
    basis = _emission_quat(direction)
    if basis is None:
        return None
    values = {k: node.get(field, default) for k, node, field, default in (
        ("rate", layer, "number", None), ("rateVariation", layer, "numberVariation", 0),
        ("life", layer, "life", None), ("lifeVariation", layer, "lifeVariation", 0),
        ("speed", layer, "velocity", 0), ("speedVariation", layer, "velocityVariation", 0),
        ("start", layer, "startTime", 0), ("end", layer, "endTime", None),
        ("radius", emitter, "radius", None))}
    if not (all(isinstance(v, (int, float)) and np.isfinite(v) and v >= 0 for v in values.values())
            and 0 < values["rate"] + values["rateVariation"] <= 120 and 0 < values["life"] <= 6
            and values["life"] + values["lifeVariation"] <= 6 and values["end"] > values["start"]):
        return None
    forces = []
    for force in layer.get("forces") or ():
        if not force.get("forceIsActive"):
            continue
        kind = force.get("forceType")
        timing = force.get("dragForceTimingType")
        if (kind not in ("drag", "wind", "pointgr") or timing not in ("const", "ovr_prt", "ovr_layer", "seconds")
                or force.get("worldAlign") or force.get("isGlobal")
                or not force.get("dragForceInfinityRange")):
            return None
        power = force.get("dragForceLine")
        if isinstance(power, list) and len(power) == 4 and power[0] == 2:
            curves = [_particle_segments([2, axis]) for axis in power[1:]]
        elif isinstance(power, list) and len(power) == 3:
            curves = [_particle_segments(axis) for axis in power]
        else:
            return None
        if not all(curves):
            return None
        forces.append({"kind": kind, "timing": timing, "power": curves,
            "direction": force.get("forceDirection"),
            "center": force.get("dragForcePosition"), "radius": force.get("pointGravityRadius"),
            "randomTarget": bool(force.get("pointGravityUseRandomPointsOnSphere")),
            "kill": bool(force.get("killParticles")),
            "turbulence": _particle_segments(force.get("turbulenceLine", 0)),
            "turbulenceFrequency": force.get("windTurbulenceFrequency", 0),
            "frequency": force.get("forceWindFreq", 0), "bias": force.get("forceWindBias", 1),
            "backward": force.get("backwardTurbulenceProbability", 0),
            "velocityTurbulence": bool(force.get("isVelocityTurbulence"))})
    return {**values, "basis": basis, "power": math.hypot(*direction), "forces": forces,
            "lodMask": layer["activeLODS"]}


def _nested_point_sprites(layer, emitter, transform, position, scale, duration, offset, read_atlas, *,
                          socket_pose=None):
    """Propagate the finite parent trajectory into its inherited single sprites."""
    inner = layer.get("innerEmitter")
    direction = emitter.get("emissionVector")
    rotation = _emission_quat(direction)
    if (not isinstance(inner, dict) or emitter.get("type") != 0 or inner.get("type") != 0
            or rotation is None or emitter.get("shortEffect") or inner.get("shortEffect")
            or emitter.get("emissionVelocityVector") or layer.get("isLooped")
            or any(layer.get(key) for key in ("lifeVariation", "numberVariation", "sizeOverLife3ds",
                                             "simplifiedForces", "applyGlobalForces"))):
        return [], False
    start, end, rate, life = (layer.get(k) for k in ("startTime", "endTime", "number", "life"))
    if not (all(isinstance(v, (int, float)) and np.isfinite(v) for v in (start, end, life))
            and 0 <= start < end <= duration and 0 < life <= 6):
        return [], False
    step = 1 / 60
    if layer.get("isSingle") is True:
        # A single parent spawns on its first eligible update. Limit this
        # path to windows that close before it can need a replacement.
        first = (math.floor(start / step) + 1) * step
        if first > end or first + life <= end:
            return [], False
        births = [first]
    else:
        if not isinstance(rate, (int, float)) or not np.isfinite(rate) or rate <= 0:
            return [], False
        count = math.floor((end - start) * rate)
        if not 0 < count <= 64:
            return [], False
        births = [start + (i + 1) / rate for i in range(count)]
    try:
        speed_at = _mesh_motion_curve(layer.get("velocityOverLife"), 1, 1)
        speed = _mesh_motion_curve(layer.get("velocity"), 1, 0)
        speed_variation = _mesh_motion_curve(layer.get("velocityVariation"), 1, 0)
        size = _mesh_motion_curve(layer.get("size3d"), 3, [1, 1, 0])
        size_variation = _mesh_motion_curve(layer.get("sizeVariation3d"), 3, [0, 0, 0])
        forces = _mesh_motion_forces(layer)
    except (TypeError, ValueError, KeyError):
        return [], False
    if any(f.get("forceType") == "drag" and f.get("forceIsActive") and not (
            isinstance(f.get("dragForceLine"), list) and len(f["dragForceLine"]) == 3
            and all(isinstance(v, (int, float)) for v in f["dragForceLine"])
            and f["dragForceLine"][0] == f["dragForceLine"][1] == f["dragForceLine"][2])
            for f in layer.get("forces") or ()):
        return [], False
    cone = emitter.get("emissionRange", 0)
    if not isinstance(cone, (int, float)) or not 0 <= cone <= 360:
        return [], False
    rows, complete = [], True
    children = []
    for child in inner.get("layers", []):
        if child.get("isDisabled"):
            continue
        path = child.get("spritePath")
        if (not isinstance(path, str) or child.get("inheritPosition") is not True
                or child.get("particleOrientation") != 1 or child.get("isSingle") is not True
                or child.get("colorRandom") is not None and not isinstance(child["colorRandom"], int)):
            complete = False
            continue
        try:
            tex, frames = read_atlas(path)
        except (ValueError, OSError, UnicodeError):
            complete = False
            continue
        tint = child
        if "colorRandom" in child and "colorOverLife" not in child:
            tint = {**child, "colorOverLife": child["colorRandom"]}
        children.append((tint, tex, frames))
    axis = np.array(rotation[:3])
    rng = random.Random(0)
    for birth in births:
        origin, basis = position, transform[:3, :3] / scale
        if socket_pose is not None:
            pose = socket_pose(offset + birth)
            sampled_scale = _uniform_scale(pose)
            if sampled_scale is None or not math.isclose(sampled_scale, scale, rel_tol=1e-6, abs_tol=1e-6):
                complete = False
                continue
            origin, basis = pose[:3, 3], pose[:3, :3] / sampled_scale
        theta = math.radians(cone) * 0.5 * rng.random()
        phi = math.tau * rng.random()
        emit = np.array([math.cos(phi) * math.sin(theta), math.sin(phi) * math.sin(theta), math.cos(theta)])
        cross = 2 * np.cross(axis, emit)
        emit += rotation[3] * cross + np.cross(axis, cross)
        velocity = (basis @ emit) * math.hypot(*direction) * (speed(birth) + speed_variation(birth)*rng.random())[0]
        size_factor = size(birth) + size_variation(birth) * rng.random()
        motion = np.zeros(3)
        keys = []
        for j in range(math.ceil(life / step) + 1):
            age = j * step
            over = min(age/life, 1.)
            if j:
                motion += velocity * speed_at(over)[0] * step
                layer_time = birth + age - start
                for kind, timing, a, b, curve in forces:
                    if a <= layer_time <= b:
                        time = {"ovr_prt": over, "ovr_layer": layer_time/(end-start), "seconds": age, "const": 0}[timing]
                        power = curve(time) * step
                        if kind == "drag":
                            velocity *= np.maximum(0, 1-power)
                        else:
                            velocity[2] -= power[0]
            keys.append(motion.tolist())
        for child, texture, frames in children:
            entry = _sprite_entry(child, inner, origin, None, texture, frames, duration, offset + birth, scale,
                                  native_life=True)
            # Child groups using independent births or waiting for a parent's death
            # need their own timeline. This path supports one inherited sprite.
            if entry is None or entry["start"] != 0 or entry["life"] != life or entry["end"] > life:
                complete = False
                continue
            entry["size"] = [x * y for x, y in zip(entry["size"], size_factor[:2], strict=True)]
            entry["follow"] = {"step": step, "keys": keys}
            entry["sortOrigin"] = origin.tolist()
            rows.append(entry)
    return rows, complete


def _moving_mesh_entries(layer, emitter, transform, position, scale, duration, offset):
    """A short point burst with independent mesh poses and world-aligned forces."""
    orient = layer.get("particleOrientation")
    if (emitter.get("type") != 0 or emitter.get("shortEffect") or emitter.get("emissionVelocityVector")
            or any(emitter.get(k) for k in ("generateOnSurface", "colorOverLife"))
            or orient not in (1, 8) or layer.get("cullMode") != 2 or layer.get("blending") not in (1, 3)
            or any(layer.get(k) for k in (
                "isSingle", "isLooped", "isLong", "numberVariation", "simplifiedForces", "applyGlobalForces",
                "sizeVariation3d", "frameOverLifeEnabled", "randomFrameOnStart",
                "enableFlow", "enableMask", "enableNoise", "enableAlphaRemap", "enableVertexAnimation",
                "enableUvScale", "enableUvScroll", "useVertexColor", "useFresToAlpha", "useThreePointGradient",
                "softParticles", "foregroundEffect", "waterDeformation", "inheritChangesScale",
            )) or any(layer.get("pivotPoint3d") or ())):
        return None
    # Choose the moving class by authored speed/force/spin flags.
    if not any(layer.get(k) for k in ("velocity", "velocityVariation", "forces", "spin3d")):
        return None
    start, end, rate, life = (layer.get(k) for k in ("startTime", "endTime", "number", "life"))
    if not (all(isinstance(v, (int, float)) and np.isfinite(v) for v in (start, end, rate, life))
            and 0 <= start < end <= duration and rate > 0 and life > 0):
        return None
    variation = layer.get("lifeVariation") or 0.0
    direction = emitter.get("emissionVector")
    emission = _emission_quat(direction)
    cone = emitter.get("emissionRange") or 0
    count = math.floor((end - start) * rate)
    if (emission is None or not isinstance(cone, (int, float)) or not 0 <= cone <= 360
            or not isinstance(variation, (int, float)) or variation < 0
            or not 0 < count <= 64 or not 0 < life + variation <= 6):
        return None
    try:
        size = _mesh_motion_curve(layer.get("size3d"), 3, [1, 1, 1])(0)
        size_over = _mesh_motion_curve(layer.get("sizeOverLife3ds"), 3, [1, 1, 1])
        angle = _mesh_motion_curve(layer.get("angle3d"), 3, [0, 0, 0])(0)
        angle_var = _mesh_motion_curve(layer.get("angleVariation3d"), 3, [0, 0, 0])(0)
        spin = _mesh_motion_curve(layer.get("spin3d"), 3, [0, 0, 0])(0)
        spin_var = _mesh_motion_curve(layer.get("spinVariation3d"), 3, [0, 0, 0])(0)
        spin_over = _mesh_motion_curve(layer.get("spinOverLife3ds", layer.get("spinOverLife3d")), 3, [1, 1, 1])
        speed = _mesh_motion_curve(layer.get("velocity"), 1, 0)
        speed_var = _mesh_motion_curve(layer.get("velocityVariation"), 1, 0)
        speed_over = _mesh_motion_curve(layer.get("velocityOverLife"), 1, 1)
        forces = _mesh_motion_forces(layer)
    except (TypeError, ValueError, KeyError):
        return None
    rgba = layer.get("colorOverLife", layer.get("colorRandom"))
    color, channels = _color(rgba)
    alpha = (rgba & 255) / 255 if isinstance(rgba, int) else 1.0
    if color is None:
        return None
    if channels is not None:
        if any(len(axis) != 1 for axis in channels):
            return None
        color = [axis[0][1] for axis in channels]
        native_alpha = _native_curve(rgba[4], max_keys=64)
        if native_alpha is None or len(native_alpha[0]) != 1:
            return None
        alpha = native_alpha[0][0][1]
    raw_alpha = layer.get("alphaOverLife", alpha)
    if isinstance(raw_alpha, (int, float)):
        ramp, steps = [[0, raw_alpha, 0, 0]], 0
    elif isinstance(raw_alpha, list) and len(raw_alpha) == 2 and raw_alpha[0] == 2:
        curve = _native_curve(raw_alpha[1], allow_steps=True, max_keys=64)
        if curve is None:
            return None
        ramp, steps = curve
    else:
        return None
    if len(ramp) > 8:
        return None

    basis = transform[:3, :3] / scale
    matrix = np.eye(4)
    matrix[:3, 3] = position
    axis = np.array(emission[:3])
    rows = []
    rng = random.Random(0)
    step = 1 / 60
    for i in range(count):
        birth = start + (i + 1) / rate
        lifetime = life + variation * rng.random()
        theta = math.radians(cone) * 0.5 * rng.random()
        phi = math.tau * rng.random()
        velocity = np.array([math.cos(phi) * math.sin(theta), math.sin(phi) * math.sin(theta), math.cos(theta)])
        cross = 2 * np.cross(axis, velocity)
        velocity += emission[3] * cross + np.cross(axis, cross)
        velocity = basis @ velocity * math.hypot(*direction) * (speed(birth) + speed_var(birth) * rng.random())[0]
        rotation = np.radians(angle + angle_var * rng.random())
        spin_step = np.radians(spin + spin_var * rng.random())
        if layer.get("randomSpinDirection") and rng.random() < 0.5:
            spin_step *= -1
        displacement = np.zeros(3)
        keys = []
        for j in range(math.ceil(lifetime / step) + 1):
            age = j * step
            over_life = min(age / lifetime, 1.0)
            if j:
                displacement += velocity * speed_over(over_life)[0] * step
                rotation += spin_step * spin_over(over_life) * step
                for kind, timing, t0, t1, curve in forces:
                    loop_time = birth + age - start
                    if not t0 <= loop_time <= t1:
                        continue
                    t = {"ovr_prt": over_life, "ovr_layer": loop_time / (end-start),
                         "seconds": age, "const": 0.0}[timing]
                    power = curve(t) * step
                    if kind == "drag":
                        velocity *= np.maximum(0.0, 1.0 - power)
                    else:
                        velocity[2] -= power[0]
            keys.append([round(float(v), 7) for v in (*displacement, *rotation, *(size * size_over(over_life)))])
        rows.append({"matrix": matrix.T.ravel().tolist(), "sortOrigin": position.tolist(),
                     "blend": "alpha" if layer["blending"] == 1 else "additive",
                     "color": color, "alphaRamp": ramp, "alphaSteps": steps, "single": True,
                     "rate": rate, "life": lifetime, "start": birth, "end": birth + lifetime,
                     "duration": duration, "offset": offset,
                     "motion": {"step": step, "keys": keys, "facing": None if orient == 1 else basis.T.ravel().tolist()}})
    return rows


def _relaxed_layer(layer: dict) -> dict:
    """Relax client-only layer features the analytic attachment renderer omits.

    The map exporter is intentionally strict because map particles are
    contract-verified. Attachments include view-dependent, stretched and
    force-driven layers; keep their sprite/curves but drop terms the shared
    ambient particle shader cannot represent (forces, stripes, flow/mask,
    perspective/stripe orientation), and use camera-facing quads.
    """
    out = dict(layer)
    out["forces"] = []
    out["simplifiedForces"] = []
    if layer.get("isSingle") is not True:
        out["particleOrientation"] = 1
    for key in ("applyGlobalForces", "isLooped", "randomOffsetOnStart",
                "useFresToAlpha", "usePerspectiveMapping", "useThreePointGradient",
                "useVertexColor", "foregroundEffect", "enableUvScale", "enableUvScroll",
                "enableMaskUvScale", "enableMaskUvScroll", "enableFlowAnimation",
                "enableNoiseScroll", "enableFlow", "enableMask", "enableNoise",
                "enableAlphaRemap", "enableVertexAnimation", "waterDeformation",
                "spinOverLife", "sizeOverLifeXY"):
        if key in out:
            out[key] = False if isinstance(out.get(key), bool) else None
    for key in ("stripeLifetime", "stripeStartSize"):
        if key in out:
            out[key] = 0
    # Authored 3D size curves may use bezier/4-component keys and mismatched
    # axes; the shared billboard shader only has paired x/y curves. Keep the
    # base size so the effect remains visible instead of dropping the layer.
    out["sizeOverLife3ds"] = None
    return out


def _relaxed_emitter(emitter: dict) -> dict:
    out = dict(emitter)
    if out.get("emissionVelocityVector") is not None:
        out["emissionVelocityVector"] = None
    return out


def _particle_joint_bindings(scene: dict, joints_by_entity: dict[int, dict[str, int]]):
    """Resolve pe.attachementToJoint on the direct parent's skeleton (11.22.0, 0xafc051)."""
    bindings = {}

    def visit(entity):
        joints = joints_by_entity.get(id(entity), {})
        skeleton = entity_components(entity).get("SkeletonComponent", {}).get("joints", {})
        for child in nested(entity):
            comps = entity_components(child)
            uid = comps.get("ParticleEffectComponent", {}).get("pe.attachementToJoint")
            if isinstance(uid, str) and uid:
                transform = compose_static(None, comps.get("TransformComponent"))
                joint = joints.get(uid)
                # Steam 11.22.0 0xafc0c6..0xafc162: a missing UID skips only
                # the joint override. The emitter continues in its own entity space.
                if joint is not None or any(j.get("joint.uid") == uid
                                            for j in skeleton.values() if isinstance(j, dict)):
                    bindings[id(child)] = (joint, np.eye(4) if transform is None else transform)
            visit(child)

    visit(scene)
    return bindings


def _finite_spawn_windows(entry: dict) -> list[dict]:
    """Give overlapping finite bursts independent particle lifetimes."""
    window, repeats = entry.get("spawnWindow"), entry.get("repeatCount")
    if window is None or repeats is None or entry.get("prewarm"):
        return [entry]
    period = entry["duration"]
    last_death = window[1] + entry["life"] + entry["lifeVariation"]
    if last_death <= period:
        return [entry]
    # Reuse a burst track only once all its live particles have expired.
    # Interleaving the tracks keeps the original cadence across the effect.
    tracks = min(repeats, math.ceil(last_death / period))
    duration = last_death if tracks == repeats else tracks * period
    return [{**entry, "duration": duration, "offset": entry["offset"] + i * period,
             "repeatCount": (repeats - i + tracks - 1) // tracks}
            for i in range(tracks)]


def _inherited_socket_rate(entry, layer, effect, binding, rotation, offset, scale):
    """Stationary, continuously emitted billboards inheriting the live joint frame."""
    if (binding is None or effect.get("pe.inheritScale") is not False or layer.get("layerType") != "particles"
            or layer.get("inheritPosition") is not True or layer.get("inheritChangesRotation") is not True
            or layer.get("inheritChangesScale") is not False or layer.get("particleOrientation") != 1
            or layer.get("startTime") != 0 or layer.get("endTime") != entry["duration"]
            or any(layer.get(k) for k in ("isLooped", "forces", "simplifiedForces", "applyGlobalForces"))
            or any(entry.get(k) for k in ("speed", "speedVariation", "prewarm", "repeatCount", "countVariation"))
            or not math.isclose(scale, 1., abs_tol=1e-6)):
        return None
    joint, local = binding
    if rotation is not None:
        local = local @ rotation
    size = _uniform_scale(local)
    if size is None:
        return None
    axes = local[:3, :3] / size
    if not np.allclose(axes.T @ axes, np.eye(3), atol=1e-6) or np.linalg.det(axes) <= 0:
        return None
    # Translation is in joint-local units. Normalize the world basis only for
    # particle dimensions, after applying the full local transform to the center.
    center = local[:3, 3] + local[:3, :3] @ offset
    basis = _matrix_quat(axes)
    if basis is None or not np.isfinite(center).all():
        return None
    return joint, {**entry, "position": center.tolist(), "basis": basis, "ignoreWorldScale": True}


def _owns_joint(nodes, branch, joint):
    """A joint in another visibility branch cannot own this layer."""
    if branch is None:
        return True
    pending = [branch]
    while pending:
        index = pending.pop()
        if index == joint:
            return True
        pending.extend(nodes[index].get("children", ()))
    return False


def _socket_rate_windows(entry, socket_pose, emitter_matrix, scale):
    """Bake object-space pose deltas for the explicit births of a finite rate layer."""
    window = entry.get("spawnWindow") or entry.get("birthWindow")
    repeats = entry.get("repeatCount")
    if window is None or repeats is None or entry.get("prewarm") or entry.get("countVariation") or entry.get("simpleForce"):
        return []
    start, end = window
    count = math.floor((end - start) * entry["count"])
    if not 0 < count <= 8192:  # The rate renderer's per-emitter instance budget.
        return []
    period = entry["duration"]
    duration = max(period, end + entry["life"] + entry["lifeVariation"])
    original_axes = emitter_matrix[:3, :3] / scale
    rows = []
    for cycle in range(repeats):
        offset = entry["offset"] + cycle * period
        poses = []
        for i in range(count):
            pose = socket_pose(offset + start + (i + 1) / entry["count"])
            sampled_scale = _uniform_scale(pose)
            if sampled_scale is None or not math.isclose(sampled_scale, scale, rel_tol=1e-6, abs_tol=1e-6):
                return []
            rotation = _matrix_quat(pose[:3, :3] / sampled_scale @ original_axes.T)
            if rotation is None:
                return []
            poses.append([*(pose[:3, 3] - entry["position"]).tolist(), *rotation])
        row = {**entry, "spawnWindow": window, "duration": duration, "offset": offset, "repeatCount": 1,
               "socketBirthPoses": poses}
        row.pop("birthWindow", None)
        rows.append(row)
    return rows


def export_attachment_particles(scene: dict, source: Path, glb, game_data: Path,
                                *, initial_transform=None, track_pose=False, effect_starts=None,
                                allow_legacy_approximation=False, static_preview=False,
                                motion_starts=None,
                                joint_nodes: dict[int, dict[str, int]] | None = None,
                                mesh_entries: list[dict] | None = None,
                                branch_nodes: dict[int, int] | None = None,
                                stripe_entries: list[dict] | None = None,
                                live_socket_rates=False,
                                ) -> tuple[list[dict], list[dict], dict]:
    """Return normalized particle entries and diagnostics for one attachment SC2."""
    emitters = {}
    for node in scene.get("#dataNodes", []):
        if node.get("##name") == "ParticleEmitterNode":
            raw = decode_bytes(node.get("#id"))
            if raw is not None and len(raw) == 8:
                emitters[int.from_bytes(raw, "little")] = node
    entries = []
    sprites = []
    stats = Counter()
    atlas_cache: dict[str, tuple[int, list[list[float]]] | None] = {}
    preview_starts = (_preview_particle_starts(scene) or None) if effect_starts is None else effect_starts
    # Static skin previews keep their existing layer support when supplied
    # with an explicit schedule for scene Added.
    relaxed = preview_starts is None or static_preview or allow_legacy_approximation
    bindings = _particle_joint_bindings(scene, joint_nodes) if joint_nodes is not None else {}
    live_sockets = {}
    sockets = particle_socket_poses(scene, source, motion_starts, initial_transform,
                                    joint_nodes=joint_nodes, live=live_sockets if live_socket_rates else None)
    geometry = None
    mesh_cache = {}
    geometry_path = source.with_name(source.name.replace(".sc2.dvpl", ".scg.dvpl"))

    sprite_seed = 0

    def load_atlas(reference: str):
        if reference not in atlas_cache:
            try:
                atlas_cache[reference] = _atlas(game_data, reference)
            except (OSError, ValueError, UnicodeError):
                atlas_cache[reference] = None
        return atlas_cache[reference]

    def stripe_atlas(reference, sampler):
        result = load_atlas(reference)
        if result is None:
            raise ValueError(f"Missing particle atlas: {reference}")
        data, rects = result
        return glb.image(("attachmentStripe", reference, sampler), data, "image/png"), rects

    def read_atlas(reference):
        result = load_atlas(reference)
        if result is None:
            raise ValueError(f"Missing particle atlas: {reference}")
        data, rects = result
        return glb.image(("attachmentParticle", reference), data, "image/png"), rects

    for entity, comps, m, anchor, preview_delay, branch in _active_particle_entities(
            scene, initial_transform, preview_starts=preview_starts, branch_nodes=branch_nodes):
        extras = glb.nodes[branch].setdefault("extras", {}) if branch is not None else None
        effect = comps.get("ParticleEffectComponent")
        if not effect:
            continue
        joint = None
        if binding := bindings.get(id(entity)):
            joint, m = binding
            if joint is None or effect.get("pe.inheritScale") is not False:
                stats["unsupported_particle_joint"] += 1
                continue
        duration = effect.get("pe.effectDuration")
        if not (isinstance(duration, (int, float)) and np.isfinite(duration) and duration > 0):
            stats["skipped_duration"] += 1
            continue
        preview = preview_delay if isinstance(preview_delay, EffectStart) else None
        authored_repeats = effect.get("pe.repeatsCount")
        if authored_repeats != 0xFFFFFFFF and not (
                preview is not None and isinstance(authored_repeats, int) and authored_repeats > 0):
            stats["skipped_trigger"] += 1
            continue
        repeats = preview.repeats if preview is not None else None
        if authored_repeats != 0xFFFFFFFF:
            repeats = min(authored_repeats, repeats) if repeats is not None else authored_repeats
        start_from = effect.get("pe.startFromTime")
        if not (isinstance(start_from, (int, float)) and np.isfinite(start_from) and start_from >= 0):
            stats["skipped_trigger"] += 1
            continue
        scale = 1.0 if joint is not None else _uniform_scale(m)
        if scale is None:
            stats["skipped_scale"] += 1
            continue
        try:
            _, quat, _ = matrix_trs(m)
        except ValueError:
            stats["skipped_scale"] += 1
            continue
        lod = None
        if effect_starts is not None and "LodComponent" in comps:
            distances = comps["LodComponent"].get("lc.loddist", {})
            lod = [distances.get(f"distance{i}") for i in range(4)]
            if (not all(isinstance(v, (int, float)) and np.isfinite(v) for v in lod)
                    or any(a > b for a, b in zip(lod, lod[1:]))):
                stats["unsupported_sprite_lod"] += 1
                continue
        effect_transform = m
        for instance in effect.get("pe.emitters", []):
            emitter = _emitter(emitters, instance)
            if not emitter:
                stats["skipped_emitter"] += 1
                continue
            rotation = instance.get("emitter.rotation")
            rotated = None
            m = effect_transform
            if rotation not in (None, [0.0, 0.0, 0.0, 1.0]):
                rotated = compose_static(None, {"tc.localRotation": rotation})
                if rotated is None:
                    stats["skipped_emitter_rotation"] += 1
                    continue
                m = m @ rotated
            local = instance.get("emitter.position")
            if not (isinstance(local, (list, tuple)) and len(local) == 3
                    and all(np.isfinite(v) for v in local)):
                stats["skipped_emitter_position"] += 1
                continue
            spawn_offset = np.asarray(local, dtype=np.float64)
            position = m[:3, 3] if joint is not None else m[:3, 3] + m[:3, :3] @ spawn_offset
            socket_bound = id(entity) in sockets
            socket = sockets.get(id(entity))

            def emitter_pose(at):
                pose = socket(at)
                if rotated is not None:
                    pose = pose @ rotated
                pose = pose.copy()
                pose[:3, 3] += pose[:3, :3] @ spawn_offset
                return pose

            offset = preview.delay if preview is not None else preview_delay
            for layer in emitter.get("layers", []):
                if layer.get("isDisabled") is True:
                    continue
                active = layer.get("activeLODS")
                if not (isinstance(active, list) and len(active) == 4 and any(active)):
                    stats["skipped_lod"] += 1
                    continue
                if stripe_entries is not None and layer.get("layerType") in ("particlesStripe", "superEmitter"):
                    parent = None
                    if layer["layerType"] == "superEmitter":
                        parent = _stripe_parent(layer, emitter)
                        inner = layer.get("innerEmitter") or {}
                        stripes = [l for l in inner.get("layers", ()) if not l.get("isDisabled")]
                        stripe_source = inner
                        if not parent or not stripes or any(l.get("layerType") != "particlesStripe" for l in stripes):
                            stripes = []
                    else:
                        stripes, stripe_source = [layer], emitter
                    if stripes:
                        matrix = m.copy()
                        matrix[:3, 3] = m[:3, 3] + m[:3, :3] / scale @ spawn_offset
                        rendered = 0
                        for stripe in stripes:
                            try:
                                row = _stripe_row(stripe, stripe_source, effect, matrix, stripe_atlas, offset, lod, parent)
                            except (OSError, ValueError, TypeError, UnicodeError):
                                row = None
                            if row is None:
                                continue
                            row["name"] = str(entity.get("name", ""))
                            if repeats is not None:
                                row["repeatCount"] = repeats
                            target = glb.nodes[joint].setdefault("extras", {}) if joint is not None else extras
                            if target is None:
                                if track_pose and anchor is not None:
                                    row["poseAnchor"] = anchor
                                stripe_entries.append(row)
                            else:
                                target.setdefault("attachmentStripes", []).append(row)
                            if stripe.get("enableFog"):
                                stats["unsupported_stripe_fog"] += 1
                            rendered += 1
                        if rendered:
                            stats["rendered_stripe"] += rendered
                            if rendered != len(stripes):
                                stats["unsupported_stripe"] += len(stripes) - rendered
                            continue
                if layer.get("layerType") == "superEmitter":
                    nested_rows, complete = [], False
                    if joint is None and anchor is None and not start_from:
                        delay = preview.delay if preview is not None else preview_delay
                        if not socket_bound:
                            nested_rows, complete = _nested_point_sprites(
                                layer, emitter, m, position, scale, duration, delay, read_atlas)
                        elif socket is not None and repeats is not None:
                            complete = True
                            for cycle in range(repeats):
                                rows, full = _nested_point_sprites(
                                    layer, emitter, m, position, scale, duration, delay + cycle * duration,
                                    read_atlas, socket_pose=emitter_pose)
                                nested_rows.extend(rows)
                                complete &= full
                    for row in nested_rows:
                        row["playOnce"] = socket_bound or bool(preview and preview.once)
                        if repeats is not None:
                            row["repeatCount"] = 1 if socket_bound else repeats
                        if lod is not None:
                            row["lod"] = {"distances": lod, "active": active}
                        if row.get("randomFrameOnStart"):
                            sprite_seed += 1
                            row["randomFrameSeed"] = sprite_seed
                    if extras is None:
                        sprites.extend(nested_rows)
                    elif nested_rows:
                        extras.setdefault("ambientSprites", []).extend(nested_rows)
                    if nested_rows:
                        stats["rendered_nested_sprite"] += len(nested_rows)
                    if not complete:
                        stats["unsupported_nested_emitter"] += 1
                    continue
                if layer.get("layerType") == "particlesStripe":
                    stats["unsupported_stripe"] += 1
                    continue
                path = layer.get("spritePath")
                if not isinstance(path, str):
                    stats["skipped_sprite"] += 1
                    continue
                loaded = load_atlas(path)
                if loaded is None:
                    stats["missing_atlas"] += 1
                    continue
                image, frames = loaded
                key = ("attachmentParticle", path)
                texture = glb.image(key, image, "image/png")
                try:
                    soft_slope = _soft_depth_slope(layer)
                    fuse_edges = _fuse_blend_edges(layer)
                except ValueError:
                    stats["invalid_particle_material"] += 1
                    continue
                render_layer = _relaxed_layer(layer) if relaxed else layer
                render_emitter = _relaxed_emitter(emitter) if relaxed else emitter
                if (mesh_entries is not None and layer.get("enableFlowAnimation") and joint is None
                        and (anchor is None or track_pose) and effect.get("pe.inheritScale") is False):
                    from export_attachment_flow import native_flow_rows

                    native_origin = m[:3, 3] + m[:3, :3] / scale @ spawn_offset
                    seed = (source.name, entity.get("name", ""), layer.get("name", ""), tuple(local))
                    try:
                        native_rows = native_flow_rows(layer, emitter, glb, game_data, m, native_origin,
                                                       duration, offset, repr(seed), frames)
                    except (OSError, TypeError, ValueError, KeyError, UnicodeError):
                        native_rows = None
                    if native_rows:
                        if layer.get("layerType") == "mesh":
                            if geometry is None and geometry_path.is_file():
                                geometry = Geometry(geometry_path)
                            source_id = layer.get("meshGeometryId")
                            if geometry is not None and source_id not in mesh_cache:
                                mesh_cache[source_id] = _mesh_particle_geometry(geometry, glb, source_id)
                            mesh = mesh_cache.get(source_id)
                        else:
                            if "nativeFlowQuad" not in mesh_cache:
                                quad = np.array([[.5, .5, 0], [-.5, .5, 0], [.5, -.5, 0], [-.5, -.5, 0]])
                                uv = np.array([[0, 0], [1, 0], [0, 1], [1, 1]])
                                mesh_cache["nativeFlowQuad"] = glb.mesh(quad, None, [uv], [0, 2, 1, 1, 2, 3], None,
                                                                        share_key=("nativeFlowQuad",))
                            mesh = mesh_cache["nativeFlowQuad"]
                        if mesh is not None and layer.get("spriteSampler") in (0x201150, 0x201155):
                            sampler = layer["spriteSampler"]
                            texture = glb.image(("nativeFlowAlbedo", path, sampler), image, "image/png")
                            _native_mesh_sampler(glb, texture, sampler)
                            for row in native_rows:
                                row.update(mesh=mesh, texture=texture, rect=frames[0][:4],
                                           name=str(entity.get("name", "")), playOnce=bool(preview and preview.once))
                                if repeats is not None:
                                    row["repeatCount"] = repeats
                                if start_from:
                                    row["prewarm"] = start_from
                                if lod is not None:
                                    row["lod"] = {"distances": lod, "active": active}
                                if track_pose and anchor is not None:
                                    row["poseAnchor"] = anchor
                            if extras is None:
                                mesh_entries.extend(native_rows)
                            else:
                                extras.setdefault("ambientMeshParticles", []).extend(native_rows)
                            if layer.get("enableFog"):
                                stats["unsupported_mesh_fog"] += 1
                            stats["rendered_native_flow"] += 1
                            continue
                if mesh_entries is not None and layer.get("layerType") == "mesh":
                    entry = _mesh_particle_entry(layer, emitter, m, position, scale, duration, offset)
                    if entry is None:
                        entry = _stationary_mesh_entry(layer, emitter, m, position, scale, duration, offset)
                    if entry is None:
                        entry = _flow_mesh_entry(layer, emitter, m, position, scale, duration, offset)
                    has_legacy_flow = entry is not None and "flow" in entry
                    mesh_rows = [entry] if entry is not None else None
                    styled = None
                    if mesh_rows is None:
                        mesh_origin = m[:3, 3] + m[:3, :3] / scale @ spawn_offset
                        mesh_rows = _styled_mesh_entries(layer, emitter, m, mesh_origin, scale, duration, offset)
                        if mesh_rows is not None:
                            try:
                                styled = _styled_mesh_material(glb, game_data, layer, path, image, frames)
                            except (OSError, ValueError, UnicodeError):
                                stats["unsupported_mesh_material"] += 1
                                continue
                    if mesh_rows is None and allow_legacy_approximation:
                        # PrepareEmitterParameters rotates spawn position while preserving length.
                        mesh_origin = m[:3, 3] + m[:3, :3] / scale @ spawn_offset
                        mesh_rows = _moving_mesh_entries(layer, emitter, m, mesh_origin, scale, duration, offset)
                    if (mesh_rows is None or (joint is not None and not has_legacy_flow and styled is None)
                            or (anchor is not None and joint is None and not track_pose)
                            or effect.get("pe.inheritScale") is not False):
                        stats["unsupported_mesh"] += 1
                        continue
                    if geometry is None:
                        if not geometry_path.is_file():
                            stats["missing_mesh_geometry"] += 1
                            continue
                        geometry = Geometry(geometry_path)
                    source_id = layer.get("meshGeometryId")
                    if styled and styled.get("vertexColors") and geometry.groups.get(source_id, {}).get("vertexFormat") != 0x0F:
                        stats["unsupported_mesh_color"] += 1
                        continue
                    if source_id not in mesh_cache:
                        mesh_cache[source_id] = _mesh_particle_geometry(geometry, glb, source_id)
                    mesh = mesh_cache[source_id]
                    if mesh is None:
                        stats["unsupported_mesh"] += 1
                        continue
                    if has_legacy_flow:
                        flow_path = layer.get("flowmapPath")
                        if len(frames) != 1 or frames[0][:4] != [0, 0, 1, 1] or not isinstance(flow_path, str):
                            stats["unsupported_mesh_flow_atlas"] += 1
                            continue
                        loaded_flow = load_atlas(flow_path)
                        if loaded_flow is None:
                            stats["missing_mesh_flow"] += 1
                            continue
                        flow_image, flow_frames = loaded_flow
                        if len(flow_frames) != 1:
                            stats["unsupported_mesh_flow_atlas"] += 1
                            continue
                        entry["flow"].update(texture=glb.image(("attachmentParticle", flow_path), flow_image, "image/png"),
                                             rect=flow_frames[0][:4])
                    mask_record = None
                    if styled is None and layer.get("enableMask") and (mask := layer.get("maskSpritePath")):
                        loaded_mask = load_atlas(mask)
                        if loaded_mask is None:
                            stats["missing_mesh_mask"] += 1
                            continue
                        mask_image, mask_frames = loaded_mask
                        if len(mask_frames) not in (1, len(frames) if mesh_rows[0].get("fps") else 0):
                            stats["unsupported_mesh_mask"] += 1
                            continue
                        mask_record = {"texture": glb.image(("attachmentParticle", mask), mask_image, "image/png"),
                                       "frames": [frame[:4] for frame in mask_frames]}
                    for entry in mesh_rows:
                        entry.update(mesh=mesh, texture=texture, rect=frames[0][:4],
                                     name=str(entity.get("name", "")), playOnce=bool(preview and preview.once))
                        if repeats is not None:
                            entry["repeatCount"] = repeats
                        if start_from:
                            entry["prewarm"] = start_from
                        if entry.get("fps"):
                            entry["frames"] = [frame[:4] for frame in frames]
                        if lod is not None:
                            entry["lod"] = {"distances": lod, "active": active}
                        if mask_record is not None:
                            entry["mask"] = mask_record
                        if styled is not None:
                            entry.update(styled)
                    if joint is not None:
                        glb.nodes[joint].setdefault("extras", {}).setdefault("ambientMeshParticles", []).extend(mesh_rows)
                    elif extras is not None:
                        extras.setdefault("ambientMeshParticles", []).extend(mesh_rows)
                    else:
                        if track_pose and anchor is not None:
                            for entry in mesh_rows:
                                entry["poseAnchor"] = anchor
                        mesh_entries.extend(mesh_rows)
                    if layer.get("enableFog"):
                        stats["unsupported_mesh_fog"] += 1
                    stats["rendered_mesh"] += len(mesh_rows)
                    continue
                if layer.get("isSingle") is True:
                    orientation = render_layer.get("particleOrientation")
                    axes = ([bit for bit in (1, 2, 4, 8) if orientation & bit]
                            if isinstance(orientation, int) and 0 < orientation <= 15 else [])
                    orientations = axes or [orientation]
                    stretch = (_emitted_direction(emitter, m)
                               if layer.get("isLong") is True else None)
                    fixed = [_sprite_entry({**layer, "particleOrientation": bit}, emitter,
                                           position, quat, texture, frames, duration, offset, scale,
                                           native_life=True, stretch_direction=stretch)
                             for bit in orientations]
                    if any(entry is None for entry in fixed) and (effect_starts is None or relaxed):
                        fixed = [_sprite_entry({**render_layer, "particleOrientation": bit}, render_emitter,
                                               position, quat, texture, frames, duration, offset, scale,
                                               stretch_direction=stretch)
                                 for bit in orientations]
                        if all(entry is not None for entry in fixed):
                            stats["approximate_fixed_sprite_layer"] += 1
                    if any(entry is None for entry in fixed):
                        stats["unsupported"] += 1
                        continue
                    try:
                        if layer.get("enableFlow") is True:
                            flow_path = layer["flowmapPath"]
                            image_data, rects = _atlas(game_data, flow_path)
                            texture_id = glb.image(("attachmentParticleFlow", flow_path,
                                                    layer.get("flowmapSampler")), image_data, "image/png")
                            _native_mesh_sampler(glb, texture_id, layer.get("flowmapSampler"))
                            flow = {"texture": texture_id, "rect": rects[0][:4],
                                    "speed": float(layer["flowSpeed"]),
                                    "strength": float(layer["flowOffset"]),
                                    "uvScale": ([float(v) for v in layer.get("uvScale", [1.0, 1.0])]
                                                if layer.get("enableUvScale") else [1.0, 1.0]),
                                    "uvSpeed": ([float(v) for v in layer.get("uvScrollSpeed", [0.0, 0.0])]
                                                if layer.get("enableUvScroll") else [0.0, 0.0])}
                            for entry in fixed:
                                entry["flow"] = flow
                        if layer.get("enableNoise") is True:
                            noise_path = layer["noisePath"]
                            image_data, rects = _atlas(game_data, noise_path)
                            texture_id = glb.image(("attachmentParticleNoise", noise_path,
                                                    layer.get("noiseSampler")), image_data, "image/png")
                            _native_mesh_sampler(glb, texture_id, layer.get("noiseSampler"))
                            noise_rng = random.Random(repr((source.name, entity.get("name", ""),
                                                      layer.get("name", ""), "noise")))
                            if layer.get("enableNoiseScroll"):
                                speed = [float(layer.get(k, 0))
                                         + float(layer.get(k + "Variation", 0) or 0) * noise_rng.random()
                                         for k in ("noiseUScrollSpeed", "noiseVScrollSpeed")]
                            else:
                                speed = [0.0, 0.0]
                            strength = (float(layer["noiseScale"])
                                        + float(layer.get("noiseScaleVariation", 0) or 0) * noise_rng.random())
                            noise = {"texture": texture_id, "rect": rects[0][:4],
                                     "speed": speed, "strength": strength}
                            for entry in fixed:
                                entry["noise"] = noise
                        if layer.get("enableMask") is True:
                            mask_path = layer["maskSpritePath"]
                            image_data, rects = _atlas(game_data, mask_path)
                            texture_id = glb.image(("attachmentParticleMask", mask_path,
                                                    layer.get("maskSampler")), image_data, "image/png")
                            _native_mesh_sampler(glb, texture_id, layer.get("maskSampler"))
                            mask = {"texture": texture_id, "rect": rects[0][:4]}
                            for entry in fixed:
                                entry["mask"] = mask
                    except (OSError, ValueError, TypeError, UnicodeError):
                        stats["unsupported"] += 1
                        continue
                    sprite_seed += 1
                    for entry in fixed:
                        if entry.get("nativeLife"):
                            entry["sortOrigin"] = m[:3, 3].tolist()
                        if entry.get("randomFrameOnStart"):
                            entry["randomFrameSeed"] = sprite_seed
                        if preview is not None and preview.once:
                            entry["playOnce"] = True
                        if repeats is not None:
                            entry["repeatCount"] = repeats
                        if start_from:
                            entry["prewarm"] = start_from
                        if soft_slope is not None:
                            entry["softDepthSlope"] = soft_slope
                        if fuse_edges is not None:
                            entry["fuseBlendEdges"] = fuse_edges
                        if track_pose and anchor is not None:
                            entry["poseAnchor"] = anchor
                        if lod is not None:
                            entry["lod"] = {"distances": lod, "active": active}
                        if joint is not None:
                            entry["ignoreWorldScale"] = True
                            if any(local):
                                entry["emitterOffset"] = spawn_offset.tolist()
                    if joint is not None:
                        glb.nodes[joint].setdefault("extras", {}).setdefault("ambientSprites", []).extend(fixed)
                    elif extras is not None:
                        extras.setdefault("ambientSprites", []).extend(fixed)
                    else:
                        sprites.extend(fixed)
                    stats["rendered_sprite"] += len(fixed)
                    if (fixed[0].get("nativeLife") and layer.get("sizeOverLife3ds") is not None
                            and "sizeRamp" not in fixed[0]):
                        stats["unsupported_sprite_size_curve"] += 1
                    continue
                segments = _alpha_segments(layer.get("alphaOverLife"))
                rate_layer = _rate_sprite_layer(layer)
                if segments is not None:
                    rate_layer["alphaOverLife"] = None
                entry = _particle_sprite(rate_layer, emitter, allow_inherit=True,
                                         allow_spin_curve=True, allow_mesh=False,
                                         blend_map=ATTACHMENT_BLENDING, allow_client_shockwave=True,
                                         attachment_curves=True)
                used_relaxed = False
                if entry is None and relaxed:
                    rate_layer = {**render_layer, "alphaOverLife": None} if segments is not None else render_layer
                    entry = _particle_sprite(rate_layer, render_emitter, allow_inherit=True,
                                             allow_spin_curve=True, blend_map=ATTACHMENT_BLENDING,
                                             allow_client_shockwave=True, attachment_curves=True)
                    if entry is not None:
                        used_relaxed = True
                        stats["approximate_sprite_layer"] += 1
                elif entry is not None:
                    if force_data := rate_layer.get("_constantForces"):
                        entry["constantForces"] = force_data
                    if "_simpleForce" in rate_layer:
                        entry["simpleForce"] = rate_layer["_simpleForce"]
                    if "_fresnel" in rate_layer:
                        entry["fresnel"] = rate_layer["_fresnel"]
                    for source_field, output_field in (("_sizeXSegments", "sizeXSegments"),
                                                       ("_sizeYSegments", "sizeYSegments"),
                                                       ("_spinSegments", "spinSegments")):
                        if source_field in rate_layer:
                            entry[output_field] = rate_layer[source_field]
                if entry is None:
                    stats["unsupported"] += 1
                    continue
                for key in ("size", "sizeVariation", "rectSize"):
                    if key in entry:
                        entry[key] = [float(v) * scale for v in entry[key]]
                for key in ("radius", "innerRadius", "speed", "speedVariation"):
                    if key in entry:
                        entry[key] = float(entry[key]) * scale
                entry = {
                    **entry, "particles": True, "position": [float(v) for v in position],
                    "texture": texture,
                    "frames": frames if (entry.get("frameFPS") or entry.get("randomFrameOnStart"))
                    else frames[:1],
                    "duration": float(duration), "offset": offset,
                    "basis": quat,
                }
                if segments is not None:
                    entry["alphaSegments"] = segments
                    start = layer.get("startTime", 0.0)
                    end = min(layer["endTime"], duration)
                    if 0 < end - start <= entry["life"] + entry["lifeVariation"]:
                        entry["spawnWindow"] = [float(start), float(end)]
                    if used_relaxed and layer.get("forces") and not render_layer.get("forces"):
                        stats["approximate_particle_forces"] += 1
                if repeats is not None:
                    entry["repeatCount"] = repeats
                    start = layer.get("startTime", 0.0)
                    end = min(layer["endTime"], duration)
                    if 0 < end - start <= entry["life"] + entry["lifeVariation"]:
                        entry["spawnWindow"] = [float(start), float(end)]
                    elif end > start:
                        entry["birthWindow"] = [float(start), float(end)]
                if start_from:
                    entry["prewarm"] = start_from
                if soft_slope is not None:
                    entry["softDepthSlope"] = soft_slope
                if fuse_edges is not None:
                    entry["fuseBlendEdges"] = fuse_edges
                if track_pose and anchor is not None:
                    entry["poseAnchor"] = anchor
                if lod is not None:
                    entry["lod"] = {"distances": lod, "active": active}
                outputs = [entry]
                orientation = layer.get("particleOrientation")
                if isinstance(orientation, int):
                    bits = [bit for bit in (1, 2, 4, 8) if orientation & bit]
                    if len(bits) == 1 and bits[0] > 1:
                        entry["orientation"] = bits[0]
                    elif len(bits) > 1:
                        outputs = []
                        for bit in bits:
                            clone = {**entry}
                            if bit == 1:
                                clone.pop("orientation", None)
                            else:
                                clone["orientation"] = bit
                            outputs.append(clone)
                if socket_bound:
                    inherited = (_inherited_socket_rate(entry, layer, effect, live_sockets.get(id(entity)),
                                                        rotated, spawn_offset, scale)
                                 if joint is None and anchor is None else None)
                    if inherited is not None and _owns_joint(glb.nodes, branch, inherited[0]):
                        target, row = inherited
                        glb.nodes[target].setdefault("extras", {}).setdefault("ambientParticles", []).append(row)
                        stats["rendered_inherited_socket"] += 1
                        continue
                    outputs = ([burst for output in outputs for burst in _socket_rate_windows(output, emitter_pose, m, scale)]
                               if socket is not None and joint is None else [])
                    if not outputs:
                        stats["unsupported_particle_socket"] += 1
                else:
                    outputs = [burst for output in outputs for burst in _finite_spawn_windows(output)]
                if joint is None:
                    if extras is None:
                        entries.extend(outputs)
                    else:
                        extras.setdefault("ambientParticles", []).extend(outputs)
                else:
                    for output in outputs:
                        output["ignoreWorldScale"] = True
                        if any(local):
                            # The rate shader uses the bone basis alone. Its geometry already
                            # rotates velocity and offsets by the effect-local basis.
                            orient = m[:3, :3] / np.linalg.norm(m[:3, :3], axis=0)
                            output["emitterOffset"] = (orient @ spawn_offset).tolist()
                        glb.nodes[joint].setdefault("extras", {}).setdefault("ambientParticles", []).append(output)
                stats["rendered"] += len(outputs)
    return entries, sprites, dict(stats)
