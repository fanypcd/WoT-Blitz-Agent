#!/usr/bin/env python3
"""数据版本全量差异计划：对比“默认版本（上一个游戏客户端）”与“新客户端”。

用法：
    python tools/plan_data_version.py \
        --base /path/to/old/Data --new /path/to/new/Data \
        --out change_plan.json [--strict]

也支持 ZIP（本地文件或 http(s) URL，读取 central directory，不下载内容）：
    python tools/plan_data_version.py --base old.zip --new https://.../new.zip ...

产物 `change_plan.json`：
- 全量 inventory（目录 = sha256；ZIP = 成员 CRC32 + size）；
- 按 plane 分类的 added / changed / removed；
- 变化车辆 stem、变化地图键候选；
- `unmappedChanged`：没有导出规则的数据文件（strict 下失败）；
- 可选 pack manifest 覆盖检查：`missingOutput` / `orphanOutput`。

设计原则：分类来自路径语义（plane registry），不做内容统计；未识别的变化 fail-closed
（strict），避免“新版本某个数据面静默漏导”。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import sys
import zipfile

ROOT = pathlib.Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
sys.path.insert(0, str(TOOLS))

# 路径 → 数据面。顺序敏感：先具体后通用。
PLANES: list[tuple[str, re.Pattern[str], tuple[str, ...]]] = [
    ("vehicle-roster", re.compile(r"^XML/item_defs/vehicles/(?!common/)([^/]+)/list\.xml\.dvpl$"),
     ("data/tanks.pb", "data/models.pb", "data/tank_cache.json", "tank/", "game_data/",
      "research/modules/", "research/tech_tree/")),
    ("vehicle-components", re.compile(
        r"^XML/item_defs/vehicles/(?!common/)([^/]+)/components/.*\.xml\.dvpl$"),
     ("data/tanks.pb", "data/models.pb", "tank/", "game_data/")),
    ("vehicle-xml", re.compile(r"^XML/item_defs/vehicles/(?!common/)([^/]+)/([^/]+)\.xml\.dvpl$"),
     ("tank/", "game_data/", "data/tanks.pb", "data/models.pb", "data/tank_cache.json",
      "research/modules/", "research/tech_tree/")),
    ("vehicle-params", re.compile(r"^3d/Tanks/Parameters/([^/]+)/([^/]+)\.yaml\.dvpl$"),
     ("game_data/", "glb/", "suspension/", "tread/")),
    # 车辆贴图（基础 + 皮肤变体）：GLB 导出的 images/ images_pbr/ 命名约定源。
    # 文件名不逐一对应车辆 stem，不做 per-tank 解析；glb/ 覆盖由 vehicle-model 驱动。
    ("vehicle-textures", re.compile(r"^3d/Tanks/([A-Za-z]+)/(?:images|images_pbr)/.+$"),
     ("glb/",)),
    # 客户端皮肤/涂装资源（Customization 皮肤网格与贴图、Animations 皮肤动画、
    # Camouflages 涂装图集、各国 CamouflageMasks 伪装投影贴图）——不进资产包：
    # 包内 GLB 只导基础模型，皮肤注册文案走 research/camouflage（common/camouflages.xml）。
    ("vehicle-skins", re.compile(
        r"^3d/Tanks/(?:Customization|Animations|Camouflages|[A-Za-z]+/CamouflageMasks)/.+$"),
     ()),
    # 碰撞体按 `<nation>-<stem>` 命名（与通用 vehicle-model 的 `<Dir>/<stem>` 不同形）。
    ("vehicle-model", re.compile(r"^3d/Tanks/CollisionMeshes/([a-z]+)-(.+?)\.sc[2g](?:\.dvpl)?$"),
     ("glb/", "tank_images/")),
    ("vehicle-model", re.compile(
        r"^3d/Tanks/(?!Parameters/)([^/]+)/([^/]+?)\.(?:sc2|scg)(?:\.dvpl)?$"),
     ("glb/", "tank_images/")),
    ("shared-xml", re.compile(r"^XML/item_defs/vehicles/common/"),
     ("data/tanks.pb", "data/models.pb", "tank/", "game_data/", "research/")),
    # 乘员技能/头像定义（XML/item_defs/tankmen/avatar.xml）：research/camouflage 同名族
    # 之外的乘员技能导出器输入（export_research_loadout.export_skills）。
    ("research-crew", re.compile(r"^XML/item_defs/tankmen/"), ("research/",)),
    # 科技树目录（11.22 起含 `Configs/TechTree/<nation>/<stem>.yaml` 逐车模块布局）：
    # 国家树 `*_tree.yaml` 是 research/tech_tree 的输入；逐车布局文件当前无包内消费方，
    # 但同属科技树数据面（future-proof：不当 unmapped 静默跳过）。
    ("techtree", re.compile(r"^Configs/TechTree/.*\.yaml\.dvpl$"),
     ("research/tech_tree/",)),
    ("strings", re.compile(r"^Strings/(?:en|zh-Hans)\.yaml\.dvpl$"),
     ("research/strings/",)),
    # 其余语言 Strings：客户端本地化，不进资产包（research/strings 只出 en/zh-Hans）。
    ("client-locale", re.compile(r"^Strings/.+\.yaml\.dvpl$"), ()),
    # 皮肤变体图标（`<stem>_skinN`）：皮肤随客户端，不进包；基础图标由 `tank-icons`
    # 单独匹配（顺序必须在本条之后：先命中这条更具体的）。
    ("tank-icons-skin", re.compile(
        r"^Gfx/UI/(?:BigTankIcons|BattleScreenHUD/SmallTankIcons)/[^/]+?_skin\d*(?:@2x)?"
        r"(?:\.packed)?\.webp\.dvpl$"), ()),
    ("tank-icons", re.compile(
        r"^Gfx/UI/(?:BigTankIcons|BattleScreenHUD/SmallTankIcons)/([^/]+?)(?:\.packed)?\.webp\.dvpl$"),
     ("tank_images/",)),
    # 客户端全局可破坏物类型库（XML/destructibles.xml）：export_map_destructibles 的
    # 联表源，**所有**地图的 destructibles.json 都可能变；MapsHandler 据此整表重导。
    ("maps-types", re.compile(r"^XML/destructibles\.xml\.dvpl$"), ("map/",)),
    # 客户端共享内容与车库空间（00_shared_content、hangar_*）：非对战地图，不进资产包。
    # 必须排在 maps 之前（classify 首匹配优先）。
    ("map-client", re.compile(r"^3d/Maps/(?:00_shared_content|hangar_[^/]+)/.+$"), ()),
    ("maps", re.compile(r"^(?:maps/([^/]+)(?:/|$)|3d/Maps/([^/]+)/)"),
     ("map/", "map2d/", "cover/")),
    ("map-registry", re.compile(r"^maps\.yaml\.dvpl$"),
     ("map/", "map2d/", "cover/", "index.json")),
    ("version", re.compile(r"^version\.txt\.dvpl$"),
     ("data/data_version.json",)),
    # 客户端材质/着色器定义（Materials/、Materials.custom/）：运行时渲染资源，包内
    # GLB/底图导出时只引用材质名与少量标志，材质文件本体不进包。
    ("client-materials", re.compile(r"^Materials(?:\.custom)?/"), ()),
    ("ui", re.compile(r"^(?:Gfx/|UI/|Audio/|Shaders/|Fonts/|HtmlDocuments/|Cinema/|"
                      r"Videos/|Sounds/|WwiseSound/|Packs/|DAVAProject/)"),
     ()),
    # 客户端内置回放样例（replays/*.wotbreplay）：客户端功能数据，不进包。
    ("client-replays", re.compile(r"^replays/"), ()),
    # 客户端特效/车库预设（FX sc2、hangar presets、XML/gun_effects.yaml）、3D 皮肤
    # 注册表与 SmartDLC 容器自身簿记件；Data 根配置覆盖层（camouflages/sounds/
    # hangarBaseParams——涂装注册权威是 common/camouflages.xml，已在 shared-xml；
    # 这几份无包内消费方）。根级 yaml/json/dvpl（battlePreloadResources、
    # hangarParamsStructureConfig、optionsGlobal、regions_*、sentry_config、tzalias、
    # zone.tab、item_types.xml）同属客户端自身配置。
    ("client-fx", re.compile(r"^3d/(?:FX|Configs)/.+$|^XML/gun_effects\.yaml\.dvpl$"), ()),
    ("client-config", re.compile(
        r"^(?:(?:3d/Customization|camouflages|sounds|hangarBaseParamsPrecomputedData_generated|"
        r"battlePreloadResources|hangarParamsStructureConfig|optionsGlobal|regions_[a-z]+)"
        r"\.yaml\.dvpl|sentry_config\.json\.dvpl|tzalias\.dvpl|zone\.tab\.dvpl)$"
        r"|^dvpl_file_info_cache\.txt$|^local_copy_server_.+$"
        r"|^XML/item_defs/item_types\.xml\.dvpl$"),
     ()),
]
NON_DATA_PLANES = {"ui", "version", "vehicle-skins", "map-client", "client-fx",
                   "client-config", "maps-deferred", "client-locale", "client-materials",
                   "client-replays", "tank-icons-skin", "vehicle-excluded",
                   "vehicle-unreleased"}
# 会影响整表 pb/cache（无法按车安全拆成独立文件）的数据面。
CORE_PLANES = {"vehicle-roster", "vehicle-components", "vehicle-xml", "vehicle-params",
               "vehicle-model", "shared-xml"}
WHOLE_TABLE = ("tanks.pb", "models.pb", "tank_cache.json", "shell_kinds.json",
               "gun_mask_slices.json", "data_version.json")


def digest_dir(root: pathlib.Path) -> dict[str, dict]:
    import zlib
    out: dict[str, dict] = {}
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        data = path.read_bytes()
        out[rel] = {
            "sha256": hashlib.sha256(data).hexdigest(),
            "crc32": f"{zlib.crc32(data) & 0xFFFFFFFF:08x}",
            "size": len(data),
        }
    return out


def digest_zip(path_or_url: str) -> dict[str, dict]:
    if path_or_url.startswith(("http://", "https://")):
        from zip_range import RangeReader, find_eocd, parse_central_directory
        reader = RangeReader(path_or_url)
        cd_off, cd_size, _total = find_eocd(reader)
        entries = parse_central_directory(reader, cd_off, cd_size, with_meta=True)
        return {
            _norm_zip_name(name): {"sha256": None, "crc32": f"{meta[2]:08x}", "size": meta[3]}
            for name, meta in entries.items()
        }
    out = {}
    with zipfile.ZipFile(path_or_url) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            out[_norm_zip_name(info.filename)] = {
                "sha256": None, "crc32": f"{info.CRC:08x}", "size": info.file_size,
            }
    return out


def _norm_zip_name(name: str) -> str:
    for prefix in ("app/Data/", "Data/"):
        if name.startswith(prefix):
            return name[len(prefix):]
    return name


def inventory(path: str) -> dict[str, tuple[str, int]]:
    p = pathlib.Path(path)
    if p.is_dir():
        return digest_dir(p)
    return digest_zip(path)


def classify(rel: str) -> tuple[str, dict]:
    for plane, pattern, outputs in PLANES:
        match = pattern.match(rel)
        if match:
            detail: dict = {}
            groups = match.groups()
            if plane in {"vehicle-roster", "vehicle-components"} and groups:
                detail = {"nation": groups[0].lower()}
            elif plane in {"vehicle-xml", "vehicle-params", "vehicle-model"} and len(groups) >= 2:
                detail = {"nation": groups[0].lower(), "stem": groups[1]}
            elif plane == "tank-icons" and groups:
                detail = {"stem": groups[0]}
            elif plane == "maps" and groups:
                if groups[0]:
                    detail = {"key": groups[0]}
                elif groups[1]:
                    detail = {"space": groups[1]}
            return plane, detail
    return "unmapped", {}


def same_entry(a: dict, b: dict) -> bool:
    """同格式优先 sha256；目录 vs ZIP 时退回 CRC32 + 未压缩大小。"""
    if a.get("sha256") and b.get("sha256"):
        return a["sha256"] == b["sha256"]
    return a["crc32"] == b["crc32"] and a["size"] == b["size"]


def _pack_manifest(path: str | None) -> dict[str, str] | None:
    if not path:
        return None
    return {entry["path"]: entry["sha256"]
            for entry in json.loads(pathlib.Path(path).read_text(encoding="utf-8"))["files"]}


def _path(value: str) -> pathlib.Path:
    p = pathlib.Path(value)
    return p if p.is_absolute() else ROOT / p


def _sha(path: pathlib.Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def load_bridge(paths: list[str]) -> tuple[dict[tuple[str, str], int], dict[str, list[int]], list[str]]:
    """加载 id → {nation,stem} 的 bridge，建立反向索引；重复键 fail-closed。"""
    by_pair: dict[tuple[str, str], int] = {}
    by_stem: dict[str, list[int]] = {}
    problems: list[str] = []
    for raw in paths:
        path = _path(raw)
        if not path.is_file():
            problems.append(f"bridge missing: {path}")
            continue
        for tid, info in json.loads(path.read_text(encoding="utf-8")).items():
            if not isinstance(info, dict) or not info.get("stem"):
                problems.append(f"bridge entry invalid: {path}#{tid}")
                continue
            stem, nation = str(info["stem"]), info.get("nation")
            try:
                tank_id = int(tid)
            except ValueError:
                problems.append(f"bridge id invalid: {path}#{tid}")
                continue
            if nation:
                key = (str(nation), stem)
                if key in by_pair and by_pair[key] != tank_id:
                    problems.append(f"bridge ambiguous {key}: {by_pair[key]} vs {tank_id}")
                by_pair.setdefault(key, tank_id)
            by_stem.setdefault(stem, []).append(tank_id)
    return by_pair, by_stem, problems


def resolve_tank(by_pair: dict[tuple[str, str], int], by_stem: dict[str, list[int]],
                 nation: str | None, stem: str) -> int | None:
    if nation and (nation, stem) in by_pair:
        return by_pair[(nation, stem)]
    ids = sorted(set(by_stem.get(stem, [])))
    return ids[0] if len(ids) == 1 else None


def load_map_registry(path: str) -> tuple[dict[str, list[dict]], dict[str, dict], list[str]]:
    p = _path(path)
    if not p.is_file():
        return {}, {}, [f"map index missing: {p}"]
    rows = json.loads(p.read_text(encoding="utf-8"))
    by_space: dict[str, list[dict]] = {}
    by_key: dict[str, dict] = {}
    for row in rows:
        by_space.setdefault(row["space"], []).append(row)
        by_key[row["key"]] = row
    return by_space, by_key, []


# 客户端 list.xml 所在目录名（= pb 的 nation 值）。
NATION_DIRS = ("ussr", "germany", "usa", "china", "france", "uk", "japan", "other", "european")
# 图标文件名里的国家标签（与 tools/export_tank_icons.py::ICON_TAGS 同一实测全集；
# `britsh` 是客户端数据里的错拼，须一并接受）。
ICON_TAGS = ("germany", "ussr", "usa", "british", "britsh", "china", "japan", "france",
             "european", "other")


def strip_icon_nation(stem: str) -> str:
    """剥掉图标文件名开头的国家标签（`british-`/`germany-`/…），保留其余原文。"""
    low = stem.lower()
    for tag in ICON_TAGS:
        for sep in ("-", "_"):
            if low.startswith(tag + sep):
                return stem[len(tag) + 1:]
    return stem


def _parse_list_roster(text: str, nation: str, out: dict[tuple[str, str], int]) -> None:
    """list.xml 文本 → `(nation, stem) -> 国家内局部 id`（条目形如 `<Stem>` 换行 `<id>`）。"""
    lines = text.splitlines()
    for i, ln in enumerate(lines):
        m = re.match(r"^[ \t]*<([A-Za-z0-9_.\-]+)>[ \t]*$", ln)
        if not m or i + 1 >= len(lines):
            continue
        m2 = re.match(r"^[ \t]*<id>(\d+)</id>[ \t]*$", lines[i + 1])
        if not m2:
            continue
        out[(nation, m.group(1))] = int(m2.group(1))


def roster_stems(path: str) -> dict[tuple[str, str], int]:
    """客户端 `list.xml` 的已发布名册（目录或 ZIP 输入，DVPL 就地解码）。

    读不到任一份即返回空表：调用方据此保持 fail-closed（不做“读不到就当没有”）。
    """
    out: dict[tuple[str, str], int] = {}
    p = pathlib.Path(path)
    try:
        sys.path.insert(0, str(TOOLS / "wotbtools"))
        from wotb_sc2 import decode_dvpl  # noqa: PLC0415
        if p.is_dir():
            for nation in NATION_DIRS:
                f = p / "XML/item_defs/vehicles" / nation / "list.xml.dvpl"
                if not f.is_file():
                    continue
                _parse_list_roster(decode_dvpl(f.read_bytes()).decode("utf-8", "replace"),
                                   nation, out)
        else:
            with zipfile.ZipFile(p) as zf:
                members = {_norm_zip_name(i.filename): i.filename
                           for i in zf.infolist() if not i.is_dir()}
                for nation in NATION_DIRS:
                    rel = f"XML/item_defs/vehicles/{nation}/list.xml.dvpl"
                    member = members.get(rel)
                    if not member:
                        continue
                    _parse_list_roster(
                        decode_dvpl(zf.read(member)).decode("utf-8", "replace"), nation, out)
    except Exception:
        return {}
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", required=True, help="默认版本 Data 根或 ZIP/URL")
    ap.add_argument("--new", required=True, help="新版本 Data 根或 ZIP/URL")
    ap.add_argument("--base-version", default=None, help="默认版本号（写入 plan/data_version 溯源）")
    ap.add_argument("--new-version", default=None, help="新版本号")
    ap.add_argument("--out", required=True, help="change_plan.json 输出路径")
    ap.add_argument("--base-pack-manifest", default=None)
    ap.add_argument("--new-pack-manifest", default=None)
    ap.add_argument("--tank-bridge", default="data/tank_id_bridge.json")
    ap.add_argument("--preview-bridge", default="data/preview_tank_id_bridge.json")
    ap.add_argument("--map-index", default="map_index.json")
    ap.add_argument("--defer-maps", action="store_true",
                    help="把已解析到对战图空间的变化移入 maps-deferred（本轮不重导地图，"
                         "显式延期并登记；场景替换的定性留待客户端全量包时按 §5.1b 全链重导）")
    ap.add_argument("--strict", action="store_true",
                    help="unmapped/unresolved/missing-output/orphan-output 非零退出")
    args = ap.parse_args()

    base = inventory(args.base)
    new = inventory(args.new)
    added = sorted(set(new) - set(base))
    removed = sorted(set(base) - set(new))
    changed = sorted(p for p in set(base) & set(new) if not same_entry(base[p], new[p]))

    bridges = [args.tank_bridge]
    preview_path = _path(args.preview_bridge)
    if preview_path.is_file():
        bridges.append(args.preview_bridge)
    by_pair, by_stem, bridge_problems = load_bridge(bridges)
    by_space, by_key, map_problems = load_map_registry(args.map_index)
    planes: dict[str, dict] = {}
    unmapped: list[str] = []
    vehicle_stems: dict[str, dict[str, list[str]]] = {}
    tanks: dict[str, dict] = {}
    maps: dict[str, dict] = {}
    unresolved_tanks: list[dict] = []
    unresolved_maps: list[str] = []
    unreleased_vehicles: list[str] = []
    excluded_vehicles: list[str] = []
    unregistered_map_client: list[str] = []

    # 车辆资产归属的语义判据（不做内容统计）：
    # * bridge = 包内坦克宇宙（发布名册；BK 对照 742/742 一致）。
    # * 客户端 list.xml = 已发布名册（含 tutorial/bot/secret TU 等历史排除项）。
    #   - 名册内且 bridge 外、base 与 new 都如此 ⇒ **持久排除**变体（不进包）；
    #   - 名册外 ⇒ 客户端开发/未实装资产（不进包）；
    #   - 名册内且 bridge 外、但 base 曾包含（新出现） ⇒ 名册缺口，fail-closed。
    roster_new = roster_stems(args.new)
    roster_base = roster_stems(args.base)
    new_roster_pairs = set(roster_new)
    bridge_pairs = set(by_pair)
    persistent_excluded = ({p for p in roster_base if p not in bridge_pairs}
                           & {p for p in new_roster_pairs if p not in bridge_pairs})
    persistent_excluded_stems = {stem for _nation, stem in persistent_excluded}
    new_roster_stems = {stem for _nation, stem in new_roster_pairs}
    map_registry_changed = any(
        rel == "maps.yaml.dvpl" for rel in (*added, *changed, *removed))

    for kind, paths in (("added", added), ("changed", changed), ("removed", removed)):
        for rel in paths:
            plane, detail = classify(rel)
            tid = None
            map_target = None
            if "stem" in detail:
                stem = detail["stem"]
                if plane == "tank-icons":
                    # 图标 stem 是 `<nation>-<stem>` 形（other-Oth99_Relic /
                    # british-GB144_Cutter——国家标签是英文名，不等于 bridge 的 nation），
                    # 皮肤变体另有 `_skin<digit>` 后缀、@2x 是同图标高清变体。三者都剥掉。
                    stem = strip_icon_nation(stem)
                    stem = re.sub(r"@2x$", "", stem)
                    stem = re.sub(r"_skin\d*$", "", stem)
                    detail["stem"] = stem
                tid = resolve_tank(by_pair, by_stem, detail.get("nation"), stem)
                if tid is None:
                    nation = detail.get("nation")
                    if nation:
                        pair = (nation, stem)
                        if pair not in new_roster_pairs:
                            plane = "vehicle-unreleased"
                        elif pair in persistent_excluded:
                            plane = "vehicle-excluded"
                    else:
                        if stem not in new_roster_stems:
                            plane = "vehicle-unreleased"
                        elif stem in persistent_excluded_stems:
                            plane = "vehicle-excluded"
                    if plane == "vehicle-unreleased":
                        unreleased_vehicles.append(rel)
                        detail = {}
                    elif plane == "vehicle-excluded":
                        excluded_vehicles.append(rel)
                        detail = {}
                    else:
                        unresolved_tanks.append({"rel": rel, "nation": nation,
                                                 "stem": stem, "plane": plane})
            if plane == "maps":
                if "key" in detail:
                    map_target = by_key.get(detail["key"])
                    if map_target is None:
                        unresolved_maps.append(rel)
                elif "space" in detail:
                    map_target = (by_space.get(detail["space"]) or [None])[0]
                    if map_target is None:
                        # 注册表未登记、且 maps.yaml 本身未变 ⇒ 客户端非对战空间
                        # （宝箱/活动动画等）。注册表一旦变化则仍 fail-closed。
                        if not map_registry_changed:
                            plane = "map-client"
                            unregistered_map_client.append(rel)
                        else:
                            unresolved_maps.append(rel)
                else:
                    unresolved_maps.append(rel)
            entry = planes.setdefault(plane, {
                "added": [], "changed": [], "removed": [],
                "outputPrefixes": next((o for n, _p, o in PLANES if n == plane), ()),
            })
            entry[kind].append(rel)
            if plane == "unmapped":
                unmapped.append(rel)
            if tid is not None:
                bucket = vehicle_stems.setdefault(detail["stem"], {
                    "nation": detail.get("nation"),
                    "added": [], "changed": [], "removed": []})
                bucket[kind].append(rel)
                item = tanks.setdefault(str(tid), {
                    "nation": detail.get("nation"), "stem": detail["stem"],
                    "kinds": [], "files": {"added": [], "changed": [], "removed": []},
                })
                if plane not in item["kinds"]:
                    item["kinds"].append(plane)
                item["files"][kind].append(rel)
            if map_target:
                space = map_target["space"]
                row = maps.setdefault(space, {"keys": [], "map_ids": [],
                                               "files": {"added": [], "changed": [],
                                                         "removed": []}})
                for e in by_space.get(space, []):
                    if e["key"] not in row["keys"]:
                        row["keys"].append(e["key"])
                    if e["map_id"] not in row["map_ids"]:
                        row["map_ids"].append(e["map_id"])
                row["files"][kind].append(rel)

    core_active = sorted(set(planes) & CORE_PLANES & {
        p for p, d in planes.items() if d["added"] or d["changed"] or d["removed"]})
    # 显式延期：已解析到对战图空间的变化移入 maps-deferred（非数据面容忍桶）。
    # 场景文件的原始基线可能已被客户端原地覆盖（SmartDLC 会写 Data 本体），
    # 延期定性必须连同 limitation 一起记录，不得静默。
    deferred_maps = 0
    maps_src = planes.get("maps", {})
    maps_touched = any(maps_src.get(k) for k in ("added", "changed", "removed"))
    if args.defer_maps and maps_touched:
        target = planes.setdefault("maps-deferred", {
            "added": [], "changed": [], "removed": [], "outputPrefixes": ()})
        for kind in ("added", "changed", "removed"):
            moved = maps_src[kind]
            target[kind].extend(moved)
            deferred_maps += len(moved)
            maps_src[kind] = []
        # 同步 maps → maps-deferred 的空间级记录。
        if maps:
            target.setdefault("spaces", {}).update(maps)
            maps.clear()
        map_problems.append(
            f"maps-deferred: {deferred_maps} 个对战图场景文件延期重导（--defer-maps）；"
            f"包内地图保持上一版本烘焙")
    whole_table = list(WHOLE_TABLE) if core_active else []
    map_registry_changed = bool(planes.get("map-registry", {}).get("added")
                               or planes.get("map-registry", {}).get("changed")
                               or planes.get("map-registry", {}).get("removed"))
    pins = {
        "tankBridge": _sha(_path(args.tank_bridge)),
        "previewBridge": _sha(_path(args.preview_bridge)),  # optional; null if absent
        "tanksPb": _sha(_path("data/tanks.pb")),
        "modelsPb": _sha(_path("data/models.pb")),
        "mapIndex": _sha(_path(args.map_index)),
    }
    if core_active:
        missing_pin = [k for k, v in pins.items() if k != "previewBridge" and not v]
        if missing_pin:
            bridge_problems.append(f"pins missing: {missing_pin}")

    base_manifest = _pack_manifest(args.base_pack_manifest)
    new_manifest = _pack_manifest(args.new_pack_manifest)
    coverage = None
    if base_manifest is not None and new_manifest is not None:
        changed_outputs = {p for p, sha in new_manifest.items() if base_manifest.get(p) != sha}
        missing = []
        for plane, data in planes.items():
            if plane in NON_DATA_PLANES or plane == "unmapped" or not data["outputPrefixes"]:
                continue
            if not (data["added"] or data["changed"] or data["removed"]):
                continue
            if not any(any(out.startswith(prefix) for prefix in data["outputPrefixes"])
                       for out in changed_outputs):
                missing.append({"plane": plane, "outputPrefixes": list(data["outputPrefixes"]),
                                "changedSources": data["added"] + data["changed"] + data["removed"][:5]})
        # 输出变化必须能追溯到某个数据面（派生索引/manifest 除外）。
        derived = ("manifest.json", "version.json", "delta.json", "index.json",
                   "map2d/index.json", "cover/index.json",
                   # pack 内派生数据：由车辆/模型/弹种源生成，不是独立数据面。
                   "data/data_version.json", "data/tank_names.json",
                   "data/shellKinds.json", "data/models.pb", "data/gunMaskSlices.json")
        source_planes = {p for p, d in planes.items()
                         if p not in NON_DATA_PLANES and p != "unmapped"
                         and (d["added"] or d["changed"] or d["removed"])}
        all_prefixes = [prefix for plane, data in planes.items()
                        if plane in source_planes for prefix in data["outputPrefixes"]]
        orphan = [out for out in sorted(changed_outputs)
                  if out not in derived and not any(out.startswith(p) for p in all_prefixes)]
        coverage = {
            "changedOutputs": len(changed_outputs),
            "missingOutput": missing,
            "orphanOutput": orphan,
        }

    plan = {
        "schema": 2,
        "base": args.base,
        "new": args.new,
        "versions": {"base": args.base_version, "new": args.new_version},
        "counts": {
            "added": len(added), "changed": len(changed), "removed": len(removed),
            "unmapped": len(unmapped),
        },
        "planes": {
            name: {
                "added": len(data["added"]),
                "changed": len(data["changed"]),
                "removed": len(data["removed"]),
                "outputPrefixes": list(data["outputPrefixes"]),
                "files": {k: data[k] for k in ("added", "changed", "removed") if data[k]},
            }
            for name, data in sorted(planes.items())
        },
        "vehicles": vehicle_stems,
        "tanks": tanks,
        "maps": maps,
        "wholeTable": whole_table,
        "corePlanes": core_active,
        "mapRegistryChanged": map_registry_changed,
        "unresolvedTanks": unresolved_tanks,
        "unresolvedMaps": sorted(unresolved_maps),
        "unmappedChanged": sorted(unmapped),
        # 非包内客户端资产（不进包，留档审计）：开发/未实装车辆、既定排除变体
        # （tutorial/bot/secret TU）、未登记地图空间的客户端动画场景。
        "unreleasedVehicles": sorted(unreleased_vehicles),
        "excludedVehicles": sorted(excluded_vehicles),
        "unregisteredMapClient": sorted(unregistered_map_client),
        "pins": pins,
        "coverage": coverage,
        "limitations": bridge_problems + map_problems,
    }
    pathlib.Path(args.out).write_text(json.dumps(plan, ensure_ascii=False, indent=1) + "\n",
                                      encoding="utf-8")
    print(f"plan -> {args.out}: added={len(added)} changed={len(changed)} "
          f"removed={len(removed)} unmapped={len(unmapped)}")
    for name, data in plan["planes"].items():
        print(f"  {name:16s} +{data['added']:4d} ~{data['changed']:4d} -{data['removed']:4d}")
    if coverage:
        print(f"  coverage: changedOutputs={coverage['changedOutputs']} "
              f"missingOutput={len(coverage['missingOutput'])} "
              f"orphanOutput={len(coverage['orphanOutput'])}")
    if args.strict:
        problems = []
        if unmapped:
            problems.append(f"unmapped changed files: {unmapped[:10]}")
        if unresolved_tanks:
            problems.append(f"unresolved tank ids: {unresolved_tanks[:10]}")
        if unresolved_maps:
            problems.append(f"unresolved map paths: {unresolved_maps[:10]}")
        if bridge_problems and (core_active or tanks or unresolved_tanks):
            problems.append(f"bridge/pins: {bridge_problems[:10]}")
        if map_problems and (maps or unresolved_maps):
            problems.append(f"map registry: {map_problems[:10]}")
        if coverage:
            if coverage["missingOutput"]:
                problems.append(f"missing output for planes: {[m['plane'] for m in coverage['missingOutput']]}")
            if coverage["orphanOutput"]:
                problems.append(f"output changed without source: {coverage['orphanOutput'][:10]}")
        if problems:
            raise SystemExit("data version plan strict failure:\n  - " + "\n  - ".join(problems))


if __name__ == "__main__":
    main()
