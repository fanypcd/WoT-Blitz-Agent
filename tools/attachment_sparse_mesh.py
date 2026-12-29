"""A one-slot, low-rate mesh following an explicitly exported, animated joint."""
from __future__ import annotations

from collections import Counter

import numpy as np

from export_tank_glb import Glb
from attachment_particle_rate import _rate_curve
from attachment_particle_timeline import first_tick
from attachment_relay import _bound_clip
from export_map_ambient_sprites import UNIT_SCALE_EPSILON, _finite


def sparse_joints(glb: Glb, roots, records, clips, schedules) -> dict[int, str]:
    """Map only scene-local, unambiguously driven GLB joint indices to their source UIDs."""
    if not roots or not records or not clips or not schedules:
        return {}
    if len({clip["name"] for clip in clips}) != len(clips):
        return {}
    reachable = set()
    pending = list(roots)
    while pending:
        node = pending.pop()
        if node in reachable:
            return {}
        reachable.add(node)
        pending.extend(glb.nodes[node].get("children", ()))
    used = {glb.nodes[n]["skin"] for n in reachable if "mesh" in glb.nodes[n] and "skin" in glb.nodes[n]}
    owners = Counter(j for skin in glb.skins for j in skin["joints"])
    nodes = [{c["target"]["node"] for c in clip["channels"]} for clip in clips]
    targets = Counter(j for group in nodes for j in group)
    result = {}
    for clip, animated in zip(clips, nodes, strict=True):
        proof = clip.get("extras", {}).get("wotbMotionBinding", {})
        skins = proof.get("skins", [])
        cues = schedules.get(clip["name"])
        if (len(skins) != 1 or not cues or cues[0].get("at") != 0
                or any(set(cue) != {"at", "repeats"} or not _finite(cue["at"])
                       or type(cue["repeats"]) is not int or cue["repeats"] != 1
                       or (i and cue["at"] <= cues[i-1]["at"]) for i, cue in enumerate(cues))):
            continue
        skin_id = skins[0]
        if type(skin_id) is not int or not 0 <= skin_id < len(glb.skins) or skin_id not in used:
            continue
        records_for_skin = [r for r in records if r.get("skin") == skin_id]
        if (len(records_for_skin) != 1
                or not _bound_clip(clip, cues, {skin_id: records_for_skin[0]})):
            continue
        skin = glb.skins[skin_id]
        uids = skin.get("extras", {}).get("wotbJointUids", [])
        if (len(uids) != len(skin["joints"]) or not all(isinstance(uid, str) and uid for uid in uids)
                or len(set(uids)) != len(uids)):
            continue
        for uid, node in zip(uids, skin["joints"], strict=True):
            if (node in animated and node in reachable and owners[node] == targets[node] == 1
                    and records_for_skin[0]["joints"].get(uid) == node):
                result[node] = uid
    return result


def _vector(v, n):
    return isinstance(v, list) and len(v) == n and all(_finite(x) and abs(x) <= 1e6 for x in v)


def _clock(effect, layer, preview):
    duration = effect.get("pe.effectDuration")
    life = layer.get("life")
    variation = layer.get("numberVariation")
    if (not _finite(duration) or duration % 1 or not 1 <= duration <= 10000
            or not _finite(life) or not 0 < life <= 2 or not _finite(variation) or variation not in (.5, 1.)
            or first_tick(life, strict=False) * variation > 60
            or effect.get("pe.clearOnRestart") is not True or effect.get("pe.stopWhenEmpty") is not False
            or effect.get("pe.inheritScale") is not False or effect.get("pe.attachementToJoint")
            or type(effect.get("pe.repeatsCount")) is not int or effect["pe.repeatsCount"] != 0xffffffff
            or not _finite(effect.get("pe.startFromTime")) or effect["pe.startFromTime"] != 0
            or any(not _finite(layer.get(k)) or layer[k] != duration for k in ("endTime", "loopEndTime"))
            or any(not _finite(layer.get(k)) or layer[k] != 0 for k in ("number", "startTime"))
            or any(not _finite(layer.get(k, 0.)) or layer.get(k, 0.) != 0 for k in (
                "numberDistanceVariation", "lifeVariation", "deltaTime", "deltaVariation", "loopVariation"))
            or preview.cues or not _finite(preview.delay) or not 0 <= preview.delay <= 1e6):
        return False
    if preview.delay == 0:
        return preview.once is False and preview.repeats is None
    return preview.once is True and type(preview.repeats) is int and preview.repeats == 1


