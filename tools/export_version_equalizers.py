#!/usr/bin/env python3
"""按数据版本导出 Tier Equalizer（并驾齐驱）五系数。

同一份 `tier_equializer.csv.dvpl` 在不同客户端版本可能不同（实测 11.21/11.22
Matilda 装甲系数 3.64 → 3.1）。运行期和版本比较都必须使用各自数据集对应的
客户端表，不能把当前客户端的 `data/equalizer.json` 复制给所有版本。

输入：`--map`（dataset id → 客户端 Data 根）或内置的本地主线映射。
输出：`<out>/<dataset>.json`（与 `data/equalizer.json` 同形状，额外带
`meta.datasetId`）和 `<out>/index.json`。

用法：
    python tools/export_version_equalizers.py \
        --out data/equalizer
    python tools/export_version_equalizers.py \
        --map version-equalizer-sources.json --out data/equalizer
    python tools/export_version_equalizers.py --sync-current 11.22.0
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

TOOLS_DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS_DIR))
sys.path.insert(0, str(TOOLS_DIR / "wotbtools"))

import export_equalizer as ee  # noqa: E402

REPO_ROOT = TOOLS_DIR.parent
DEFAULT_OUT = REPO_ROOT / "data" / "equalizer"

# 本地数据版本的客户端 Data 根。只列有实际客户端副本的版本；预览服版本
# (11.4.*) 没有对应 Equalizer 表，保持不可用而不是借用主线系数。
DEFAULT_SOURCES: dict[str, str] = {
    "11.21.0": "release/t11_11210_1_work/Data",
    "11.21.0_1": "release/t11_11210_1_work/Data",
    "11.22.0": "release/t11_11220_work/Data",
    "11.22.0_1": "release/t11_11220_1_work/Data",
    "11.22.0_2": "release/standard-20261204/smartdlc-11220_2/Data",
}


def load_sources(path: pathlib.Path | None) -> dict[str, pathlib.Path]:
    raw = DEFAULT_SOURCES if path is None else json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not raw:
        raise ee.EqualizerError("版本映射必须是非空对象：{dataset: client Data 根}")
    out: dict[str, pathlib.Path] = {}
    for dataset, root in raw.items():
        if not isinstance(dataset, str) or not dataset:
            raise ee.EqualizerError(f"数据集 id 非法：{dataset!r}")
        if not isinstance(root, str) or not root:
            raise ee.EqualizerError(f"{dataset} 的 Data 根非法：{root!r}")
        path_root = pathlib.Path(root)
        out[dataset] = path_root if path_root.is_absolute() else REPO_ROOT / path_root
    return out


def export_one(dataset: str, game_data: pathlib.Path, bridge, roster) -> dict:
    text, source, sha256, stale = ee.load_table(game_data)
    rows = ee.parse_csv(text)
    sidecar = ee.build_sidecar(
        rows, bridge, roster,
        source=source, sha256=sha256,
        client_version=ee.read_client_version(game_data),
        stale_copy=stale,
    )
    sidecar["meta"]["datasetId"] = dataset
    return sidecar


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--map", type=pathlib.Path, default=None,
                    help="dataset id → 客户端 Data 根的 JSON；缺省用内置主线映射")
    ap.add_argument("--out", type=pathlib.Path, default=DEFAULT_OUT,
                    help="逐版本 sidecar 输出目录（默认 data/equalizer）")
    ap.add_argument("--bridge", type=pathlib.Path,
                    default=REPO_ROOT / "data" / "tank_id_bridge.json")
    ap.add_argument("--roster", type=pathlib.Path,
                    default=REPO_ROOT / "data" / "tank_cache.json")
    ap.add_argument("--sync-current", metavar="DATASET", default=None,
                    help="把该版本 sidecar 同时写到 data/equalizer.json（默认数据集）")
    args = ap.parse_args(argv)

    try:
        sources = load_sources(args.map)
        bridge = ee.load_bridge(args.bridge)
        roster = ee.load_roster_ids(args.roster)
    except (ee.EqualizerError, json.JSONDecodeError) as exc:
        print(f"!! {exc}", file=sys.stderr)
        return 1

    args.out.mkdir(parents=True, exist_ok=True)
    index: dict[str, dict] = {}
    for dataset, game_data in sorted(sources.items()):
        if not game_data.is_dir():
            print(f"!! {dataset}: 客户端 Data 目录不存在: {game_data}", file=sys.stderr)
            return 1
        try:
            sidecar = export_one(dataset, game_data, bridge, roster)
        except ee.EqualizerError as exc:
            print(f"!! {dataset}: {exc}", file=sys.stderr)
            return 1
        path = args.out / f"{dataset}.json"
        path.write_text(json.dumps(sidecar, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
        meta = sidecar["meta"]
        index[dataset] = {
            "file": path.name,
            "clientVersion": meta["clientVersion"],
            "sha256": meta["sha256"],
            "rows": meta["rows"],
            "matched": meta["matched"],
            "staleCopy": meta["staleCopy"],
        }
        print(f"{dataset}: version={meta['clientVersion']} rows={meta['rows']} "
              f"matched={meta['matched']} stale={meta['staleCopy']} -> {path}")

    index_path = args.out / "index.json"
    index_path.write_text(json.dumps({"schema": 1, "datasets": index}, ensure_ascii=False,
                                     indent=2) + "\n", encoding="utf-8")
    print(f"wrote {index_path} ({len(index)} datasets)")

    if args.sync_current:
        sidecar_path = args.out / f"{args.sync_current}.json"
        if not sidecar_path.is_file():
            print(f"!! --sync-current {args.sync_current}: 没有该数据集的 sidecar", file=sys.stderr)
            return 1
        current = REPO_ROOT / "data" / "equalizer.json"
        current.write_text(sidecar_path.read_text(encoding="utf-8"), encoding="utf-8")
        print(f"synced {sidecar_path} -> {current}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())