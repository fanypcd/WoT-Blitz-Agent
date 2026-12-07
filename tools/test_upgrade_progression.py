#!/usr/bin/env python3
"""XI `upgradeProgression` 导出契约的独立回归测试（无 pytest 依赖）。

覆盖：
1. `tank_upgrade_attributes.xml` 的属性定义解析（modifier/script/内联 params）；
2. 车辆 `<upgradeProgression>` → WotbTools `UpgradeProgression` 形状
   （节点 id/techName/type/attributes、alternativeNodes→choices、provenance）；
3. 顶级总 HP = 车体 + 顶炮塔 + 所有 MAX_HEALTH 节点；
4. 若本地存在预览构建产物（`.t11p2/research_work`），核对 5 辆 XI 的真实值。

用法：python tools/test_upgrade_progression.py
"""

from __future__ import annotations

import json
import pathlib
import sys
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import export_research_loadout as E  # noqa: E402

ATTRIBUTES_XML = """<root><attributes>
  <attribute>
    <attributeName>ATTRIBUTE_NAME_MAX_HEALTH</attributeName>
    <modifier>MODIFIER_ADD</modifier>
    <script>MaxHealthUpgrade</script>
    <icon>~res:/icon_hp</icon>
    <title>TankUpgrade/Attribute/MaxHealth</title>
  </attribute>
  <attribute>
    <attributeName>ATTRIBUTE_NAME_FORWARD_MAX_SPEED</attributeName>
    <modifier>MODIFIER_ADD</modifier>
    <script>SpeedLimitUpgrade<params><type>forward</type></params></script>
    <icon>~res:/icon_speed</icon>
    <title>TankUpgrade/Attribute/MaxSpeed</title>
  </attribute>
  <attribute>
    <attributeName>SAS_ALLOW_ACTIVATE_ON_HIT</attributeName>
    <modifier>MODIFIER_BOOLEAN</modifier>
  </attribute>
</attributes></root>"""

PROGRESSION_XML = """<upgradeProgression>
  <matrix><rows>2</rows><columns>2</columns></matrix>
  <alternativeMechanicGroups>
    <alternativeMechanicGroup>
      <techName>tier11_choice</techName>
      <displayName>Group/Name</displayName>
      <description>Group/Desc</description>
      <icon>~res:/group</icon>
      <xpCost>20000</xpCost>
      <gridPosition><row>2</row><column>2</column></gridPosition>
      <requiredNodes><node>tier11_hp_01</node></requiredNodes>
      <alternativeNodes>
        <node>alt_allow</node>
        <node>alt_other</node>
      </alternativeNodes>
    </alternativeMechanicGroup>
  </alternativeMechanicGroups>
  <nodes>
    <node>
      <id>1</id><techName>tier11_hp_01</techName><nodeType>NODETYPE_COMMON</nodeType>
      <xpCost>10000</xpCost>
      <gridPosition><row>1</row><column>1</column></gridPosition>
      <attributes><attribute>
        <attributeName>ATTRIBUTE_NAME_MAX_HEALTH</attributeName><value>100</value>
      </attribute></attributes>
    </node>
    <node>
      <id>2</id><techName>tier11_speed_01</techName><nodeType>NODETYPE_COMMON</nodeType>
      <xpCost>12000</xpCost>
      <gridPosition><row>1</row><column>2</column></gridPosition>
      <requiredNodes><node>tier11_hp_01</node></requiredNodes>
      <attributes><attribute>
        <attributeName>ATTRIBUTE_NAME_FORWARD_MAX_SPEED</attributeName><value>2</value>
      </attribute></attributes>
    </node>
    <node>
      <id>3</id><techName>alt_allow</techName><nodeType>NODETYPE_ALTERNATIVE_MECHANIC</nodeType>
      <displayName>Alt/Allow</displayName>
      <description>Alt/Allow/Desc</description>
      <icon>~res:/alt_allow</icon>
      <attributes><attribute>
        <attributeName>SAS_ALLOW_ACTIVATE_ON_HIT</attributeName><value>true</value>
      </attribute></attributes>
    </node>
    <node>
      <id>4</id><techName>alt_other</techName><nodeType>NODETYPE_ALTERNATIVE_MECHANIC</nodeType>
      <attributes><attribute>
        <attributeName>ATTRIBUTE_NAME_MAX_HEALTH</attributeName><value>50</value>
      </attribute></attributes>
    </node>
  </nodes>
</upgradeProgression>"""

