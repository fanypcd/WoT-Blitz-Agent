#!/usr/bin/env python3
"""`tools/version_diff.py` 的独立回归测试（无 pytest 依赖）。

覆盖：
- 配置按 turret_local/gun_local 配对；重复键 fail-closed；
- 仅 shell_global_ids 变化不产生语义变化；
- 装甲板增/删/厚度变化；
- mechanics / stats.clip / skills.effects.lobbyIcon 单侧字段进 schema 桶；
- 研发模块 stem 重命名 + unlock 目标解析后不误报；
- 地图变体按 map_id/space 聚合，不把 variantKey 自指的目录当新增地图；
- destructibles 健康变化 vs 名称重命名分开计数；
- lineage 校验与 build_pair 集成；
- 配置 chip 同时携带可展示字段路径与配置身份，避免 UI 解析含点的炮名。
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import struct
import sys
import tempfile
import threading
import time
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import serve_version_compare as svc  # noqa: E402
import version_diff as vd  # noqa: E402
from asset_release import content_digest, manifest_sha256  # noqa: E402
from serve_version_compare import Comparisons, RequestError  # noqa: E402
from export_research_loadout import Components, export_module_kind  # noqa: E402


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_json(path: pathlib.Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def write_pack(root: pathlib.Path, *, dataset: str, release: str, caches: dict,
               tanks: dict, modules: list | None = None, tree: dict | None = None,
               maps: dict | None = None, destructibles: dict | None = None,
               extra_files: dict | None = None, skills: dict | None = None) -> None:
    root.mkdir(parents=True, exist_ok=True)
    _write_json(root / "version.json", {
        "schema": 1,
        "dataset_id": dataset,
        "label": dataset,
        "game_version": "release/11.21.0",
        "variant": None,
        "release": release,
        "content_digest": "sha256:" + "0" * 64,
        "manifest_sha256": "0" * 64,
        "tank_count": len(caches),
    })
    _write_json(root / "manifest.json", {
        "version": 1,
        "generated": "2026-01-01T00:00:00+00:00",
        "upstream_commit": "a" * 40,
        "worktree_dirty": False,
        "files": [],
    })
    _write_json(root / "data" / "tank_cache.json", caches)
    for tank_id, tank in tanks.items():
        _write_json(root / "tank" / f"{tank_id}.json", tank)
    if modules is not None:
        _write_json(root / "research" / "modules" / "ussr.json", {
            "meta": {"nation": "ussr", "count": len(modules)},
            "tanks": {module.get("name") or module.get("tankId"): module for module in modules},
        })
    if tree is not None:
        _write_json(root / "research" / "tech_tree" / "ussr.json", tree)
    if skills is not None:
        _write_json(root / "research" / "skills.json", skills)
    if maps is not None:
        _write_json(root / "index.json", {"version": 1, "maps": maps})
    if destructibles is not None:
        _write_json(root / "map" / "rudniki" / "destructibles.json", destructibles)
    for rel, data in (extra_files or {}).items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode("utf-8"))


def base_cache(tank_id: str = "1") -> dict:
    return {
        tank_id: {
            "name": "T-34", "tier": 5, "type": "mediumTank", "nation": "ussr",
            "is_premium": False, "is_collector": False,
            "armor": {"turret_front": 60, "turret_sides": 60, "turret_rear": 55,
                      "hull_front": 50, "hull_sides": 50, "hull_rear": 45},
            "hp": 680, "speed_forward": 48, "speed_reverse": 18,
            "hull_traverse": 46.0, "view_range": 240.0, "turret_traverse_speed": 49.0,
            "gun_depression": 8.0, "gun_elevation": 26.0,
            "shells": [
                {"shell_type": "ap", "penetration": 125, "damage": 160},
                {"shell_type": "he", "penetration": 39, "damage": 200},
            ],
        }
    }


def base_tank(config: dict | None = None, armor_model: dict | None = None) -> dict:
    cfg = {
        "id": 0, "turret_name": "", "turret_local": 0, "gun_local": 0,
        "label": "76 mm L-11", "caliber": 76, "reload_time": 8.3,
        "aim_time": 2.5, "dispersion": 0.47, "dpm": 1012.0,
        "standard_damage": 160.0, "pitch_limits": {"min": -8.0, "max": 26.0},
        "shells": [
            {"type": "ap", "penetration": 125, "damage": 160},
            {"type": "he", "penetration": 39, "damage": 200},
        ],
        "engines": [{"name": "V-2", "power": 400.0, "fire_chance": 0.15}],
    }
    if config:
        cfg.update(config)
    return {
        "tank_id": 1, "name": "T-34", "tier": 5, "type": "mediumTank", "nation": "ussr",
        "hp": 680, "speed_forward": 48, "speed_reverse": 18, "hull_traverse": 46.0,
        "view_range": 240.0, "gun_depression": 8.0, "gun_elevation": 26.0,
        "armor": {"hull": {"front": 50, "sides": 50, "rear": 45},
                  "turret": {"front": 60, "sides": 60, "rear": 55}},
        "armor_model": armor_model or {
            "hull": {"plates": {"1": 50.0, "3": 50.0}, "primary": {"front": "armor_1", "sides": "armor_3"}, "spaced": []},
            "turret": {"plates": {"1": 60.0}, "primary": {"front": "armor_1"}, "spaced": []},
            "gun": {"plates": {"1": 52.0}, "primary": {"front": "armor_1"}, "spaced": ["1"]},
            "chassis": {"left_track": 20.0, "right_track": 20.0},
        },
        "configs": [cfg],
    }


def base_modules() -> list:
    return [{
        "tankId": 1, "name": "T-34", "tier": 5,
        "chassis": [{"stem": "T-34_mod_1941", "name_en": "T-34 mod. 1941", "level": 4, "price": 0,
                     "stats": {"rotationSpeed": 43.0}, "unlocks": []}],
        "turrets": [{
            "stem": "T-34_mod_1940", "name_en": "T-34 mod. 1940", "level": 4, "price": 0,
            "stats": {"rotationSpeed": 40.0},
            "guns": [{"stem": "_76mm_L-11", "name_en": "76 mm L-11", "level": 4, "price": 0,
                      "stats": {"reloadTime": 8.3}, "unlocks": []}],
            "unlocks": [],
        }],
        "engines": [{
            "stem": "V-2", "name_en": "V-2", "level": 1, "price": 0,
            "stats": {"power": 400.0},
            "unlocks": [{"kind": "engine", "stem": "V-2", "cost": {"xp": 100}}],
        }],
    }]


def base_tree() -> dict:
    return {
        "meta": {"gameVersion": "x"},
        "nodes": [{"stem": "T-34", "tankId": 1, "tier": 5, "price": 0, "tags": [], "x": 1, "y": 1}],
        "pending": [],
        "edges": [],
    }


def test_config_pairing_by_local_id() -> None:
    old = base_tank()["configs"][0]
    new = dict(old, reload_time=9.0)
    result = vd.diff_configs([old], [new])
    assert not result["unpairedOld"] and not result["unpairedNew"]
    assert any(change["path"] == "reload_time" for change in result["configs"][0]["changes"])


def test_config_duplicate_is_unpaired() -> None:
    old = base_tank()["configs"][0]
    result = vd.diff_configs([old, dict(old)], [old])
    assert result["unpairedOld"], "重复 localId 必须进 unpaired，不能按下标配对"
    assert not result["changed"] and not result["added"] and not result["removed"]
    old_tank = {**base_tank(), "configs": [old, dict(old)]}
    detail = vd.diff_tank("1", base_cache()["1"], base_cache()["1"], old_tank, base_tank(),
                          {}, {}, None, None, {}, {})
    assert detail["_schemaOnly"] and detail["unresolved"][0].startswith("configs.unpairedOld:")


def test_shell_global_ids_only_is_ignored() -> None:
    old = base_tank()["configs"][0]
    new = dict(old, shell_global_ids=[999, 1000])
    result = vd.diff_configs([old], [new])
    assert not result["changed"]
    assert not result["configs"][0]["changes"]


def test_armor_plate_changes() -> None:
    old_model = base_tank()["armor_model"]
    new_model = json.loads(json.dumps(old_model))
    new_model["hull"]["plates"]["3"] = 72.0
    new_model["hull"]["plates"]["2"] = 60.0
    result = vd.diff_armor_model(old_model, new_model)
    assert any(item["plate"] == "3" and item["old"] == 50.0 and item["new"] == 72.0 for item in result["plates"])
    assert any(item["plate"] == "2" for item in result["addedPlates"])
    assert result["changed"]


def test_mechanics_is_schema_only() -> None:
    cache = base_cache()["1"]
    old_tank = base_tank()
    new_tank = dict(old_tank, mechanics=[{"name": "LTCamo"}])
    detail = vd.diff_tank("1", cache, cache, old_tank, new_tank, {}, {}, None, None, {}, {})
    assert detail is not None and detail.get("_schemaOnly")
    assert detail["schema"]["added"].get("mechanics") == 1


def test_research_clip_is_schema_only() -> None:
    old = base_modules()[0]
    new = json.loads(json.dumps(old))
    new["turrets"][0]["guns"][0]["stats"]["clip"] = {"count": 4, "rate": 10.0}
    result = vd.diff_research(old, new, {}, {})
    assert not result["changed"]
    assert result["schema"]["added"].get("stats.clip") == 1


def test_research_stem_rename_and_unlock_resolution() -> None:
    old = base_modules()[0]
    new = json.loads(json.dumps(old))
    new["engines"][0]["stem"] = "V-2_3"
    new["engines"][0]["unlocks"][0]["stem"] = "V-2_3"
    result = vd.diff_research(old, new, {}, {})
    assert not result["changed"], "stem 重命名但显示名/目标不变，不应算变化"
    assert not result["unresolved"]


def test_items_lobby_icon_is_schema_only() -> None:
    old = {"meta": {"gameVersion": "a"}, "items": {"lucky_shot": {"effects": {"chance": 0.01}}}}
    new = {"meta": {"gameVersion": "b"}, "items": {"lucky_shot": {"effects": {"chance": 0.01,
           "lobbyIcon": "~res:/x"}}}}
    result = vd.diff_doc(old, new)
    assert not result["changed"]
    assert result["schema"]["added"].get("effects.lobbyIcon") == 1


def test_map_variant_self_key_is_not_new_map() -> None:
    original = vd.repo_map_spaces
    vd.repo_map_spaces = lambda: {6: "06_rudniki_rd", 60: "06_rudniki_rd"}
    try:
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            old = root / "old"
            new = root / "new"
            maps_old = {"6": {"key": "rudniki", "display": "Mines", "variantKey": "rudniki"}}
            maps_new = {
                "6": {"key": "rudniki", "display": "Mines", "variantKey": "rudniki"},
                "60": {"key": "rudniki_01", "display": "Mines - Hill", "variantKey": "rudniki_01", "variant": "rd1"},
            }
            write_pack(old, dataset="a", release="a-r1", caches=base_cache(), tanks={"1": base_tank()},
                       maps=maps_old, destructibles={"instances": []},
                       extra_files={"map/rudniki/scenery.glb": b"old"})
            write_pack(new, dataset="b", release="b-r1", caches=base_cache(), tanks={"1": base_tank()},
                       maps=maps_new,
                       destructibles={"instances": [{"id": 1, "name": "CollisionVolume",
                                                     "collision": {"health": 150, "collision_type": 10},
                                                     "type": {"health": 150}, "pos": [0, 0, 0]}]},
                       extra_files={"map/rudniki/scenery.glb": b"new"})
            # 旧侧 destructibles 也写入
            _write_json(old / "map" / "rudniki" / "destructibles.json",
                        {"instances": [{"id": 1, "name": "old", "collision": {"health": 5},
                                        "type": {"health": 5}, "pos": [0, 0, 0]}]})
            result = vd.diff_maps(old, new, {}, {})
            assert result["added"] == []
            assert len(result["variantAdded"]) == 1
            assert len(result["maps"]) == 1
            assert result["maps"][0]["key"] == "rudniki"
            assert result["maps"][0]["counts"]["destructibleHealthChanged"] == 2
    finally:
        vd.repo_map_spaces = original


def test_destructibles_health_vs_rename() -> None:
    old = {"instances": [{"id": 1, "name": "old", "collision": {"health": 5, "collision_type": 3},
                          "type": {"health": 5, "file": "a"}, "pos": [0, 0, 0]}]}
    new = {"instances": [{"id": 1, "name": "CollisionVolume", "collision": {"health": 150, "collision_type": 10},
                          "type": {"health": 150, "file": "a"}, "pos": [0, 0, 0]}]}
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        _write_json(root / "old.json", old)
        _write_json(root / "new.json", new)
        result = vd.diff_destructibles(root / "old.json", root / "new.json")
        assert result["healthChanged"] == 2
        assert result["collisionTypeChanged"] == 1
        assert result["renamed"] == 1


def test_lineage_validation() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = pathlib.Path(tmp) / "lineage.json"
        _write_json(path, {"schema": 1, "lineage": [
            {"dataset": "a"}, {"dataset": "b", "predecessor": "a"}, {"dataset": "c", "predecessor": "a"},
        ]})
        try:
            vd.load_lineage(path)
        except vd.DiffError:
            pass
        else:
            raise AssertionError("坏 lineage 必须失败")


def test_build_pair_added_and_changed() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        old = root / "old"
        new = root / "new"
        out = root / "out"
        cache_old = base_cache()
        cache_new = base_cache()
        cache_new["1"] = dict(cache_new["1"], hp=700)
        cache_new["2"] = dict(cache_new["1"], name="T-34-85", is_premium=True, is_collector=False)
        tank_new = base_tank()
        tank_new["hp"] = 700
        tank2 = base_tank()
        tank2.update({"tank_id": 2, "name": "T-34-85", "hp": 700})
        modules_new = base_modules() + [{
            **base_modules()[0], "tankId": 2, "name": "T-34-85",
        }]
        write_pack(old, dataset="a", release="a-r1", caches=cache_old, tanks={"1": base_tank()},
                   modules=base_modules(), tree=base_tree(), maps={})
        write_pack(new, dataset="b", release="b-r1", caches=cache_new, tanks={"1": tank_new, "2": tank2},
                   modules=modules_new, tree=base_tree(), maps={})
        entry = vd.build_pair(old, new, out)
        assert entry["counts"]["tanks"]["added"] == 1
        assert entry["counts"]["tanks"]["changed"] == 1
        summary_path = out / entry["path"] / "summary.json"
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        assert any(item["status"] == "added" and item["id"] == 2 for item in summary["tanks"])
        added = next(item for item in summary["tanks"] if item["status"] == "added")
        changed = next(item for item in summary["tanks"] if item["status"] == "changed")
        assert added["premium"] is True and added["collector"] is False
        assert changed["premium"] is False and changed["collector"] is False
        assert any(change["path"] == "hp" for item in summary["tanks"]
                   if item["status"] == "changed" for change in item["chips"])


def test_build_pair_preserves_config_only_change() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        old = root / "old"
        new = root / "new"
        out = root / "out"
        write_pack(old, dataset="a", release="a-r1", caches=base_cache(),
                   tanks={"1": base_tank()}, modules=base_modules(), tree=base_tree(), maps={})
        write_pack(new, dataset="b", release="b-r1", caches=base_cache(),
                   tanks={"1": base_tank({"reload_time": 9.0})}, modules=base_modules(),
                   tree=base_tree(), maps={})
        entry = vd.build_pair(old, new, out, strict=True)
        assert entry["counts"]["tanks"]["changed"] == 1
        assert entry["counts"]["tanks"]["configChanged"] == 1
        summary = vd.load_json(out / entry["path"] / "summary.json")
        row, = summary["tanks"]
        assert row["categories"] == ["firepower"]
        chip, = row["chips"]
        assert (chip["changePath"], chip["old"], chip["new"]) == ("reload_time", 8.3, 9.0)
        detail = vd.load_json(out / entry["path"] / row["detail"])
        change, = detail["configs"]["configs"][0]["changes"]
        assert change == {"path": "reload_time", "category": "firepower", "old": 8.3, "new": 9.0}


def test_live_comparison_binds_ordered_dataset_manifests() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        datasets = root / "datasets"
        entries = []
        for dataset, hp in (("a", 680), ("b", 700)):
            pack = datasets / dataset
            cache = base_cache()
            cache["1"]["hp"] = hp
            write_pack(pack, dataset=dataset, release=f"{dataset}-r1", caches=cache,
                       tanks={"1": base_tank()}, maps={})
            manifest = vd.load_json(pack / "manifest.json")
            version = vd.load_json(pack / "version.json")
            version.update(status="active", generated=manifest["generated"],
                           manifest_sha256=manifest_sha256(pack), content_digest=content_digest(pack, manifest))
            if dataset == "b":
                version["variant"] = "test"
            _write_json(pack / "version.json", version)
            entries.append({"id": dataset, **version})
        _write_json(root / "versions.json", {"schema": 1, "datasets": entries})
        live = Comparisons(datasets, warm_reverse=False)
        forward = live.compare("a", "a-r1", "b", "b-r1")
        reverse = live.compare("b", "b-r1", "a", "a-r1")
        assert live.compare("a", "a-r1", "b", "b-r1") is forward
        assert forward["summary.json"]["pair"]["to"]["variant"] == "test"
        for result, before, after in ((forward, 680, 700), (reverse, 700, 680)):
            assert result["tanks/1.json"]["changes"][0]["old"] == before
            assert result["tanks/1.json"]["changes"][0]["new"] == after
        try:
            live.compare("a", "a-r0", "b", "b-r1")
        except RequestError as error:
            assert error.status == 409
        else:
            raise AssertionError("a stale catalog release must not be compared")
        _write_json(datasets / "a" / "manifest.json", {"version": 1, "files": []})
        try:
            Comparisons(datasets).compare("a", "a-r1", "b", "b-r1")
        except RequestError as error:
            assert error.status == 409
        else:
            raise AssertionError("an altered manifest must not be compared")


def test_live_comparison_keeps_full_pair_matrix_cached() -> None:
    # 冷计算一次要 4-15s；结果缓存必须装下全部有序配对（4 个 dataset 即 12 条），
    # 被挤出的配对会整段重算，页面表现为"切一次方向等好几秒"。
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        datasets = root / "datasets"
        entries = []
        for dataset in ("a", "b", "c", "d"):
            pack = datasets / dataset
            cache = base_cache()
            cache["1"]["hp"] = 680 + ord(dataset)
            write_pack(pack, dataset=dataset, release=f"{dataset}-r1", caches=cache,
                       tanks={"1": base_tank()}, maps={})
            manifest = vd.load_json(pack / "manifest.json")
            version = vd.load_json(pack / "version.json")
            version.update(status="active", generated=manifest["generated"],
                           manifest_sha256=manifest_sha256(pack), content_digest=content_digest(pack, manifest))
            _write_json(pack / "version.json", version)
            entries.append({"id": dataset, **version})
        _write_json(root / "versions.json", {"schema": 1, "datasets": entries})
        live = Comparisons(datasets, warm_reverse=False)
        pairs = [(f, t) for f in ("a", "b", "c", "d") for t in ("a", "b", "c", "d") if f != t]
        assert len(pairs) == 12
        first = {pair: live.compare(pair[0], f"{pair[0]}-r1", pair[1], f"{pair[1]}-r1") for pair in pairs}
        for pair in pairs:
            assert live.compare(pair[0], f"{pair[0]}-r1", pair[1], f"{pair[1]}-r1") is first[pair]


def test_live_comparison_rejects_when_inflight_cap_is_saturated() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        datasets = root / "datasets"
        entries = []
        for dataset in ("a", "b", "c"):
            pack = datasets / dataset
            write_pack(pack, dataset=dataset, release=f"{dataset}-r1", caches=base_cache(),
                       tanks={"1": base_tank()}, maps={})
            manifest = vd.load_json(pack / "manifest.json")
            version = vd.load_json(pack / "version.json")
            version.update(status="active", generated=manifest["generated"],
                           manifest_sha256=manifest_sha256(pack), content_digest=content_digest(pack, manifest))
            _write_json(pack / "version.json", version)
            entries.append({"id": dataset, **version})
        _write_json(root / "versions.json", {"schema": 1, "datasets": entries})
        live = Comparisons(datasets, max_inflight=2, warm_reverse=False)
        release = threading.Event()
        real_compare_pair = svc.compare_pair

        def slow_compare_pair(base, target, **kwargs):
            if not release.wait(timeout=10):
                raise AssertionError("compute stub was not released")
            return real_compare_pair(base, target, **kwargs)

        svc.compare_pair = slow_compare_pair
        try:
            failures: list[RequestError] = []

            def run(pair: tuple[str, str]) -> None:
                try:
                    live.compare(pair[0], f"{pair[0]}-r1", pair[1], f"{pair[1]}-r1")
                except RequestError as error:
                    failures.append(error)

            busy_pair = ("a", "b")
            blocked = [("a", "c"), ("b", "c")]
            workers = [threading.Thread(target=run, args=(pair,)) for pair in blocked]
            for worker in workers:
                worker.start()
            deadline = time.monotonic() + 5
            while len(live.inflight) < len(blocked) and time.monotonic() < deadline:
                time.sleep(0.01)
            assert len(live.inflight) == len(blocked), live.inflight.keys()
            run(busy_pair)
            assert [error.status for error in failures] == [503], failures
            release.set()
            for worker in workers:
                worker.join(timeout=15)
                assert not worker.is_alive()
            assert len(live.results) == len(blocked)
        finally:
            svc.compare_pair = real_compare_pair
            release.set()


def test_live_comparison_warms_reverse_pair_for_swap() -> None:
    # 正向算完的瞬间后台预热反向（同一条真实计算路径）：
    # 用户切换方向时必须直接命中缓存，而不是再等一次 4-15s 的冷计算。
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        datasets = root / "datasets"
        entries = []
        for dataset, hp in (("a", 680), ("b", 700)):
            pack = datasets / dataset
            cache = base_cache()
            cache["1"]["hp"] = hp
            write_pack(pack, dataset=dataset, release=f"{dataset}-r1", caches=cache,
                       tanks={"1": base_tank()}, maps={})
            manifest = vd.load_json(pack / "manifest.json")
            version = vd.load_json(pack / "version.json")
            version.update(status="active", generated=manifest["generated"],
                           manifest_sha256=manifest_sha256(pack), content_digest=content_digest(pack, manifest))
            _write_json(pack / "version.json", version)
            entries.append({"id": dataset, **version})
        _write_json(root / "versions.json", {"schema": 1, "datasets": entries})
        live = Comparisons(datasets)
        real_compare_pair = svc.compare_pair
        calls: list[tuple[str, str]] = []
        call_lock = threading.Lock()

        def counting_compare_pair(base, target, **kwargs):
            result = real_compare_pair(base, target, **kwargs)
            with call_lock:
                calls.append((pathlib.Path(base).name, pathlib.Path(target).name))
            return result

        svc.compare_pair = counting_compare_pair
        try:
            forward = live.compare("a", "a-r1", "b", "b-r1")
            reverse_key = (("b", "b-r1", manifest_sha256(datasets / "b")),
                           ("a", "a-r1", manifest_sha256(datasets / "a")))
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline and (reverse_key not in live.results or len(calls) < 2):
                time.sleep(0.01)
            assert reverse_key in live.results, "reverse pair was not warmed"
            assert sorted(calls) == [("a", "b"), ("b", "a")], calls
            warmed = live.results[reverse_key]
            reverse = live.compare("b", "b-r1", "a", "a-r1")
            assert reverse is warmed
            assert len(calls) == 2, calls  # 命中预热缓存，不再计算
            assert reverse is not forward
            assert reverse["tanks/1.json"]["changes"][0]["old"] == 700
            assert reverse["tanks/1.json"]["changes"][0]["new"] == 680
            assert forward["tanks/1.json"]["changes"][0]["old"] == 680
        finally:
            svc.compare_pair = real_compare_pair


def test_lazy_maps_defers_deep_detail_to_map_detail():
    # 懒加载：summary 只按 manifest 哈希标注"哪张图变了"（毫秒级），
    # GLB/grass/destructibles 深比对推迟到 map_detail；两条路径的详情逐字段一致。
    def scenery_glb(count, extra_names=()):
        nodes = [{"name": f"tree_{i}.sc2", "mesh": i} for i in range(count)]
        nodes += [{"name": name, "mesh": len(nodes) + i} for i, name in enumerate(extra_names)]
        doc = {
            "asset": {"version": "2.0"},
            "scene": 0,
            "scenes": [{"nodes": list(range(len(nodes)))}],
            "nodes": nodes,
            "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]} for _ in nodes],
            "accessors": [{"componentType": 5126, "count": 3, "type": "VEC3",
                           "min": [0, 0, 0], "max": [0, 0, 0]}],
            "buffers": [{"byteLength": 36}],
            "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 36}],
        }
        # GLB 布局：magic/version/total → chunk length/type("JSON")/data
        payload = json.dumps(doc, separators=(",", ":")).encode("utf-8")
        header = (b"glTF" + struct.pack("<II", 2, 20 + len(payload))
                  + struct.pack("<I", len(payload)) + b"JSON")
        return header + payload

    destructibles_old = {"instances": [{"id": 1, "name": "old", "collision": {"health": 5, "collision_type": 3},
                                        "type": {"health": 5, "file": "a"}, "pos": [0, 0, 0]}]}
    destructibles_new = {"instances": [{"id": 1, "name": "old", "collision": {"health": 150, "collision_type": 3},
                                        "type": {"health": 150, "file": "a"}, "pos": [0, 0, 0]}]}
    with tempfile.TemporaryDirectory() as tmp:
        old = pathlib.Path(tmp) / "old"
        new = pathlib.Path(tmp) / "new"
        maps_fixture = {1: {"key": "karelia", "display": "Karelia", "space": "karelia"}}
        write_pack(old, dataset="a", release="a-r1", caches=base_cache(), tanks={"1": base_tank()},
                   maps=maps_fixture,
                   extra_files={"map/karelia/scenery.glb": scenery_glb(3),
                                "map/karelia/grass.bin": bytes(36),
                                "map/karelia/destructibles.json": destructibles_old})
        write_pack(new, dataset="b", release="b-r1", caches=base_cache(), tanks={"1": base_tank()},
                   maps=maps_fixture,
                   extra_files={"map/karelia/scenery.glb": scenery_glb(3, ("bush02.sc2",)),
                                "map/karelia/grass.bin": bytes(48),
                                "map/karelia/destructibles.json": destructibles_new})
        _, full_res = vd.compare_pair(old, new)
        _, lazy_res = vd.compare_pair(old, new, lazy_maps=True)
        full_row = full_res["summary.json"]["maps"][0]
        lazy_row = lazy_res["summary.json"]["maps"][0]
        assert "counts" in full_row and "counts" not in lazy_row
        for key in ("mapId", "key", "display", "displayOld", "variantIds", "categories", "detail"):
            assert lazy_row[key] == full_row[key], key
        assert "maps/1.json" in full_res and "maps/1.json" not in lazy_res
        detail_lazy = vd.map_detail(old, new, vd.load_json(old / "manifest.json"),
                                    vd.load_json(new / "manifest.json"), 1)
        assert detail_lazy == full_res["maps/1.json"]
        assert detail_lazy["scenery"]["added"] == {"bush02.sc2": 1}
        assert detail_lazy["grass"] == {"old": 3, "new": 4}
        assert detail_lazy["destructibles"]["healthChanged"] == 2  # collision.health + type.health
        assert detail_lazy["destructibles"]["collisionTypeChanged"] == 0
        try:
            vd.map_detail(old, new, vd.load_json(old / "manifest.json"),
                          vd.load_json(new / "manifest.json"), 99)
        except vd.MapNotInPair:
            pass
        else:
            raise AssertionError("a map absent from both datasets must fail closed")


def test_live_comparison_serves_map_detail_on_demand():
    # 服务默认懒加载：summary 不含地图详情资源；maps/<id>.json 按需计算并缓存；
    # 不在配对里的地图 fail-closed 404。
    def scenery_glb(count, extra_names=()):
        nodes = [{"name": f"tree_{i}.sc2", "mesh": i} for i in range(count)]
        nodes += [{"name": name, "mesh": len(nodes) + i} for i, name in enumerate(extra_names)]
        doc = {
            "asset": {"version": "2.0"},
            "scene": 0,
            "scenes": [{"nodes": list(range(len(nodes)))}],
            "nodes": nodes,
            "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]} for _ in nodes],
            "accessors": [{"componentType": 5126, "count": 3, "type": "VEC3",
                           "min": [0, 0, 0], "max": [0, 0, 0]}],
            "buffers": [{"byteLength": 36}],
            "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 36}],
        }
        payload = json.dumps(doc, separators=(",", ":")).encode("utf-8")
        header = (b"glTF" + struct.pack("<II", 2, 20 + len(payload))
                  + struct.pack("<I", len(payload)) + b"JSON")
        return header + payload

    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        datasets = root / "datasets"
        entries = []
        maps_fixture = {1: {"key": "karelia", "display": "Karelia", "space": "karelia"}}
        for dataset, scenery in (("a", scenery_glb(3)), ("b", scenery_glb(3, ("bush02.sc2",)))):
            pack = datasets / dataset
            write_pack(pack, dataset=dataset, release=f"{dataset}-r1", caches=base_cache(),
                       tanks={"1": base_tank()}, maps=maps_fixture,
                       extra_files={"map/karelia/scenery.glb": scenery})
            manifest = vd.load_json(pack / "manifest.json")
            version = vd.load_json(pack / "version.json")
            version.update(status="active", generated=manifest["generated"],
                           manifest_sha256=manifest_sha256(pack), content_digest=content_digest(pack, manifest))
            _write_json(pack / "version.json", version)
            entries.append({"id": dataset, **version})
        _write_json(root / "versions.json", {"schema": 1, "datasets": entries})
        live = Comparisons(datasets)
        resources = live.compare("a", "a-r1", "b", "b-r1")
        assert "maps/1.json" not in resources
        detail = live.map_resource("a", "a-r1", "b", "b-r1", 1)
        assert detail["scenery"]["added"] == {"bush02.sc2": 1}
        assert live.map_resource("a", "a-r1", "b", "b-r1", 1) is detail
        try:
            live.map_resource("a", "a-r1", "b", "b-r1", 2)
        except RequestError as error:
            assert error.status == 404
        else:
            raise AssertionError("a map absent from both datasets must 404")


def test_build_pair_compares_each_vehicle_loadout() -> None:
    def item(stem, **fields):
        return {"stem": stem, "mode": "common", "name_en": stem, **fields}

    target_rule = {"ids": ["ussr:T-34"], "tiers": {"min": 4, "max": 5}, "nations": ["ussr"]}
    old_consumables = {"items": [item("unchanged"), item("clipExcluded", filter={"exclude": [{"extendedTags": ["clip"]}]})]}
    new_consumables = {"items": [
        item("unchanged", name_en="renamed"),
        item("clipExcluded", filter={"exclude": [{"extendedTags": ["clip"]}]}),
        item("targeted", filter={"include": [target_rule]}),
        item("excluded", filter={"include": [target_rule], "exclude": [{"ids": ["1"]}]}),
        item("ability", isAbility=True), item("specialMode", mode="madgames"),
    ]}
    entry = {**base_modules()[0], "consumableSlots": 3, "provisionSlots": 3}
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        cases = (
            ("old", old_consumables, [item("food")], ["rammer"], {}),
            ("new", new_consumables, [], ["rammer", "optics"], {"is_burst": True}),
        )
        for side, consumables, provisions, devices, config in cases:
            cache = base_cache()
            cache.update(base_cache("2"))
            doc = {"devices": [item(stem) for stem in devices],
                   "presets": {"defaultPreset": [{"left": stem} for stem in devices]}}
            write_pack(root / side, dataset=side, release=side, caches=cache,
                       tanks={"1": base_tank(config), "2": base_tank()},
                       modules=[entry, {**entry, "tankId": 2, "name": "Other"}],
                       maps={},
                       extra_files={"research/consumables.json": consumables,
                                    "research/provisions.json": {"items": provisions}, "research/devices.json": doc})
        out = root / "out"
        pair = vd.build_pair(root / "old", root / "new", out, strict=True)
        summary = vd.load_json(out / pair["path"] / "summary.json")
        assert pair["counts"]["tanks"]["changed"] == 2
        assert all("loadout" in row["categories"] for row in summary["tanks"])
        for row in summary["tanks"]:
            detail = vd.load_json(out / pair["path"] / row["detail"])
            loadout = {change["path"]: change for change in detail["changes"] if change["category"] == "loadout"}
            expected = {"loadout.devices.optics", "loadout.provisions.food"}
            if row["id"] == 1:
                expected.update({"loadout.consumables.targeted", "loadout.consumables.clipExcluded"})
                assert loadout["loadout.consumables.targeted"]["new"]["stem"] == "targeted"
                assert loadout["loadout.consumables.clipExcluded"]["new"] is None
            assert loadout.keys() == expected
            assert loadout["loadout.provisions.food"]["old"]["stem"] == "food"


def test_item_details_preserve_values_and_name_filter_membership() -> None:
    def item(ids, power):
        return {"id": 29, "stem": "reload", "icon": "reload", "name_en": "Reload boost",
                "filter": {"include": [{"ids": ids, "nations": ["france"]}]}, "script": {"power": power}}

    old = {"consumables": {"items": [item(["france:A", "france:B"], 10)]}}
    new = {"consumables": {"items": [item(["france:B", "france:C"], 12)]}}
    _, details = vd.diff_items(old, new, {"france:A": "A"}, {"france:C": "C"})
    rule, power = details["consumables"]
    assert rule["field"] == "filter.include" and rule["item"]["icon"] == "reload"
    assert rule["vehicles"] == {"removed": [{"id": "france:A", "name": "A"}],
                                "added": [{"id": "france:C", "name": "C"}]}
    assert (power["field"], power["old"], power["new"]) == ("script.power", 10, 12)
    new["consumables"]["items"][0]["filter"]["include"][0]["nations"] = ["uk"]
    _, details = vd.diff_items(old, new, {}, {})
    rule = details["consumables"][0]
    assert "vehicles" not in rule and rule["new"][0]["nations"] == ["uk"]


def test_voiceover_tag_is_not_a_research_change() -> None:
    assert not vd.diff_research({"tags": ["collectible"]}, {"tags": ["no_voiceover", "collectible"]}, {}, {})["changed"]
    changes = vd.diff_research({"tags": []}, {"tags": ["no_voiceover", "collectible"]}, {}, {})["changes"]
    assert len(changes) == 1 and changes[0]["new"] == ["collectible"]


def test_flat_cache_armor_reaches_tank_summary() -> None:
    old = base_cache()["1"]
    new = {**old, "armor": {**old["armor"], "hull_sides": 65}}
    detail = vd.diff_tank("1", old, new, None, None, {}, {}, None, None, {}, {})
    assert detail["categories"] == ["armor"]
    assert detail["chips"] == [{"path": "armor.hull.sides", "old": 50, "new": 65}]


def test_gun_health_exports_and_reaches_tank_summary() -> None:
    root = ET.fromstring("<tank><turrets0><turret><guns><gun>shared</gun></guns></turret></turrets0></tank>")
    with tempfile.TemporaryDirectory() as tmp:
        components = Components(pathlib.Path(tmp))
        components.shared["guns"]["gun"] = ET.fromstring("<gun><maxHealth>700</maxHealth></gun>")
        old = {"turrets": export_module_kind(root, "turrets", components, {}, {}, "other")}
        inline = root.find("./turrets0/turret/guns/gun")
        ET.SubElement(inline, "maxHealth").text = "100000"
        ET.SubElement(inline, "maxHealth").text = "999999"
        new = {"turrets": export_module_kind(root, "turrets", components, {}, {}, "other")}

    cache = base_cache()["1"]
    detail = vd.diff_tank("1", cache, cache, None, None, {}, {}, old, new, {}, {})
    change, = detail["changes"]
    assert change["path"].startswith("research.gun:") and change["path"].endswith(".stats.maxHealth")
    assert (change["old"], change["new"], change["category"]) == (700, 999999, "survivability")
    assert "survivability" in detail["categories"]
    assert not detail["research"]["changes"]
    assert detail["chips"] == [{"path": change["path"], "old": 700, "new": 999999}]

    old["turrets"][0]["guns"][0]["stats"].pop("maxHealth")
    legacy = vd.diff_research(old, new, {}, {})
    assert legacy["changed"]
    assert legacy["schema"]["added"] == {}
    health, = legacy["tankChanges"]
    assert health["path"].startswith("research.gun:") and health["path"].endswith(".stats.maxHealth")
    assert (health["old"], health["new"], health["category"]) == (None, 999999, "survivability")


def test_config_chip_carries_structured_path_and_identity():
    configs = {
        "configs": [{
            "key": {"turret": "", "gun": "7,5 cm Kw.K. L/100"},
            "changes": [{
                "path": "shells.ap.penetration",
                "old": 200, "new": 210,
            }],
        }],
    }
    chips = vd.tank_chips([], None, configs)
    assert len(chips) == 1
    chip = chips[0]
    assert chip["path"].startswith("configs.|7,5 cm Kw.K. L/100.")
    assert chip["changePath"] == "shells.ap.penetration"
    assert chip["config"] == {"turret": "", "gun": "7,5 cm Kw.K. L/100"}


def test_map_scenery_instance_counts():
    # 场景物件计数 = GLB 带 mesh 节点数（导出器契约），按名字多重集算增删。
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        old = root / "old"
        new = root / "new"
        out = root / "out"

        def scenery_glb(count, extra_names=()):
            nodes = [{"name": f"tree_{i}.sc2", "mesh": i} for i in range(count)]
            nodes += [{"name": name, "mesh": len(nodes) + i} for i, name in enumerate(extra_names)]
            doc = {
                "asset": {"version": "2.0"},
                "scene": 0,
                "scenes": [{"nodes": list(range(len(nodes)))}],
                "nodes": nodes,
                "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]} for _ in nodes],
                "accessors": [{"componentType": 5126, "count": 3, "type": "VEC3",
                               "min": [0, 0, 0], "max": [0, 0, 0]}],
                "buffers": [{"byteLength": 36}],
                "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 36}],
            }
            # GLB 布局：magic/version/total → chunk length/type("JSON")/data
            payload = json.dumps(doc, separators=(",", ":")).encode("utf-8")
            header = (b"glTF" + struct.pack("<II", 2, 20 + len(payload))
                      + struct.pack("<I", len(payload)) + b"JSON")
            return header + payload

        maps_fixture = {1: {"key": "karelia", "display": "Karelia", "space": "karelia"}}
        write_pack(old, dataset="a", release="a-r1", caches=base_cache(),
                   tanks={"1": base_tank()}, modules=base_modules(), tree=base_tree(), maps=maps_fixture,
                   extra_files={"map/karelia/scenery.glb": scenery_glb(3),
                                "map/karelia/grass.bin": bytes(36)})
        write_pack(new, dataset="b", release="b-r1", caches=base_cache(),
                   tanks={"1": base_tank()}, modules=base_modules(), tree=base_tree(), maps=maps_fixture,
                   extra_files={"map/karelia/scenery.glb": scenery_glb(3, ("bush02.sc2",)),
                                "map/karelia/grass.bin": bytes(48)})
        entry = vd.build_pair(old, new, out)
        summary = json.loads((out / entry["path"] / "summary.json").read_text(encoding="utf-8"))
        row = next(item for item in summary["maps"] if item["key"] == "karelia")
        assert row["counts"]["sceneryOld"] == 3
        assert row["counts"]["sceneryNew"] == 4
        assert row["counts"]["sceneryAdded"] == 1
        assert row["counts"]["sceneryRemoved"] == 0
        assert row["counts"]["grassOld"] == 3
        assert row["counts"]["grassNew"] == 4
        detail = json.loads((out / entry["path"] / "maps" / "1.json").read_text(encoding="utf-8"))
        assert detail["scenery"]["added"] == {"bush02.sc2": 1}


def test_config_added_produces_changed_tank():
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        old = root / "old"
        new = root / "new"
        out = root / "out"
        cfg = base_tank()["configs"][0]
        cfg2 = dict(cfg, gun_local=1, label="85 mm D-5T", caliber=85)
        new_tank = base_tank()
        new_tank["configs"] = [cfg, cfg2]
        write_pack(old, dataset="a", release="a-r1", caches=base_cache(),
                   tanks={"1": base_tank()}, modules=base_modules(), tree=base_tree(), maps={})
        write_pack(new, dataset="b", release="b-r1", caches=base_cache(),
                   tanks={"1": new_tank}, modules=base_modules(), tree=base_tree(), maps={})
        entry = vd.build_pair(old, new, out)
        summary = json.loads((out / entry["path"] / "summary.json").read_text(encoding="utf-8"))
        row = next(item for item in summary["tanks"] if item["id"] == 1)
        assert row["status"] == "changed"
        assert "firepower" in row["categories"]
        detail = json.loads((out / entry["path"] / "tanks" / "1.json").read_text(encoding="utf-8"))
        assert detail["configs"]["added"][0]["gun"] == "85 mm D-5T"
        assert any(chip["path"] == "configs" for chip in detail["chips"])


def write_appearance(root: pathlib.Path, family: str, files: dict) -> None:
    """把外观文件写进 pack 并登记 manifest（键相对 family 目录）。"""
    manifest = vd.load_json(root / "manifest.json")
    entries = {entry["path"]: entry for entry in manifest["files"]}
    for rel, data in files.items():
        raw = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode("utf-8")
        path = root / family / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        key = f"{family}/{rel}"
        entries[key] = {"path": key, "bytes": len(raw), "sha256": _sha(raw)}
    manifest["files"] = [entries[key] for key in sorted(entries)]
    _write_json(root / "manifest.json", manifest)


def attachment_part(anchor: str, file: str = "parts/part.glb", *,
                     slot: str = "SlotType1", item: str = "EmoBox",
                     states: dict | None = None) -> dict:
    part = {"slot": slot, "item": item, "anchor": anchor,
            "matrix": [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0,
                       0.0, 0.0, 1.0, 0.0, float(len(anchor)), 0.0, 0.0, 1.0],
            "hangarOnly": False, "source": "~res:/3d/Tanks/Customization/EmoBox.sc2",
            "file": file}
    if states:
        part["states"] = states
    return part


def write_attachments(root: pathlib.Path, *, dataset: str, release: str, placement: dict,
                      parts: dict[str, bytes], key: str = "set_emobox") -> None:
    write_pack(root, dataset=dataset, release=release, caches=base_cache(),
               tanks={"1": base_tank()}, maps={})
    item = {"key": key, "id": 7, "group": "legendary", "kind": ["customization"],
            "names": {"en": {"name": "What's-in-the-Box?"}, "zh-Hans": {"name": "百变魔术箱"}},
            "tankIds": [1], "placements": {"1": placement}}
    write_appearance(root, "attachments", {
        "index.json": {"schema": 1, "items": [item]},
        "effects/index.json": {"schema": 1, "scenes": {}, "clips": {}, "sprites": {},
                               "items": {key: []}},
        **{name: data for name, data in parts.items()},
    })


def camouflage_item(key: str, *, kind: list[str] | None = None,
                    tank_ids: list[int] | None = None) -> dict:
    return {"key": key, "id": 1, "group": "standard", "kind": kind or ["summer"],
            "names": {"en": {"name": key}, "zh-Hans": {"name": key}},
            "tankIds": tank_ids if tank_ids is not None else [1]}


def camouflage_catalog_item(key: str, appearance: dict | None, registration: dict | None = None) -> dict:
    return {"key": key, "id": 1, "appearance": appearance, "registration": registration or [{"id": "1"}]}


def write_camouflage(root: pathlib.Path, *, dataset: str, release: str, items: list[dict],
                     catalog_items: list[dict], patterns: dict[str, str],
                     masks: dict[str, str] | None = None,
                     media: dict[str, bytes] | None = None) -> None:
    write_pack(root, dataset=dataset, release=release, caches=base_cache(),
               tanks={"1": base_tank()}, maps={})
    files = {
        "index.json": {"schema": 1, "catalog": "catalog.json", "patterns": "patterns.json",
                       "masks": "masks.json", "items": items},
        "catalog.json": {"items": catalog_items},
        "patterns.json": {ref: {"file": file, "decoder": "DXT1", "source": f"{ref}.dds",
                                "size": [4, 4]} for ref, file in patterns.items()},
        "masks.json": {ref: {"file": file, "decoder": "PVR3", "size": [4, 4],
                             "pngChannels": {"decalmask": "A"}}
                       for ref, file in (masks or {}).items()},
    }
    for file in (*patterns.values(), *(masks or {}).values()):
        files[file] = (media or {}).get(file, b"png:" + file.encode())
    write_appearance(root, "camouflage", files)


def garage_scene(scene_id: str, **overrides) -> dict:
    scene = {"id": scene_id, "names": {"en": f"Garage {scene_id}", "zh-Hans": f"车库 {scene_id}"},
             "source": f"3d/Maps/{scene_id}.sc2", "file": f"{scene_id}/scene.glb",
             "environmentFile": f"{scene_id}/environment.webp",
             "preview": f"{scene_id}/preview.webp",
             "anchor": {"pointNumber": 1, "translation": [0, 0, 0]},
             "spawnPoints": [{"pointNumber": 1, "translation": [0, 0, 0]}],
             "lighting": {"version": 1, "intensity": 1.0},
             "missingTextures": []}
    scene.update(overrides)
    return scene


def write_garage(root: pathlib.Path, *, dataset: str, release: str, scenes: list[dict],
                 default: str, media: dict[str, bytes] | None = None) -> None:
    write_pack(root, dataset=dataset, release=release, caches=base_cache(),
               tanks={"1": base_tank()}, maps={})
    files = {"index.json": {"schema": 1, "default": default, "scenes": scenes}}
    for scene in scenes:
        for field in ("file", "environmentFile", "preview"):
            path = scene[field]
            files[path] = (media or {}).get(path, b"garage:" + path.encode())
    write_appearance(root, "garage", files)


def test_attachment_mounts_are_keyed_by_module_and_slot() -> None:
    parts = {"parts/part.glb": b"glb-a", "parts/turret2.glb": b"glb-b"}
    placement = {"parts": [
        attachment_part("turret_01", "parts/part.glb"),
        attachment_part("turret_02", "parts/turret2.glb"),
    ]}
    changed = {"parts": [
        attachment_part("turret_01", "parts/part.glb"),
        {**attachment_part("turret_02", "parts/turret2.glb"),
         "matrix": [2.0] + attachment_part("turret_02")["matrix"][1:]},
    ]}
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        old, new = root / "old", root / "new"
        write_attachments(old, dataset="a", release="a-r1", placement=placement, parts=parts)
        write_attachments(new, dataset="b", release="b-r1", placement=changed, parts=parts)
        left = vd.attachment_snapshot(vd.load_json(old / "attachments/index.json"),
                                      vd.load_json(old / "attachments/effects/index.json"),
                                      vd.manifest_index(old))
        mounts = left["set_emobox"]["mounts"]["1"]["parts"]
        assert sorted(mounts) == ["turret_01/SlotType1", "turret_02/SlotType1"]
        assert mounts["turret_02/SlotType1"]["anchor"] == "turret_02"
        counts, details, availability, _ = vd.diff_appearance(
            old, new, vd.manifest_index(old), vd.manifest_index(new))
        assert availability["attachments"] == {"from": True, "to": True}
        assert counts["attachments"]["changed"] == ["set_emobox"]
        assert [row["field"] for row in details["attachments"]] == ["mounts"]


def test_attachment_duplicate_mount_fails_closed() -> None:
    placement = {"parts": [attachment_part("turret_01"), attachment_part("turret_01")]}
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp) / "pack"
        write_attachments(root, dataset="a", release="a-r1", placement=placement,
                          parts={"parts/part.glb": b"glb-a"})
        try:
            vd.attachment_snapshot(vd.load_json(root / "attachments/index.json"),
                                   vd.load_json(root / "attachments/effects/index.json"),
                                   vd.manifest_index(root))
        except vd.DiffError as error:
            assert "Duplicate attachment mount" in str(error)
        else:
            raise AssertionError("同模块同槽位重复必须 fail-closed")


def test_attachment_preview_generation_and_partial_coverage_are_not_client_changes() -> None:
    states = {"garage": {"file": "parts/garage.glb"}, "battle": {"file": "parts/battle.glb"}}
    placement = {"parts": [attachment_part("turret_01", "parts/garage.glb", states=states)]}
    changed_states = {"garage": {"file": "parts/garage.glb"}, "battle": {"file": "parts/battle2.glb"}}
    changed = {"parts": [attachment_part("turret_01", "parts/garage.glb", states=changed_states)]}
    partial = {"parts": placement["parts"], "partial": True, "warnings": ["broken"]}
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        old, new, partial_pack = root / "old", root / "new", root / "partial"
        parts = {"parts/garage.glb": b"garage", "parts/battle.glb": b"battle",
                 "parts/battle2.glb": b"battle-2"}
        write_attachments(old, dataset="a", release="a-r1", placement=placement, parts=parts)
        write_attachments(new, dataset="b", release="b-r1", placement=changed, parts=parts)
        write_attachments(partial_pack, dataset="c", release="c-r1", placement=partial, parts=parts)
        for other in (new, partial_pack):
            counts, details, _, _ = vd.diff_appearance(old, other, vd.manifest_index(old), vd.manifest_index(other))
            assert counts["attachments"] == {"added": [], "removed": [], "changed": []}
            assert "attachments" not in details


def test_attachment_effects_compare_client_payloads_and_not_shared_materials() -> None:
    root = "~res:/3d/Tanks/Customization/EmoBox.sc2"
    scene_file = "source/3d/Tanks/Customization/EmoBox.sc2.dvpl"
    material = "source/Materials/Textured.material.dvpl"
    generated = "scenes/3d/Tanks/Customization/EmoBox.sc2.json"
    placement = {"parts": [attachment_part("turret_01")]}
    with tempfile.TemporaryDirectory() as tmp:
        base = pathlib.Path(tmp)
        for name, payload, shader in (("a", b"native", b"old"), ("b", b"native", b"new"),
                                      ("c", b"edited", b"new")):
            pack = base / name
            write_attachments(pack, dataset=name, release=name, placement=placement,
                              parts={"parts/part.glb": name.encode()})
            write_appearance(pack, "attachments", {
                "effects/index.json": {"schema": 1, "items": {"set_emobox": [root]},
                                       "clips": {}, "sprites": {},
                                       "scenes": {scene_file.removeprefix("source/"): {
                                           "file": scene_file, "sceneData": generated,
                                           "references": {"~res:/Materials/Textured.material": material},
                                       }}},
                f"effects/{scene_file}": payload,
                f"effects/{material}": shader,
                f"effects/{generated}": {"exporterVersion": name},
            })
        old = base / "a"
        for name, expected in (("b", []), ("c", ["effects"])):
            other = base / name
            _, details, _, _ = vd.diff_appearance(old, other, vd.manifest_index(old), vd.manifest_index(other))
            assert [row["field"] for row in details.get("attachments", [])] == expected


def test_camouflage_tiles_resolve_through_patterns() -> None:
    items = [camouflage_item("summer_camo")]
    catalog = [camouflage_catalog_item("summer_camo", {
        "texture": "ussr/ussr_s_01", "colorMap": "ussr/images_pbr/ussr_s_01_BC",
        "alpha": 0.7})]
    patterns = {"ussr/ussr_s_01": "patterns/ussr_s_01.png",
                "ussr/images_pbr/ussr_s_01_BC": "patterns/ussr_s_01_BC.png"}
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        old, new = root / "old", root / "new"
        write_camouflage(old, dataset="a", release="a-r1", items=items, catalog_items=catalog,
                         patterns=patterns,
                         media={"patterns/ussr_s_01.png": b"tile-a"})
        write_camouflage(new, dataset="b", release="b-r1", items=items, catalog_items=catalog,
                         patterns=patterns,
                         media={"patterns/ussr_s_01.png": b"tile-b"})
        counts, details, availability, _ = vd.diff_appearance(
            old, new, vd.manifest_index(old), vd.manifest_index(new))
        assert availability["camouflageAppearance"] == {"from": True, "to": True}
        assert counts["camouflageAppearance"]["changed"] == ["summer_camo"]
        assert [row["field"] for row in details["camouflageAppearance"]] == ["tiles"]
        snapshot = vd.camouflage_snapshot(vd.load_json(old / "camouflage/index.json"),
                                          vd.load_json(old / "camouflage/catalog.json"),
                                          vd.load_json(old / "camouflage/patterns.json"),
                                          vd.manifest_index(old))
        assert snapshot["summer_camo"]["tiles"] == {
            "ussr/ussr_s_01": _sha(b"tile-a"),
            "ussr/images_pbr/ussr_s_01_BC": _sha(b"png:patterns/ussr_s_01_BC.png"),
        }


def test_camouflage_preview_states_hash_each_variant() -> None:
    # State animation files are part of the visible appearance: a state file
    # whose bytes change must be reported even when the base preview and the
    # catalog strings stay identical.
    item = camouflage_item("skin_legend")
    item["presets"] = {"1": {"preset": "Skin", "preview": {
        "file": "models/1/skin/model.glb",
        "states": {"garage": {"file": "models/1/skin/model.glb", "partial": False},
                   "destroyed": {"file": "models/1/skin/model-state-destroyed.glb",
                                 "partial": True}}}}}
    catalog = [camouflage_catalog_item("skin_legend", {"texture": "tile/a"})]
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        old, new = root / "old", root / "new"
        for target, dataset, release, destroyed in ((old, "a", "a-r1", b"old-destroyed"),
                                                    (new, "b", "b-r1", b"new-destroyed")):
            write_camouflage(target, dataset=dataset, release=release, items=[item],
                             catalog_items=catalog, patterns={"tile/a": "patterns/a.png"})
            write_appearance(target, "camouflage", {
                "models/1/skin/model.glb": b"garage",
                "models/1/skin/model-state-destroyed.glb": destroyed})
        snapshot = vd.camouflage_snapshot(vd.load_json(old / "camouflage/index.json"),
                                          vd.load_json(old / "camouflage/catalog.json"),
                                          vd.load_json(old / "camouflage/patterns.json"),
                                          vd.manifest_index(old))
        assert snapshot["skin_legend"]["previews"]["1"] == _sha(b"garage")
        assert snapshot["skin_legend"]["previewStates"]["1"] == {
            "garage": _sha(b"garage"), "destroyed": _sha(b"old-destroyed")}
        counts, details, _, _ = vd.diff_appearance(
            old, new, vd.manifest_index(old), vd.manifest_index(new))
        assert counts["camouflageAppearance"]["changed"] == ["skin_legend"]
        change, = details["camouflageAppearance"]
        assert change["field"] == "previewStates"
        shared = vd.manifest_index(old)
        file = "models/1/skin/model.glb"
        assert vd.appearance_state_binding(shared, "camouflage", file, {"scene": 3}) == {
            "sha256": _sha(b"garage"), "scene": 3}
        assert vd.appearance_state_binding(shared, "camouflage", file, {"scene": 2}) != (
            vd.appearance_state_binding(shared, "camouflage", file, {"scene": 3}))
        incomplete = vd.manifest_index(old)
        del incomplete["camouflage/models/1/skin/model-state-destroyed.glb"]
        try:
            vd.diff_appearance(old, new, incomplete, vd.manifest_index(new))
        except vd.DiffError as error:
            assert "model-state-destroyed.glb" in str(error)
        else:
            raise AssertionError("missing state media must fail closed")


def test_camouflage_missing_pattern_binding_fails_closed() -> None:
    catalog = [camouflage_catalog_item("summer_camo", {"texture": "ussr/missing"})]
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp) / "pack"
        write_camouflage(root, dataset="a", release="a-r1",
                         items=[camouflage_item("summer_camo")], catalog_items=catalog,
                         patterns={"ussr/known": "patterns/known.png"})
        try:
            vd.appearance_catalog(root, vd.manifest_index(root), "camouflage")
        except vd.DiffError as error:
            assert "Missing camouflage pattern binding" in str(error)
        else:
            raise AssertionError("图案引用必须有 patterns.json 绑定")


def test_camouflage_duplicate_registration_fails_closed() -> None:
    duplicate = [camouflage_item("summer_camo"), camouflage_item("summer_camo")]
    catalog = [camouflage_catalog_item("summer_camo", {"texture": "tile/a"})]
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp) / "pack"
        write_camouflage(root, dataset="a", release="a-r1", items=duplicate,
                         catalog_items=catalog, patterns={"tile/a": "patterns/a.png"})
        try:
            vd.appearance_catalog(root, vd.manifest_index(root), "camouflage")
        except vd.DiffError as error:
            assert "Duplicate camouflage identifiers" in str(error)
        else:
            raise AssertionError("重复涂装注册键必须 fail-closed")


def test_camouflage_excludes_customization_registrations() -> None:
    items = [camouflage_item("summer_camo"), camouflage_item("set_light", kind=["customization"])]
    catalog = [camouflage_catalog_item("summer_camo", {"texture": "tile/a"}),
               camouflage_catalog_item("set_light", None)]
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp) / "pack"
        write_camouflage(root, dataset="a", release="a-r1", items=items, catalog_items=catalog,
                         patterns={"tile/a": "patterns/a.png"})
        snapshot = vd.appearance_catalog(root, vd.manifest_index(root), "camouflage")
        assert sorted(snapshot) == ["summer_camo"]


def test_camouflage_resource_tables_report_texture_changes() -> None:
    items = [camouflage_item("summer_camo")]
    catalog = [camouflage_catalog_item("summer_camo", {"texture": "tile/a"})]
    patterns = {"tile/a": "patterns/a.png", "tile/unused": "patterns/unused.png"}
    old_masks = {"3d/Tanks/USSR/CamouflageMasks/T-34_CM.dx11.pvr.dvpl": "masks/old.png"}
    new_masks = {"3d/Tanks/USSR/CamouflageMasks/T-34_CM.dx11.pvr.dvpl": "masks/new.png",
                 "3d/Tanks/USSR/CamouflageMasks/T-34_2_CM.dx11.pvr.dvpl": "masks/added.png"}
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        old, new = root / "old", root / "new"
        media = {"patterns/a.png": b"same", "patterns/unused.png": b"same",
                 "masks/old.png": b"mask-old", "masks/new.png": b"mask-new",
                 "masks/added.png": b"mask-added"}
        write_camouflage(old, dataset="a", release="a-r1", items=items, catalog_items=catalog,
                         patterns=patterns, masks=old_masks, media=media)
        write_camouflage(new, dataset="b", release="b-r1", items=items, catalog_items=catalog,
                         patterns=patterns, masks=new_masks, media=media)
        counts, details, _, resources = vd.diff_appearance(
            old, new, vd.manifest_index(old), vd.manifest_index(new))
        assert counts["camouflageAppearance"]["changed"] == []
        assert not details.get("camouflageAppearance")
        table = resources["camouflageAppearance"]["masks"]
        assert table["changed"] == ["3d/Tanks/USSR/CamouflageMasks/T-34_CM.dx11.pvr.dvpl"]
        assert table["added"] == ["3d/Tanks/USSR/CamouflageMasks/T-34_2_CM.dx11.pvr.dvpl"]
        assert resources["camouflageAppearance"]["patterns"]["changed"] == []


def test_garage_default_lighting_and_media() -> None:
    old_scenes = [garage_scene("hangar_main_2022"), garage_scene("hangar_platoon22")]
    new_scenes = [garage_scene("hangar_main_2022"),
                  garage_scene("hangar_platoon22",
                               lighting={"version": 1, "intensity": 2.0},
                               missingTextures=["~res:/Gfx/missing.tex"])]
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        old, new = root / "old", root / "new"
        write_garage(old, dataset="a", release="a-r1", scenes=old_scenes,
                     default="hangar_main_2022")
        write_garage(new, dataset="b", release="b-r1", scenes=new_scenes,
                     default="hangar_platoon22",
                     media={"hangar_main_2022/environment.webp": b"environment-2"})
        counts, details, availability, _ = vd.diff_appearance(
            old, new, vd.manifest_index(old), vd.manifest_index(new))
        assert availability["garages"] == {"from": True, "to": True}
        assert counts["garages"]["changed"] == ["hangar_main_2022", "hangar_platoon22"]
        fields = {}
        for row in details["garages"]:
            fields.setdefault(row["id"], set()).add(row["field"])
        assert fields["hangar_main_2022"] == {"default", "environment"}
        assert {"lighting", "missingTextures", "default"} <= fields["hangar_platoon22"]
        main_row = next(row for row in details["garages"]
                        if row["id"] == "hangar_main_2022" and row["field"] == "default")
        assert main_row["old"] is True and main_row["new"] is False


def test_appearance_single_side_baseline_is_unavailable() -> None:
    items = [camouflage_item("summer_camo")]
    catalog = [camouflage_catalog_item("summer_camo", {"texture": "tile/a"})]
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        with_pack = root / "with"
        without = root / "without"
        write_camouflage(with_pack, dataset="a", release="a-r1", items=items,
                         catalog_items=catalog, patterns={"tile/a": "patterns/a.png"})
        write_pack(without, dataset="b", release="b-r1", caches=base_cache(),
                   tanks={"1": base_tank()}, maps={})
        counts, details, availability, resources = vd.diff_appearance(
            with_pack, without, vd.manifest_index(with_pack), vd.manifest_index(without))
        assert availability["camouflageAppearance"] == {"from": True, "to": False}
        assert "camouflageAppearance" not in counts
        assert "camouflageAppearance" not in details
        assert "camouflageAppearance" not in resources
        assert availability["attachments"] == {"from": False, "to": False}
        assert availability["garages"] == {"from": False, "to": False}


def test_appearance_self_compare_is_empty() -> None:
    items = [camouflage_item("summer_camo")]
    catalog = [camouflage_catalog_item("summer_camo", {"texture": "tile/a"})]
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp) / "pack"
        write_camouflage(root, dataset="a", release="a-r1", items=items,
                         catalog_items=catalog, patterns={"tile/a": "patterns/a.png"},
                         masks={"mask/a": "masks/a.png"})
        counts, details, availability, resources = vd.diff_appearance(
            root, root, vd.manifest_index(root), vd.manifest_index(root))
        assert not any(any(status for status in summary.values()) for summary in counts.values())
        assert not details
        assert not any(any(table.values()) for family in resources.values()
                       for table in family.values())


def test_build_pair_emits_appearance_contract() -> None:
    placement = {"parts": [attachment_part("turret_01"), attachment_part("turret_02")]}
    changed = {"parts": [attachment_part("turret_01"),
                         attachment_part("turret_02", "parts/turret2.glb", item="SecondItem")]}
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        old, new, out = root / "old", root / "new", root / "out"
        parts = {"parts/part.glb": b"glb-a", "parts/turret2.glb": b"glb-b"}
        write_attachments(old, dataset="a", release="a-r1", placement=placement, parts=parts)
        write_attachments(new, dataset="b", release="b-r1", placement=changed, parts=parts)
        entry = vd.build_pair(old, new, out, strict=True)
        summary = json.loads((out / entry["path"] / "summary.json").read_text(encoding="utf-8"))
        items = json.loads((out / entry["path"] / "items.json").read_text(encoding="utf-8"))
        assert summary["appearanceAvailability"]["attachments"] == {"from": True, "to": True}
        assert summary["appearanceResources"] == items["appearanceResources"]
        assert summary["itemChanges"]["attachments"][0]["field"] == "mounts"
        assert entry["counts"]["items"]["files"]["attachments"]["changed"] == 1
        item = summary["itemChanges"]["attachments"][0]["item"]
        assert item["kind"] == ["customization"] and item["group"] == "legendary"
        assert item["vehicles"] == [{"id": 1, "name": "T-34"}]
        assert summary["appearanceTanks"]["1"]["name"] == "T-34"
        assert summary["itemChanges"]["attachments"][0]["affectedVehicles"] == ["1"]


def test_cosmetic_vehicle_attribution_uses_bindings_and_eligibility() -> None:
    old = {"vehicles": [1, 2, 3],
           "previews": {"1": "hash-a", "2": "hash-b", "3": "hash-c"}}
    new = {"vehicles": [1, 2, 4], "previews": {"1": "hash-d", "2": "hash-b", "4": "hash-e"}}
    assert vd.appearance_affected_vehicles("previews", old, new) == {"1"}
    assert vd.appearance_affected_vehicles("vehicles", old, new) == {"3", "4"}
    assert vd.appearance_affected_vehicles("rarity", old, new) == {"1", "2"}
    assert vd.appearance_affected_vehicles("previews", {"vehicles": [1, 2], "previews": old["previews"]},
                                           {"vehicles": [1, 2], "previews": {"1": "hash-d", "2": "hash-b"}}) == {"1"}


def test_build_pair_emits_gun_health_contract() -> None:
    old_modules = base_modules()
    new_modules = base_modules()
    new_modules[0]["turrets"][0]["guns"][0]["stats"]["maxHealth"] = 180
    with tempfile.TemporaryDirectory() as tmp:
        root = pathlib.Path(tmp)
        old, new, out = root / "old", root / "new", root / "out"
        write_pack(old, dataset="a", release="a-r1", caches=base_cache(),
                   tanks={"1": base_tank()}, modules=old_modules, tree=base_tree(), maps={})
        write_pack(new, dataset="b", release="b-r1", caches=base_cache(),
                   tanks={"1": base_tank()}, modules=new_modules, tree=base_tree(), maps={})
        entry = vd.build_pair(old, new, out, strict=True)
        summary = json.loads((out / entry["path"] / "summary.json").read_text(encoding="utf-8"))
        row, = summary["gunHealth"]
        assert (row["id"], row["name"], row["gun"], row["old"], row["new"]) == (
            1, "T-34", "76 mm L-11", None, 180)
        tank, = summary["tanks"]
        assert tank["status"] == "changed" and "survivability" in tank["categories"]
        detail = json.loads((out / entry["path"] / "tanks" / "1.json").read_text(encoding="utf-8"))
        change, = detail["changes"]
        assert change["path"].startswith("research.gun:") and change["path"].endswith(".stats.maxHealth")
        assert (change["old"], change["new"]) == (None, 180)
        assert summary["counts"]["schema"]["added"] == {}


def main() -> int:
    tests = [
        test_config_pairing_by_local_id,
        test_config_duplicate_is_unpaired,
        test_shell_global_ids_only_is_ignored,
        test_armor_plate_changes,
        test_mechanics_is_schema_only,
        test_research_clip_is_schema_only,
        test_live_comparison_keeps_full_pair_matrix_cached,
        test_live_comparison_rejects_when_inflight_cap_is_saturated,
        test_live_comparison_warms_reverse_pair_for_swap,
        test_lazy_maps_defers_deep_detail_to_map_detail,
        test_live_comparison_serves_map_detail_on_demand,
        test_research_stem_rename_and_unlock_resolution,
        test_items_lobby_icon_is_schema_only,
        test_map_variant_self_key_is_not_new_map,
        test_destructibles_health_vs_rename,
        test_lineage_validation,
        test_build_pair_added_and_changed,
        test_build_pair_preserves_config_only_change,
        test_live_comparison_binds_ordered_dataset_manifests,
        test_build_pair_compares_each_vehicle_loadout,
        test_item_details_preserve_values_and_name_filter_membership,
        test_voiceover_tag_is_not_a_research_change,
        test_flat_cache_armor_reaches_tank_summary,
        test_gun_health_exports_and_reaches_tank_summary,
        test_config_chip_carries_structured_path_and_identity,
        test_config_added_produces_changed_tank,
        test_map_scenery_instance_counts,
        test_attachment_mounts_are_keyed_by_module_and_slot,
        test_attachment_duplicate_mount_fails_closed,
        test_attachment_preview_generation_and_partial_coverage_are_not_client_changes,
        test_attachment_effects_compare_client_payloads_and_not_shared_materials,
        test_camouflage_tiles_resolve_through_patterns,
        test_camouflage_preview_states_hash_each_variant,
        test_camouflage_missing_pattern_binding_fails_closed,
        test_camouflage_duplicate_registration_fails_closed,
        test_camouflage_excludes_customization_registrations,
        test_camouflage_resource_tables_report_texture_changes,
        test_garage_default_lighting_and_media,
        test_appearance_single_side_baseline_is_unavailable,
        test_appearance_self_compare_is_empty,
        test_build_pair_emits_appearance_contract,
        test_cosmetic_vehicle_attribution_uses_bindings_and_eligibility,
        test_build_pair_emits_gun_health_contract,
    ]
    for test in tests:
        test()
        print(f"PASS {test.__name__}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
