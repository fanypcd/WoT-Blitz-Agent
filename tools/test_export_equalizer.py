#!/usr/bin/env python3
"""`tools/export_equalizer.py` 的独立回归测试（无 pytest 依赖）。

覆盖：
- 客户端 CSV 表头/五列解析；
- 列数、数值、重复键 fail-closed；
- nation:stem → tank_id 联表、unmatched/notInRoster 报告；
- 本机客户端真实文件 smoke（有客户端时：647 行 / Matilda / Lorraine 精确值）。
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import export_equalizer as ee  # noqa: E402

HEADER = ";".join(ee.HEADER)


def expect_error(fn, needle: str) -> None:
    try:
        fn()
    except ee.EqualizerError as exc:
        assert needle in str(exc), f"错误文本不含 {needle!r}: {exc}"
    else:
        raise AssertionError("预期 EqualizerError，实际成功")


def _csv(*rows: str) -> str:
    return "\n".join([HEADER, *rows]) + "\n"


def test_parse_csv_good():
    rows = ee.parse_csv(_csv(
        "uk:GB07_Matilda;4.1;2.83;1.6;2.56;3.1",
        "france:F134_Lorraine_120_Alby;1.2;1.05;1.4;1.1;1.15",
    ))
    assert rows[0][0] == "uk:GB07_Matilda"
    assert rows[0][1] == {
        "health": 4.1, "penetration": 2.83, "module_health": 1.6,
        "damage": 2.56, "armor": 3.1,
    }
    assert rows[1][1]["armor"] == 1.15


def test_parse_csv_bad_header():
    expect_error(lambda: ee.parse_csv("name;armor\nuk:X;1\n"), "表头不符")


def test_parse_csv_bad_column_count():
    expect_error(lambda: ee.parse_csv(_csv("uk:X;1;2;3")), "列")


def test_parse_csv_bad_number():
    expect_error(lambda: ee.parse_csv(_csv("uk:X;1;2;3;4;oops")), "数值非法")


def test_parse_csv_non_positive():
    expect_error(lambda: ee.parse_csv(_csv("uk:X;1;2;3;4;0")), "有限正数")
    expect_error(lambda: ee.parse_csv(_csv("uk:X;1;2;3;4;nan")), "有限正数")


def test_parse_csv_duplicate_key():
    expect_error(
        lambda: ee.parse_csv(_csv("uk:X;1;2;3;4;5", "uk:X;1;2;3;4;5")),
        "重复",
    )


def test_build_sidecar_join_and_reports():
    bridge = {("uk", "GB07_Matilda"): 849, ("france", "F134_Lorraine_120_Alby"): 23617}
    rows = [
        ("uk:GB07_Matilda", {"health": 4.1, "penetration": 2.83, "module_health": 1.6,
                             "damage": 2.56, "armor": 3.1}),
        ("xx:Not_In_Bridge", {"health": 1.0, "penetration": 1.0, "module_health": 1.0,
                              "damage": 1.0, "armor": 1.0}),
    ]
    sidecar = ee.build_sidecar(
        rows, bridge, {849},
        source="unit-test", sha256="0" * 64, client_version="11.22.0", stale_copy=False,
    )
    assert list(sidecar["tanks"]) == ["849"]
    assert sidecar["tanks"]["849"]["armor"] == 3.1
    assert sidecar["meta"]["matched"] == 1
    assert sidecar["meta"]["unmatched"] == ["xx:Not_In_Bridge"]
    assert sidecar["meta"]["notInRoster"] == []
    assert sidecar["meta"]["staleCopy"] is False


def test_build_sidecar_reports_not_in_roster():
    bridge = {("uk", "GB07_Matilda"): 849}
    rows = [("uk:GB07_Matilda", {"health": 1.0, "penetration": 1.0,
                                 "module_health": 1.0, "damage": 1.0, "armor": 1.0})]
    sidecar = ee.build_sidecar(
        rows, bridge, {1},
        source="unit-test", sha256="0" * 64, client_version=None, stale_copy=True,
    )
    assert sidecar["meta"]["notInRoster"] == [849]
    assert sidecar["meta"]["staleCopy"] is True


def test_load_bridge_from_json():
    with tempfile.TemporaryDirectory() as td:
        p = pathlib.Path(td) / "bridge.json"
        p.write_text(json.dumps({"849": {"nation": "uk", "stem": "GB07_Matilda"}}),
                     encoding="utf-8")
        assert ee.load_bridge(p) == {("uk", "GB07_Matilda"): 849}


def test_real_client_smoke():
    data = pathlib.Path(r"D:/SteamLibrary/steamapps/common/World of Tanks Blitz/Data")
    if not (data / ee.REL_CSV).is_file():
        print("  （跳过：本机无客户端 CSV）")
        return
    text, source, sha, stale = ee.load_table(data)
    rows = ee.parse_csv(text)
    assert len(rows) == 647, f"11.22 实测 647 行，得到 {len(rows)}"
    assert not stale
    assert source.endswith("tier_equializer.csv.dvpl")
    assert len(sha) == 64
    table = dict(rows)
    assert table["uk:GB07_Matilda"]["armor"] == 3.1
    assert table["uk:GB07_Matilda"]["health"] == 4.1
    assert table["france:F134_Lorraine_120_Alby"]["armor"] == 1.15
    print(f"  客户端 CSV: {len(rows)} 行，Matilda 3.1 / Lorraine 1.15")


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"{len(fns)} tests passed")