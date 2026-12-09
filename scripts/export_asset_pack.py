#!/usr/bin/env python3
"""导出纯静态资产包（架构契约 §13；供对象存储/静态托管直传）。

把 Agent 资产端点的"文件选择逻辑"在打包时执行一次，产物是傻瓜静态主机
都能伺服的目录树——前端配置 `?assets=<部署域名>` 后按静态路径取用：

    <包根>/
    ├── index.json                      # 数字 id → key/space/display（前端一次性装载）
      ├── glb/{tank_id}/model.glb, collision.glb, track_damage.glb（可选）
    ├── tank_images/{id}.webp
    ├── tank_images/crops.json          # 逐车封面图内容框（展示层缩放定位；与 tank_images/ 1:1，
    │                                   #   源 data/cache/tank_icon_crops.json ← export_tank_icons --emit-crops）
    ├── suspension/{tank_id}.json       # 逐车悬挂（tools/export_tank_suspension.py，additive）
    ├── gun-effects/                    # 逐炮后坐、炮口与射击粒子（可选）
    ├── camouflage/, attachments/, garage/  # 装甲查看器，同版客户端导出与独立清单
    ├── data/{tanks.pb, models.pb, tank_cache.json, data_version.json, shellKinds.json,
    │         gunMaskSlices.json, tankMechanics.json, equalizer.json}
    ├── research/**                     # 坦克百科配置器数据（data/research 非图标部分：全局目录/
    │                                   #   物品/技能/params/strings + 逐车 modules；图标留 WotbTools）
    ├── ui/{battle-damage,flags,medals,crew-skills,ribbons,tournament,lobby-icons}/**  # 客户端 UI 单图元素
    │                                   #   （data/cache/ui ← tools/export_ui_elements.py；
    │                                   #    DVPL 剥壳裸 webp，docs/game-data-sources.md §2.9）
    └── map/{key}/
        ├── ground.webp                 # /api/playback/map 的高清底图答案
        │                               # ⚠️ 本脚本会用 client colormap 重写 ground.webp、
        │                               #   覆盖掉俯视重合成结果——打包后必须重跑
        │                               #   `python tools/composite_overhead.py --pack <pack> --all
        │                               #   --write --render-dir release/overhead-bake
        │                               #   --base-dir data/cache/maps`，再 `--refresh-manifest`
        ├── mini.webp                   # res=mini 的答案
        ├── terrain.u16.bin             # /api/playback/terrain 的答案
        ├── terrain.json                # X-Terrain-Meta 头的 sidecar 化 {size,zmax,zmin,span}
        ├── scenery.glb                 # 场景 GLB
        ├── ground.layers.json          # groundmeta 的答案
        └── ground/{cm,lm,tile0,tile1,mask0,mask1,hmap0,hmap1}.webp  # groundtex 的答案

用法：
    wotb-agent dump-map-index > map_index.json      # 需游戏客户端在场（注册表源）
    wotb-agent dump-shell-kinds --out data/shell_kinds.json   # 弹种反解表（须与 data/tanks.pb 同版）
    python tools/export_tank_mechanics.py           # 逐车机制 + 官方机制文案（客户端同版）
    python scripts/export_asset_pack.py --map-index map_index.json
    # --out 缺省为仓库根 release/asset_pack；如显式指定请用绝对路径——
    # 相对路径按 cwd 解析，曾在 frontend/dist 下误落 1.3GB 副本。

仅打包已存在的文件（缺卷积贴图/场景的地图自动缩量）；manifest.json 附全量 sha256。
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "tools"))
from common_io import read_glb_json, sha256_file
from pack_incremental import overlay_bytes
from apply_equalizer_to_pack import apply_to_tree
from camouflage_pack import export_files as camouflage_files, install_tree, inventory_files, validate_version
from check_asset_coverage import authored_track_absences, require_coverage
from export_tank_glb import read_tank_table
from tank_image_overrides import apply_covers, load_catalog, matches_dataset

GROUND_LAYERS = ["cm", "lm", "tile0", "tile1", "mask0", "mask1", "hmap0", "hmap1"]
VIEWER_ASSETS = ("camouflage", "attachments", "garage")
sha256 = sha256_file


def glb_variant_map(path: Path) -> dict[str, str]:
    """读 GLB scene extras 的 `variantByMapId`（map_id → 变体标签）。

    多变体地图的资产只物化一份，index 里每个 id 仍需要自己的变体标签：预览端据此
    切换变体、按标签取该变体的基地点位；3D 侧由 GLB scene extras 自行裁剪边界。
    只读 GLB 头 + JSON chunk，不加载 43MB 二进制体。
    """
    try:
        document = read_glb_json(path)
    except (OSError, ValueError, UnicodeDecodeError):
        return {}
    extras = ((document.get("scenes") or [{}])[0].get("extras") or {})
    mapping = extras.get("variantByMapId")
    return mapping if isinstance(mapping, dict) else {}


def copy_first(srcs: list[Path], dst: Path) -> bool:
    """按优先级拷贝首个存在的来源（镜像服务端回退链）；返回是否命中。"""
    for s in srcs:
        if s.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(s, dst)
            return True
    return False


def git_provenance() -> dict:
    """包的来源：生成它的 upstream commit，以及生成时工作区是否干净。

    `worktree_dirty=True` 的包**不等于**该 commit——消费方据此判断能否用包内的
    sha256 去对照某个 commit 复现。取不到 git（非仓库/无 git）时返回空 dict，
    不因此中断打包（旧行为）。
    """
    try:
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=PROJECT_ROOT,
                             capture_output=True, text=True, check=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain"], cwd=PROJECT_ROOT,
                                    capture_output=True, text=True, check=True).stdout.strip())
    except Exception:
        return {}
    return {"upstream_commit": sha, "worktree_dirty": dirty}


def refresh_manifest(out: Path, data: Path, *, generated: str | None = None,
                     provenance: dict | None = None, data_version: dict | None = None) -> int:
    """按包目录**现有内容**重算 manifest.json（不重新打包）。

    为什么需要：`tools/composite_overhead.py --write` 在打包器之后改写
    `map/*/ground.webp`，变体物化与 2D 底图导出亦会新增目录，manifest 须以包内
    实际字节的逐文件 sha256 为权威。发布到资产源（Alibaba asset origin）前跑一次
    本模式即可保证 manifest 与包内容自洽。
    """
    if not out.is_dir():
        print(f"!! 包目录不存在: {out}", file=sys.stderr)
        return 2
    if provenance is None:
        provenance = git_provenance()
    if data_version is None:
        dv_path = data / "data_version.json"
        if dv_path.is_file():
            try:
                data_version = json.loads(dv_path.read_text(encoding="utf-8"))
            except Exception:
                data_version = None
    for namespace in VIEWER_ASSETS:
        index = out / namespace / "index.json"
        if index.is_file():
            validate_version(json.loads(index.read_text(encoding="utf-8")), data_version or {}, namespace)
    entries: list[dict] = []
    # `overhead/` = frontend/scripts/bake-ground-overhead.mjs 落进包目录的**中间渲染件**
    # （36×2 个文件 ≈ 2.4 GB），不属于发布内容：打包器从不生成它，重算时同样必须跳过。
    skip_dirs = {out / "overhead"}
    for f in sorted(out.rglob("*")):
        if any(d in f.parents for d in skip_dirs):
            continue
        # manifest 不登记自己；version.json / delta.json 是发布元数据（asset_release.py
        # 在 manifest 之后写），也不能进内容清单——否则重算一次 manifest 就会把
        # content_digest / manifest_sha256 打乱（dataset 版本管理契约）。
        if not f.is_file() or f.name in {"manifest.json", "version.json", "delta.json"}:
            continue
        rel = f.relative_to(out).as_posix()
        entries.append({"path": rel, "bytes": f.stat().st_size, "sha256": sha256_file(f)})
    manifest = {
        "version": 1,
        "generated": generated or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        **provenance,
        "data_version": data_version,
        "files": entries,
    }
    # Candidate directories can share hard links with an immutable release.
    overlay_bytes(out, "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=1).encode("utf-8"))
    mb = sum(e["bytes"] for e in entries) / 1e6
    print(f"manifest.json 已按包内容重算: {len(entries)} 文件 / {mb:.1f}MB → {out / 'manifest.json'}")
    return 0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=PROJECT_ROOT / "release" / "asset_pack")
    ap.add_argument("--data", type=Path, default=PROJECT_ROOT / "data")
    ap.add_argument("--map-index", type=Path, default=None,
                    help="wotb-agent dump-map-index 的 JSON 输出（--refresh-manifest 时不需要）")
    ap.add_argument("--refresh-manifest", action="store_true",
                    help="不重新打包：按 --out 现有内容重算 manifest.json 的逐文件 sha256")
    ap.add_argument("--dataset-id", help="WG 原图所属 dataset；与稍后 stamp 的公开路径独立")
    ap.add_argument("--equalizer", type=Path, default=None,
                    help="该客户端版本的 Equalizer sidecar；缺省读 <data>/equalizer.json，缺失则清空内嵌系数")
    ap.add_argument("--raw-tank-images", type=Path,
                    help="增量候选包的 WG 原始封面目录（与 --refresh-manifest、--dataset-id 一起使用）")
    ap.add_argument("--camouflage-dir", type=Path,
                    help="同版涂装导出目录（--all 或 --runtime-from），随包放到 camouflage/")
    ap.add_argument("--attachments-dir", type=Path, help="同版挂件导出目录，随包放到 attachments/")
    ap.add_argument("--garage-dir", type=Path, help="同版车库导出目录，随包放到 garage/")
    args = ap.parse_args()

    if (args.out / "version.json").exists():
        ap.error("已 stamp 的包不可变；请使用单独的未发布候选目录")
    viewer_assets = {}
    for namespace in VIEWER_ASSETS:
        source = getattr(args, f"{namespace}_dir")
        if source is None:
            continue
        try:
            if source.resolve().is_relative_to(args.out.resolve()):
                raise ValueError(f"{namespace} 源目录必须在候选包之外")
            version = json.loads((args.data / "data_version.json").read_text(encoding="utf-8"))
            index = json.loads((source / "index.json").read_text(encoding="utf-8"))
            validate_version(index, version, namespace)
            files = (camouflage_files(source) if namespace == "camouflage"
                     else inventory_files(source, namespace))
            viewer_assets[namespace] = (source, files)
        except (OSError, ValueError, KeyError) as error:
            ap.error(str(error))
    if args.refresh_manifest:
        if bool(args.dataset_id) != bool(args.raw_tank_images):
            ap.error("增量覆盖须同时指定 --dataset-id 和 --raw-tank-images")
        if args.raw_tank_images:
            catalog = load_catalog()
            version_path = args.out / "data/data_version.json"
            source = None
            if version_path.is_file():
                version = json.loads(version_path.read_text(encoding="utf-8"))
                source = (version.get("preview") or {}).get("source")
            apply_covers(args.out, args.raw_tank_images, matches_dataset(catalog, args.dataset_id, source), catalog)
        if viewer_assets:
            if not (args.out / "index.json").is_file():
                ap.error("增量接入查看器资产需要已有候选资产包")
            pack_version = json.loads((args.out / "data/data_version.json").read_text(encoding="utf-8"))
            for namespace, (source, _) in viewer_assets.items():
                if (args.out / namespace).exists():
                    ap.error(f"候选包已包含 {namespace}")
                index = json.loads((source / "index.json").read_text(encoding="utf-8"))
                validate_version(index, pack_version, namespace)
            for namespace, (source, files) in viewer_assets.items():
                install_tree(source, args.out, files, namespace)
        raise SystemExit(refresh_manifest(args.out, args.data))
    if args.raw_tank_images:
        ap.error("全量打包从 --data/cache/tank_images 读取原图")
    if args.map_index is None:
        ap.error("--map-index 必填（除非使用 --refresh-manifest）")

    maps = json.loads(args.map_index.read_text(encoding="utf-8"))
    data = args.data
    cache_maps = data / "cache" / "maps"
    terrain_cache = data / "cache" / "terrain"
    out = args.out
    models_dir = data / "cache" / "models"
    ui_dir = data / "cache" / "ui"
    try:
        require_coverage(models_dir, ui_dir, authored_track_absences(models_dir / "_export_status.json"))
        roster = {str(tank) for tank in read_tank_table(data / "tanks.pb")}
        models = {file.parent.name for file in models_dir.glob("*/model.glb")}
        if roster != models:
            raise ValueError(f"model.glb missing={sorted(roster - models)} unexpected={sorted(models - roster)}")
    except (OSError, ValueError) as error:
        ap.error(f"{error}. 由同版客户端重跑 export_tank_glb.py 和 export_ui_elements.py --all")
    # sound/wpn（炮声）由 tools/export_gun_sounds.py 直接产出在包内，不在打包器重建面内；
    # 重建会 wipe 整个 out——先挪到包目录外暂存，重建后原位放回并登记进 manifest。
    # 2026-11-19 炮声补发后 sound/wpn 属于 manifest 内容（未登记文件在 asset_release
    # verify 是 fail-closed），不能在重打包时丢掉。
    sounds_backup: Path | None = None
    if (out / "sound" / "wpn").is_dir():
        sounds_backup = out.parent / f".asset_pack-sounds-{os.getpid()}"
        if sounds_backup.exists():
            shutil.rmtree(sounds_backup)
        shutil.move(str(out / "sound" / "wpn"), str(sounds_backup))
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    files: list[Path] = []
    for namespace, (source, assets) in viewer_assets.items():
        files.extend(install_tree(source, out, assets, namespace))

    def cp(src: Path, rel: str) -> bool:
        dst = out / rel
        if src.is_file():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            files.append(dst)
            return True
        return False

    # ---- 坦克 GLB（data/cache/models/{id}/，四级回退的最终答案已落盘） ----
    glb_n = 0
    if models_dir.is_dir():
        for f in sorted(models_dir.rglob("*.glb")):
            if cp(f, f"glb/{f.parent.name}/{f.name}"):
                glb_n += 1
        for f in sorted(models_dir.glob("*/phase.json")):
            cp(f, f"glb/{f.parent.name}/phase.json")

    # ---- 坦克封面 ----
    img_n = 0
    img_dir = data / "cache" / "tank_images"
    if img_dir.is_dir():
        for f in sorted(img_dir.rglob("*.webp")):
            if cp(f, f"tank_images/{f.name}"):
                img_n += 1

    # 封面图内容框（展示层缩放定位，视觉对齐旧紧裁口径；与 tank_images/ 1:1，
    # 图标重导后须重跑 `export_tank_icons.py --emit-crops`，缺源/数量失配即拒绝打包）
    crops = data / "cache" / "tank_icon_crops.json"
    if not crops.is_file():
        ap.error(f"缺少 {crops} —— 先运行 `python tools/export_tank_icons.py --emit-crops`")
    crops_doc = json.loads(crops.read_text(encoding="utf-8"))
    crops_n = len(crops_doc.get("icons", {}))
    if crops_n != img_n:
        ap.error(f"tank_icon_crops 与包内图标数不一致：{crops_n} vs {img_n}"
                 " —— 图标重导后须重跑 `--emit-crops`")
    shutil.copyfile(crops, out / "tank_images" / "crops.json")
    files.append(out / "tank_images" / "crops.json")

    # ---- 射击复现数据前提：碰撞盒 JSON（game_data/）+ per-tank 数据（tank/，dump-tank-data 产物） ----
    gd = data / "game_data"
    if gd.is_dir():
        for f in sorted(gd.rglob("*.json")):
            cp(f, f"game_data/{f.relative_to(gd).as_posix()}")
    td = data / "tank_data"
    if td.is_dir():
        for f in sorted(td.rglob("*.json")):
            cp(f, f"tank/{f.name}")

    # ---- 配置器数据面（data/research；图标留在 WotbTools common，其余全部随资产包） ----
    # 逐车模块与物品/技能/参数/文案都是配置器数据，随资产包更新；新坦克无需 WotbTools
    # 发版。缺目录即拒绝打包，避免发布“配置器不可用”的包（fail-closed）。
    research_n = 0
    rd = data / "research"
    if not rd.is_dir() or not (rd / "modules").is_dir():
        ap.error("缺少 data/research —— 先运行 "
                 "`python tools/export_research_loadout.py --out data/research`")
    for f in sorted(rd.rglob("*")):
        if not f.is_file():
            continue
        rel = f.relative_to(rd)
        if rel.parts and rel.parts[0] == "icons":
            continue  # 全局图标集留在 WotbTools common/research/icons
        if cp(f, f"research/{rel.as_posix()}"):
            research_n += 1

    # ---- 客户端 UI 单图元素（data/cache/ui；国家旗帜/勋章/技能图标/大厅图标） ----
    # 客户端资源名即路径（`ui/flags/flag_text_usa.webp` 等），语义绑定来自客户端 UI yaml
    # （docs/game-data-sources.md §2.9）。缺目录/空组即拒绝打包——静默发布“没有旗帜”的包
    # 会让消费方在运行期 404 且难以定位；重跑 `tools/export_ui_elements.py --all` 即可。
    ui_n = 0
    if not ui_dir.is_dir():
        ap.error("缺少 data/cache/ui —— 先运行 `python tools/export_ui_elements.py --all`")
    for group in sorted(p for p in ui_dir.iterdir() if p.is_dir()):
        sources = sorted(group.rglob("*.webp"))
        if not sources:
            ap.error(f"UI 组 {group.name} 为空 —— 重跑 "
                     f"`python tools/export_ui_elements.py --group {group.name}`")
        for f in sources:
            if cp(f, f"ui/{group.name}/{f.relative_to(group).as_posix()}"):
                ui_n += 1
    if not ui_n:
        ap.error("data/cache/ui 下没有任何 webp —— 重跑 `python tools/export_ui_elements.py --all`")

    # ---- 逐车悬挂参数（tools/export_tank_suspension.py 产物；additive） ----
    # 客户端 `Parameters/*.yaml` 的 suspension 块（逐轮行程 + 履带静止折线 + 弯曲/铺放系数 +
    # tank 侧 textureScale），供 3D 回放做逐轮贴地/履带形变/花纹滚动。语义与未定项见
    # docs/tank-suspension-client-re.md；缺文件的 tank 由前端回落整台刚体（fail-closed）。
    sus_n = 0
    sd = data / "tank_suspension"
    if sd.is_dir():
        for f in sorted(sd.glob("*.json")):
            if cp(f, f"suspension/{f.name}"):
                sus_n += 1

    # Optional client-authored replay gun profiles and their muzzle particle scenes.
    gun_effects = data / "replay_gun_effects"
    gun_effects_index = gun_effects / "index.json"
    if gun_effects_index.is_file():
        gun_index = json.loads(gun_effects_index.read_text(encoding="utf-8"))
        if gun_index.get("schema") != 1:
            ap.error("gun-effects/index.json schema must be 1")
        gun_files = {file for references in gun_index["effects"].values() for file in references.values()}
        for name in sorted(gun_files):
            if Path(name).name != name or not name.endswith(".glb") or not (gun_effects / name).is_file():
                ap.error(f"gun-effects/index.json references a missing or invalid GLB: {name}")
        cp(gun_effects_index, "gun-effects/index.json")
        for name in sorted(gun_files):
            cp(gun_effects / name, f"gun-effects/{name}")

    # ---- 逐车地面履带印（tools/export_tank_tread.py 产物；additive） ----
    # 客户端 `Parameters/*.yaml` 的 treadParameters 块（印记条带宽/间距 + 贴图引用）与
    # 解码好的 `tread/textures/*.webp`（客户端 DDS 无损转码），供 3D 回放画碾压痕。
    # 无 treadParameters 块的 tank 不产 json（数据面口径见 docs/data-inventory.md 履带印行）。
    tread_n = 0
    td = data / "tank_tread"
    if td.is_dir():
        for f in sorted(td.glob("*.json")):
            if cp(f, f"tread/{f.name}"):
                tread_n += 1
    tt = data / "tank_tread_textures"
    if tt.is_dir():
        for f in sorted(tt.glob("*.webp")):
            if cp(f, f"tread/textures/{f.name}"):
                tread_n += 1
        # alpha 归一化表放 **tread/textures.json**（与前端 `/tread/textures.json` 的取用
        # 路径一致；2026-10-11 首传曾误放 tread/textures/ 下 ⇒ 生产 404、归一化静默失效）
        meta = tt / "textures.json"
        if meta.is_file() and cp(meta, "tread/textures.json"):
            tread_n += 1

    # ---- 核心数据（前端展示名/弹种表的自足来源） ----
    core_n = 0
    for name in ["tanks.pb", "models.pb", "tank_cache.json", "data_version.json"]:
        if cp(data / name, f"data/{name}"):
            core_n += 1

    # Equalizer 系数必须以 pack 所属客户端版本为准：sidecar 是唯一权威，
    # 同时重写 tank/*.json 与 tank_cache 的内嵌字段，避免旧版本包继承当前工作区系数。
    eq_path = args.equalizer if args.equalizer is not None else data / "equalizer.json"
    if args.equalizer is not None and not eq_path.is_file():
        ap.error(f"缺少 --equalizer 文件: {eq_path}")
    if eq_path.is_file() and args.dataset_id:
        try:
            sidecar_dataset = (json.loads(eq_path.read_text(encoding="utf-8")).get("meta") or {}).get("datasetId")
        except (OSError, json.JSONDecodeError) as exc:
            ap.error(f"无法读取 --equalizer {eq_path}: {exc}")
        if sidecar_dataset and sidecar_dataset != args.dataset_id:
            ap.error(f"Equalizer sidecar 属于 dataset {sidecar_dataset!r}，"
                     f"但打包 dataset 是 {args.dataset_id!r} —— 拒绝把其他版本系数带进包")
    eq_info = apply_to_tree(out, eq_path if eq_path.is_file() else None,
                            write_sidecar=eq_path.is_file())
    if eq_path.is_file():
        files.append(out / "data" / "equalizer.json")
        core_n += 1
    print(f"equalizer: {eq_info}")
    # 精简展示名表（id → 名称）：客户端路径 tank_name 的自足来源（wotbagent 数据，不依赖消费方 tankopedia）
    tc = data / "tank_cache.json"
    if tc.is_file():
        names = {}
        for tid, info in json.loads(tc.read_text(encoding="utf-8")).items():
            name = (info or {}).get("name")
            if name:
                names[str(tid)] = name
        (out / "data" / "tank_names.json").write_text(
            json.dumps(names, ensure_ascii=False, sort_keys=True), encoding="utf-8")
        files.append(out / "data" / "tank_names.json")
        core_n += 1

    # 弹种反解表（wotb-agent dump-shell-kinds 产物，tanks.pb 全量展开）。2026-10-15 起随包
    # 分发：此前内嵌消费方前端构建，是唯一绕过 COS 的数据项（data-inventory §2.3，已退役）。
    # 缺源即拒绝打包——静默缺表会让消费方弹种判定退回无注入语义且无人察觉（fail-closed）。
    sk = data / "shell_kinds.json"
    if not sk.is_file():
        ap.error(f"缺少 {sk} —— 先运行 `wotb-agent dump-shell-kinds --out data/shell_kinds.json`"
                 "（须与打包所用的 tanks.pb 同一次刷新产出）")
    shutil.copyfile(sk, out / "data" / "shellKinds.json")
    files.append(out / "data" / "shellKinds.json")
    core_n += 1

    # 逐车机制清单 + 官方机制文案（tools/export_tank_mechanics.py 产物）：坦克百科详情页
    # 的“机制”区按车显示客户端文本，装甲查看器按 TrayShell 分段算距离伤害。缺源即拒绝
    # 打包——静默缺表会让机制区整体消失且无人察觉（fail-closed）。
    tm = data / "tank_mechanics.json"
    if not tm.is_file():
        ap.error(f"缺少 {tm} —— 先运行 `python tools/export_tank_mechanics.py`"
                 "（须与本机客户端 Strings/Parameters 同版）")
    shutil.copyfile(tm, out / "data" / "tankMechanics.json")
    files.append(out / "data" / "tankMechanics.json")
    core_n += 1

    # 客户端 maskSlice 完整记录（emit_vehicle_pb 产物）：逐车逐炮位的裁切平面原值，
    # 装甲查看器按客户端 position/normal/planeSliceMode 重建炮管裁切面。缺源即拒绝
    # 打包——静默缺表会让 viewer 回退到旧的“标量 + 轴对齐”近似（与客户端不一致且无人察觉）。
    gm = data / "gun_mask_slices.json"
    if not gm.is_file():
        ap.error(f"缺少 {gm} —— 先运行 `python tools/emit_vehicle_pb.py`"
                 "（从客户端 maskSlice 生成，须与 models.pb 同批刷新）")
    shutil.copyfile(gm, out / "data" / "gunMaskSlices.json")
    files.append(out / "data" / "gunMaskSlices.json")
    core_n += 1

    # ---- 地图（按注册表逐张物化；对齐四个端点的文件选择语义） ----
    map_n = 0
    with_terrain = 0
    missing_scale = []
    seen_spaces: dict[str, str] = {}   # space → 首个物化 key（变体图共享资产）
    for e in maps:
        key, space = e["key"], e["space"]
        if space in seen_spaces:
            continue  # 同 space 变体：资产只物化一份，index 多 id 指向同一目录
        seen_spaces[space] = key
        mid = str(e["map_id"])
        mdir = out / "map" / key
        got = []

        # map?id= 高清底图：手动覆盖（data/maps/<name|key>.{webp,png,jpg,jpeg}）
        # → data/cache/maps/{space}.ground.webp
        overrides = [data / "maps" / f"{s}.{ext}"
                     for s in (e.get("_param", key), key)
                     for ext in ("webp", "png", "jpg", "jpeg")]
        if copy_first(overrides + [cache_maps / f"{space}.ground.webp"],
                      mdir / "ground.webp"):
            got.append("ground")

        # res=mini：提取缓存 {space}.minimap.webp（客户端提取/随包兜底为运行时链，包外）
        if (cache_maps / f"{space}.minimap.webp").is_file():
            cp(cache_maps / f"{space}.minimap.webp", f"map/{key}/mini.webp")
            got.append("mini")

        # terrain：手动覆盖 data/maps/{key}.heightmap.u16.bin（契约 = corner 口径镜像数据）
        #          → 缓存 data/cache/terrain/{key}.hm.c2.u16.bin（文件名自描述布局；
        #            修正前的旧名 {key}.hm.u16.bin 是离散翻转布局，仅无 c2 时兜底且不写
        #            terrainLayout——前端读取边界按旧布局自行平移一列补正）；
        # 尺度 = sidecar data/cache/maps/{space}.json 的 worldBounds（缺尺度不打包 terrain
        # ——与服务端"错标尺度比 404 更糟"同一裁决），sidecar 物化为 terrain.json
        scale_src = cache_maps / f"{space}.json"
        scale = None
        if scale_src.is_file():
            v = json.loads(scale_src.read_text(encoding="utf-8"))
            b = v.get("worldBounds") or {}
            mn, mx = b.get("min"), b.get("max")
            if isinstance(mn, list) and isinstance(mx, list) and len(mn) >= 3 and len(mx) >= 3:
                # span = 水平世界跨度 max(dx,dy)——与服务端 terrain_scale（map_assets.rs）
                # 同式；前端 sampleHeight/rebuildGround 以它做水平米制换算。
                # 勿写 zmax-zmin（那是垂直高度差）：错值会把地形压成 span×span 小块
                span_h = max(float(mx[0]) - float(mn[0]), float(mx[1]) - float(mn[1]))
                scale = {"size": 512,
                         "zmax": round(float(mx[2]), 1),
                         "zmin": round(float(mn[2]), 1),
                         "span": round(span_h, 1)}
        terrain_srcs = [data / "maps" / f"{key}.heightmap.u16.bin",
                        terrain_cache / f"{key}.hm.c2.u16.bin",
                        terrain_cache / f"{key}.hm.u16.bin"]
        hit = copy_first(terrain_srcs, mdir / "terrain.u16.bin")
        terrain_src = next((s for s in terrain_srcs if s.is_file()), None) if hit else None
        if hit and scale:
            # terrain.json = X-Terrain-Meta 头的 sidecar 化：顶层必须是前端消费的
            # size/zmax/zmin/span（worldBounds 等导出器原字段保留在子对象）
            got.append("terrain")
            with_terrain += 1
            side = {}
            if scale_src.is_file():
                try:
                    side = json.loads(scale_src.read_text(encoding="utf-8"))
                except Exception:
                    side = {}
            side.update(scale)
            # terrainLayout 必须与字节一致（WotbTools PR #615 decodeTerrainField：2 原样用、
            # 缺省按旧布局平移一列、未知值 fail-closed 回退 2D）——错标比缺省更糟
            if terrain_src.name.endswith(".hm.u16.bin"):
                print(f"  ⚠ terrain {key}: 只有旧布局缓存（{terrain_src.name}），"
                      f"terrain.json 不写 terrainLayout——请重跑 fetch-terrain --force")
            else:
                side["terrainLayout"] = 2
            # bin 的 sha256（配对锚点）：terrain.json（no-cache）与 terrain.u16.bin
            # （max-age=3600）是两个独立请求，发布切换期可能错配（旧 JSON+新 bin = 双重
            # 补正、新 JSON+缓存旧 bin = 漏补正）；前端拿该 hash 做缓存破坏 URL 即可保证
            # 配对。与 manifest.json 的逐文件 sha256 同源
            side["terrainBinSha256"] = sha256_file(mdir / "terrain.u16.bin")
            # 让位掩码（cover）与贴地结构脚印（structs）均已撤销（2026-10-11 用户裁示：
            # 只对齐客户端）——清掉历史字段，terrain.json 只承载客户端已有的元数据
            for legacy in ("cover", "coverStats", "structs", "structsStats"):
                side.pop(legacy, None)
            (out / f"map/{key}/terrain.json").write_text(
                json.dumps(side, ensure_ascii=False), encoding="utf-8")
            files.append(out / f"map/{key}/terrain.json")
        elif hit:
            missing_scale.append(key)
            (mdir / "terrain.u16.bin").unlink(missing_ok=True)

        # scenery：data/cache/maps/{space}.glb
        if cp(cache_maps / f"{space}.glb", f"map/{key}/scenery.glb"):
            got.append("scenery")

        # 可破坏物清单（tools/export_map_destructibles.py 产物，按 key 目录）：
        # 回放 destructible_events 的 (cell, slot) 联表目标（逆向总集 §5.4 公式）
        if cp(cache_maps / key / "destructibles.json", f"map/{key}/destructibles.json"):
            got.append("destructibles")

        # 逐图光照参数（tools/export_map_lighting.py：太阳方向/色/强度 + 环境色 + 雾 + IBL
        # 引用 + dynamicLights 动态光源）——3D 侧方向光与半球环境光的来源；缺失时消费端
        # 回落硬编码灯光，不阻断）
        if cp(cache_maps / f"{space}.lighting.json", f"map/{key}/lighting.json"):
            got.append("lighting")

        # 投影贴花（tools/export_map_glb.py 产物，2026-11 审计 B9；当前内容仅 plant 有）：
        # <space>.decals.json + 解码图集 <space>.decal_<name>.webp（去 <space>. 前缀
        # 收进 map/<key>/，decals.json.textures 里的文件名即包内相对名）。缺失时
        # 消费端无贴花层，不阻断
        if cp(cache_maps / f"{space}.decals.json", f"map/{key}/decals.json"):
            got.append("decals")
        for dpath in sorted(cache_maps.glob(f"{space}.decal_*.webp")):
            cp(dpath, f"map/{key}/{dpath.name[len(space) + 1:]}")

        # 草层（tools/export_map_glb.py 产物，2026-11-17 审计 H1）：grass.json + grass.bin
        # + grass.glb（原型 4 变体 + 逐图 albedo）。缺失（无草系统的图）→ 消费端无草层，不阻断
        if cp(cache_maps / f"{space}.grass.json", f"map/{key}/grass.json"):
            got.append("grass")
            cp(cache_maps / f"{space}.grass.bin", f"map/{key}/grass.bin")
            cp(cache_maps / f"{space}.grass.glb", f"map/{key}/grass.glb")

        # 逐图 IBL 环境贴图（tools/export_map_ibl.py：客户端 specular 立方图 → 等距柱状投影）
        # ——动态物/坦克的环境反射来源；缺失时消费端不设 scene.environment（不阻断）
        if cp(cache_maps / f"{space}.ibl.webp", f"map/{key}/ibl.webp"):
            got.append("ibl")

        # groundmeta + groundtex：{space}.ground.layers.json + {space}.ground.{layer}.webp
        if cp(cache_maps / f"{space}.ground.layers.json", f"map/{key}/ground.layers.json"):
            got.append("layers")
        for k in GROUND_LAYERS:
            cp(cache_maps / f"{space}.ground.{k}.webp", f"map/{key}/ground/{k}.webp")

        if got:
            map_n += 1
            files.extend(p for p in mdir.rglob("*") if p.is_file())

    # ---- 包的来源（upstream commit + 生成时的数据版本清单） ----
    provenance = git_provenance()
    data_version = None
    dv_path = data / "data_version.json"
    if dv_path.is_file():
        try:
            data_version = json.loads(dv_path.read_text(encoding="utf-8"))
        except Exception:
            data_version = None

    catalog = load_catalog()
    preview_source = ((data_version or {}).get("preview") or {}).get("source")
    if matches_dataset(catalog, args.dataset_id, preview_source):
        apply_covers(out, img_dir, True, catalog)

    # ---- index.json（前端一次性装载：数字 id → key） ----
    # 多变体地图：key = 资产目录（同 space 只物化一份，所有变体共用），variant =
    # 该 id 在场景里的变体标签（来自 GLB scene extras），variantKey = 注册表原 key。
    # 预览端按 id 选变体（3D 裁剪边界用）、按 variant 取该变体的基地点位。
    generated = datetime.now(timezone.utc).isoformat(timespec="seconds")
    variant_cache: dict[str, dict[str, str]] = {}

    def variant_of(entry: dict) -> str | None:
        space = entry["space"]
        if space not in variant_cache:
            variant_cache[space] = glb_variant_map(cache_maps / f"{space}.glb")
        return variant_cache[space].get(str(entry["map_id"]))

    index_maps = {}
    for e in maps:
        item = {
            "key": seen_spaces.get(e["space"], e["key"]),
            "display": e["display"],
            "variantKey": e["key"],
        }
        label = variant_of(e)
        if label:
            item["variant"] = label
        index_maps[str(e["map_id"])] = item
    index = {
        "version": 1,
        "generated": generated,
        **provenance,
        "maps": index_maps,
    }
    (out / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1),
                                    encoding="utf-8")
    files.append(out / "index.json")

    # ---- manifest（sha256，部署前校验包完整性） ----
    # 放回保留的炮声资产并统一经 refresh_manifest 登记（见上方 wipe 前的暂存说明）
    if sounds_backup is not None:
        (out / "sound" / "wpn").parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(sounds_backup), str(out / "sound" / "wpn"))
    rc = refresh_manifest(out, data, generated=generated, provenance=provenance, data_version=data_version)
    if rc != 0:
        raise SystemExit(rc)

    print(f"资产包已导出: {out}")
    print(f"  GLB {glb_n} 个文件 / 封面 {img_n} 张 / 核心数据 {core_n} 个 / 地图 {map_n} 张"
          f"（含地形 {with_terrain}）/ 悬挂 {sus_n} 辆 / 配置器数据 {research_n} 件"
          f" / UI 元素 {ui_n} 件")
    if missing_scale:
        print(f"  ⚠ 缺地形尺度（sidecar worldBounds），terrain 未打包: {', '.join(missing_scale)}")
    print("  部署：整目录上传到静态主机/对象存储根路径；CORS 允许页面来源 GET/HEAD。")


if __name__ == "__main__":
    main()
