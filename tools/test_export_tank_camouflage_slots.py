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


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"{len(fns)} tests passed")