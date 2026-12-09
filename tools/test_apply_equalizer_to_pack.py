#!/usr/bin/env python3
"""`tools/apply_equalizer_to_pack.py` 的独立回归测试（无 pytest 依赖）。

覆盖：
- sidecar 权威覆盖 tank JSON / tank_cache / data/equalizer.json；
- 旧版本包缺少某车系数时移除内嵌字段（fail-closed，不继承当前版本）；
- 硬链接文件用 os.replace 断开，不截断其他 release 的共享 inode。
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import apply_equalizer_to_pack as ap  # noqa: E402

FACTORS = {"health": 1.0, "penetration": 2.0, "module_health": 3.0,
           "damage": 4.0, "armor": 5.0}


def _write(path: pathlib.Path, doc) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc), encoding="utf-8")


def _sidecar(path: pathlib.Path, tanks: dict, dataset: str = "test") -> None:
    _write(path, {"meta": {"datasetId": dataset, "clientVersion": "11.22.0"},
                  "tanks": tanks})


def test_apply_overwrites_tank_and_cache_and_writes_sidecar():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        pack = root / "pack"
        _write(pack / "tank" / "1.json", {"tank_id": 1, "equalizer": dict(FACTORS, armor=9.9)})
        _write(pack / "tank" / "2.json", {"tank_id": 2, "equalizer": dict(FACTORS)})
        _write(pack / "data" / "tank_cache.json", {
            "1": {"name": "A", "equalizer": dict(FACTORS, armor=9.9)},
            "2": {"name": "B", "equalizer": dict(FACTORS)},
        })
        sidecar = root / "eq.json"
        _sidecar(sidecar, {"1": FACTORS})
        result = ap.apply_to_tree(pack, sidecar)
        assert result["filesChanged"] == 2  # 1 updated, 2 removed
        assert result["cacheEntriesChanged"] == 2
        assert json.loads((pack / "tank" / "1.json").read_text())["equalizer"] == FACTORS
        assert "equalizer" not in json.loads((pack / "tank" / "2.json").read_text())
        assert json.loads((pack / "data" / "tank_cache.json").read_text())["1"]["equalizer"] == FACTORS
        assert "equalizer" not in json.loads((pack / "data" / "tank_cache.json").read_text())["2"]
        side = json.loads((pack / "data" / "equalizer.json").read_text())
        assert list(side["tanks"]) == ["1"] and side["tanks"]["1"] == FACTORS
        assert side["meta"]["datasetId"] == "test"


def test_apply_without_sidecar_clears_all_embedded_coefficients():
    with tempfile.TemporaryDirectory() as tmp:
        pack = pathlib.Path(tmp) / "pack"
        _write(pack / "tank" / "1.json", {"tank_id": 1, "equalizer": FACTORS})
        _write(pack / "data" / "tank_cache.json", {"1": {"name": "A", "equalizer": FACTORS}})
        result = ap.apply_to_tree(pack, None, write_sidecar=False)
        assert result["filesChanged"] == 1 and result["cacheEntriesChanged"] == 1
        assert "equalizer" not in json.loads((pack / "tank" / "1.json").read_text())
        assert "equalizer" not in json.loads((pack / "data" / "tank_cache.json").read_text())["1"]
        assert not (pack / "data" / "equalizer.json").exists()


def test_apply_breaks_hardlink_instead_of_truncating_other_release():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        a = root / "a" / "tank" / "1.json"
        b = root / "b" / "tank" / "1.json"
        _write(a, {"tank_id": 1, "equalizer": dict(FACTORS, armor=9.9)})
        b.parent.mkdir(parents=True)
        os.link(a, b)
        sidecar = root / "eq.json"
        _sidecar(sidecar, {"1": FACTORS})
        ap.apply_to_tree(root / "a", sidecar)
        assert json.loads(a.read_text())["equalizer"] == FACTORS
        assert json.loads(b.read_text())["equalizer"]["armor"] == 9.9
        assert a.stat().st_ino != 0


def test_rejects_bad_sidecar_shape():
    with tempfile.TemporaryDirectory() as tmp:
        sidecar = pathlib.Path(tmp) / "eq.json"
        _sidecar(sidecar, {"1": {"health": 1.0}})
        try:
            ap.load_sidecar(sidecar)
        except ap.EqualizerPackError as exc:
            assert "恰好包含" in str(exc)
        else:
            raise AssertionError("缺列 sidecar 必须失败")


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"{len(fns)} tests passed")