# 反例：ALTERNATIVE 节点带 gridPosition/xpCost（客户端不会这样给）
PROGRESSION_XML_ALT_WITH_GRID = PROGRESSION_XML.replace(
    '<id>3</id><techName>alt_allow</techName><nodeType>NODETYPE_ALTERNATIVE_MECHANIC</nodeType>',
    '<id>3</id><techName>alt_allow</techName><nodeType>NODETYPE_ALTERNATIVE_MECHANIC</nodeType>'
    '<xpCost>5000</xpCost><gridPosition><row>2</row><column>1</column></gridPosition>',
)

# 反例：requiredNodes 成环（speed_01 ↔ hp_01）
PROGRESSION_XML_CYCLE = PROGRESSION_XML.replace(
    '<requiredNodes><node>tier11_hp_01</node></requiredNodes>\n      <attributes><attribute>\n'
    '        <attributeName>ATTRIBUTE_NAME_FORWARD_MAX_SPEED</attributeName>',
    '<requiredNodes><node>tier11_speed_01</node></requiredNodes>\n      <attributes><attribute>\n'
    '        <attributeName>ATTRIBUTE_NAME_FORWARD_MAX_SPEED</attributeName>',
).replace(
    '<gridPosition><row>1</row><column>1</column></gridPosition>\n      <attributes><attribute>\n'
    '        <attributeName>ATTRIBUTE_NAME_MAX_HEALTH</attributeName><value>100</value>',
    '<gridPosition><row>1</row><column>1</column></gridPosition>\n'
    '      <requiredNodes><node>tier11_speed_01</node></requiredNodes>\n'
    '      <attributes><attribute>\n'
    '        <attributeName>ATTRIBUTE_NAME_MAX_HEALTH</attributeName><value>100</value>',
)

# 反例：gridPosition 越界（matrix 只有 2x2）
PROGRESSION_XML_OUT_OF_MATRIX = PROGRESSION_XML.replace(
    '<gridPosition><row>1</row><column>2</column></gridPosition>',
    '<gridPosition><row>3</row><column>2</column></gridPosition>',
)


def test_parser_roundtrip() -> None:
    attrs = E.parse_upgrade_attributes(ET.fromstring(ATTRIBUTES_XML))
    assert attrs["ATTRIBUTE_NAME_MAX_HEALTH"]["script"] == "MaxHealthUpgrade", attrs
    assert attrs["ATTRIBUTE_NAME_FORWARD_MAX_SPEED"]["params"] == {"type": "forward"}, attrs
    assert attrs["SAS_ALLOW_ACTIVATE_ON_HIT"]["modifier"] == "MODIFIER_BOOLEAN", attrs

    progression = E.parse_upgrade_progression(
        ET.fromstring(PROGRESSION_XML), attrs,
        "game-version", "client:src", "sha", "client:attrs", "attrs-sha",
    )
    assert [n["id"] for n in progression["nodes"]] == [1, 2, 3, 4], progression
    # 布局事实：matrix / gridPosition / xpCost / requiredNodes / 组级字段
    assert progression["matrix"] == {"rows": 2, "columns": 2}, progression
    assert progression["nodes"][0]["gridPosition"] == [1, 1], progression["nodes"][0]
    assert progression["nodes"][0]["xpCost"] == 10000, progression["nodes"][0]
    assert "requiredNodes" not in progression["nodes"][0], progression["nodes"][0]
    assert progression["nodes"][1]["gridPosition"] == [1, 2], progression["nodes"][1]
    assert progression["nodes"][1]["requiredNodes"] == ["tier11_hp_01"], progression["nodes"][1]
    for key in ("gridPosition", "xpCost", "requiredNodes"):
        assert key not in progression["nodes"][2], (key, progression["nodes"][2])
    assert progression["alternativeGroups"][0]["xpCost"] == 20000, progression
    assert progression["alternativeGroups"][0]["gridPosition"] == [2, 2], progression
    assert progression["alternativeGroups"][0]["requiredNodes"] == ["tier11_hp_01"], progression
    assert progression["nodes"][2]["attributes"] == [
        {"name": "SAS_ALLOW_ACTIVATE_ON_HIT", "value": True}
    ], progression
    # 客户端节点级展示元数据（有则保留；无则省略字段）
    assert progression["nodes"][2]["displayName"] == "Alt/Allow", progression["nodes"][2]
    assert progression["nodes"][2]["description"] == "Alt/Allow/Desc", progression["nodes"][2]
    assert progression["nodes"][2]["icon"] == "~res:/alt_allow", progression["nodes"][2]
    assert "displayName" not in progression["nodes"][0], progression["nodes"][0]
    assert progression["alternativeGroups"] == [{
        "id": "tier11_choice",
        "choices": [3, 4],
        "xpCost": 20000,
        "gridPosition": [2, 2],
        "requiredNodes": ["tier11_hp_01"],
        "icon": "~res:/group",
        "displayName": "Group/Name",
        "description": "Group/Desc",
    }], progression
    # 只带本车节点实际引用的定义（与 WotbTools fixture 同口径）
    assert set(progression["attributeDefinitions"]) == {
        "ATTRIBUTE_NAME_MAX_HEALTH",
        "ATTRIBUTE_NAME_FORWARD_MAX_SPEED",
        "SAS_ALLOW_ACTIVATE_ON_HIT",
    }, progression["attributeDefinitions"]
    assert progression["provenance"] == {
        "gameVersion": "game-version",
        "source": "client:src",
        "sha256": "sha",
        "attributesSource": "client:attrs",
        "attributesSha256": "attrs-sha",
    }, progression["provenance"]

    tank = {
        "hull": {"hp": 1000},
        "turrets": [{"stats": {"maxHealth": 500}}],
    }
    # 顶级 = 所有非 alternative 节点 + 每个组首个 choice：100 + (alt_other 50 不计)
    assert E.upgrade_top_hp(tank, progression) == 1600


