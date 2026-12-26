"""涂装导出器的多槽位、质量包装与图卡裁边回归。

2026-11-30 修：一个实体可带多个同类型 SlotComponent，`entity_components`
只留最后一个，导致 59 个传奇涂装找不到 `Skin_*` 挂点；`Low` 质量包装和旧式
`sc.template` 也没有解析。图卡是 256² 画布里的 181² 内容框，整张下发会让
选择器里的卡图缩小约 29%。
"""
import io
import pathlib
import sys

from PIL import Image

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "wotbtools"))

from export_tank_camouflage import (  # noqa: E402
    flatten_entities, resolve_slot_candidates, slot_records, stable_source_entities,
)
from export_tank_camouflage_media import crop_icon  # noqa: E402


def test_slot_records_read_every_component_shape():
    node = {
        "components": {
            "0000": {"comp.typename": "SlotComponent", "sc.slotName": "Skin_A_hull",
                     "sc.template": "Skin_A_Hull", "sc.attachmentTranslation": [1, 2, 3],
                     "sc.attachmentRotation": [0, 0, 0, 1], "sc.attachmentScale": [1, 1, 1]},
            "0001": {"comp.typename": "SlotComponent", "sc.slotName": "Skin_A_FX",
                     "sc.template": "Skin_A_FX"},
            "0002": {"comp.typename": "NewSlotComponent", "slots": {
                "0000": {"name": "skin_gun_05", "transform": {"position": [0, 0, 0]}},
            }},
        },
    }
    rows = list(slot_records(node, None))
    assert [row[0] for row in rows] == ["Skin_A_hull", "Skin_A_FX", "skin_gun_05"]
    assert rows[0][1]["template"] == "Skin_A_Hull"
    assert rows[0][1]["transform"]["position"] == [1, 2, 3]
    assert rows[1][1]["transform"]["scale"] == [1, 1, 1]


def test_flatten_entities_descends_low_quality_wrapper():
    entities = {
        "Low": {
            "Skin_A_hull": {"item": "Skin_A_Hull"},
            "Skin_A_turret": {"item": "Skin_A_Turret"},
        },
        "Skin_A_gun": {"item": "Skin_A_Gun"},
    }
    assert dict(flatten_entities(entities)) == {
        "Skin_A_hull": {"item": "Skin_A_Hull"},
        "Skin_A_turret": {"item": "Skin_A_Turret"},
        "Skin_A_gun": {"item": "Skin_A_Gun"},
    }


def test_slot_candidates_keep_duplicates_and_alias_mask_or_template():
    transform = {"position": [0, 0, 0], "quaternion": [0, 0, 0, 1], "scale": [1, 1, 1]}
    gun_a = ({"name": "Skin_04_gun_01_mask", "transform": transform}, None, "gun_01_mask")
    gun_b = ({"name": "Skin_04_gun_01_mask", "transform": transform}, None, "gun_02_mask")
    hull = ({"name": "SlotType4", "template": "JagdPzIV_mskin", "transform": transform},
            None, "hull")
    slots = {"Skin_04_gun_01_mask": [gun_a, gun_b], "SlotType4": [hull]}
    assert resolve_slot_candidates(slots, "Skin_04_gun_01_mask") == [gun_a, gun_b]
    assert resolve_slot_candidates(slots, "Skin_04_gun_01") == [gun_a, gun_b]
    assert resolve_slot_candidates(slots, "JagdPzIV_mskin") == [hull]
    assert resolve_slot_candidates(slots, "missing") == []


def test_icon_crop_trims_transparent_canvas():
    image = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    for y in range(8):
        for x in range(8):
            image.putpixel((x, y), (255, 0, 0, 255))
    encoded = io.BytesIO()
    image.save(encoded, "WEBP", lossless=True)
    raw = encoded.getvalue()
    cropped, crop, source_size = crop_icon(raw)
    assert crop == [0, 0, 8, 8]
    assert source_size == [16, 16]
    result = Image.open(io.BytesIO(cropped))
    assert result.size == (8, 8)


def test_icon_without_padding_is_byte_exact():
    image = Image.new("RGBA", (8, 8), (0, 0, 255, 255))
    encoded = io.BytesIO()
    image.save(encoded, "WEBP", lossless=True)
    raw = encoded.getvalue()
    cropped, crop, source_size = crop_icon(raw)
    assert cropped == raw
    assert crop is None
    assert source_size == [8, 8]


def test_diagnostic_entity_ids_are_record_positions():
    result = {"body": {"attachmentSkins": [
        {"entity": "gatling_draw_silhouette", "sourceEntity": 2075363678336},
        {"entity": "turret", "sourceEntity": 2284492973632},
    ]}}
    stable = stable_source_entities(result)
    assert stable is result
    assert [r["sourceEntity"] for r in stable["body"]["attachmentSkins"]] == [0, 1]


def test_diagnostic_entity_ids_leave_scenes_without_skins_alone():
    result = {"preset": "plain", "body": {"attachmentSkins": []}}
    assert stable_source_entities(result) == {"preset": "plain", "body": {"attachmentSkins": []}}
    assert stable_source_entities({"preset": "plain"}) == {"preset": "plain"}


def test_hangar_only_never_changes_battle_and_keeps_legacy_scene_zero():
    import tempfile
    with tempfile.TemporaryDirectory() as directory:
        _verify_scopes(pathlib.Path(directory))


