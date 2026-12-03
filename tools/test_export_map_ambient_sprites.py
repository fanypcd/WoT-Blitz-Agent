"""场景常驻粒子导出器的单位缩放判据。

场景变换带 float32 舍入（Normandy `fire_tank1` 为 `0.99999994`）；导出器曾按精确
`[1,1,1]` 比较而整只实体 fail-closed，漏掉两层粒子。这里锁定「近单位按单位处理、
真正非单位仍拒绝」的契约。
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "wotbtools"))

from export_map_ambient_sprites import (  # noqa: E402
    UNIT_SCALE_EPSILON,
    _is_unit_scale,
    _particle_sprite,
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

    The runtime accepts a list of time/value keys, including for a constant
    size. A naked [time, value] pair would cause the layer to be discarded.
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


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"{len(fns)} tests passed")