def test_top_shell_bonuses() -> None:
    """逐弹槽点满加成：top 选择语义、distance==500 不计近距、稀疏槽位稠密化、fail-closed。"""

    def progression(nodes, groups=()):
        defs = {
            "ATTRIBUTE_NAME_SHELL_PIERCING_POWER_100_SLOT_1": {
                "script": "ShellPiercingPowerUpgrade", "params": {"slotIndex": "0", "distance": "100"}},
            "ATTRIBUTE_NAME_SHELL_PIERCING_POWER_500_SLOT_1": {
                "script": "ShellPiercingPowerUpgrade", "params": {"slotIndex": "0", "distance": "500"}},
            "ATTRIBUTE_NAME_SHELL_DAMAGE_SLOT_2": {
                "script": "ShellDamageUpgrade", "params": {"slotIndex": "1"}},
        }
        return {
            "nodes": nodes,
            "alternativeGroups": list(groups),
            "attributeDefinitions": defs,
        }

    node = lambda nid, ntype, attrs: {"id": nid, "type": ntype, "attributes": attrs}  # noqa: E731
    common_pen = {"name": "ATTRIBUTE_NAME_SHELL_PIERCING_POWER_100_SLOT_1", "value": 10}
    far_pen = {"name": "ATTRIBUTE_NAME_SHELL_PIERCING_POWER_500_SLOT_1", "value": 8}
    dmg2 = {"name": "ATTRIBUTE_NAME_SHELL_DAMAGE_SLOT_2", "value": 40}
    alt_far = {"name": "ATTRIBUTE_NAME_SHELL_PIERCING_POWER_500_SLOT_1", "value": 100}
    alt_near = {"name": "ATTRIBUTE_NAME_SHELL_PIERCING_POWER_100_SLOT_1", "value": 99}

    # top 选择 = 全部 COMMON + 每组首个 choice；ALTERNATIVE 备选（非首个 choice）不计，
    # distance==500 不进近距加成。
    prog = progression(
        [node(1, "NODETYPE_COMMON", [common_pen, far_pen]),
         node(2, "NODETYPE_ALTERNATIVE_MECHANIC", [alt_far, alt_near]),
         node(3, "NODETYPE_ALTERNATIVE_MECHANIC", [dmg2])],
        groups=[{"choices": [3, 2]}],
    )
    assert E.upgrade_top_shell_bonuses(prog) == [
        {"pen": 10.0, "damage": 0.0}, {"pen": 0.0, "damage": 40.0},
    ], E.upgrade_top_shell_bonuses(prog)

    # 稀疏槽位稠密化：仅有 slotIndex=1 时 slotIndex=0 补 0
    prog_sparse = progression([node(1, "NODETYPE_COMMON", [dmg2])])
    assert E.upgrade_top_shell_bonuses(prog_sparse) == [
        {"pen": 0.0, "damage": 0.0}, {"pen": 0.0, "damage": 40.0},
    ], E.upgrade_top_shell_bonuses(prog_sparse)

    # 无弹槽属性的车 → None（不写旁路表条目）
    prog_plain = {
        "nodes": [node(1, "NODETYPE_COMMON", [{"name": "ATTRIBUTE_NAME_MAX_HEALTH", "value": 100}])],
        "alternativeGroups": [],
        "attributeDefinitions": {},
    }
    assert E.upgrade_top_shell_bonuses(prog_plain) is None

    # slotIndex 缺失/负数 fail-closed
    bad_defs = {"ATTRIBUTE_NAME_SHELL_DAMAGE_SLOT_2": {
        "script": "ShellDamageUpgrade", "params": {}}}
    try:
        E.upgrade_top_shell_bonuses({
            "nodes": [node(1, "NODETYPE_COMMON", [dmg2])],
            "alternativeGroups": [], "attributeDefinitions": bad_defs})
    except RuntimeError as exc:
        assert "slotIndex" in str(exc), exc
    else:
        raise AssertionError("missing slotIndex: expected RuntimeError")


