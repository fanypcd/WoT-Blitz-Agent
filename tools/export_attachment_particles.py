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

from export_map_ambient_sprites import (ATTACHMENT_BLENDING, UNIT_SCALE_EPSILON, _atlas, _curve_keys, _emission_quat,
                                        _emitter, _particle_sprite, _rate_loop, _rate_window, _simplified_simple_force,
                                        _soft_depth_slope)
from attachment_point_gravity import point_gravity
from attachment_particle_rate import (bind_rate_tint, detached_billboard, finite_rate, ordered_socket_rate,
                                      ordered_world_rate, repeating_drag_rate, steady_wind)
from attachment_particle_timeline import first_tick, single_sprite_motion, timed_mesh_entries
from attachment_particle_sockets import particle_socket_poses
from attachment_particle_visibility import fixed_stretch_rate, moving_stretch_rate
from attachment_speed_rate import archive_speed_rate, speed_rate
from export_tank_glb import (
    Geometry, compose_static, decode_bytes, entity_components, is_pose_node, matrix_trs, nested,
    state_keep_children,
)


@dataclass(frozen=True)
class EffectStart:
    delay: float
    once: bool
    repeats: int | None = None
    cues: tuple[tuple[float, bool], ...] = ()

    def cue(self, time: float, enabled: bool) -> EffectStart | None:
        """Record an immediate stop or a clearing restart on the host timeline."""
        rows = self.cues or ((self.delay, True),)
        if time < rows[-1][0]:
            raise ValueError("Unordered effect cue")
        if time == rows[-1][0]:
            rows = rows[:-1]
        if not rows and not enabled:
            return None
        if enabled or rows[-1][1]:
            rows = (*rows, (time, enabled))
        if len(rows) > 256:
            raise ValueError("Excessive effect cues")
        return EffectStart(self.delay, self.once, self.repeats, rows if len(rows) > 1 else ())


def _bind_effect_cues(row, preview):
    if preview and preview.cues:
        row["effectCues"] = {"schema": 1, "keys": preview.cues}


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
    branch_nodes: dict[int, int] | None = None, opening_branch=None,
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
        if not keep_container and not (opening_branch and len(children) == 1
                                       and opening_branch == (id(children[0]), branches.get(id(children[0])))):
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
    The viewer rebuilds the width from this basis and each draw's camera.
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


def _single_pulse(layer, start, end, life, duration):
    """One single-particle birth per authored window, no simulated RNG."""
    gap = layer.get("deltaTime", 0.)
    finish = layer.get("loopEndTime")
    if (not layer.get("isLooped") or not layer.get("isSingle")
            or any(layer.get(k) for k in ("lifeVariation", "deltaVariation", "loopVariation"))
            or not all(type(v) in (int, float) and math.isfinite(v) for v in (gap, finish))
            or not 1 / 60 <= end - start <= life <= gap or min(finish, duration) < end):
        return None
    return {"gap": gap, "finish": min(finish, duration)}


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
    uv = {}
    for enabled, key, default in (("enableUvScale", "uvScale", [1., 1.]), ("enableUvScroll", "uvScrollSpeed", [0., 0.])):
        if not layer.get(enabled):
            continue
        value = layer.get(key)
        if (value is not None and (not isinstance(value, list) or len(value) != 2
                                    or not all(type(v) in (int, float) and np.isfinite(v) for v in value))):
            return None
        if not layer.get("enableFlow"):
            if layer.get(key + "Variation") or layer.get(key + "OverLife"):
                return None
            if value is not None and value != default:
                sampler = layer.get("spriteSampler")
                if sampler not in (0x201150, 0x201151, 0x201154, 0x201155):
                    return None
                uv[key] = value
                uv["uvClamp"] = [sampler & 3, (sampler >> 2) & 3]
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
                or (layer.get("noiseScaleOverLife") is not None
                    and _particle_segments(layer["noiseScaleOverLife"]) is None)
                or any(layer.get(k) is not None and (type(layer[k]) not in (int, float)
                                                     or not math.isfinite(layer[k])) for k in
                       ("noiseUScrollSpeedOverLife", "noiseVScrollSpeedOverLife"))):
            return None
    effect_duration = float(duration)
    pulse = None
    if layer.get("isLooped") is True:
        loop_end = layer.get("loopEndTime")
        gap = layer.get("deltaTime", 0.)
        if (not isinstance(loop_end, (int, float)) or not np.isfinite(loop_end) or loop_end <= start
                or layer.get("deltaVariation") or layer.get("loopVariation")):
            return None
        if gap:
            pulse = _single_pulse(layer, start, end, life, duration)
            if not native_life or not pulse:
                return None
        else:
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
        if (native_life and not layer.get("velocityVariation") and layer.get("velocityOverLife") is None
                and not emitter.get("emissionRange") and not emitter.get("emissionVelocityVector")):
            entry["stretchSpeed"] = velocity * math.hypot(*emitter.get("emissionVector", [0., 0., 1.]))
    elif basis is not None:
        entry["basis"] = basis
    entry.update(uv)
    if pulse is not None:
        entry["singleLoop"] = pulse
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
    if not isinstance(value, list):
        return None
    if len(value) == 3 and all(type(v) in (int, float) and math.isfinite(v) and v >= 0 for v in value):
        return [[[0., float(v), 0., 0.]] for v in value[:2]]
    if len(value) != 4 or value[0] != 2:
        return None
    # The terminal key has no outgoing interval. Interior holds cannot
    # be represented by the size shader's continuous cubic evaluator.
    ramps = [_native_curve(axis, max_keys=64, allow_steps=True) for axis in value[1:3]]
    return [ramp[0] for ramp in ramps] if all(ramp and not ramp[1] for ramp in ramps) else None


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
            or layer.get("particleOrientation") != 8 or layer.get("cullMode") not in (0, 2)
            or not all(layer.get(k) is True for k in ("inheritPosition", "inheritChangesRotation"))
            or any(layer.get(k) for k in (
                "velocity", "velocityVariation", "velocityOverLife", "lifeVariation", "forces",
                "simplifiedForces", "applyGlobalForces", "isLong", "sizeVariation3d", "angleVariation3d",
                "spin3d", "spinVariation3d", "spinOverLife3d", "randomFrameOnStart", "enableFlow",
                "enableNoise", "enableAlphaRemap", "enableVertexAnimation", "useFresToAlpha",
                "useThreePointGradient", "useVertexColor", "softParticles", "enableFog", "foregroundEffect",
                "enableMaskUvScale", "enableMaskUvScroll", "waterDeformation",
            )) or layer.get("blending") not in (1, 3)):
        return None
    single = layer.get("isSingle") is True
    start, end, life = (layer.get(k) for k in ("startTime", "endTime", "life"))
    if not (all(isinstance(v, (int, float)) and np.isfinite(v) for v in (start, end, life))
            and 0 <= start < end and life > 0):
        return None
    pulse = _single_pulse(layer, start, end, life, duration)
    if layer.get("isLooped") and not pulse:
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
    row = {"matrix": particle.T.ravel().tolist(), "sortOrigin": position.tolist(),
           "blend": ATTACHMENT_BLENDING[layer["blending"]], "doubleSided": layer["cullMode"] == 0,
           "color": color, "alphaRamp": ramp, "alphaSteps": steps, "single": single,
           "rate": rate, "life": life, "start": start, "end": end, "duration": duration, "offset": offset,
           "fps": fps, "loopFrames": layer.get("loopSpriteAnimation") is not False,
           "blendFrames": layer.get("enableFrameBlend") is True}
    if pulse:
        row["singleLoop"] = pulse
    if size_curve is not None:
        if life > 6:  # The consumer accepts at most 361 keys.
            return None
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
            or any(layer.get(k) for k in (
                "velocity", "velocityVariation", "velocityOverLife", "forces", "simplifiedForces", "applyGlobalForces",
                "sizeVariation3d", "lifeVariation", "isLong", "useThreePointGradient",
                "enableAlphaRemap", "enableFlowAnimation", "enableNoiseAnimation",
                "foregroundEffect", "waterDeformation",
            )) or (layer.get("enableFlow") and any(layer.get(k) for k in (
                "flowSpeedVariation", "flowOffsetVariation", "flowSpeedOverLife", "flowOffsetOverLife",
            ))) or (layer.get("enableNoise") and any(layer.get(k) for k in (
                "noiseScaleVariation", "noiseUScrollSpeedVariation", "noiseVScrollSpeedVariation",
                "noiseScaleOverLife", "noiseUScrollSpeedOverLife", "noiseVScrollSpeedOverLife",
            ))) or (not single and layer.get("numberVariation")) or any(layer.get("pivotPoint3d") or ())):
        return None
    deform = layer.get("enableVertexAnimation") is True
    rate = 1 if single else layer.get("number")
    start, end, life = (layer.get(k) for k in ("startTime", "endTime", "life"))
    if not (all(isinstance(v, (int, float)) and np.isfinite(v) for v in (rate, start, end, life))
            and rate > 0 and 0 <= start < end and start < duration and 0 < life <= 6):
        return None
    pulse = None if deform else _single_pulse(layer, start, end, life, duration)
    if layer.get("isLooped") and not pulse:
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
        if pulse:
            row.update(singleLoop=pulse, end=end)
        elif single and not deform and not layer.get("isLooped"):
            row["end"] = min(end, duration)
        if vertex_birth is not None:
            row["vertexBirth"] = vertex_birth
        rows.append(row)
    return rows


def _native_mesh_sampler(glb, texture, sampler):
    # rhi_Type.h SamplerState::Sampler packs U/V/W, min/mag/mip in
    # independent two-bit fields. Preserve the known client upper bits.
    if type(sampler) is not int or sampler >> 12 != 0x201:
        raise ValueError("Unsupported native particle sampler")
    u, v, w, minimum, maximum, mip = ((sampler >> shift) & 3 for shift in range(0, 12, 2))
    if max(u, v, w, mip) > 2 or max(minimum, maximum) > 1:
        raise ValueError("Invalid native particle sampler")
    address = (10497, 33071, 33648)  # REPEAT, CLAMP_TO_EDGE, MIRRORED_REPEAT
    settings = {"wrapS": address[u], "wrapT": address[v], "magFilter": 9728 + maximum,
                "minFilter": (9728, 9984, 9986)[mip] + minimum}
    if settings not in glb.samplers:
        glb.samplers.append(settings)
    glb.textures[texture]["sampler"] = glb.samplers.index(settings)
    return texture


