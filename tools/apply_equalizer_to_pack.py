#!/usr/bin/env python3
"""把某个数据版本的原生 Tier Equalizer sidecar 应用到 asset pack。

`tank/*.json` 与 `data/tank_cache.json` 里内嵌的 `equalizer` 必须与 pack 所属
客户端版本一致。打包器用当前工作区的 `data/tank_data` 时很容易把当前版本系数
带进旧版本包；本工具用 sidecar 作为唯一权威，逐车设置或移除字段。

用法：
    python tools/apply_equalizer_to_pack.py \
        --pack release/asset_pack_11210_1_r2 \
        --equalizer data/equalizer/11.21.0.json --allow-stamped
    python tools/apply_equalizer_to_pack.py --pack ... --check
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
import tempfile

TOOLS_DIR = pathlib.Path(__file__).resolve().parent
REPO_ROOT = TOOLS_DIR.parent

FACTORS = ("health", "penetration", "module_health", "damage", "armor")


class EqualizerPackError(RuntimeError):
    pass


def load_sidecar(path: pathlib.Path) -> tuple[dict[int, dict[str, float]], dict]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EqualizerPackError(f"{path}: 无法读取 sidecar: {exc}") from exc
    tanks = doc.get("tanks")
    if not isinstance(tanks, dict):
        raise EqualizerPackError(f"{path}: 缺少 tanks 对象")
    out: dict[int, dict[str, float]] = {}
    for raw_id, factors in tanks.items():
        try:
            tank_id = int(raw_id)
        except (TypeError, ValueError) as exc:
            raise EqualizerPackError(f"{path}: tank_id 非法: {raw_id!r}") from exc
        if not isinstance(factors, dict) or set(factors) != set(FACTORS):
            raise EqualizerPackError(f"{path}: tank {tank_id} 的系数必须恰好包含 {FACTORS}")
        clean: dict[str, float] = {}
        for key in FACTORS:
            value = factors[key]
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise EqualizerPackError(f"{path}: tank {tank_id}.{key} 不是数值: {value!r}")
            clean[key] = float(value)
        out[tank_id] = clean
    return out, doc.get("meta") or {}


def _dump(path: pathlib.Path, doc: dict) -> None:
    # asset release 树大量使用硬链接去重；就地截断会同时改坏其他 release。
    # 同目录临时文件 + os.replace 只断开本路径的链接。
    payload = json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(payload)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def apply_to_tree(pack: pathlib.Path, sidecar_path: pathlib.Path | None, *,
                  check: bool = False, write_sidecar: bool = True) -> dict:
    """按 sidecar 重写 pack 内 tank JSON / tank_cache / data/equalizer.json。

    sidecar_path=None 表示该版本没有可用系数：移除所有内嵌 equalizer，避免把
    当前工作区版本的值带进旧包。返回结构与 check 语义同 CLI。
    """
    if sidecar_path is None:
        tanks, meta = {}, {}
    else:
        tanks, meta = load_sidecar(sidecar_path)
    changed = 0

    tank_dir = pack / "tank"
    if tank_dir.is_dir():
        for path in sorted(tank_dir.glob("*.json")):
            try:
                tank_id = int(path.stem)
            except ValueError:
                continue
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                raise EqualizerPackError(f"{path}: JSON 非法: {exc}") from exc
            want = tanks.get(tank_id)
            before = doc.get("equalizer")
            if want is None:
                if "equalizer" not in doc:
                    continue
                doc.pop("equalizer")
            else:
                if before == want:
                    continue
                doc["equalizer"] = want
            changed += 1
            if not check:
                _dump(path, doc)

    cache_path = pack / "data" / "tank_cache.json"
    cache_changed = 0
    if cache_path.is_file():
        try:
            cache = json.loads(cache_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise EqualizerPackError(f"{cache_path}: JSON 非法: {exc}") from exc
        for raw_id, entry in cache.items():
            if not isinstance(entry, dict):
                continue
            try:
                tank_id = int(raw_id)
            except ValueError:
                continue
            want = tanks.get(tank_id)
            before = entry.get("equalizer")
            if want is None:
                if "equalizer" not in entry:
                    continue
                entry.pop("equalizer")
            else:
                if before == want:
                    continue
                entry["equalizer"] = want
            cache_changed += 1
        if cache_changed and not check:
            _dump(cache_path, cache)

    sidecar_written = False
    if write_sidecar:
        out_path = pack / "data" / "equalizer.json"
        payload = {"meta": meta, "tanks": {str(tid): tanks[tid] for tid in sorted(tanks)}}
        before = None
        if out_path.is_file():
            try:
                before = json.loads(out_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                before = None
        if before != payload:
            sidecar_written = True
            if not check:
                out_path.parent.mkdir(parents=True, exist_ok=True)
                _dump(out_path, payload)

    return {
        "filesChanged": changed,
        "cacheEntriesChanged": cache_changed,
        "tanksWithCoefficients": len(tanks),
        "sidecarWritten": sidecar_written,
        "clientVersion": meta.get("clientVersion"),
        "datasetId": meta.get("datasetId"),
    }


def _pack_dataset(pack: pathlib.Path) -> str | None:
    version_path = pack / "version.json"
    if not version_path.is_file():
        return None
    try:
        return (json.loads(version_path.read_text(encoding="utf-8")) or {}).get("dataset_id")
    except json.JSONDecodeError:
        return None


def _stamped(pack: pathlib.Path) -> bool:
    version_path = pack / "version.json"
    if not version_path.is_file():
        return False
    try:
        doc = json.loads(version_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return False
    return bool(doc.get("stamped_at"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--pack", type=pathlib.Path, required=True)
    ap.add_argument("--equalizer", type=pathlib.Path, required=True,
                    help="逐版本 sidecar（tools/export_version_equalizers.py 产物）")
    ap.add_argument("--check", action="store_true", help="只统计差异，不写文件")
    ap.add_argument("--allow-stamped", action="store_true",
                    help="允许修改已 stamp 的包（仅本地诊断；发布包应重新打包/stamp）")
    args = ap.parse_args(argv)

    pack = args.pack if args.pack.is_absolute() else REPO_ROOT / args.pack
    sidecar = args.equalizer if args.equalizer.is_absolute() else REPO_ROOT / args.equalizer
    if not pack.is_dir():
        print(f"!! pack 不存在: {pack}", file=sys.stderr)
        return 2
    if _stamped(pack) and not args.allow_stamped:
        print(f"!! {pack} 已 stamp；修改会破坏发布不变量。"
              "本地诊断请显式 --allow-stamped，正式更新请重新打包并发布新 release。",
              file=sys.stderr)
        return 2
    try:
        _tanks, meta = load_sidecar(sidecar)
        pack_dataset = _pack_dataset(pack)
        if meta.get("datasetId") and pack_dataset and meta["datasetId"] != pack_dataset:
            print(f"!! sidecar dataset {meta['datasetId']!r} 与 pack {pack_dataset!r} 不一致；"
                  "拒绝把其他版本系数写进该包", file=sys.stderr)
            return 2
        result = apply_to_tree(pack, sidecar, check=args.check)
    except EqualizerPackError as exc:
        print(f"!! {exc}", file=sys.stderr)
        return 1
    mode = "check" if args.check else "write"
    print(f"[{mode}] {pack}: {result}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())