def test_duplicate_attribute_names_recorded() -> None:
    """同节点同名属性：按逐条叠加保留 + 登记 provenance.attributeDuplicates。

    事实来源 = 客户端 Ho-Ri 4 的 `tier11_dmg_main_gun_01`（SLOT_2 写了两遍 30/55、
    没有 SLOT_3）——不替客户端纠错，也不静默吞掉。
    """
    attrs = E.parse_upgrade_attributes(ET.fromstring(ATTRIBUTES_XML))
    xml = """<upgradeProgression>
  <matrix><rows>1</rows><columns>1</columns></matrix>
  <alternativeMechanicGroups/>
  <nodes><node>
    <id>1</id><techName>dmg</techName><nodeType>NODETYPE_COMMON</nodeType>
    <xpCost>12000</xpCost><gridPosition><row>1</row><column>1</column></gridPosition>
    <attributes>
      <attribute><attributeName>ATTRIBUTE_NAME_MAX_HEALTH</attributeName><value>40</value></attribute>
      <attribute><attributeName>ATTRIBUTE_NAME_MAX_HEALTH</attributeName><value>55</value></attribute>
    </attributes>
  </node></nodes>
</upgradeProgression>"""
    progression = E.parse_upgrade_progression(
        ET.fromstring(xml), attrs, "v", "client:src", "sha", "client:attrs", "attrs-sha")
    assert [a["value"] for a in progression["nodes"][0]["attributes"]] == [40, 55], progression
    assert progression["provenance"]["attributeDuplicates"] == [{
        "techName": "dmg", "attribute": "ATTRIBUTE_NAME_MAX_HEALTH", "values": [40, 55],
    }], progression["provenance"]
    # 无重复的车不写该字段（既有模块 JSON 形状不变）
    clean = E.parse_upgrade_progression(
        ET.fromstring(PROGRESSION_XML), attrs, "game-version", "client:src", "sha",
        "client:attrs", "attrs-sha")
    assert "attributeDuplicates" not in clean["provenance"], clean["provenance"]


def test_layout_fail_closed() -> None:
    """布局字段反例：alternative 带 grid、requiredNodes 成环、gridPosition 越界。"""
    attrs = E.parse_upgrade_attributes(ET.fromstring(ATTRIBUTES_XML))
    for name, xml in (
        ("alternative with grid", PROGRESSION_XML_ALT_WITH_GRID),
        ("requiredNodes cycle", PROGRESSION_XML_CYCLE),
        ("gridPosition outside matrix", PROGRESSION_XML_OUT_OF_MATRIX),
    ):
        try:
            E.parse_upgrade_progression(ET.fromstring(xml), attrs,
                                        "game-version", "client:src", "sha",
                                        "client:attrs", "attrs-sha")
        except ValueError as exc:
            assert "upgrade" in str(exc), (name, exc)
        else:
            raise AssertionError(f"{name}: expected ValueError")


