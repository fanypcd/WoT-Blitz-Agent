"""Regression checks for version and inventory enforcement on a camouflage release."""
from pathlib import Path
import hashlib
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET

from camouflage_pack import export_files, install_tree
from export_tank_camouflage_pack import consolidate_previews, preview_entry


class CamouflagePackTests(unittest.TestCase):
    def test_preview_index_resolves_states_in_one_shared_glb(self):
        import struct
        import numpy as np
        from export_tank_glb import Glb

        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            folder = out / "models" / "19537" / "skin3_gb_vickers_light_105"
            folder.mkdir(parents=True)
            glb = Glb(share_payloads=True)
            positions = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=np.float32)
            scenes = []
            for scene in range(2):
                glb.image(("texture", scene), b"encoded image", "image/png")
                mesh = glb.mesh(positions, None, [], [0, 1, 2], None)
                node = glb.node("hull", mesh)
                scenes.append(glb.preview_scene([node], {"state": scene}, len(glb.animations)))
            data = glb.finish([], "test", preview_scenes=scenes)
            file = folder / "model.glb"
            file.write_bytes(data)
            size = struct.unpack_from("<I", data, 12)[0]
            doc = json.loads(data[20:20 + size])
            self.assertEqual(list(folder.iterdir()), [file])
            self.assertEqual(len(doc["scenes"]), 2)
            self.assertEqual(len(doc["meshes"]), 1)
            self.assertEqual(len(doc["accessors"]), 2)
            self.assertEqual(len(doc["bufferViews"]), 3)
            self.assertNotEqual(doc["scenes"][0]["nodes"], doc["scenes"][1]["nodes"])
            self.assertEqual(doc["images"][0]["bufferView"], doc["images"][1]["bufferView"])
            entry = preview_entry(out, folder, {"previewStates": {
                "garage": {"scene": 0, "partial": False},
                "destroyed": {"scene": 1, "partial": True},
            }})
            self.assertEqual(entry["file"], "models/19537/skin3_gb_vickers_light_105/model.glb")
            self.assertEqual(entry["states"]["destroyed"], {"scene": 1, "partial": True})

    def test_consolidate_previews_shares_identical_bytes_and_keeps_distinct_ones(self):
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp)
            keys = ["skin_x", "skin_x_1stauc_lot2", "skin_x_1stauc_lot3", "skin_y"]
            for key in keys:
                folder = out / "models" / "4481" / key
                folder.mkdir(parents=True)
                (folder / "model.glb").write_bytes(b"same bytes" if key.startswith("skin_x") else b"other bytes")
                (folder / "model.json").write_text("{}", encoding="utf-8")
            items = [{"key": key, "presets": {"4481": {"preview": {
                "file": f"models/4481/{key}/model.glb"}}}} for key in keys]
            shared = consolidate_previews(items, out)
            self.assertEqual(shared, {"sharedPreviews": 2, "sharedPreviewBytes": 20})
            for item in items[:3]:
                self.assertEqual(item["presets"]["4481"]["preview"]["file"],
                                 "models/4481/skin_x/model.glb")
            self.assertEqual(items[3]["presets"]["4481"]["preview"]["file"],
                             "models/4481/skin_y/model.glb")
            survivors = sorted(path.relative_to(out).as_posix()
                               for path in (out / "models").rglob("*") if path.is_file())
            self.assertEqual(survivors, ["models/4481/skin_x/model.glb", "models/4481/skin_x/model.json",
                                         "models/4481/skin_y/model.glb", "models/4481/skin_y/model.json"])

    def test_animation_mask_previews_preserve_rgb_and_original_alpha(self):
        from PIL import Image
        from export_tank_camouflage_media import export_animation_mask_previews

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            patterns = {key: {"file": f"patterns/{key}.png"} for key in ("opaque", "ordinary", "variant")}
            (root / "patterns").mkdir()
            for entry in patterns.values():
                Image.new("RGBA", (1, 1), (17, 31, 59, 0)).save(root / entry["file"])
            catalog = {"items": [
                {"appearance": {"colorMap": "opaque", "animation": {"isAnimated": True, "aniMask": True},
                                "override": {"uk": {"colorMap": "variant",
                                                    "animation": {"power": 2}}}}},
                {"appearance": {"texture": "ordinary", "animation": {"isAnimated": True}}},
            ]}
            self.assertEqual(export_animation_mask_previews(root, catalog, patterns), 2)
            self.assertNotIn("opaquePreviewFile", patterns["ordinary"])
            for key in ("opaque", "variant"):
                with Image.open(root / patterns[key]["opaquePreviewFile"]) as preview:
                    self.assertEqual(preview.mode, "RGB")
                    self.assertEqual(preview.getpixel((0, 0)), (17, 31, 59))
                with Image.open(root / patterns[key]["file"]) as source:
                    self.assertEqual(source.getpixel((0, 0)), (17, 31, 59, 0))

    def test_pvr3_mask_channel_follows_decoded_layout(self):
        from export_tank_camouflage import pvr3_mask_channel

        # 0x...6C decodes RGB (mask in R=G=B); 0x...61 decodes alpha-only.
        self.assertEqual(pvr3_mask_channel(0x80000006C), "R")
        self.assertEqual(pvr3_mask_channel(0x800000061), "A")
        self.assertIsNone(pvr3_mask_channel(0x800000000))

    def test_picker_order_uses_client_rarity_then_registration_id(self):
        from export_tank_camouflage import order_picker_items

        rows = {key: ET.fromstring(f"<{key}><group>{group}</group></{key}>")
                for key, group in (("basic", "standard"), ("first", "legendary"),
                                   ("second", "legendary"), ("engineered", "special"))}
        picker = {"groups": {"standard": {"rarity": 10}, "legendary": {"rarity": 40},
                             "special": {"rarity": 30}}}
        items = [{"key": key, "id": item_id} for key, item_id in (
            ("basic", 1), ("second", 99), ("engineered", 6), ("first", 20),
        )]
        order_picker_items(items, rows, picker)
        self.assertEqual([item["key"] for item in items], ["first", "second", "engineered", "basic"])

    def test_inventory_labels_keep_vehicle_names_separate(self):
        from export_tank_camouflage import appearance_text

        row = ET.fromstring("<skin><userString>#camouflage</userString></skin>")
        result = appearance_text(row, {"shortUserString": "#vehicle"}, {
            "en": {"#camouflage": "Paint name", "#vehicle": "Vehicle name"},
            "ru": {"#vehicle": "Native vehicle name"},
        })
        self.assertEqual(result["localizationKeys"]["name"], "#camouflage")
        self.assertEqual(result["names"]["en"], {"name": "Paint name", "shortVehicle": "Vehicle name"})
        self.assertEqual(result["names"]["ru"], {"shortVehicle": "Native vehicle name"})

    def test_installs_only_verified_same_build(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            source = root / "export"
            source.mkdir()
            entries = []
            for name in ("index.json", "catalog.json", "patterns.json", "resources.json", "masks.json", "icons.json"):
                content = json.dumps({"schema": 1, "gameVersion": "build-a release/11.22.0 WOTB_Win7"}).encode()
                (source / name).write_bytes(content)
                entries.append({"path": name, "bytes": len(content),
                                "sha256": hashlib.sha256(content).hexdigest()})
            (source / "inventory.json").write_text(json.dumps({"files": entries}), encoding="utf-8")
            version = {"game_version": "release/11.22.0", "new_game_version": "build-a release/11.22.0"}
            with self.assertRaisesRegex(ValueError, "does not match"):
                export_files(source, {**version, "new_game_version": "build-b release/11.22.0"})

            out = root / "pack"
            out.mkdir()
            files = export_files(source, version)
            copied = install_tree(source, out, files)
            self.assertEqual(len(copied), 7)
            for path in copied:
                self.assertEqual(path.read_bytes(), (source / path.name).read_bytes())
            with self.assertRaisesRegex(ValueError, "already installed"):
                install_tree(source, out, files)

            (source / "patterns.json").write_bytes(b"unexpected")
            with self.assertRaisesRegex(ValueError, "inventory mismatch"):
                export_files(source, version)

    def test_runtime_export_resolves_vehicle_masks_to_published_png(self):
        from export_tank_camouflage_media import export_runtime, write_inventory

        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "full"
            out = Path(temp) / "runtime"
            out.mkdir()
            raw = "source/3d/Mask.dx11.dds.dvpl"
            png = "masks/decoded.png"
            docs = {
                "index.json": {"schema": 1, "resources": "resources.json",
                               "counts": {"sourceFiles": 1}, "items": [{"key": "test"}]},
                "resources.json": {},
                "catalog.json": {},
                "patterns.json": {},
                "icons.json": {},
                "masks.json": {raw: {"file": png, "pngChannels": {"decalmask": "R"}}},
                "vehicles/1.json": {"sourceScene": None, "masks": [
                    {"masks": {"decalmask": {"file": raw, "reference": "Mask.tex"}}}]},
            }
            for name, data in {**{name: json.dumps(doc).encode() for name, doc in docs.items()},
                               raw: b"client", png: b"decoded"}.items():
                file = source / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_bytes(data)
            write_inventory(source)
            export_runtime(source, out)
            published = json.loads((out / "vehicles/1.json").read_bytes())
            binding = published["masks"][0]["masks"]["decalmask"]
            self.assertEqual(binding, {"file": png, "reference": "Mask.tex",
                                       "source": raw.removeprefix("source/"), "pngChannel": "R"})
            self.assertNotIn("sourceScene", published)
            self.assertEqual((out / png).read_bytes(), b"decoded")
            self.assertFalse((out / "source").exists())
            self.assertFalse((out / "resources.json").exists())
            self.assertIn(out / png, export_files(out))


if __name__ == "__main__":
    unittest.main()
