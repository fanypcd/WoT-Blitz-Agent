"""场景常驻粒子导出器的单位缩放判据。

场景变换带 float32 舍入（Normandy `fire_tank1` 为 `0.99999994`）；导出器曾按精确
`[1,1,1]` 比较而整只实体 fail-closed，漏掉两层粒子。这里锁定「近单位按单位处理、
真正非单位仍拒绝」的契约。
"""
import pathlib
import sys
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "wotbtools"))

from export_map_ambient_sprites import (  # noqa: E402
    UNIT_SCALE_EPSILON,
    _is_unit_scale,
    _particle_sprite,
    export_scene_ambient_sprites,
)


def test_unit_scale_accepts_exact_and_float32_roundoff():
    assert _is_unit_scale([1.0, 1.0, 1.0])
    assert _is_unit_scale([0.99999994, 0.99999994, 1.0])
    assert _is_unit_scale([1.0 + UNIT_SCALE_EPSILON / 2, 1.0 - UNIT_SCALE_EPSILON / 2, 1.0])


def test_unit_scale_rejects_real_scaling_and_malformed_values():
    assert not _is_unit_scale([1.0, 1.0, 1.0 + 2 * UNIT_SCALE_EPSILON])
    assert not _is_unit_scale([0.5, 1.0, 1.0])
    assert not _is_unit_scale([1.0, 1.0])
    assert not _is_unit_scale([1.0, 1.0, float("nan")])


def test_particle_without_size_curve_exports_curve_shape():
    """`sizeOverLife` must stay a key list even when the source has no curve.

    The attachment exporter clears `sizeOverLife3ds` for the billboard shader;
    emitting the bare `[0, 1]` pair made the runtime validator reject every
    rate layer (no particles for TeslaGun/Flametharpoon).
    """
    layer = {
        "layerType": "particles", "isSingle": False,
        "activeLODS": [True, True, True, True],
        "size3d": [1.0, 1.0, 1.0], "life": 1.0, "number": 1,
        "startTime": 0.0, "endTime": 1.0,
        "particleOrientation": 1, "blending": 1, "frameOverLifeEnabled": False,
        "angle3d": [0.0, 0.0, 0.0], "spin3d": [0.0, 0.0, 0.0],
        "forces": [], "inheritPosition": False,
    }
    emitter = {"type": 0, "shortEffect": False, "shockwaveMode": 0, "generateOnSurface": False}
    entry = _particle_sprite(layer, emitter)
    assert entry is not None
    assert entry["sizeOverLife"] == [[0.0, 1.0]]
    assert entry["alphaOverLife"] == [[0.0, 1.0]]


def test_scene_start_fixed_and_rate_layers_inherit_nearest_variant():
    from export_map_ambient_sprites import SCENE_ADDED, PARTICLE_START, IDENTITY_QUAT

    instance = {"emitter.rotation": IDENTITY_QUAT, "emitter.scale": [1, 1, 1], "emitter.position": [0, 0, 0]}
    action = {"start": {"act.event": SCENE_ADDED, "act.type": PARTICLE_START, "act.entityName": "*** Self ***",
                        "act.delay": 0, "act.delayVariation": 0, "act.stopAfterNRepeats": -1,
                        "act.stopWhenEmpty": False}}
    emitter = {"layers": [{"spritePath": "fixed", "activeLODS": [True] * 4},
                          {"spritePath": "rate", "activeLODS": [True] * 4}]}
    effect = {"pe.effectDuration": 2, "pe.repeatsCount": 0xFFFFFFFF, "pe.startFromTime": 0,
              "pe.emitters": [instance]}
    lod = {"lc.loddist": {f"distance{i}": i for i in range(4)}}

    def enabled(label=None):
        return {"variant": label, "ActionComponent": action, "ParticleEffectComponent": effect,
                "LodComponent": lod}

    entities = [
        ("#hierarchy[0]", {"variant": "A"}),
        ("#hierarchy[0].#hierarchy[0]", enabled()),
        ("#hierarchy[0].#hierarchy[1]", enabled("B")),
        ("#hierarchy[1]", enabled()),
    ]
    from types import SimpleNamespace
    glb = SimpleNamespace(add_texture=lambda *_: 1)
    transform = {"translation": [0, 0, 0], "rotation": IDENTITY_QUAT, "scale": [1, 1, 1]}
    with patch("export_map_ambient_sprites._emitter", return_value=emitter), \
         patch("export_map_ambient_sprites._atlas", return_value=(b"image", [[0, 0, 1, 1]])), \
         patch("export_map_ambient_sprites._fixed_sprite",
               side_effect=lambda layer, _: {"fps": 0} if layer["spritePath"] == "fixed" else None), \
         patch("export_map_ambient_sprites._particle_sprite", return_value={}):
        entries = export_scene_ambient_sprites(None, {}, entities, dict.get, lambda _: transform, glb,
                                               variant_label=lambda entity: entity.get("variant"))
    assert [(row.get("mdVariant"), row.get("particles", False)) for row in entries] == [
        ("A", False), ("A", True), ("B", False), ("B", True), (None, False), (None, True),
    ]


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"{len(fns)} tests passed")