def _switch_graph():
    from test_attachment_action_queue import commands, connect, fn, literal
    nodes = commands(
        ("enter", "Event", {"ScenarioEventNode.eventName": "Added"}),
        ("switch", "Branch", {}),
        ("self", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentEntity"}),
        ("yes", "Function", fn("ActivateState", state=literal("int64", 1))),
        ("no", "Function", fn("ActivateState", state=literal("int64", 0))))
    connect(nodes, "enter", "event", "switch", "exec")
    for pin, name in [("true", "yes"), ("false", "no")]:
        connect(nodes, "switch", pin, name, "exec")
        connect(nodes, "self", "entity", name, "entity")
    return nodes


def _holder(nodes):
    return {"#sceneComponents": {"0": {"ssc.scripts": {"script": {"nodes": nodes}}}},
            "#hierarchy": [{"name": "hull", "components": {
                "0": {"comp.typename": "ScenarioComponent", "scenario.scriptId": "script"},
                "1": {"comp.typename": "StateSwitcherComponent", "ssc.activeState": 0,
                      "ssc.state0": "default", "ssc.state1": "equipped"}}}]}


def test_material_predicate_requires_a_bound_player_and_keeps_destruction_distinct():
    from attachment_preview_actions import attachment_actions, apply_attachment_preview, preview_states
    from attachment_preview_scenario import PresetScope
    from test_attachment_action_queue import commands, connect, fn, literal
    nodes = _switch_graph()
    nodes.update(commands(
        ("scene", "SceneInfo", {"scenarioSceneInfoNode.infoKind": "GetCurrentScene"}),
        ("tank", "Function", {**fn("GetPlayerTankComponent"), "scenarioFunctionNode.className": "Scene"}),
        ("config", "Function", {**fn("GetAppliedSkinMaterialConfigName"),
                                 "scenarioFunctionNode.className": "TankComponent"}),
        ("compare", "Function", {**fn("Compare"), "scenarioFunctionNode.className": "String",
                                  "defaults": {"2": literal("String", "Second")}}),
        ("dead", "Event", {"ScenarioEventNode.eventName": "Custom",
                           "defaults": {"Event Name": literal("String", "TankDeadInBattle")}})))
    for edge in [("scene", "scene", "tank", "scene"), ("tank", "result", "config", "tank"),
                 ("config", "result", "compare", "1"), ("compare", "result", "switch", "condition"),
                 ("dead", "event", "no", "exec")]:
        connect(nodes, *edge)
    body = _holder(nodes)
    assert "" in attachment_actions(body)[1]
    scope = PresetScope("Second", {})
    assert "destroyed" in preview_states(body, preset=scope)
    actions, pending = attachment_actions(body, preset=scope)
    assert not pending
    switch = body["#hierarchy"][0]["components"]["1"]
    apply_attachment_preview(body, actions, ())
    assert switch["ssc.activeState"] == 1
    apply_attachment_preview(body, actions, ("TankDeadInBattle",))
    assert switch["ssc.activeState"] == 0
    assert attachment_actions(body, preset=PresetScope("second", {}))[0][0].switch_index == 0
    nodes["tank"]["node"]["scenarioFunctionNode.className"] = "Other"
    assert "" in attachment_actions(body, preset=scope)[1]


def _verify_scopes(tmp_path):
    import json
    from unittest.mock import patch
    from export_tank_camouflage import export_preset

    slot = {"name": "holder", "transform": {"position": [0, 0, 0], "quaternion": [0, 0, 0, 1],
                                            "scale": [1, 1, 1]}}
    from test_attachment_action_queue import commands, connect, fn, literal
    nodes = _switch_graph()
    nodes.update(commands(("query", "Function", fn("FindChildByName", name=literal("String", "prop")))))
    connect(nodes, "self", "entity", "query", "entity")
    connect(nodes, "query", "result", "switch", "condition")
    scene = _holder(nodes)
    scene["#dataNodes"] = [{"configArchive_0": {"configName": "paint"}}]
    scene["#hierarchy"][0]["components"]["2"] = {"comp.typename": "NewSlotComponent", "slots": {"0": slot}}
    scene["#hierarchy"].append({"name": "turret", "#hierarchy": [{"name": "prop"}]})
    look = {"preset": "paint", "customEntities": {"holder": {"item": "prop", "hangarOnly": True}}}
    parts = {"prop": {"Path": "~res:/prop.sc2"}}
    for name in ("prop.sc2.dvpl", "prop.scg.dvpl"):
        (tmp_path / name).touch()
    installed = []

    def render(source, glb, *_args, **_kwargs):
        if source.name == "body.sc2.dvpl":
            installed.append(_kwargs["scene"]["#hierarchy"][0]["components"]["1"]["ssc.activeState"])
        return [glb.node(source.name)], {"meshes": 1, "tex_fail": []}, None

    with (patch("export_tank_camouflage.scene_at", return_value={"#hierarchy": []}),
          patch("export_tank_camouflage.export_visual", side_effect=render),
          patch("export_attachment_particles.export_attachment_particles", return_value=([], [], {}))):
        result = export_preset(tmp_path, tmp_path, tmp_path / "body.sc2.dvpl", scene, look, parts)
    assert result["previewStates"]["battle"]["scene"] == 0
    assert result["previewStates"]["garage"]["scene"] == 1
    assert installed == [0, 1]
    assert not result["partial"] and result["states"] == {"hull": 0}
    data = (tmp_path / "model.glb").read_bytes()
    doc = json.loads(data[20:20 + int.from_bytes(data[12:16], "little")])
    for index, names in enumerate([["body.sc2.dvpl"], ["body.sc2.dvpl", "prop.sc2.dvpl"]]):
        root, = doc["scenes"][index]["nodes"]
        assert [doc["nodes"][i]["name"] for i in doc["nodes"][root]["children"]] == names


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"{len(fns)} tests passed")