def test_real_preview_artifact() -> None:
    """本地预览合并产物存在时核对 5 辆 XI 的客户端导出值。"""
    modules_dir = ROOT / ".t11p2/research_work/modules"
    sidecar = ROOT / ".t11p2/upgrade_top_hp.json"
    if not modules_dir.is_dir() or not sidecar.is_file():
        print("skip real preview artifact (.t11p2/research_work missing)")
        return
    expected = {15153: 2850, 27905: 2200, 28161: 3100, 30241: 2900, 30497: 2200}
    expected_abilities = {
        15153: ["rechargeableNitro"], 27905: ["combatFrenzy"],
        28161: ["rammingConfiguration"], 30241: ["burstMode"],
        30497: ["steadyAimSystem"],
    }
    found: dict[int, int] = {}
    abilities: dict[int, list[str]] = {}
    for path in sorted(modules_dir.glob("*.json")):
        for tank in json.loads(path.read_text(encoding="utf-8")).get("tanks", {}).values():
            progression = tank.get("upgradeProgression")
            if not progression:
                continue
            assert tank["gameVersion"] == progression["provenance"]["gameVersion"], tank["tankId"]
            hp = E.upgrade_top_hp(tank, progression)
            if hp is not None:
                found[tank["tankId"]] = hp
            if tank.get("vehicleAbilities"):
                abilities[tank["tankId"]] = tank["vehicleAbilities"]
    top_hp = json.loads(sidecar.read_text(encoding="utf-8"))["tanks"]
    assert {int(k): v for k, v in top_hp.items()} == expected, top_hp
    assert found == expected, found
    assert abilities == expected_abilities, abilities


def _rule_matches(rule: dict, tank: dict) -> bool:
    if not rule:
        return False
    tiers = rule.get("tiers")
    if tiers and not (tiers["min"] <= tank["tier"] <= tiers["max"]):
        return False
    if "ids" in rule:
        if f"{tank['nation']}:{tank['stem']}" not in rule["ids"] and str(tank["tankId"]) not in rule["ids"]:
            return False
    if "nations" in rule and tank["nation"] not in rule["nations"]:
        return False
    if "extendedTags" in rule and not any(tag in tank["tags"] for tag in rule["extendedTags"]):
        return False
    return True


def _available(item: dict, tank: dict) -> bool:
    flt = item.get("filter")
    if not flt:
        return True
    if any(_rule_matches(rule, tank) for rule in flt.get("exclude") or []):
        return False
    include = flt.get("include") or []
    return any(_rule_matches(rule, tank) for rule in include) if include else True


def test_xi_item_catalogs() -> None:
    """XI 的消耗品/补给过滤器必须覆盖 tier 11；isVehicleAbility 不进装配池。"""
    root = ROOT / ".t11p2/research_work"
    if not (root / "consumables.json").is_file() or not (root / "provisions.json").is_file():
        print("skip XI item catalogs (.t11p2/research_work missing)")
        return
    catalogs = {
        kind: json.loads((root / f"{kind}.json").read_text(encoding="utf-8"))["items"]
        for kind in ("consumables", "provisions")
    }
    # 预览客户端的公共物品过滤器已扩到 11（11.21 现役仍为 10）。
    extinguisher = next(x for x in catalogs["consumables"] if x["stem"] == "autoExtinguisher")
    assert extinguisher["filter"]["include"][0]["tiers"]["max"] == 11, extinguisher
    # XI 自身能力（isVehicleAbility）不是机库装配项。
    for kind, stem in (
        ("consumables", "rechargeableNitro"),
        ("provisions", "steadyAimSystem"),
        ("provisions", "combatFrenzy"),
        ("provisions", "burstMode"),
        ("provisions", "rammingConfiguration"),
    ):
        item = next(x for x in catalogs[kind] if x["stem"] == stem)
        assert item["isAbility"] is True, (kind, stem, item)

    tanks = [
        {"tier": 11, "nation": "usa", "stem": "A183_XM69_Hacker", "tankId": 30497,
         "tags": ["mediumTank"]},
        {"tier": 11, "nation": "china", "stem": "Ch67_BZ_79", "tankId": 15153,
         "tags": ["heavyTank"]},
    ]
    for tank in tanks:
        for kind in ("consumables", "provisions"):
            available = [
                item["stem"] for item in catalogs[kind]
                if not item.get("isAbility")
                and item.get("mode") == "common"
                and _available(item, tank)
            ]
            assert len(available) >= 5, (tank["stem"], kind, available)
            assert "rechargeableNitro" not in available, available
            assert "steadyAimSystem" not in available, available