def _material(layer, frames):
    if (frames != [[0., 0., 1., 1., 0., 0., 1., 1.]]
            or not isinstance(layer.get("maskSpritePath"), str) or not layer["maskSpritePath"]
            or not isinstance(layer.get("spritePath"), str) or not layer["spritePath"]
            or layer["maskSpritePath"] == layer["spritePath"]
            or any(type(layer.get(k)) is not int or layer[k] != v for k, v in (
                ("spriteSampler", 0x201150), ("maskSampler", 0x201155), ("particleOrientation", 8),
                ("cullMode", 2), ("blending", 3), ("colorRandom", 0xffffffff)))
            or not all(layer.get(k) is True for k in (
                "enableMask", "enableUvScale", "enableUvScroll", "inheritPosition",
                "inheritChangesRotation", "inheritChangesScale"))
            or any(layer.get(k) for k in (
                "enableMaskUvScale", "enableMaskUvScroll", "enableFlow", "enableFlowAnimation",
                "enableFrameBlend", "enableNoise", "enableAlphaRemap", "enableVertexAnimation",
                "useVertexColor", "frameOverLifeEnabled", "randomFrameOnStart", "useFresToAlpha",
                "usePerspectiveMapping", "useThreePointGradient", "foregroundEffect", "waterDeformation",
                "randomOffsetOnStart", "softParticles", "enableFog", "sortingFudge", "isLong", "forces",
                "simplifiedForces", "applyGlobalForces", "randomSpinDirection", "degradeStrategy", "scaleVelocityFactor"))
            or any(layer.get(k) is not None for k in (
                "velocityOverLife", "colorOverLife", "colorOverLifeVariation", "sizeOverLife3ds",
                "spinOverLife3d", "spinOverLife3ds", "angleOverLife3d", "animSpeedOverLife",
                "alphaErosionOverLife", "uvScaleVariation", "uvScaleOverLife", "uvScrollSpeedVariation",
                "uvScrollSpeedOverLife"))
            or layer.get("alphaOverLifeBehavior", 0) != 0 or layer.get("colorOverLifeBehavior", 0) != 0
            or any(not _finite(layer.get(k, 0.)) or layer.get(k, 0.) != 0 for k in ("velocity", "velocityVariation"))
            or any(not _vector(layer[k], 3) or any(layer[k]) for k in (
                "angle3d", "angleVariation3d", "pivotPoint3d", "spin3d", "spinVariation3d", "sizeVariation3d") if k in layer)):
        return False
    return (_vector(layer.get("uvScrollSpeed"), 2) and _vector(layer.get("uvScale"), 2)
            and layer["uvScale"] == [1., 1.] and _vector(layer.get("size3d"), 3) and layer["size3d"] == [1., 1., 1.])


def sparse_mesh(layer, emitter, effect, instance, frames, preview, local, lod, segments):
    if (layer.get("layerType") != "mesh" or layer.get("isSingle") is not False or layer.get("isLooped") is not True
            or type(layer.get("meshGeometryId")) is not int or layer["meshGeometryId"] < 0
            or type(emitter.get("type")) is not int or emitter["type"] != 0
            or type(emitter.get("shockwaveMode")) is not int or emitter["shockwaveMode"] != 0
            or emitter.get("shortEffect") is not False or emitter.get("generateOnSurface") is not False
            or not _finite(emitter.get("emissionRange")) or emitter["emissionRange"] != 0
            or not _finite(emitter.get("life")) or emitter["life"] != effect.get("pe.effectDuration")
            or not _vector(emitter.get("emissionVector"), 3)
            or any(emitter.get(k) is not None for k in ("colorOverLife", "emissionVelocityVector"))
            or not _vector(instance.get("emitter.position"), 3) or any(instance["emitter.position"])
            or not _vector(instance.get("emitter.scale"), 3) or instance["emitter.scale"] != [1., 1., 1.]
            or not _vector(instance.get("emitter.rotation"), 4) or instance["emitter.rotation"] != [0., 0., 0., 1.]
            or not _vector(lod, 4) or min(lod) < 0 or not all(type(x) is bool for x in layer["activeLODS"])
            or not _clock(effect, layer, preview) or not _material(layer, frames)):
        return None
    # Keep the full local translation for the joint. The rendering basis
    # normalizes the world axes because the component turns scale inheritance off.
    if (local.shape != (4, 4) or not np.isfinite(local).all() or np.max(np.abs(local)) > 1e6
            or not np.array_equal(local[3], [0., 0., 0., 1.]) or np.linalg.det(local[:3, :3]) <= 0
            or not np.allclose(local[:3, :3].T @ local[:3, :3], np.eye(3), atol=UNIT_SCALE_EPSILON, rtol=0.)):
        return None
    alpha = _rate_curve(layer.get("alphaOverLife"), segments, signed=True)
    if (not alpha or alpha[1]["keys"][0][0] != 0 or alpha[1]["keys"][-1][0] > 1
            or not all(_vector(key, 4) for key in alpha[1]["keys"])):
        return None
    row = {"matrix": local.T.ravel().tolist(), "ignoreWorldScale": True, "orientation": 8,
           "blend": "additive", "doubleSided": False, "backSide": False, "color": [1., 1., 1.],
           "alphaSegments": alpha[1], "uvSpeed": layer["uvScrollSpeed"], "size": layer["size3d"],
           "duration": effect["pe.effectDuration"], "life": layer["life"], "offset": preview.delay,
           "prewarm": 0., "count": 0., "countVariation": layer["numberVariation"], "clearOnRestart": True,
           "rect": frames[0][:4], "frames": [frames[0][:4]], "lod": {"distances": lod, "active": layer["activeLODS"]}}
    if preview.once:
        row["repeatCount"] = 1
    return row
