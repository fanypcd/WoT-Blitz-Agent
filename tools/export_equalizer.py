#!/usr/bin/env python3
"""客户端原生 Tier Equalizer（并驾齐驱）五系数导出。

数据源（客户端原始文件，**不读 BlitzKit**）：
  `Data/XML/item_defs/vehicles/common/tier_equializer.csv.dvpl`
  —— 客户端把 equalizer 拼成了 `equializer`，按正常拼写搜不到。

DVPL 解码后是分号 CSV：
  name;maxHealthFactor;piercingPowerFactor;moduleHealthFactor;damageFactor;armorFactor
  uk:GB07_Matilda;4.1;2.83;1.6;2.56;3.1

五列依次是 Equalizer 模式下该车的：血量、穿深、模块血量、伤害、装甲厚度倍率。
键 `nation:vehicle_stem` 与 `data/tank_id_bridge.json` 的 (nation, stem) 逐字对应；
647 行全部可联表（11.22 实测 647/647）。

输出 `data/equalizer.json`（运行期由 `TankResolver` 读取，写入 tank_cache/tank_data）：
  {
    "meta": {"source": ..., "sha256": ..., "clientVersion": ..., "rows": 647,
             "matched": 647, "unmatched": [], "notInRoster": [], "staleCopy": false},
    "tanks": {"849": {"health": 4.1, "penetration": 2.83, "module_health": 1.6,
                      "damage": 2.56, "armor": 3.1}, ...}
  }

口径纪律：
  * 优先 loose 文件；只有 loose 缺失才回退 `item_defs.zip` 内的旧副本，并在 meta
    标 `staleCopy=true`（旧副本可能仍是上一版本系数，例如 Matilda armor 3.64）。
  * 表头必须恰好五列；任一行列数不对、非有限正数、键重复 → fail-closed。
  * CSV 中无法联表的键只报告到 `meta.unmatched`，不猜 tank_id、不写入产物。
  * tank_id 不在当前名册的条目报告到 `meta.notInRoster`（仍保留在 sidecar 中，
    由消费方按 tank_id 取用；名册外条目不构成错误）。

用法：
    python tools/export_equalizer.py                 # 默认客户端 + data/equalizer.json
    python tools/export_equalizer.py --check         # 只校验并打印摘要
    python tools/export_equalizer.py --game-data <Data> --out <path>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import pathlib
import sys
import zipfile

TOOLS_DIR = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS_DIR))
sys.path.insert(0, str(TOOLS_DIR / "wotbtools"))

from wotb_sc2 import decode_dvpl  # noqa: E402

REPO_ROOT = TOOLS_DIR.parent
REL_CSV = pathlib.Path("XML/item_defs/vehicles/common/tier_equializer.csv.dvpl")
ZIP_REL = "vehicles/common/tier_equializer.csv.dvpl"
HEADER = [
    "name",
    "maxHealthFactor",
    "piercingPowerFactor",
    "moduleHealthFactor",
    "damageFactor",
    "armorFactor",
]
FACTOR_KEYS = ["health", "penetration", "module_health", "damage", "armor"]


class EqualizerError(RuntimeError):
    pass


def default_game_data() -> pathlib.Path:
    try:
        from export_tank_glb import default_game_data as _default  # noqa: WPS433

        return _default()
    except Exception:  # 仅工具入口兜底，不掩盖显式 --game-data
        return pathlib.Path("D:/SteamLibrary/steamapps/common/World of Tanks Blitz/Data")


def read_client_version(game_data: pathlib.Path) -> str | None:
    """客户端 `Data/version.txt.dvpl` 首行（如 `11.22.0.1379_...`）。"""
    path = game_data / "version.txt.dvpl"
    if not path.is_file():
        return None
    try:
        text = decode_dvpl(path.read_bytes()).decode("utf-8", "replace")
    except Exception:
        return None
    first = text.strip().splitlines()[0].strip()
    return first.split()[0] if first else None


def load_table(game_data: pathlib.Path) -> tuple[str, str, str, bool]:
    """返回 (csv_text, source_desc, sha256, stale_copy)。

    loose 文件优先；只有缺失才回退 item_defs.zip 内旧副本。
    """
    loose = game_data / REL_CSV
    if loose.is_file():
        raw = loose.read_bytes()
        return (
            decode_dvpl(raw).decode("utf-8"),
            REL_CSV.as_posix(),
            hashlib.sha256(raw).hexdigest(),
            False,
        )

    zip_path = game_data / "XML" / "item_defs.zip"
    if not zip_path.is_file():
        raise EqualizerError(
            f"缺少客户端 Equalizer 表：{loose}；也不存在 {zip_path}"
        )
    with zipfile.ZipFile(zip_path) as zf:
        try:
            raw = zf.read(ZIP_REL)
        except KeyError as exc:
            raise EqualizerError(
                f"{zip_path} 内缺少 {ZIP_REL}"
            ) from exc
    return (
        decode_dvpl(raw).decode("utf-8"),
        f"{zip_path.name}:{ZIP_REL}",
        hashlib.sha256(raw).hexdigest(),
        True,
    )


def parse_csv(text: str) -> list[tuple[str, dict[str, float]]]:
    """解析客户端 CSV；表头/列数/数值/重复键全部 fail-closed。"""
    lines = text.splitlines()
    if not lines:
        raise EqualizerError("CSV 为空")
    header = [h.strip() for h in lines[0].split(";")]
    if header != HEADER:
        raise EqualizerError(f"表头不符：得到 {header!r}，期望 {HEADER!r}")

    rows: list[tuple[str, dict[str, float]]] = []
    seen: set[str] = set()
    for lineno, line in enumerate(lines[1:], start=2):
        if not line.strip():
            continue
        parts = line.split(";")
        if len(parts) != len(HEADER):
            raise EqualizerError(
                f"第 {lineno} 行有 {len(parts)} 列（期望 {len(HEADER)}）：{line!r}"
            )
        name = parts[0].strip()
        if not name or ":" not in name:
            raise EqualizerError(f"第 {lineno} 行键非法（期望 nation:stem）：{name!r}")
        if name in seen:
            raise EqualizerError(f"第 {lineno} 行键重复：{name!r}")
        seen.add(name)
        values: list[float] = []
        for raw in parts[1:]:
            try:
                value = float(raw)
            except ValueError as exc:
                raise EqualizerError(
                    f"第 {lineno} 行数值非法：{raw!r}"
                ) from exc
            if not math.isfinite(value) or value <= 0:
                raise EqualizerError(
                    f"第 {lineno} 行系数必须为有限正数：{raw!r}"
                )
            values.append(value)
        rows.append((name, dict(zip(FACTOR_KEYS, values))))
    if not rows:
        raise EqualizerError("CSV 没有数据行")
    return rows


def load_bridge(path: pathlib.Path) -> dict[tuple[str, str], int]:
    data = json.loads(path.read_text(encoding="utf-8"))
    out: dict[tuple[str, str], int] = {}
    for tid, info in data.items():
        try:
            tank_id = int(tid)
            nation = str(info["nation"])
            stem = str(info["stem"])
        except (KeyError, TypeError, ValueError) as exc:
            raise EqualizerError(f"tank_id_bridge 条目非法：{tid!r} {info!r}") from exc
        out[(nation, stem)] = tank_id
    return out


def build_sidecar(
    rows: list[tuple[str, dict[str, float]]],
    bridge: dict[tuple[str, str], int],
    roster_ids: set[int] | None,
    *,
    source: str,
    sha256: str,
    client_version: str | None,
    stale_copy: bool,
) -> dict:
    tanks: dict[int, dict[str, float]] = {}
    unmatched: list[str] = []
    not_in_roster: list[int] = []
    for key, factors in rows:
        nation, stem = key.split(":", 1)
        tank_id = bridge.get((nation, stem))
        if tank_id is None:
            unmatched.append(key)
            continue
        if tank_id in tanks:
            raise EqualizerError(f"tank_id {tank_id} 被多个 CSV 键命中（{key}）")
        tanks[tank_id] = factors
        if roster_ids is not None and tank_id not in roster_ids:
            not_in_roster.append(tank_id)

    ordered = {str(tid): tanks[tid] for tid in sorted(tanks)}
    return {
        "meta": {
            "source": source,
            "sha256": sha256,
            "clientVersion": client_version,
            "rows": len(rows),
            "matched": len(ordered),
            "unmatched": sorted(unmatched),
            "notInRoster": sorted(not_in_roster),
            "staleCopy": stale_copy,
        },
        "tanks": ordered,
    }


def load_roster_ids(path: pathlib.Path) -> set[int] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return {int(k) for k in data}
    except Exception:
        return None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--game-data", type=pathlib.Path, default=None,
                    help="客户端 Data 根（默认按 export_tank_glb.GAME_DIR_CANDIDATES）")
    ap.add_argument("--bridge", type=pathlib.Path,
                    default=REPO_ROOT / "data" / "tank_id_bridge.json",
                    help="tank_id ↔ (nation, stem) 桥表")
    ap.add_argument("--roster", type=pathlib.Path,
                    default=REPO_ROOT / "data" / "tank_cache.json",
                    help="当前名册（仅用于 meta.notInRoster 报告）")
    ap.add_argument("--out", type=pathlib.Path,
                    default=REPO_ROOT / "data" / "equalizer.json")
    ap.add_argument("--check", action="store_true", help="只校验并打印摘要，不写文件")
    args = ap.parse_args(argv)

    game_data = args.game_data or default_game_data()
    if not game_data.is_dir():
        print(f"!! 客户端 Data 目录不存在: {game_data}（用 --game-data 指定）", file=sys.stderr)
        return 2

    try:
        text, source, sha256, stale = load_table(game_data)
        rows = parse_csv(text)
        bridge = load_bridge(args.bridge)
        roster = load_roster_ids(args.roster)
        sidecar = build_sidecar(
            rows, bridge, roster,
            source=source, sha256=sha256,
            client_version=read_client_version(game_data),
            stale_copy=stale,
        )
    except EqualizerError as exc:
        print(f"!! {exc}", file=sys.stderr)
        return 1

    meta = sidecar["meta"]
    print(
        f"source={meta['source']} staleCopy={meta['staleCopy']} "
        f"version={meta['clientVersion']} rows={meta['rows']} "
        f"matched={meta['matched']} unmatched={len(meta['unmatched'])} "
        f"notInRoster={len(meta['notInRoster'])}"
    )
    if meta["unmatched"]:
        print(f"  unmatched: {', '.join(meta['unmatched'])}")
    if meta["notInRoster"]:
        print(f"  notInRoster: {meta['notInRoster']}")
    if stale:
        print("  !! 使用 item_defs.zip 旧副本；请确认客户端 loose 文件是否存在", file=sys.stderr)

    if args.check:
        return 0
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(sidecar, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"wrote {args.out} ({meta['matched']} tanks)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())