def test_module_durability_params() -> None:
    """预览 params 增量：modulesDumpSection 7×6 参数，且不进入 mainSections。"""
    root = ROOT / ".t11p2/research_work"
    structure_path = root / "params/structure.json"
    format_path = root / "params/format.json"
    if not structure_path.is_file() or not format_path.is_file():
        print("skip module durability params (.t11p2/research_work missing)")
        return
    structure = json.loads(structure_path.read_text(encoding="utf-8"))
    sections = {s.get("section"): s for s in structure["sections"]}
    assert "modulesDumpSection" in sections, sections.keys()
    assert "modulesDumpSection" not in structure.get("mainSections", []), structure.get("mainSections")
    subsections = [s.get("subsection") for s in sections["modulesDumpSection"]["content"]]
    assert subsections == [
        "trackDevice", "engineDevice", "gunDevice", "ammobayDevice",
        "turretRotatorDevice", "surveyingDeviceDevice", "fuelTankDevice",
    ], subsections
    fmt = json.loads(format_path.read_text(encoding="utf-8"))["params"]
    prefixes = ("track", "engine", "gun", "ammobay", "turretRotator",
                "surveyingDevice", "fuelTank")
    suffixes = ("MaxHealth", "RegenHealth", "HysteresisHealth",
                "RegenPerSec", "BurnPerSec", "RepairTime")
    keys = [key for key in fmt if key.startswith(prefixes) and key.endswith(suffixes)]
    assert len(keys) == 42, (len(keys), keys)
    assert fmt["engineBurnPerSec"] == {
        "units": "UNIT_PER_SECOND", "digits": 1, "biggerIsBetter": False,
    }, fmt["engineBurnPerSec"]
    assert fmt["engineRepairTime"] == {
        "units": "SECOND", "digits": 2, "biggerIsBetter": False,
    }, fmt["engineRepairTime"]
    assert fmt["engineMaxHealth"] == {}, fmt["engineMaxHealth"]


def test_ability_gun_references() -> None:
    from unittest.mock import patch

    class Components:
        definitions = {
            ("guns", "secondary"): ET.fromstring(
                "<gun><reloadTime>19</reloadTime><clip><count>2</count><rate>40</rate>"
                "</clip><shots><ap/><rocket><speed>40</speed><piercingPower>342 342</piercingPower></rocket></shots></gun>"),
            ("shells", "ap"): ET.fromstring(
                "<ap><kind>ARMOR_PIERCING</kind><piercingPower>276 276</piercingPower><damage><armor>150</armor></damage><speed>1200</speed></ap>"),
            ("shells", "rocket"): ET.fromstring(
                "<rocket><damage><armor>320</armor></damage><speed>0</speed>"
                "<kind>HOLLOW_CHARGE</kind><piercingPower>1 2</piercingPower><maxSpeed>300</maxSpeed><maxDistance>350</maxDistance><acceleration>20</acceleration></rocket>"),
        }

        def __init__(self, path):
            assert path.parts[-2:] == ("germany", "components")

        def shared_def(self, kind, stem):
            return self.definitions.get((kind, stem))

    with patch.object(E, "Components", Components):
        gun = E.auxiliary_gun(pathlib.Path("."), "germany:secondary")
        assert gun == {"reference": "germany:secondary", "reloadTime": 19,
                       "clip": {"count": 2, "rate": 40},
                       "shots": [{"stem": "ap", "damage": 150, "speed": 1200, "type_id": 0,
                                  "penetration": 276, "penetration_far": 276},
                                 {"stem": "rocket", "damage": 320, "speed": 40,
                                  "type_id": 2, "penetration": 342, "penetration_far": 342,
                                  "maxSpeed": 300, "maxDistance": 350, "acceleration": 20}]}
        try:
            E.auxiliary_gun(pathlib.Path("."), "germany:missing")
        except ValueError as exc:
            assert "missing ability gun" in str(exc)
        else:
            raise AssertionError("dangling ability gun reference accepted")


def main() -> None:
    tests = [fn for name, fn in globals().items()
             if name.startswith("test_") and callable(fn)]
    for fn in tests:
        fn()
    print(f"upgrade progression tests ({len(tests)}): PASS")


if __name__ == "__main__":
    main()
