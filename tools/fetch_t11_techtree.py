#!/usr/bin/env python3
"""从 11.22 tier XI 超测预览 ZIP（公开 CDN，见 docs/game-data-sources.md §2.7）按需提取
科技树与车辆清单事实，产出 `--tech-tree-extra` 增量 JSON 供
`tools/export_research_loadout.py --with-research-graph` 合并 XI 节点。

完整包约 20 GB，本工具**不做全量下载**：ZIP central directory 支持 Range 定位，
只取下列小文件的字节区间并解压：

- `Data/Configs/TechTree/{nation}_tree.yaml.dvpl`（9 国：XI 节点 position / premium_rows）
- `Data/XML/item_defs/vehicles/{nation}/list.xml.dvpl`（preview bridge 中各国车辆的
  list 事实：id/level/price/tags/userString）

预览车的 tankId 用 `data/preview_tank_id_bridge.json` 对号（主 bridge 只含 11.21 的
738 辆；预览 bridge 由 11.22 包 list.xml 的 `(id<<8)|国家低位` 派生）。
输出（默认 `data/research_t11_preview/tech_tree_extra.json`）：

    {
      "meta": {"source": "...", "gameVersion": "...", "fetchedAt": "...", "tanks": [...]},
      "trees": {"<nation>": {"premiumRows": int, "tanks": {"<stem>": {"position": [x, y]}}}},
      "list":  {"<nation>": {"<stem>": {"tankId": int, "listId": int, "level": int,
                                         "price": int, "priceRaw": str, "tags": str,
                                         "userString": str}}}
    }

fail-closed：任何定位/解压/DVPL/yaml 解析失败直接报错退出，不写部分产物。
只读远端与本地文件；不执行包内任何内容。
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

TOOLS_DIR = pathlib.Path(__file__).resolve().parent
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))
sys.path.insert(0, str(TOOLS_DIR / "wotbtools"))
from wotb_sc2 import decode_dvpl  # noqa: E402
from zip_range import (  # noqa: E402
    CHUNK,
    ZIP64_EOCD_LOCATOR_SIG,
    ZIP64_EOCD_SIG,
    ZIP_EOCD_SIG,
    ZIP_LOCAL_SIG,
    RangeReader,
    find_eocd,
    parse_central_directory,
    read_member,
)

DEFAULT_URL = "http://cdn.static.wotb.app/win7/WotBlitz_11.4.0.130_t11p2.zip"
REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
NATIONS = ["ussr", "germany", "usa", "china", "france", "uk", "japan", "other", "european"]
DEFAULT_EXPECTED_MARKER = "11.22_supertest_tier11_5"


def parse_tree_yaml(text: str) -> tuple[dict[str, list[int]], int | None]:
    import yaml

    data = yaml.safe_load(text) or {}
    tanks = {}
    for stem, v in (data.get("tanks") or {}).items():
        position = v.get("position") if isinstance(v, dict) else None
        if not position:
            raise RuntimeError(f"tree entry without position: {stem}")
        tanks[str(stem)] = {"position": [int(position[0]), int(position[1])]}
    premium_rows = data.get("premium_rows")
    return tanks, (int(premium_rows) if premium_rows is not None else None)


def parse_list(text: str) -> dict[str, dict]:
    out = {}
    for v in ET.fromstring(text):
        price_raw = (v.findtext("price") or "").strip()
        out[v.tag] = {
            "listId": int(v.findtext("id")),
            "level": int(v.findtext("level") or 0),
            "price": int(price_raw) if price_raw.isdigit() else 0,
            "priceRaw": price_raw,
            "tags": (v.findtext("tags") or "").split(),
            "userString": v.findtext("userString"),
        }
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", default=DEFAULT_URL)
    ap.add_argument("--out", default="data/research_t11_preview/tech_tree_extra.json")
    ap.add_argument("--preview-bridge", default="data/preview_tank_id_bridge.json")
    ap.add_argument("--data-root", default=None,
                    help="同时物化最小预览 Data 根（--modules-only --merge 的 --game-data "
                         "入参；含 version/Strings/预览车所在国别的 XML+components+Parameters）")
    ap.add_argument("--expected-marker", default=DEFAULT_EXPECTED_MARKER,
                    help=f"version.txt 必含的构建标记（fail-closed）；默认 {DEFAULT_EXPECTED_MARKER}")
    args = ap.parse_args()

    bridge = json.loads((REPO_ROOT / args.preview_bridge).read_text(encoding="utf-8"))
    by_nation_stem = {(v["nation"], v["stem"]): int(tid) for tid, v in bridge.items()}
    preview_nations = sorted({v["nation"] for v in bridge.values()})

    reader = RangeReader(args.url)
    print(f"zip size = {reader.length} bytes")
    cd_offset, cd_size, _total = find_eocd(reader)
    print(f"central directory at {cd_offset} (+{cd_size} bytes)")
    entries = parse_central_directory(reader, cd_offset, cd_size)
    print(f"central directory entries: {len(entries)}")

    wanted: dict[str, str] = {}
    data_root_members: set[str] = set()
    if args.data_root:
        # 最小 Data 根成员（zip 内任意前缀，按尾部/包含路径匹配）：version、Strings、
        # 预览车所在国别的 list + components、每辆预览车的车辆 XML 与 Parameters yaml。
        for name in entries:
            lowered = name.lower()
            if lowered.endswith("data/version.txt.dvpl"):
                data_root_members.add(name)
                continue
            if lowered.endswith(("strings/en.yaml.dvpl", "strings/zh-hans.yaml.dvpl")):
                data_root_members.add(name)
                continue
            for nation in preview_nations:
                comp_dir = f"xml/item_defs/vehicles/{nation}/components/"
                if lowered.endswith(f"xml/item_defs/vehicles/{nation}/list.xml.dvpl"):
                    data_root_members.add(name)
                elif comp_dir in lowered and lowered.endswith(".xml.dvpl") \
                        and "/" not in lowered[lowered.index(comp_dir) + len(comp_dir):]:
                    data_root_members.add(name)
            for nation in preview_nations:
                for tid, v in bridge.items():
                    if v["nation"] != nation:
                        continue
                    stem = v["stem"]
                    if lowered.endswith(f"xml/item_defs/vehicles/{nation}/{stem}.xml.dvpl".lower()):
                        data_root_members.add(name)
                    if f"3d/tanks/parameters/{nation}/{stem}" in lowered and lowered.endswith(".dvpl"):
                        data_root_members.add(name)
        print(f"data-root members: {len(data_root_members)}")
    for name in entries:
        # 独立版布局可能带目录前缀（app/Data/... 或 Data/...）：按尾部路径匹配。
        lowered = name.lower()
        for nation in NATIONS:
            if lowered.endswith(f"configs/techtree/{nation}_tree.yaml.dvpl"):
                wanted[name] = f"tree:{nation}"
        for nation in preview_nations:
            if lowered.endswith(f"xml/item_defs/vehicles/{nation}/list.xml.dvpl"):
                wanted[name] = f"list:{nation}"
    missing = [n for n in NATIONS if not any(k.endswith(f"tree:{n}") for k in wanted.values())]
    if missing:
        raise RuntimeError(f"tree yaml not found in zip for nations: {missing}")
    print(f"selected {len(wanted)} members")

    trees: dict[str, dict] = {}
    lists: dict[str, dict] = {}
    version_txt = None
    for name, role in sorted(wanted.items()):
        kind, nation = role.split(":", 1)
        data = read_member(reader, entries, name)
        text = decode_dvpl(data).decode("utf-8")
        if kind == "tree":
            tanks, premium_rows = parse_tree_yaml(text)
            trees[nation] = {"premiumRows": premium_rows, "tanks": tanks}
            print(f"  {name}: {len(tanks)} nodes, premium_rows={premium_rows}")
        else:
            lists[nation] = parse_list(text)
            print(f"  {name}: {len(lists[nation])} entries")
            # 顺手核验版本文件，锚定数据来源（fail-closed：构建标记不符就拒绝）
            vname = next((n for n in entries if n.lower().endswith("data/version.txt.dvpl")), None)
            if version_txt is None and vname:
                version_txt = decode_dvpl(read_member(reader, entries, vname)).decode("utf-8").strip()
    if version_txt is None:
        raise RuntimeError("Data/version.txt.dvpl not found in zip")
    if args.expected_marker not in version_txt:
        raise RuntimeError(f"unexpected version.txt: {version_txt!r} (want marker {args.expected_marker!r})")

    if args.data_root:
        root = pathlib.Path(args.data_root)
        if root.exists() and any(root.iterdir()):
            raise RuntimeError(f"data root not empty: {root}（换新目录，避免混入旧文件）")
        written = 0
        for name in sorted(data_root_members):
            # 条目形如 app/Data/<rest>（standalone 布局）：去掉到 Data/ 的前缀再落盘。
            marker = name.lower().index("data/")
            rel = pathlib.Path(name[marker + len("data/"):])
            dest = root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(read_member(reader, entries, name))
            written += 1
        print(f"data root written: {written} files -> {root}")
        probe = root / "version.txt.dvpl"
        if not probe.exists():
            raise RuntimeError(f"data root missing version.txt.dvpl: {probe}")

    # 预览定义车（list 命中）必须能在 preview bridge 对号 tankId，否则这条链路断了。
    # list.xml 全量是 11.21 现役车 + 预览 XI 定义车；bridge 只含后者，其余条目
    # 不是本工具的产物职责，丢弃。bridge 的每一条都必须命中，缺一即 fail-closed。
    for nation, items in lists.items():
        for stem, facts in items.items():
            facts["tankId"] = by_nation_stem.get((nation, stem))
    lists = {n: {s: f for s, f in items.items() if f["tankId"] is not None} for n, items in lists.items()}
    kept = [(n, s) for n, items in lists.items() for s in items]
    if len(kept) != len(bridge):
        raise RuntimeError(f"expected exactly {len(bridge)} preview-defined vehicles, got: {kept}")
    print(f"preview-defined vehicles kept: {kept}")

    out = {
        "meta": {
            "source": args.url,
            "gameVersion": version_txt,
            "fetchedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "zipSize": reader.length,
            "tanks": sorted(by_nation_stem.values()),
        },
        "trees": trees,
        "list": lists,
    }
    out_path = REPO_ROOT / args.out
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"fetched {reader._fetched} bytes via Range requests")
    print(f"out={out_path}")


if __name__ == "__main__":
    main()