def _styled_mesh_material(glb, game_data, layer, path, image, frames, *, timed=False, full_frame=False):
    deform = layer.get("enableVertexAnimation") is True

    def atlas_channel(path_key, sampler_key, animated=False):
        reference = layer.get(path_key)
        if not isinstance(reference, str):
            raise ValueError(f"Missing particle channel: {path_key}")
        image, rects = _atlas(game_data, reference)
        if full_frame and rects != frames:
            raise ValueError("Detached mesh atlas must use a full, untrimmed frame")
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

    if len(frames) != 1 and not deform and not timed:
        raise ValueError("Unsupported multi-frame styled mesh")
    sampler = layer.get("spriteSampler")
    texture = glb.image(("styledParticle", path, sampler), image, "image/png")
    material = {"texture": _native_mesh_sampler(glb, texture, sampler),
                "uvScale": vec2("uvScale", "enableUvScale", [1, 1])}
    if timed and len(frames) > 1:
        fps = layer.get("frameOverLifeFPS", 0.) if layer.get("frameOverLifeEnabled") else 0.
        if len(frames) > 64 or type(fps) not in (int, float) or not 0 <= fps < math.inf:
            raise ValueError("Unsupported mesh atlas timing")
        material.update(fps=fps, frames=[r[:4] for r in frames], loopFrames=bool(layer.get("loopSpriteAnimation")),
                        blendFrames=bool(layer.get("enableFrameBlend")))
    if layer.get("enableFlow"):
        flow_texture, rects = atlas_channel("flowmapPath", "flowmapSampler")
        speed, strength = layer.get("flowSpeed"), layer.get("flowOffset")
        if not all(isinstance(v, (int, float)) and np.isfinite(v) for v in (speed, strength)):
            raise ValueError("Invalid mesh flow")
        material["flow"] = {"texture": flow_texture, "rect": rects[0], "speed": speed, "strength": strength,
                            "uvScale": [1, 1], "uvSpeed": [0, 0]}
    if layer.get("enableMask"):
        mask_texture, rects = atlas_channel("maskSpritePath", "maskSampler", deform or timed)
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


def _rotation_variation(layer):
    """Decode constant billboard Z variation with per-axis random amplitudes."""
    value = layer.get("angleVariation3d")
    if not (isinstance(value, list) and len(value) == 7 and type(value[0]) is int and value[0] == 2
            and layer.get("layerType") == "particles"
            and type(layer.get("particleOrientation")) is int and layer["particleOrientation"] == 1
            and not any(layer.get(key) for key in ("isLong", "isSingle", "forces", "simplifiedForces",
                                                   "applyGlobalForces"))):
        return None
    # A type-2 3-vector stores three axes followed by three symmetric
    # amplitudes. WGC samples this property before the separate birth draw.
    limit = float(np.finfo(np.float32).max)
    angles = []
    for axis in value[1:4]:
        if not (isinstance(axis, list) and len(axis) == 1 and isinstance(axis[0], list)
                and len(axis[0]) == 3 and type(axis[0][0]) is int and axis[0][0] == 1 and axis[0][2] == 0
                and all(type(v) in (int, float) and abs(v) <= limit for v in axis[0][1:])):
            return None
        angles.append(axis[0][1])
    if (not all(type(v) in (int, float) and abs(v) <= limit for v in value[4:])
            or any(angles[:2]) or any(value[4:6]) or value[6] < 0):
        return None
    return angles, math.radians(value[6])


def _rate_sprite_layer(layer, *, allow_rotation_jitter=False):
    """Adapt the exact curve payload for the shared analytical sprite renderer."""
    result = layer.copy()
    if allow_rotation_jitter and (rotation := _rotation_variation(layer)):
        result["angleVariation3d"], result["_rotationVariationJitter"] = rotation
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
        if force.get("forceIsActive") is False:
            result["simplifiedForces"] = []
        elif simple_force := _simplified_simple_force(layer):
            result["_simpleForce"] = simple_force
            result["simplifiedForces"] = []
        elif (isinstance(line, list) and len(line) == 4 and line[0] == 2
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
        # WGC 11.22.0.30: absent edge-life curve falls back to 1 s at
        # point insertion (RVA 0x710343). An explicit invalid key still fails.
        ("life", "stripeLifetime", 1.), ("width", "stripeStartSize", None), ("step", "stripeVertexSpawnStep", None),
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


def _stripe_parent(layer, emitter, *, point=False):
    """Normalize radial sphere parents or cone-shaped point emission on a live socket."""
    if (layer.get("layerType") != "superEmitter" or layer.get("isSingle") or layer.get("isLooped")
            or layer.get("inheritPosition") is not True or emitter.get("type") != (0 if point else 4)
            or emitter.get("shortEffect") or emitter.get("generateOnSurface") is not (False if point else True)
            or emitter.get("shockwaveMode") != (0 if point else 1) or emitter.get("emissionVelocityVector") is not None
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
    if point:
        cone = emitter.get("emissionRange", 0)
        if (layer.get("inheritChangesRotation") is not True or layer.get("inheritChangesScale")
                or not isinstance(cone, (int, float)) or not 0 <= cone <= 360):
            return None
        values.update(radius=0., cone=math.radians(cone) / 2)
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
                or (force.get("worldAlign") and not (point and kind == "wind")) or force.get("isGlobal")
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
        if point:
            a, b = force.get("startTime"), force.get("endTime")
            if (kind not in ("drag", "wind") or not all(isinstance(t, (int, float)) and math.isfinite(t) for t in (a, b))
                    or not 0 <= a < b or force.get("turbulenceLine") or force.get("forceWindFreq")
                    or force.get("killParticles")):
                return None
            forces[-1].update(world=bool(force.get("worldAlign")), window=[a, b])
    return {**values, "basis": basis, "power": math.hypot(*direction), "forces": forces,
            "lodMask": layer["activeLODS"]}


def _stripe_sockets(scene, joints):
    """Locate the exported bone by owner identity, never by its display name."""
    from export_tank_camouflage import visit
    result = {}

    def bind(root, joint, relative=None):
        for child in nested(root):
            components = entity_components(child)
            local = compose_static(relative, components.get("TransformComponent"))
            if "ParticleEffectComponent" in components:
                result[id(child)] = (joint, np.eye(4) if local is None else local)
            bind(child, joint, local)

    for owner, components, _ in visit(scene):
        mapping = components.get("SkeletonJointBindingComponent", {}).get("map", {})
        for row in mapping.values():
            if not isinstance(row, dict):
                continue
            uid = row.get("jointUid")
            if not isinstance(uid, str) or not uid or not row.get("entityUid"):
                continue
            if sum(isinstance(r, dict) and r.get("entityUid") == row["entityUid"] for r in mapping.values()) != 1:
                continue
            joint = joints.get(id(owner), {}).get(uid)
            targets = [child for child in nested(owner) if child.get("name") == row.get("entityUid")]
            if joint is not None and len(targets) == 1:
                bind(targets[0], joint)
    return result


def _inside_branch(nodes, branch, joint):
    if branch is None:
        return True
    pending = [branch]
    while pending:
        current = pending.pop()
        if current == joint:
            return True
        pending.extend(nodes[current].get("children", ()))
    return False


def _joint_head(layer, emitter, children, inner, effect, matrix, offset, lod, repeats, atlas):
    """A single point with zero emission power can only move with its joint."""
    if (emitter.get("type") != 0 or emitter.get("emissionVector") != [0., 0., 0.]
            or emitter.get("emissionVelocityVector") is not None or emitter.get("shortEffect")
            or emitter.get("shockwaveMode") != 0 or emitter.get("generateOnSurface") is not False
            or layer.get("inheritPosition") is not True or layer.get("inheritChangesScale")
            or layer.get("isLooped") or layer.get("applyGlobalForces") or layer.get("simplifiedForces")
            or layer.get("lifeVariation") or layer.get("startTime") != 0
            or not 1/60 <= layer["endTime"] <= layer["life"] <= effect["pe.effectDuration"]
            or any(f.get("forceIsActive") is not False and f.get("forceType") != "drag"
                   for f in layer.get("forces") or ())):
        return []
    rows = []
    for child in children:
        # Spherical and flat projections are independent flags. A detached
        # tail keeps its previous samples as the base follows the socket.
        if (child.get("particleOrientation") not in (32, 33) or child.get("inheritPosition") is not False
                or child.get("inheritChangesRotation") or child.get("inheritChangesScale")
                or child.get("lifeVariation") or child.get("enableFog") or child.get("velocity")
                or child.get("startTime") != 0 or child.get("blending") not in (1, 3)
                or not 1/60 <= child["endTime"] <= child["life"] <= 6):
            return []
        mask = _child_lod(layer, child, lod)
        opacity = _particle_segments(child.get("alphaOverLife", 1))
        if not mask or not opacity:
            return []
        normalized = {**child, "particleOrientation": 32, "activeLODS": mask, "alphaOverLife": 1, "blending": 1}
        stripe = _stripe_row(normalized, inner, effect, matrix, atlas, offset, lod)
        if not stripe:
            return []
        stripe.update(name=str(child.get("name", "")), socketHead=True, basis=child["particleOrientation"],
                      opacity=opacity, opacityDuration=child["life"], end=min(layer["life"], child["life"]),
                      blend=ATTACHMENT_BLENDING[child["blending"]])
        if repeats is not None:
            stripe["repeatCount"] = repeats
        rows.append(stripe)
    return rows


def _socket_stripes(layer, emitter, effect, binding, rotation, local, offset, lod, repeats, atlas):
    if not binding or effect.get("pe.inheritScale") is not False or lod is None:
        return []
    source = _stripe_parent(layer, emitter, point=True)
    inner = layer.get("innerEmitter") or {}
    children = [c for c in inner.get("layers", []) if not c.get("isDisabled")]
    if not children:
        return []
    matrix = binding[1] if rotation is None else binding[1] @ rotation
    matrix = matrix.copy()
    factor = _uniform_scale(matrix)
    if (factor is None or not np.isfinite(matrix).all() or np.linalg.det(matrix[:3, :3]) <= 0
            or not np.allclose((matrix[:3, :3] / factor).T @ (matrix[:3, :3] / factor), np.eye(3), atol=1e-5)):
        return []
    matrix[:3, 3] += matrix[:3, :3] @ local
    if layer.get("isSingle") is True:
        return _joint_head(layer, emitter, children, inner, effect, matrix, offset, lod, repeats, atlas)
    if not source:
        return []
    rows = []
    for child in children:
        if (child.get("layerType") != "particlesStripe" or child.get("blending") not in (1, 3)
                or child.get("inheritPosition") is not True or child.get("inheritChangesRotation") is not True
                or child.get("inheritChangesScale") or child.get("enableFog") or child.get("velocity")
                or child.get("startTime") != 0 or child.get("life", 0) < source["life"] + source["lifeVariation"]):
            return []
        opacity = _particle_segments(child.get("alphaOverLife", 1))
        normalized = {**child, "inheritPosition": False, "alphaOverLife": 1, "blending": 1}
        stripe = _stripe_row(normalized, inner, effect, matrix, atlas, offset, lod, source)
        if not stripe or not opacity:
            return []
        stripe.update(name=str(child.get("name", "")), opacity=opacity, opacityDuration=child["life"],
                      end=effect["pe.effectDuration"], blend=ATTACHMENT_BLENDING[child["blending"]])
        if repeats is not None:
            stripe["repeatCount"] = repeats
        rows.append(stripe)
    return rows


def _child_lod(parent, child, lod):
    masks = [parent.get("activeLODS"), child.get("activeLODS")]
    if not all(isinstance(mask, list) and len(mask) == 4 and all(type(v) is bool for v in mask) for mask in masks):
        return None
    active_lod = [a and b for a, b in zip(*masks, strict=True)]
    if not any(active_lod) or (lod is None and masks[0] != masks[1]):
        return None
    return active_lod


def _nested_rate(child, inner, parent, life, read_atlas, lod):
    """A finite free particle keeps the parent position at birth, not at draw time."""
    from export_map_ambient_sprites import _battle_one_shot_layer

    if (child.get("layerType") != "particles" or child.get("isSingle") is not False
            or child.get("isLooped") or child.get("inheritPosition") is not False
            or child.get("inheritChangesRotation") or child.get("inheritChangesScale")
            or child.get("applyGlobalForces") or child.get("simplifiedForces")
            or (child.get("enableFog") and not child.get("numberDistanceVariation"))
            or not isinstance(child.get("spritePath"), str)):
        return None
    active_lod = _child_lod(parent, child, lod)
    if active_lod is None:
        return None
    distance = child.get("numberDistanceVariation")
    turbulence = None
    source = child
    if distance is not None:
        # WGC RVA 0x70e62a adds coefficient * parent travel to the same
        # fractional counter. The shared time-rate decoder needs a positive
        # placeholder; never emit it in the attachment contract.
        if (type(distance) not in (int, float) or not math.isfinite(distance) or distance <= 0
                or child.get("number") or child.get("numberVariation")
                or child.get("startTime") != 0 or child.get("endTime") != life):
            return None
        forces = []
        for force in child.get("forces") or []:
            if force.get("forceType") == "wind" and isinstance(force.get("windTurbulenceFrequency"), list):
                if turbulence or force.get("dragForceTimingType") != "ovr_prt":
                    return None
                turbulence = _particle_segments(force["windTurbulenceFrequency"])
                if not turbulence or any(key[1] < 0 for key in turbulence["keys"]):
                    return None
                force = {**force, "windTurbulenceFrequency": 0.}
            forces.append(force)
        source = {**child, "number": 1., "forces": forces}
    row, rate = _battle_one_shot_layer(source, inner, life)
    if not rate or not row or row.get("stretchVelocity") or child["endTime"] > life:
        return None
    # A wind track must not conceal an unrepresentable drag or gravity curve.
    active = [f for f in child.get("forces") or [] if f.get("forceIsActive") is not False]
    if len(active) != sum(len(row.get(k, ())) for k in ("constantForces", "frequencyWinds")):
        return None
    if distance is not None:
        row.update(count=0., distanceRate=distance)
        if child.get("enableFog"):
            row["environmentFog"] = True
        if turbulence:
            winds = row.get("frequencyWinds", [])
            if len(winds) != 1 or not winds[0].get("turbulence"):
                return None
            row["turbulenceCurve"] = turbulence
    texture, frames = read_atlas(child["spritePath"])
    if lod is not None:
        row["lod"] = {"distances": lod, "active": active_lod}
    return {**row, "particles": True, "texture": texture, "frames": frames}


def _unproven_noise_uv(paths):
    """Strip the local proof before serialization, keeping unknown rows diagnostic."""
    count = 0
    for row in paths:
        shared = row.pop("_sharedNoiseUv", False)
        if "noise" in row and not (shared and "parentPath" in row):
            count += 1
    return count


def _path_stripe(child, inner, layer, life, texture_atlas, lod):
    """A single detached ribbon on a finite point source. Keep parent and tail ages separate."""
    if (child.get("layerType") != "particlesStripe" or child.get("inheritPosition") is not False
            or layer.get("inheritPosition") is not False or child.get("lifeVariation")
            or not isinstance(child.get("life"), (int, float)) or not life <= child["life"] <= 6
            or child.get("startTime") != 0 or child.get("inheritChangesScale")
            or child.get("inheritChangesRotation") or child.get("blending") not in (1, 3) or child.get("enableFog")
            or not 0 < child.get("endTime", 0) <= life):
        return None
    opacity = _particle_segments(child.get("alphaOverLife", 1))
    mask = _child_lod(layer, child, lod)
    if not opacity or mask is None:
        return None
    # _stripe_row validates the common geometry, atlas and tail curves.
    normalized = {**child, "activeLODS": mask, "alphaOverLife": 1, "blending": 1, "enableNoise": False}
    effect = {"pe.startFromTime": 0., "pe.effectDuration": life}
    row = _stripe_row(normalized, inner, effect, np.eye(4), texture_atlas, 0., lod)
    if row is None:
        return None
    if child["life"] != life:
        row["opacityDuration"] = child["life"]
    if child.get("enableNoise"):
        strength = child.get("noiseScale")
        variation = child.get("noiseScaleVariation")
        if (child.get("enableNoiseScroll") or child.get("usePerspectiveMapping")
                or child.get("noiseSampler") != 0x201150 or not isinstance(child.get("noisePath"), str)
                or (variation is not None and (type(variation) not in (float, int) or variation != 0))
                or child.get("noiseScaleOverLife") is not None
                or type(strength) not in (float, int) or not math.isfinite(strength)):
            return None
        texture, frames = texture_atlas(child["noisePath"], child["noiseSampler"])
        if len(frames) != 1 or frames[0][:4] != [0, 0, 1, 1] or row["rect"] != [0, 0, 1, 1]:
            return None
        row["noise"] = {"texture": texture, "strength": strength}
        # WGC 11.22.0.30 RVA 0xb9e831 and 0xb9e897-0xb9e904 read the
        # same U/V pair. Only enableNoiseScroll (+0x2ca) offsets it.
        # The shader can sample the red channel directly with the base UV.
        disabled = ("enableNoiseScroll", "usePerspectiveMapping", "enableFlow", "enableFlowAnimation",
                    "enableUvScale", "enableUvScroll", "enableMask", "enableFrameBlend", "frameOverLifeEnabled")
        if (child["enableNoise"] is True and all(child.get(key) is False for key in disabled)
                and frames[0] == [0, 0, 1, 1, 0, 0, 1, 1]):
            row["_sharedNoiseUv"] = True
    return {**row, "blend": ATTACHMENT_BLENDING[child["blending"]], "opacity": opacity,
            "end": life, "duration": life + row["life"], "repeatCount": 1, "name": str(child.get("name", ""))}


def _nested_point_sprites(layer, emitter, transform, position, scale, duration, offset, read_atlas, *,
                          socket_pose=None, rate_rows=None, paths=None, texture_atlas=None, lod=None):
    """Propagate the finite parent trajectory into its inherited single sprites."""
    inner = layer.get("innerEmitter")
    direction = emitter.get("emissionVector")
    rotation = _emission_quat(direction)
    sphere = rate_rows is not None and isinstance(inner, dict) and inner.get("type") == 4
    if (not isinstance(inner, dict) or emitter.get("type") != 0 or (inner.get("type") != 0 and not sphere)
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
    rates = []
    ribbons = []
    for child in inner.get("layers", []):
        if child.get("isDisabled"):
            continue
        if (not sphere and paths is not None and child.get("layerType") == "particlesStripe"
                and math.isclose(scale, 1., abs_tol=1e-6)):
            try:
                stripe = _path_stripe(child, inner, layer, life, texture_atlas, lod)
            except (KeyError, TypeError, OSError, ValueError, UnicodeError):
                stripe = None
            if stripe is not None:
                ribbons.append(stripe)
            else:
                complete = False
            continue
        if sphere:
            try:
                rate_row = _nested_rate(child, inner, layer, life, read_atlas, lod)
            except (KeyError, TypeError, OSError, ValueError, UnicodeError):
                rate_row = None
            if rate_row is not None:
                rates.append(rate_row)
            else:
                complete = False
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
        for ribbon in ribbons:
            frame = np.eye(4)
            frame[:3, 3] = origin
            # The export stores positions in the host model's frame. Transform
            # the tail speed by the exact same sampled emitter basis at birth.
            drift = basis @ np.asarray(ribbon["nodeVelocity"])
            paths.append({**ribbon, "offset": offset + birth, "matrix": frame.T.ravel().tolist(),
                          "nodeVelocity": drift.tolist(),
                          "parentPath": keys[:math.ceil(life / step)]})
        for rate_row in rates:
            # The parent is retired before its last step. Children can outlive it.
            rate_rows.append({**rate_row, "position": origin.tolist(), "offset": offset + birth,
                              "duration": life, "parentPath": keys[:math.ceil(life / step)],
                              "size": [x * y for x, y in zip(rate_row["size"], size_factor[:2], strict=True)],
                              "sizeVariation": [x * y for x, y in
                                                zip(rate_row["sizeVariation"], size_factor[:2], strict=True)]})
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


def _socket_force_samples(entry, pose, scale, offset, start, end):
    """Sample a constant local vector on the common birth/force tick grid.

    The emitter can rotate after a particle detaches. Its inherited velocity
    uses the birth pose, but each 60 Hz force update uses the pose at that
    update. Never extrapolate variable birth clocks or a changing scale.
    """
    force = entry.get("simpleForce", {})
    axes = force.get("axes", [])
    rate = entry["count"]
    if (entry.get("countVariation") or force.get("world") or not float(rate).is_integer()
            or not 1 <= rate <= 8192 or entry.get("orientation", 1) != 1
            or len(axes) != 3 or not all(len(axis) == 1 for axis in axes)):
        return None
    vector = np.array([axis[0][1] for axis in axes])
    frequency = math.lcm(60, int(rate))
    ticks = (math.floor((end - start) * rate) * (frequency // int(rate))
             + math.ceil((entry["life"] + entry["lifeVariation"]) * 60) * (frequency // 60))
    if ticks >= 2048:
        return None
    values = []
    for tick in range(ticks + 1):
        matrix = pose(offset + start + tick / frequency)
        size = _uniform_scale(matrix)
        if size is None or not math.isclose(size, scale, rel_tol=1e-6, abs_tol=1e-6):
            return None
        values.append((matrix[:3, :3] / size @ vector).tolist())
    return {"frequency": frequency, "values": values}


def _fixed_force_basis(entry, pose, original_axes, scale, offset, times):
    """A local force needs the same facing throughout integration, not just at birth."""
    force = entry.get("simpleForce")
    if not force or force["world"]:
        return True
    # Match the shader's 60 Hz velocity updates. A fractional last step has
    # no subsequent displacement. Reject motion between the birth samples.
    steps = math.ceil((entry["life"] + entry["lifeVariation"]) * 60)
    if steps > 360 or len(times) * (steps + 1) * entry["repeatCount"] > 65536:
        return False
    for birth in times:
        for step in range(steps + 1):
            axes = pose(offset + birth + step / 60)[:3, :3] / scale
            if not np.allclose(axes, original_axes, rtol=1e-6, atol=1e-6):
                return False
    return True


def _retained_wind_window(entry, layer, effect, preview, prewarm):
    """Preserve short emission windows without clearing a surviving cohort."""
    period = entry["duration"]
    start, end = layer.get("startTime", 0.), layer.get("endTime", period)
    if not all(type(x) in (int, float) and math.isfinite(x) for x in (start, end)) or not 0 <= start < end <= period:
        return None
    if start == 0 and end == period:
        return 1  # The existing continuous schedule has no inactive interval.
    if (effect.get("pe.clearOnRestart") is not False or effect.get("pe.stopWhenEmpty") is not False
            or prewarm or (preview and preview.cues) or layer.get("isLooped") is not False
            or entry.get("countVariation") or entry.get("birthWindow") or entry.get("layerLoop")):
        return None
    life = entry["life"] + entry["lifeVariation"]
    count = (end - start) * entry["count"]
    if not (end - start <= life and 1 <= count <= 8192 and end + life <= period * 64):
        return None
    # One track per concurrently live generation, reused only after its
    # last possible death. Local reset wraps the wind clock, never a live tail.
    tracks = max(1, math.ceil((end + life) / period))
    span = period * tracks
    if not math.isfinite(span) or span < end + life or tracks > 64 or tracks * count > 65536:
        return None
    entry.update(spawnWindow=[start, end], clearOnRestart=True)
    return tracks


def _finite_spawn_windows(entry: dict, *, clear=False) -> list[dict]:
    """Give overlapping finite bursts independent particle lifetimes."""
    window, repeats = entry.get("spawnWindow"), entry.get("repeatCount")
    # A one-shot curved rate has explicit birth times, but the same tail
    # as a constant burst. Keep the birth cutoff fixed and extend only
    # the playback deadline. Other birthWindow schedules own their clocks.
    if window is None and repeats == 1 and "countSegments" in entry and "countVariationSegments" in entry:
        window = entry.get("birthWindow")
    if window is None or repeats is None or entry.get("prewarm"):
        return [entry]
    period = entry["duration"]
    last_death = window[1] + entry["life"] + entry["lifeVariation"]
    if last_death <= period:
        return [entry]
    if clear and repeats > 1:
        # A real restart kills every previous birth. Only the last pass
        # has no successor, so only that pass may outlive its period.
        return [{**entry, "repeatCount": repeats - 1},
                {**entry, "duration": last_death, "repeatCount": 1,
                 "offset": entry["offset"] + (repeats - 1) * period}]
    # Reuse a burst track only once all its live particles have expired.
    # Interleaving the tracks keeps the original cadence across the effect.
    tracks = min(repeats, math.ceil(last_death / period))
    duration = last_death if tracks == repeats else tracks * period
    return [{**entry, "duration": duration, "offset": entry["offset"] + i * period,
             "repeatCount": (repeats - i + tracks - 1) // tracks}
            for i in range(tracks)]


def _socket_frame(binding, rotation, offset):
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
    return joint, center, basis


def _inherited_socket_rate(entry, layer, effect, binding, rotation, offset, scale, *, stretch=False):
    """Continuously emitted billboards inheriting the live joint frame."""
    if (binding is None or effect.get("pe.inheritScale") is not False or layer.get("layerType") != "particles"
            or layer.get("inheritPosition") is not True or layer.get("inheritChangesRotation") is not True
            or layer.get("inheritChangesScale") is not False or layer.get("particleOrientation") != (0 if stretch else 1)
            or layer.get("startTime") != 0 or layer.get("endTime") != entry["duration"]
            or any(layer.get(k) for k in ("isLooped", "forces", "simplifiedForces", "applyGlobalForces"))
            or (not stretch and entry.get("speed"))
            or any(entry.get(k) for k in ("speedVariation", "prewarm", "repeatCount", "countVariation"))
            or not math.isclose(scale, 1., abs_tol=1e-6)):
        return None
    pose = _socket_frame(binding, rotation, offset)
    if not pose:
        return None
    joint, center, basis = pose
    if stretch:
        entry = {**entry, "socketStretch": True, "clearOnRestart": True,
                 "birthWindow": [0., entry["duration"]]}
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


def _socket_rate_windows(entry, socket_pose, emitter_matrix, scale, *, clear=False):
    """Bake object-space pose deltas for the explicit births of a finite rate layer."""
    window = entry.get("spawnWindow") or entry.get("birthWindow")
    repeats = entry.get("repeatCount")
    if window is None or entry.get("prewarm"):
        return []
    entry = entry.copy()
    start, end = window
    period = entry["duration"]
    steady = repeats is None
    if steady:
        settled = entry.pop("_settledAfter", None)
        if (settled is None or not math.isfinite(settled) or entry.get("countVariation")
                or end + entry["life"] + entry["lifeVariation"] > period):
            return []
        # Explicit intro bursts, then one repeating burst in the final pose.
        repeats = 1 + max(0, math.ceil((settled - entry["offset"]) / period))
        entry["repeatCount"] = repeats
        entry.pop("clearOnRestart", None)
    # Variable rates and ordered world forces use the explicit 60 Hz birth
    # schedule. Every birth on one tick shares its pose, even at high rates.
    ordered = entry.get("orderedWorldForces") == 1
    stepped = bool(entry.get("countVariation")) or ordered
    if ordered:
        count = first_tick(end, strict=False)  # Ordered windows always begin at zero.
    else:
        count = math.ceil((end - start) * 60) if stepped else math.floor((end - start) * entry["count"])
    if (not 0 < repeats <= 64 or not 0 < count <= 8192
            or (end - start) * (entry["count"] + entry.get("countVariation", 0.)) >= 8193
            or count * repeats > 65536):
        return []
    duration = max(period, end + entry["life"] + entry["lifeVariation"])
    original_axes = emitter_matrix[:3, :3] / scale
    times = [min(end, start + (i + 1) / 60) if stepped else start + (i + 1) / entry["count"]
             for i in range(count)]
    rows = []
    for cycle in range(repeats):
        offset = entry["offset"] + cycle * period
        forces = None
        if not _fixed_force_basis(entry, socket_pose, original_axes, scale, offset, times):
            forces = _socket_force_samples(entry, socket_pose, scale, offset, start, end)
            if not forces or repeats * len(forces["values"]) > 65536:
                return []
        poses = []
        for at in times:
            pose = socket_pose(offset + at)
            sampled_scale = _uniform_scale(pose)
            if sampled_scale is None or not math.isclose(sampled_scale, scale, rel_tol=1e-6, abs_tol=1e-6):
                return []
            rotation = _matrix_quat(pose[:3, :3] / sampled_scale @ original_axes.T)
            if rotation is None:
                return []
            poses.append([*(pose[:3, 3] - entry["position"]).tolist(), *rotation])
        cutoff = period if clear and cycle + 1 < repeats else duration
        row = {**entry, "duration": cutoff, "offset": offset, "repeatCount": 1}
        if forces is not None:
            row["socketForces"] = forces
        if steady and cycle == repeats - 1:
            row.pop("repeatCount")
            row["clearOnRestart"] = True
        if stepped:
            row.pop("spawnWindow", None)
            row.update(birthWindow=window, mapSingleCycle=True, socketStepPoses=poses)
        else:
            row.pop("birthWindow", None)
            row.update(spawnWindow=window, socketBirthPoses=poses)
        rows.append(row)
    return rows


def _mark_environment_fog(layer, rows, stats, kind):
    """ENABLE_FOG is per emitted layer. VERTEX_FOG belongs to the viewing scene."""
    if layer.get("enableFog") is True:
        for item in rows:
            item["environmentFog"] = True
    elif layer.get("enableFog", False) is not False:
        stats[f"unsupported_{kind}_fog"] += 1


def _rest_markers(entity_id, emitter_index, instance, layer_index, layer):
    # _emitter resolves this quality before following any clone chain.
    # Keep the original instance and layer indices, including disabled gaps.
    levels = [row.get("emitter.quality") for row in instance["emitter.data"]]
    high = "Quality: [HIGH,HIGHEST]"
    quality = high if high in levels else "Default"
    if levels.count(quality) != 1:
        return []
    marker = dict(entity=entity_id, emitter=emitter_index, quality=quality, layer=layer_index)
    if layer.get("layerType") == "particles":
        # Animated flow can expand into several native meshes before the
        # ordinary sprite/rate bindings. It has no one-to-one source proof.
        if layer.get("enableFlowAnimation"):
            return []
        if (type(layer.get("isSingle")) is bool and not layer.get("isLong")
                and layer.get("particleOrientation") in (1, 2, 4, 8)):
            return [marker]
    elif layer.get("layerType") == "superEmitter":
        children = (layer.get("innerEmitter") or {}).get("layers", ())
        active = [(i, child) for i, child in enumerate(children) if child.get("isDisabled") is not True]
        if all(child.get("layerType") == "particlesStripe" for _, child in active):
            return [dict(marker, inner=i) for i, _ in active]
    return []


def _bind_rest_rows(rows, markers):
    if markers is None:
        return True
    if len(rows) != len(markers):
        return False
    for row, marker in zip(rows, markers, strict=True):
        row["restSource"] = marker
    return True


def export_attachment_particles(scene: dict, source: Path, glb, game_data: Path,
                                *, initial_transform=None, track_pose=False, effect_starts=None,
                                allow_legacy_approximation=False, static_preview=False,
                                motion_starts=None, rest_sources: dict[int, int] | None = None,
                                nested_rate_entries: list[dict] | None = None,
                                speed_rate_entries: list[dict] | None = None,
                                detached_rate_entries: list[dict] | None = None,
                                detached_mesh_entries: list[dict] | None = None,
                                sparse_mesh_joints: dict[int, str] | None = None,
                                gradient_entries: list[dict] | None = None,
                                path_stripe_entries: list[dict] | None = None,
                                joint_nodes: dict[int, dict[str, int]] | None = None,
                                mesh_entries: list[dict] | None = None,
                                branch_nodes: dict[int, int] | None = None,
                                stripe_entries: list[dict] | None = None,
                                live_socket_rates=False, retiring_switch=False, opening_branch=None, stationary_preview=False,
                                moving_preview=False,
                                ) -> tuple[list[dict], list[dict], dict]:
    """Return normalized particle entries and diagnostics for one attachment SC2."""
    emitters = {}
    for node in scene.get("#dataNodes", []):
        if node.get("##name") == "ParticleEmitterNode":
            raw = decode_bytes(node.get("#id"))
            if raw is not None and len(raw) == 8:
                key = int.from_bytes(raw, "little")
                # A reference into a duplicated table cannot prove a rest
                # source. Let the existing missing-emitter diagnostic fire.
                emitters[key] = None if rest_sources is not None and key in emitters else node
    entries = []
    sprites = []
    stats = Counter()
    atlas_cache: dict[str, tuple[int, list[list[float]]] | None] = {}
    preview_starts = (_preview_particle_starts(scene) or None) if effect_starts is None else effect_starts
    # Static skin previews keep their existing layer support when supplied
    # with an explicit schedule for scene Added.
    relaxed = preview_starts is None or static_preview or allow_legacy_approximation
    stripe_sockets = _stripe_sockets(scene, joint_nodes or {}) if path_stripe_entries is not None else {}
    bindings = _particle_joint_bindings(scene, joint_nodes) if joint_nodes is not None else {}
    live_sockets = {}
    gradient_sockets = live_sockets if live_socket_rates else ({} if gradient_entries is not None else None)
    sockets = particle_socket_poses(scene, source, motion_starts, initial_transform,
                                    joint_nodes=joint_nodes, live=gradient_sockets)
    geometry = None
    mesh_cache = {}
    geometry_path = source.with_name(source.name.replace(".sc2.dvpl", ".scg.dvpl"))

    sprite_seed = 0

    def mesh_index(source_id, *, colors=False, plain=False):
        nonlocal geometry
        if geometry is None:
            if not geometry_path.is_file():
                stats["missing_mesh_geometry"] += 1
                return None
            geometry = Geometry(geometry_path)
        group = geometry.groups.get(source_id, {})
        if plain and (group.get("vertexFormat") != 0x0b or group.get("rhi_primitiveType") != 1):
            stats["unsupported_mesh"] += 1
            return None
        if colors and group.get("vertexFormat") != 0x0f:
            stats["unsupported_mesh_color"] += 1
            return None
        if source_id not in mesh_cache:
            mesh_cache[source_id] = _mesh_particle_geometry(geometry, glb, source_id)
        if mesh_cache[source_id] is None:
            stats["unsupported_mesh"] += 1
        return mesh_cache[source_id]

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

    pending_rest = ({key for key, value in (effect_starts or {}).items() if value is not None}
                    if rest_sources is not None else set())
    for entity, comps, m, anchor, preview_delay, branch in _active_particle_entities(
            scene, initial_transform, preview_starts=preview_starts, branch_nodes=branch_nodes,
            opening_branch=opening_branch):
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
        rest_id = None
        if rest_sources is not None:
            rest_id = rest_sources.get(id(entity))
            pending_rest.discard(id(entity))
            if (type(rest_id) is not int or rest_id != entity.get("id") or not effect.get("pe.emitters")
                    or not preview or not preview.once or repeats != 1 or preview.cues or branch is None):
                stats["unsupported_rest_source"] += 1
                continue
        for emitter_index, instance in enumerate(effect.get("pe.emitters", [])):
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
            if rest_id is not None and not emitter.get("layers"):
                stats["unsupported_rest_layer"] += 1
            for layer_index, layer in enumerate(emitter.get("layers", [])):
                if layer.get("isDisabled") is True:
                    continue
                markers = None
                if rest_id is not None:
                    markers = _rest_markers(rest_id, emitter_index, instance, layer_index, layer)
                    if not markers:
                        stats["unsupported_rest_layer"] += 1
                        continue
                active = layer.get("activeLODS")
                if not (isinstance(active, list) and len(active) == 4 and any(active)):
                    stats["skipped_lod"] += 1
                    continue
                if preview and preview.cues and (socket_bound or layer.get("layerType") not in ("particles", "mesh")):
                    # Detached paths need an independent socket history per activation.
                    stats["unsupported_particle_restart"] += 1
                    continue
                if (markers is None and stripe_entries is not None
                        and layer.get("layerType") in ("particlesStripe", "superEmitter")):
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
                            _mark_environment_fog(stripe, [row], stats, "stripe")
                            rendered += 1
                        if rendered:
                            stats["rendered_stripe"] += rendered
                            if rendered != len(stripes):
                                stats["unsupported_stripe"] += len(stripes) - rendered
                            continue
                if layer.get("layerType") == "superEmitter":
                    nested_rows, complete = [], False
                    binding = stripe_sockets.get(id(entity))
                    # A centred emitter with pe.inheritScale=false needs only
                    # the joint's world position and rotation. Do not multiply
                    # its speed or ribbon width by the joint's authored scale.
                    if (binding and socket is not None and joint is None
                            and (math.isclose(scale, 1., abs_tol=1e-6) or not np.any(spawn_offset))
                            and _inside_branch(glb.nodes, branch, binding[0])):
                        try:
                            follow = _socket_stripes(layer, emitter, effect, binding, rotated, spawn_offset,
                                                     offset, lod, repeats, stripe_atlas)
                        except (TypeError, OSError, ValueError, KeyError):
                            follow = []
                        if follow and _bind_rest_rows(follow, markers):
                            target = glb.nodes[binding[0]].setdefault("extras", {})
                            target.setdefault("wotbPathStripes", {"schema": 1, "layers": []})["layers"].extend(follow)
                            stats["rendered_socket_stripe"] += len(follow)
                            if any(f.get("world") for f in (follow[0]["parent"] or {}).get("forces", [])):
                                stats["approximate_socket_wind"] += 1
                            continue
                    if markers is not None:
                        # A rest stripe must follow its proven socket, never a
                        # different parent path with an unrelated birth clock.
                        stats["unsupported_nested_emitter"] += 1
                        continue
                    rates = [] if nested_rate_entries is not None and repeats is not None and 0 < repeats <= 64 else None
                    paths = [] if rates is not None and path_stripe_entries is not None else None
                    if joint is None and anchor is None and not start_from:
                        delay = preview.delay if preview is not None else preview_delay
                        if (emitter.get("type") == 0 and rates is not None and not socket_bound
                                and layer.get("sizeOverLife3ds")):
                            from attachment_particle_bursts import stationary_burst
                            try:
                                burst = stationary_burst(layer, emitter, duration, delay, m, position, lod, read_atlas)
                            except (TypeError, OSError, ValueError, KeyError, IndexError):
                                burst = []
                            if burst:
                                rates.extend({**row, "offset": row["offset"] + cycle * duration}
                                             for cycle in range(repeats) for row in burst)
                                complete = True
                        elif emitter.get("type") == 4 and rates is not None and socket_bound and socket is not None:
                            from attachment_particle_bursts import burst_layers
                            for cycle in range(repeats):
                                try:
                                    burst = burst_layers(layer, emitter, duration, delay + cycle * duration,
                                                         emitter_pose, lod, read_atlas)
                                except (TypeError, OSError, ValueError, KeyError):
                                    burst = []
                                if not burst:
                                    break
                                rates.extend(burst)
                            else:
                                complete = True
                        elif emitter.get("type") == 4 and paths is not None and not socket_bound:
                            from attachment_particle_bursts import flight_stripes
                            for cycle in range(repeats):
                                try:
                                    flight = flight_stripes(layer, emitter, duration, delay + cycle * duration,
                                                            lambda _: m, lod, stripe_atlas)
                                except (TypeError, OSError, ValueError, KeyError):
                                    flight = []
                                if not flight:
                                    break
                                paths.extend(flight)
                            else:
                                complete = True
                        elif not socket_bound and not (rates is not None and (layer.get("innerEmitter") or {}).get("type") == 4):
                            nested_rows, complete = _nested_point_sprites(
                                layer, emitter, m, position, scale, duration, delay, read_atlas)
                        elif (not socket_bound or socket is not None) and repeats is not None and 0 < repeats <= 64:
                            complete = True
                            for cycle in range(repeats):
                                rows, full = _nested_point_sprites(
                                    layer, emitter, m, position, scale, duration, delay + cycle * duration,
                                    read_atlas, socket_pose=emitter_pose if socket_bound else None, rate_rows=rates,
                                    paths=paths, texture_atlas=stripe_atlas, lod=lod)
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
                    if paths:
                        # Preserve the existing zero counter for noise-free paths.
                        stats["approximate_stripe_noise_uv"] += _unproven_noise_uv(paths)
                        if extras is None:
                            # A separate envelope prevents older viewers from silently
                            # interpreting a moving source as a stationary stripe.
                            path_stripe_entries.extend(paths)
                        else:
                            extras.setdefault("wotbPathStripes", {"schema": 1, "layers": []})["layers"].extend(paths)
                        stats["rendered_path_stripe"] += len(paths)
                    if rates:
                        if extras is None:
                            nested_rate_entries.extend(rates)
                        else:
                            extras.setdefault("wotbNestedRates", {"schema": 1, "layers": []})["layers"].extend(rates)
                        stats["rendered_nested_rate"] += len(rates)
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
                if (sparse_mesh_joints and preview and socket is not None and joint is None and anchor is None
                        and not track_pose and initial_transform is None and rotated is None
                        and layer.get("isLong") and repeats == 1 and offset == 0 and math.isclose(scale, 1., abs_tol=1e-6)
                        and effect_starts and effect_starts.get(id(entity)) is preview
                        and (live := live_sockets.get(id(entity))) and live[0] in sparse_mesh_joints
                        and _owns_joint(glb.nodes, branch, live[0])):
                    from attachment_joint_burst import joint_burst

                    row = joint_burst(layer, emitter, effect, instance, preview, frames, lod, _particle_segments)
                    pose = _socket_frame(live, None, spawn_offset) if row else None
                    if pose and np.isfinite(pose[1]).all() and max(map(abs, pose[1])) <= 1e6:
                        node, center, basis = pose
                        plan = glb.nodes[node].setdefault("extras", {}).setdefault("wotbJointBursts", {
                            "schema": 1, "jointUid": sparse_mesh_joints[node], "layers": []})
                        if len(plan["layers"]) >= 16:
                            stats["unsupported_joint_burst_budget"] += 1
                            continue
                        sampler = layer["spriteSampler"]
                        texture = glb.image(("attachmentParticle", path, sampler), image, "image/png")
                        row.update(position=center.tolist(), basis=basis, texture=_native_mesh_sampler(glb, texture, sampler))
                        plan["layers"].append(row)
                        stats["requires_joint_burst_inputs"] += 1
                        continue
                if (sparse_mesh_joints and preview and socket is not None and joint is None and anchor is None
                        and not track_pose and initial_transform is None and rotated is None
                        and layer.get("layerType") == "mesh" and layer.get("number") == 0
                        and effect_starts and effect_starts.get(id(entity)) is preview
                        and (live := live_sockets.get(id(entity))) and live[0] in sparse_mesh_joints
                        and _owns_joint(glb.nodes, branch, live[0])):
                    from attachment_sparse_mesh import sparse_mesh

                    node, local_matrix = live
                    row = sparse_mesh(layer, emitter, effect, instance, frames, preview, local_matrix, lod,
                                      _particle_segments)
                    if row:
                        node_extras = glb.nodes[node].setdefault("extras", {})
                        if len(node_extras.get("wotbSparseMeshes", {}).get("layers", ())) >= 16:
                            stats["unsupported_sparse_mesh_budget"] += 1
                            continue
                        mesh = mesh_index(layer["meshGeometryId"], plain=True)
                        if mesh is None:
                            continue
                        try:
                            material = _styled_mesh_material(glb, game_data, layer, path, image, frames, full_frame=True)
                        except (OSError, ValueError, UnicodeError):
                            stats["unsupported_mesh_material"] += 1
                            continue
                        sparse = node_extras.setdefault("wotbSparseMeshes", {
                            "schema": 1, "jointUid": sparse_mesh_joints[node], "layers": []})
                        row.update(material, mesh=mesh, name=str(entity.get("name", "")))
                        sparse["layers"].append(row)
                        stats["requires_sparse_mesh_inputs"] += 1
                        continue
                if ((detached_rate_entries is not None or detached_mesh_entries is not None)
                        and socket is not None and preview and preview.once is True
                        and type(preview.repeats) is int and not branch_nodes
                        and preview.repeats == 1 and not preview.cues and repeats == 1 and layer.get("isLooped")
                        and joint is None and anchor is None and branch is None and not track_pose
                        and initial_transform is None and effect_starts and effect_starts.get(id(entity)) is preview):
                    from attachment_detached_rate import burst_socket, detached_rate

                    bound = burst_socket(scene, entity, motion_starts)
                    if bound and detached_mesh_entries is not None and layer.get("layerType") == "mesh":
                        from attachment_detached_mesh import detached_mesh

                        row = detached_mesh(layer, emitter, effect, instance, frames, emitter_pose, offset, lod)
                        if row:
                            if len(detached_mesh_entries) >= 16:
                                stats["unsupported_detached_mesh_budget"] += 1
                                continue
                            mesh = mesh_index(layer["meshGeometryId"], plain=True)
                            if mesh is None:
                                continue
                            try:
                                material = _styled_mesh_material(glb, game_data, layer, path, image, frames, full_frame=True)
                            except (OSError, ValueError, UnicodeError):
                                stats["unsupported_mesh_material"] += 1
                                continue
                            del material["fps"], material["loopFrames"]
                            material["vertexAnimation"]["amplitude"] = layer["vertexAnimationAmplitude"]
                            material["mask"]["speed"] = layer["maskUvScrollSpeed"]
                            row.update(material, mesh=mesh, name=str(entity.get("name", "")))
                            if lod is not None:
                                row["lod"] = {"distances": lod, "active": active}
                            detached_mesh_entries.append(row)
                            stats["requires_detached_mesh_inputs"] += 1
                            continue
                    burst = (detached_rate(layer, emitter, effect, instance, frames, emitter_pose, offset)
                             if bound and detached_rate_entries is not None else None)
                    if burst:
                        if len(detached_rate_entries) >= 16:
                            stats["unsupported_detached_burst_budget"] += 1
                            continue
                        sampler = layer["spriteSampler"]
                        texture = glb.image(("attachmentParticle", path, sampler), image, "image/png")
                        burst["texture"] = _native_mesh_sampler(glb, texture, sampler)
                        if lod is not None:
                            burst["lod"] = {"distances": lod, "active": active}
                        detached_rate_entries.append(burst)
                        stats["requires_detached_burst_inputs"] += 1
                        continue
                if (layer.get("layerType") == "particles" and layer.get("isSingle") is True
                        and layer.get("useThreePointGradient")):
                    # A legacy sprite would sample the raw grayscale texture.
                    # Keep the material in an opt-in camouflage-only envelope.
                    from attachment_gradient_sprite import fixed_gradient, gradient_frame

                    material = None
                    if (gradient_entries is not None and not relaxed and not track_pose and anchor is None
                            and socket_bound and joint is None and rotated is None and rest_sources is None
                            and preview and effect_starts.get(id(entity)) is preview):
                        material = fixed_gradient(layer, emitter, effect, instance, preview, frames, lod)
                    binding = (gradient_frame(scene, entity, m, socket, gradient_sockets.get(id(entity)),
                                              motion_starts, source, sockets.clips)
                               if material else None)
                    pose = _socket_frame(binding, None, np.zeros(3)) if binding else None
                    if (not pose or (pose[0] is not None and not _owns_joint(glb.nodes, branch, pose[0]))):
                        stats["unsupported"] += 1
                        continue
                    bone, center, basis = pose
                    planes = [_sprite_entry({**layer, "useThreePointGradient": False, "particleOrientation": bit},
                                            emitter, center, basis, 0, frames, duration, offset, native_life=True)
                              for bit in (2, 8)]
                    if any(row is None for row in planes):
                        stats["unsupported"] += 1
                        continue
                    target = glb.nodes[bone].setdefault("extras", {}) if bone is not None else extras
                    rows = (target.setdefault("wotbGradientSprites", {"schema": 1, "layers": []})["layers"]
                            if target is not None else gradient_entries)
                    if len(rows) + len(planes) > 64:
                        stats["unsupported_gradient_sprite_budget"] += 1
                        continue
                    sampler = layer["spriteSampler"]
                    image_id = glb.image(("gradientSprite", path, sampler), image, "image/png")
                    tex = _native_mesh_sampler(glb, image_id, sampler)
                    for row in planes:
                        row.update(gradient=material, texture=tex,
                                   ignoreWorldScale=True, emitterOffset=spawn_offset.tolist(),
                                   sortOrigin=center.tolist(), prewarm=start_from, softDepthSlope=layer["depthDifferenceSlope"],
                                   lod={"distances": lod, "active": active})
                        if preview.once:
                            row.update(playOnce=True, repeatCount=1)
                    rows.extend(planes)
                    stats["rendered_gradient_sprite"] += len(planes)
                    continue
                rate_map = attractor = None
                key = ("attachmentParticle", path)
                if (preview and not preview.once and not preview.cues and repeats is None
                        and not socket_bound and joint is None and anchor is None and branch is None
                        and rotated is None and instance.get("emitter.scale") == [1., 1., 1.]):
                    if layer.get("enableFlow") or layer.get("enableNoise"):
                        from export_attachment_flow import steady_rate_map

                        rate_map = steady_rate_map(layer, emitter, effect, frames, load_atlas)
                    elif (layer.get("forces") and offset == 0 and initial_transform is None and not track_pose
                          and effect_starts is not None and effect_starts.get(id(entity)) is preview
                          and math.isclose(scale, 1., rel_tol=0., abs_tol=UNIT_SCALE_EPSILON)):
                        attractor = point_gravity(scene, entity, instance, layer, emitter, effect, frames,
                                                  _particle_segments)
                    if rate_map or attractor:
                        key = ("attachmentParticle", path, layer["spriteSampler"])
                texture = glb.image(key, image, "image/png")
                try:
                    soft_slope = _soft_depth_slope(layer)
                    fuse_edges = _fuse_blend_edges(layer)
                except ValueError:
                    stats["invalid_particle_material"] += 1
                    continue
                render_layer = _relaxed_layer(layer) if relaxed else layer
                render_emitter = _relaxed_emitter(emitter) if relaxed else emitter
                # Orientation only decides whether the shader can be represented.
                # Other bases must not fall back to an ordinary un-eroded mesh.
                erosion = layer.get("layerType") == "mesh" and "alphaErosionOverLife" in layer
                if (mesh_entries is not None and layer.get("enableFlowAnimation") and not erosion and joint is None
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
                                _bind_effect_cues(row, preview)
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
                            _mark_environment_fog(layer, native_rows, stats, "mesh")
                            stats["rendered_native_flow"] += 1
                            continue
                if mesh_entries is not None and layer.get("layerType") == "mesh":
                    if erosion and (not preview or not preview.once or repeats != 1 or preview.cues or start_from
                                    or effect.get("pe.clearOnRestart") is not False
                                    or effect.get("pe.stopWhenEmpty") is not False
                                    or effect.get("pe.inheritScale") is not False
                                    or joint is not None or socket_bound or anchor is not None or branch is not None
                                    or rotated is not None or instance.get("emitter.scale") != [1., 1., 1.]):
                        stats["unsupported_mesh"] += 1
                        continue
                    entry = None if erosion else _mesh_particle_entry(layer, emitter, m, position, scale, duration, offset)
                    if entry is None and not erosion:
                        entry = _stationary_mesh_entry(layer, emitter, m, position, scale, duration, offset)
                    if entry is None and not erosion:
                        entry = _flow_mesh_entry(layer, emitter, m, position, scale, duration, offset)
                    has_legacy_flow = entry is not None and "flow" in entry
                    mesh_rows = [entry] if entry is not None else None
                    styled = None
                    if mesh_rows is None:
                        mesh_origin = m[:3, 3] + m[:3, :3] / scale @ spawn_offset
                        if not erosion:
                            mesh_rows = _styled_mesh_entries(layer, emitter, m, mesh_origin, scale, duration, offset)
                        timed = mesh_rows is None or (len(frames) > 1 and not layer.get("enableVertexAnimation"))
                        if timed:
                            mesh_rows = timed_mesh_entries(layer, emitter, m, mesh_origin, scale, duration, offset,
                                                          _particle_segments, detached=erosion)
                        if mesh_rows is not None:
                            try:
                                styled = _styled_mesh_material(glb, game_data, layer, path, image, frames, timed=timed)
                            except (OSError, ValueError, UnicodeError):
                                stats["unsupported_mesh_material"] += 1
                                continue
                    if mesh_rows is None and allow_legacy_approximation and not erosion:
                        # PrepareEmitterParameters rotates spawn position while preserving length.
                        mesh_origin = m[:3, 3] + m[:3, :3] / scale @ spawn_offset
                        mesh_rows = _moving_mesh_entries(layer, emitter, m, mesh_origin, scale, duration, offset)
                    if (mesh_rows is None or (joint is not None and not has_legacy_flow and styled is None)
                            or (anchor is not None and joint is None and not track_pose)
                            or effect.get("pe.inheritScale") is not False):
                        stats["unsupported_mesh"] += 1
                        continue
                    mesh = mesh_index(layer.get("meshGeometryId"), colors=styled and styled.get("vertexColors"))
                    if mesh is None:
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
                        _bind_effect_cues(entry, preview)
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
                    _mark_environment_fog(layer, mesh_rows, stats, "mesh")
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
                    if any(entry is None for entry in fixed) and (motion := single_sprite_motion(
                            layer, emitter, scale, duration, _particle_segments)):
                        # Use the same deterministic birth for all crossed planes.
                        fixed = [_sprite_entry({**layer, "particleOrientation": bit, "forces": [], "isLooped": False},
                                               emitter, position, quat, texture, frames, duration, offset, scale,
                                               native_life=True) for bit in orientations]
                        for plane in fixed:
                            if plane is not None:
                                plane["follow"] = motion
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
                            if layer.get("noiseScaleOverLife") is not None:
                                noise["strengthCurve"] = _particle_segments(layer["noiseScaleOverLife"])
                            if layer.get("enableNoiseScroll"):
                                noise["offset"] = speed
                                noise["speed"] = [v * (1 if layer.get(k) is None else layer[k])
                                                  for v, k in zip(speed, ("noiseUScrollSpeedOverLife",
                                                                         "noiseVScrollSpeedOverLife"))]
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
                        _bind_effect_cues(entry, preview)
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
                    if not _bind_rest_rows(fixed, markers):
                        stats["unsupported_rest_layer"] += 1
                        continue
                    if joint is not None:
                        glb.nodes[joint].setdefault("extras", {}).setdefault("ambientSprites", []).extend(fixed)
                    elif extras is not None:
                        extras.setdefault("ambientSprites", []).extend(fixed)
                    else:
                        sprites.extend(fixed)
                    _mark_environment_fog(layer, fixed, stats, "sprite")
                    stats["rendered_sprite"] += len(fixed)
                    if (fixed[0].get("nativeLife") and layer.get("sizeOverLife3ds") is not None
                            and "sizeRamp" not in fixed[0]):
                        stats["unsupported_sprite_size_curve"] += 1
                    continue
                opacity = layer.get("alphaOverLife")
                segments = _alpha_segments(opacity)
                # The rate decoder accepts only linear keys. Keep short step
                # and cubic curves too, rather than dropping an entire layer.
                if (not segments and isinstance(opacity, list) and len(opacity) == 2 and opacity[0] == 2
                        and isinstance(opacity[1], list) and any(k and k[0] != 1 for k in opacity[1])):
                    segments = _particle_segments(opacity)
                forces = layer.get("forces")
                if forces is not None and not (isinstance(forces, list) and all(isinstance(f, dict) for f in forces)):
                    stats["unsupported"] += 1
                    continue
                rate_layer = _rate_sprite_layer(layer, allow_rotation_jitter=True)
                if attractor:
                    # The 3D rotation and native animation keys belong to
                    # the new clock. Do not also run the scalar approximation.
                    rate_layer.update(forces=[], spin3d=None, spinVariation3d=None, animSpeedOverLife=None)
                if rate_map and rate_layer.get("_constantForces"):
                    if rate_map[0] == "noise":
                        rate_layer.update(enableNoise=False, enableNoiseScroll=False)
                    else:
                        rate_layer["enableFlow"] = False
                rate = None
                constants = rate_layer.get("_constantForces", ())
                curved_count = any(isinstance(layer.get(k), list) for k in ("number", "numberVariation"))
                once = repeats == 1 or (repeats is None and preview and preview.once)
                fixed_schedule = not socket_bound and joint is None and not start_from
                if (forces and any(f.get("forceType") == "wind" for f in forces)
                        and not (preview and preview.cues)):
                    if fixed_schedule and (once or (repeats is None and effect.get("pe.clearOnRestart") is True)):
                        rate = ordered_world_rate(layer, duration, _particle_segments, emitter, scale,
                                                  once=once, detached=detached_billboard(layer, effect))
                    elif socket is not None and joint is None:
                        rate = ordered_socket_rate(layer, effect, repeats, _particle_segments, emitter, scale)
                    if rate and "constantForces" in rate:
                        rate_layer["_constantForces"] = rate["constantForces"]
                    elif rate:
                        # This wind-only stack was fully decoded above.
                        rate_layer["forces"] = []
                if curved_count:
                    if (rate is None and speed_rate_entries is not None and fixed_schedule and anchor is None
                            and branch is None and preview and not preview.cues and not once and repeats is None
                            and preview.delay == 0 and rotated is None and instance.get("emitter.scale") == [1., 1., 1.]):
                        rate = speed_rate(scene, entity, effect, emitter, layer, _particle_segments)
                    if rate is None and fixed_schedule and once:
                        rate = finite_rate(layer, duration, _particle_segments, constants)
                    elif (rate is None and fixed_schedule and repeats is None and preview and not preview.cues
                          and effect.get("pe.clearOnRestart") is True and effect.get("pe.stopWhenEmpty") is False):
                        rate = repeating_drag_rate(layer, duration, _particle_segments, constants)
                    if rate is None:
                        stats["unsupported"] += 1
                        continue
                    rate_layer.update(number=rate["count"], numberVariation=rate["countVariation"])
                elif (rate is None and not socket_bound and joint is None and repeats is None
                      and not (preview and preview.once) and effect.get("pe.clearOnRestart") is True
                      and layer.get("forces")):
                    if wind := steady_wind(rate_layer, duration, start_from):
                        rate_layer, rate = wind
                if rate is not None and not rate.get("orderedWorldForces") and not bind_rate_tint(rate, layer):
                    stats["unsupported"] += 1
                    continue
                # The effect's restart clears these layers. Arbitrary force
                # windows and moving sockets require a separate local clock.
                loop = None
                if (effect.get("pe.clearOnRestart") is True and repeats is None and not socket_bound
                        and not layer.get("forces") and not layer.get("simplifiedForces")):
                    loop = _rate_loop(layer, duration, clear_on_restart=True)
                    if loop:
                        rate_layer["isLooped"] = False
                if layer.get("isLong") and layer.get("particleOrientation") == 0:
                    rate_layer["particleOrientation"] = 1
                pivot = layer.get("pivotPoint3d")
                if (isinstance(pivot, list) and len(pivot) == 3 and pivot[2] == 0
                        and all(type(v) in (int, float) and math.isfinite(v) for v in pivot)):
                    rate_layer["pivotPoint3d"] = [0., 0., 0.]
                if segments is not None:
                    rate_layer["alphaOverLife"] = None
                entry = _particle_sprite(rate_layer, emitter, allow_inherit=True,
                                         allow_spin_curve=True, allow_mesh=False,
                                         blend_map=ATTACHMENT_BLENDING, allow_client_shockwave=True,
                                         attachment_curves=True)
                used_relaxed = False
                if entry is None and not curved_count and rate and rate.get("orderedWorldForces"):
                    # The exact sprite failed. Preserve the old scalar fallback
                    # without attaching an exact-force marker to a relaxed draw.
                    rate = None
                if entry is None and relaxed and rate is None:
                    rate_layer = {**render_layer, "alphaOverLife": None} if segments is not None else render_layer
                    entry = _particle_sprite(rate_layer, render_emitter, allow_inherit=True,
                                             allow_spin_curve=True, blend_map=ATTACHMENT_BLENDING,
                                             allow_client_shockwave=True, attachment_curves=True)
                    if entry is not None:
                        used_relaxed = True
                        stats["approximate_sprite_layer"] += 1
                elif entry is not None:
                    if pivot and any(pivot):
                        entry["pivot"] = pivot[:2]
                    if layer.get("isLong"):
                        stretch = [layer.get("scaleVelocityBase"), layer.get("scaleVelocityFactor")]
                        if not all(type(v) in (float, int) and math.isfinite(v) for v in stretch):
                            stats["unsupported"] += 1
                            continue
                        entry["stretchVelocity"] = stretch
                    if force_data := rate_layer.get("_constantForces"):
                        entry["constantForces"] = force_data
                    if "_simpleForce" in rate_layer:
                        entry["simpleForce"] = rate_layer["_simpleForce"]
                    if "_fresnel" in rate_layer:
                        entry["fresnel"] = rate_layer["_fresnel"]
                    for source_field, output_field in (("_rotationVariationJitter", "rotationVariationJitter"),
                                                       ("_sizeXSegments", "sizeXSegments"),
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
                    if used_relaxed and layer.get("forces") and not render_layer.get("forces"):
                        stats["approximate_particle_forces"] += 1
                if attractor and not used_relaxed:
                    _native_mesh_sampler(glb, texture, layer["spriteSampler"])
                    if segments is not None:
                        # The explicit alpha line replaces the color alpha.
                        entry["alpha"] = 1.
                    entry.update(pointGravity=attractor, birthWindow=[0., duration], clearOnRestart=True,
                                 prewarm=start_from)
                    stats["requires_point_gravity_inputs"] += 1
                elif rate_map and not used_relaxed:
                    channel, pixels, settings, color_alpha = rate_map
                    prefix = "flowmap" if channel == "flow" else "noise"
                    reference, sampler = layer[prefix + "Path"], layer[prefix + "Sampler"]
                    if color_alpha is not None:
                        entry["alphaSegments"] = color_alpha
                    if "alphaSegments" in entry:
                        entry["alpha"] = 1.
                    _native_mesh_sampler(glb, texture, layer["spriteSampler"])
                    index = glb.image(("attachmentParticle", reference, sampler), pixels, "image/png")
                    entry[channel] = {"texture": _native_mesh_sampler(glb, index, sampler), **settings}
                    # WGC 0xb67cd0 uses active infinite constant drag/gravity
                    # every update, independent of the authored property interval.
                    entry["constantForces"][0]["window"] = [0., duration]
                    entry.update(birthWindow=[0., duration], clearOnRestart=True)
                elif rate is not None:
                    entry.update(rate)
                    if "velocitySegments" in rate:
                        entry.pop("velocityOverLife", None)
                elif loop and not used_relaxed:
                    if loop["finish"] * (entry["count"] + entry["countVariation"]) >= 8193:
                        stats["unsupported"] += 1
                        continue
                    entry.update(layerLoop=loop, birthWindow=[layer["startTime"], layer["endTime"]])
                else:
                    _rate_window(entry, layer, repeats, segments is not None, clear=effect.get("pe.clearOnRestart"))
                # A plain wind can still pass the old scalar decoder after
                # steady_wind declines a window. Its wind cutoff limits the
                # force, not births. Check the actual emission clock as well.
                clearing = effect.get("pe.clearOnRestart") is True
                unsafe_wind = (repeats is None and not (preview and preview.once)
                               and not (entry.get("clearOnRestart") and entry.get("spawnWindow")))
                if repeats is not None and repeats > 1:
                    unsafe_wind = (not entry.get("spawnWindow") or start_from or effect.get("pe.stopWhenEmpty")
                                   or layer.get("isLooped") is not False)
                tracks = 1
                plain_wind = not socket_bound and (entry.get("wind") or entry.get("winds"))
                if plain_wind and not clearing and repeats is None and not (preview and preview.once):
                    tracks = _retained_wind_window(entry, layer, effect, preview, start_from)
                if plain_wind and (tracks is None or (clearing and unsafe_wind)):
                    if not relaxed:
                        stats["unsupported"] += 1
                        continue
                    stats["approximate_wind_window"] += 1
                if (socket is not None and repeats is None and effect.get("pe.clearOnRestart") is True
                        and layer.get("inheritPosition") is False and layer.get("isLooped") is False
                        and not entry.get("countVariation") and not start_from):
                    start, end = layer.get("startTime", 0.), min(layer["endTime"], duration)
                    if 0 <= start < end and end + entry["life"] + entry["lifeVariation"] <= duration:
                        entry["spawnWindow"] = [start, end]
                        entry["_settledAfter"] = sockets.settled.get(id(entity))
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
                if "speedModifier" in entry:
                    if markers is not None:
                        stats["unsupported_rest_layer"] += 1
                        continue
                    # Separate envelope: older viewers must not play the upper
                    # bounds as a constant rate without a sampled host channel.
                    archive_speed_rate(entry, speed_rate_entries, stats)
                    continue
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
                opening_socket = (opening_branch and branch == opening_branch[1] and id(entity) in live_sockets
                                  and _owns_joint(glb.nodes, branch, live_sockets[id(entity)][0]))
                unbranched = branch is None and (retiring_switch or (
                    stationary_preview and preview and not preview.delay and not preview.once
                    and preview.repeats is None and not preview.cues))
                fixed_socket = (socket_bound and (unbranched or opening_socket)
                                and joint is None and anchor is None
                                and not used_relaxed and rotated is None and len(outputs) == 1
                                and sockets.settled.get(id(entity)) == 0.
                                and fixed_stretch_rate(scene, layer, effect, entry, m, socket,
                                                       live_sockets.get(id(entity)), joint_nodes, motion_starts,
                                                       opening_owner=opening_branch[0] if opening_socket else None))
                if fixed_socket and clearing:
                    # Full-window stationary stretches still retire every live
                    # slot at an effect restart. Do not bake thousands of poses.
                    if (not preview or preview.once or preview.cues or effect.get("pe.stopWhenEmpty") is not False
                            or entry["count"] * entry["duration"] < 1
                            or not 0 < entry["count"] * (entry["life"] + entry["lifeVariation"]) <= 8192):
                        stats["unsupported_particle_socket"] += 1
                        continue
                    entry.update(birthWindow=[0., entry["duration"]], clearOnRestart=True)
                if socket_bound and not fixed_socket:
                    live = live_sockets.get(id(entity))
                    stretch = (moving_preview and branch is None and anchor is None and joint is None
                               and preview and not preview.once and preview.repeats is None and not preview.cues
                               and not preview.delay and not used_relaxed and rotated is None
                               and not np.any(spawn_offset) and len(outputs) == 1
                               and moving_stretch_rate(glb, scene, layer, effect, entry, m, socket,
                                                       live, joint_nodes, motion_starts))
                    inherited = (_inherited_socket_rate(entry, layer, effect, live, rotated, spawn_offset,
                                                        scale, stretch=stretch)
                                 if joint is None and anchor is None else None)
                    if inherited is not None and _owns_joint(glb.nodes, branch, inherited[0]):
                        target, row = inherited
                        if markers is not None:
                            row["restSource"], = markers
                        glb.nodes[target].setdefault("extras", {}).setdefault("ambientParticles", []).append(row)
                        _mark_environment_fog(layer, [row], stats, "rate")
                        stats["rendered_inherited_socket"] += 1
                        continue
                    outputs = ([burst for output in outputs for burst in _socket_rate_windows(output, emitter_pose, m, scale, clear=clearing)]
                               if socket is not None and joint is None else [])
                    if not outputs:
                        stats["unsupported_particle_socket"] += 1
                elif tracks and tracks > 1:
                    outputs = [{**row, "duration": tracks * duration, "offset": offset + i * duration}
                               for row in outputs for i in range(tracks)]
                else:
                    outputs = [burst for output in outputs for burst in _finite_spawn_windows(output, clear=clearing)]
                # Keep the existing scalar draw, but account for any sibling
                # force bypassed by the constant stack, once per source layer.
                if outputs and entry.get("constantForces") and not entry.get("orderedWorldForces") and any(
                        f.get("forceIsActive") is not False and f.get("forceType") not in ("drag", "grav")
                        for f in forces):
                    stats["approximate_particle_forces"] += 1
                if not _bind_rest_rows(outputs, markers):
                    stats["unsupported_rest_layer"] += 1
                    continue
                _mark_environment_fog(layer, outputs, stats, "rate")
                for output in outputs:
                    _bind_effect_cues(output, preview)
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
    if pending_rest:
        stats["unsupported_rest_source"] += len(pending_rest)
    return entries, sprites, dict(stats)
