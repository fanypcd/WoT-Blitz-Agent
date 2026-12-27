"""Regression tests for the garage mount and client heightmap contracts."""
import math
import io
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

from export_tank_garage import (
    GlbBuilder, MaterialLibrary, add_pbr_terrain, apply_alpha_mask, forward_material, garage_scene_lighting,
    garage_lightmap_slot, garage_lightmap_uvs,
    garage_material, height_grid, spawn_points, texture_index, triangle_indices, uses_pbr_textures,
    viewer_transform, visible_entities,
)


def transform_component(translation):
    return {"comp.typename": "TransformComponent", "tc.worldTranslation": translation}


def spawn(number, translation):
    return {"components": {
        "0": transform_component(translation),
        "1": {"comp.typename": "UserComponent"},
        "2": {"comp.typename": "CustomPropertiesComponent",
              "cpc.properties.archive": {"type": "spawnpoint", "pointNumber": number}},
    }}


def material_property(*values):
    return {"$bytes": (bytes([len(values) - 1, 1, 0, 0, 0]) + struct.pack(f"<{len(values)}f", *values)).hex()}


class TankGarageTests(unittest.TestCase):
    def test_native_joints_and_baked_meshes_share_one_world_basis(self):
        from export_tank_glb import quat_mat
        for rotation in [[0, 0, 0, 1], [.5, .5, -.5, .5]]:
            trs = {"translation": [1, 2, 3], "rotation": rotation, "scale": [2, 3, 4]}
            baked = viewer_transform(trs)
            animated = viewer_transform(trs, native_mesh=True)
            v = np.array([4., -3., 2.])
            a = quat_mat(animated["rotation"]) @ (v * animated["scale"]) + animated["translation"]
            b = quat_mat(baked["rotation"]) @ (np.array([v[0], v[2], -v[1]]) * baked["scale"]) + baked["translation"]
            np.testing.assert_allclose(a, b, atol=1e-10)

    def test_viewer_transform_and_placement_preserve_axis(self):
        half = math.sqrt(0.5)
        self.assertEqual(viewer_transform({
            "translation": [2, 3, 4], "rotation": [0, 0, half, half], "scale": [5, 6, 7],
        }), {"translation": [2, 4, -3], "rotation": [0, half, 0, half], "scale": [5, 7, 6]})
        scene = {"#hierarchy": [spawn(2, [1, 2, 3]), spawn(1, [4, 5, 6])]}
        points = spawn_points(scene, "platoon")
        self.assertEqual([p["pointNumber"] for p in points], [1, 2])
        self.assertEqual(points[0]["translation"], [4, 6, -5])
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            spawn_points({"#hierarchy": [spawn(1, [2, 3, 4]), spawn(1, [1, 2, 3])]}, "platoon")

    def test_states_follow_authored_names(self):
        state = {"comp.typename": "StateSwitcherComponent", "ssc.activeState": 1,
                 "ssc.statesCount": 2, "ssc.state0": "closed", "ssc.state1": "open"}
        scene = {"#hierarchy": [{"name": "door", "components": {"0": state}, "#hierarchy": [
            {"name": "closed"}, {"name": "open"}, {"name": "frame"},
        ]}]}
        self.assertEqual([obj["name"] for obj, _ in visible_entities(scene)], ["door", "open", "frame"])
        state["ssc.activeState"] = -1
        self.assertEqual(list(visible_entities(scene)), [])

    def test_tiled_heightmap_keeps_client_axis_and_exact_samples(self):
        source = np.arange(32**2, dtype="<u2").reshape(32, 32)
        blocks = source.reshape(2, 16, 2, 16).transpose(0, 2, 1, 3).tobytes()
        payload = struct.pack("<II", 32, 16) + blocks
        np.testing.assert_array_equal(height_grid(payload), source)
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            height_grid(payload[:-2])

    def test_speedtree_draw_ranges_use_declared_triangle_count(self):
        first = [0, 1, 2, 2, 1, 3]
        alternate = [2, 1, 3, 0, 1, 2]
        variants = first + alternate * 7
        group = {"primitiveCount": 2, "rhi_primitiveType": 1, "vertexCount": 4,
                 "indexCount": len(variants), "indexFormat": 0}
        group["indices"] = {"$bytes": struct.pack("<48H", *variants).hex()}
        self.assertEqual(triangle_indices(group, "SpeedTreeObject"), first)
        with self.assertRaisesRegex(ValueError, "declared triangle count"):
            triangle_indices(group, "Mesh")
        variants[-1] = 3
        group["indices"] = {"$bytes": struct.pack("<48H", *variants).hex()}
        with self.assertRaisesRegex(ValueError, "declared triangle count"):
            triangle_indices(group, "SpeedTreeObject")

    def test_pbr_lightmap_puts_ambient_occlusion_in_gltf_red_without_flipping(self):
        image = np.array([[[20, 90, 0, 255]], [[220, 190, 0, 255]]], dtype=np.uint8)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            (root / "baked.dx11.dds.dvpl").touch()
            glb = GlbBuilder()
            desc = {"textures": {"pbrLightmap": "baked.tex"}}
            missing = set()
            with (patch("export_tank_garage.load_payload", return_value=b"DDS "),
                  patch("export_tank_garage.decode_tank_dds", return_value=(image, "DXT5nm"))):
                garage_material(glb, root, root, desc, "pbr", {"SHADOW_RECEIVER"},
                                None, "pbrLightmap", missing)
            self.assertFalse(missing)
            mat = glb.materials[0]
            self.assertEqual(mat["occlusionTexture"], {"index": 0, "texCoord": 1})
            self.assertEqual(mat["extras"], {"wotbGarageLightmap": "pbrLightmap", "wotbGarageReceivesShadow": True})
            with Image.open(io.BytesIO(glb.buffer)) as decoded:
                self.assertEqual([decoded.getpixel((0, y)) for y in range(2)], [(90, 20, 0), (190, 220, 0)])

    def test_normal_and_color_export_share_client_row_order(self):
        rows = np.array([[[125, 100, 0, 255]], [[138, 144, 0, 255]]], dtype=np.uint8)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            (root / "surface.dx11.dds.dvpl").touch()
            with (patch("export_tank_garage.load_payload", return_value=b"DDS "),
                  patch("export_tank_garage.decode_tank_dds", return_value=(rows, "DXT5nm")),
                  patch("export_tank_garage.decode_dds", return_value=Image.fromarray(rows[::-1]))):
                for role in ("normal", "color"):
                    glb = GlbBuilder()
                    self.assertEqual(texture_index(glb, root, root, "surface.tex", False, set(), role), 0)
                    with Image.open(io.BytesIO(glb.buffer)) as decoded:
                        self.assertEqual([decoded.getpixel((0, y))[:2] for y in range(2)],
                                         [(125, 100), (138, 144)])

    def test_garage_sun_and_environment_preserve_source_orientation(self):
        scene = {"#sceneComponentSets": {"Default": [
            {"comp.typename": "DirectionalLightComponent",
             "light": {"intensity": 8, "color.r": 1, "color.g": 0.9, "color.b": 0.75},
             "transformNode": {"transform": {"quaternion": [0, 0, 0, 1]}}},
            {"comp.typename": "DirectionalShadowComponent", "shadowConfigHigh": {
                "directionalShadowConfig": {"ranges.x": 9},
            }},
            {"comp.typename": "IBLComponent", "ibl.enableIBL": True,
             "ibl.specular": "IBL/specular.tex", "ibl.environmentMultiplier": 2},
        ]}}
        faces = [np.full((4, 4, 3), i / 8, dtype=np.float32) for i in range(6)]
        glb = GlbBuilder()
        with tempfile.TemporaryDirectory() as temp:
            environment = Path(temp) / "hangar" / "environment.webp"
            with (patch("export_tank_garage.texture_payload", return_value=b"cube") as payload,
                  patch("export_tank_garage.decode_dds_cube", return_value=(4, 3, faces))):
                lighting = garage_scene_lighting(glb, Path(), Path(), scene, environment)
            with Image.open(environment) as standalone:
                self.assertEqual(standalone.format, "WEBP")
                self.assertEqual(standalone.size, (32, 16))
        payload.assert_called_once_with(Path(), Path(), "IBL/specular.tex")
        self.assertEqual(lighting, {"version": 1, "direction": [0.0, 0.0, 1.0],
                                    "color": [1, 0.9, 0.75], "intensity": 8, "shadowRange": 9,
                                    "environment": 0, "environmentIntensity": 2,
                                    "environmentGamma": 1.0, "environmentGroundFactor": 0.0})
        with Image.open(io.BytesIO(glb.buffer)) as panorama:
            self.assertEqual(panorama.size, (32, 16))
            # GLTFLoader uploads embedded rows in file order (flipY=false)
            # while three's equirect lookup takes v=1 as up, so the exporter
            # flips the scene-Y-up image: the last row carries the zenith sky
            # and the first row the ground. With groundFactor=0 the client
            # response (saturate(N.z)) zeroes the lower hemisphere and keeps
            # the zenith texel; near the horizon it dims the source badly.
            self.assertEqual(panorama.getpixel((16, 15)), (127,) * 3)
            self.assertEqual(panorama.getpixel((16, 0)), (0,) * 3)
            self.assertLess(panorama.getpixel((16, 8))[0], 10)

    def test_lightmap_atlas_uses_the_active_shader_coordinates(self):
        mat = {"properties": {
            "uvScale": material_property(2.0, 4.0), "uvOffset": material_property(0.5, -0.25),
            "pbrUvScale": material_property(0.5, 0.25), "pbrUvOffset": material_property(0.125, 0.5),
        }}
        uvs = [(0.5, 0.25)]
        defines = {"PBR_LIGHTMAP", "MATERIAL_LIGHTMAP"}
        modern = garage_lightmap_slot("pbr", defines)
        legacy = garage_lightmap_slot("materials", defines)
        decal = garage_lightmap_slot("materials", {"MATERIAL_DECAL"})
        self.assertEqual(garage_lightmap_uvs(uvs, mat, modern), [(0.375, 0.5625)])
        self.assertEqual(garage_lightmap_uvs(uvs, mat, legacy), [(1.5, 0.75)])
        self.assertEqual(garage_lightmap_uvs(uvs, mat, decal), uvs)
        self.assertEqual(garage_lightmap_uvs(uvs, {"properties": {}}, modern), [(0.0, 0.0)])
        self.assertIsNone(garage_lightmap_slot("pbr", {"MATERIAL_LIGHTMAP"}))

    def test_alpha_mask_multiplies_albedo_alpha_in_source_row_order(self):
        header = bytearray(52)
        header[:4] = b"PVR\x03"
        header[8:16] = b"a\0\0\0\x08\0\0\0"
        struct.pack_into("<II", header, 24, 2, 1)
        struct.pack_into("<I", header, 44, 1)
        image = Image.fromarray(np.array([[[5, 10, 15, 128]], [[25, 28, 30, 255]]], dtype=np.uint8))
        result = apply_alpha_mask(image, bytes(header) + bytes([200, 50]), "background_mask.tex")
        self.assertEqual([result.getpixel((0, y)) for y in range(2)],
                         [(5, 10, 15, 100), (25, 28, 30, 50)])
        header[8] = ord("l")
        with self.assertRaisesRegex(ValueError, "Unsupported garage A8"):
            apply_alpha_mask(image, bytes(header) + bytes([200, 50]), "background_mask.tex")

    def test_pbr_terrain_exports_native_layers_and_blend_parameters(self):
        source = {
            "tileAlbedoHeightArray": (("color", "DX10/dxgi78"), (17, 23, 54, 144)),
            "tileNormalArray": (("normal", "DXT5nm"), (101, 155, 0, 255)),
            "tileRoughnessAOArray": (("surface", "DXT5nm"), (198, 210, 0, 255)),
        }
        textures = {slot: {"basePath": kind + "_0.tex", "arrayPaths": [f"{kind}_{i}.tga" for i in range(4)]}
                    for slot, ((kind, _), _) in source.items()}
        textures.update({slot: slot + ".tex"
                         for slot in ("pbrLandscapeLightmap", "tileMaskHeightBlend", "pbrAlbedoRoughnessMap")})
        desc = {"textures": textures, "properties": {
            "textureTiling": material_property(30.0, 20.0),
            "tileScale1": material_property(0.25),
            "heightMapScaleColor": material_property(1.0, 0.5, 0.25, 0.0),
        }}
        decoded = {kind: (np.array([[rgba]], dtype=np.uint8), tag) for ((kind, tag), rgba) in source.values()}
        glb = GlbBuilder()
        material = {"extras": {}}
        with (patch("export_tank_garage.texture_payload", side_effect=lambda _g, _d, path: path.encode()),
              patch("export_tank_garage.decode_tank_dds", side_effect=lambda raw: decoded[raw.decode().split("_")[0]]),
              patch("export_tank_garage.texture_index", side_effect=[8, 9, 10])):
            add_pbr_terrain(glb, Path(), Path(), desc, {"LANDSCAPE_PBR"}, material, set())
        terrain = material["extras"]["wotbGarageTerrain"]
        self.assertEqual(terrain["albedoHeight"], [4, 5, 6, 7])
        self.assertEqual(terrain["surface"], [0, 1, 2, 3])
        self.assertEqual(terrain["tiling"], (30.0, 20.0))
        self.assertEqual(terrain["scales"], [1.0, 0.25, 1.0, 1.0])
        self.assertEqual(terrain["heightScale"], (1.0, 0.5, 0.25, 0.0))
        self.assertEqual(material["occlusionTexture"], {"index": 10, "texCoord": 0})
        for texture, expected in ((0, (101, 155, 198, 210)), (4, (17, 23, 54, 144))):
            view = glb.buffer_views[glb.images[texture]["bufferView"]]
            start = view["byteOffset"]
            with Image.open(io.BytesIO(glb.buffer[start:start + view["byteLength"]])) as image:
                self.assertEqual(image.getpixel((0, 0)), expected)

    def test_instance_overrides_parent_including_explicit_disabled_flags(self):
        parent = {"##name": "NMaterial", "#id": {"$bytes": struct.pack("<Q", 1).hex()},
                  "fxName": "~res:/Materials/StandardLightmapAllQualities.material",
                  "textures": {"baseColorMap": "parent.tex", "baseNormalMap": "normal.tex"},
                  "properties": {"pbrUvScale": material_property(1.0, 1.0)},
                  "flags": {"PBR_LIGHTMAP": 1}, "enabledPresets": {"AlphaTest": True}}
        child = {"##name": "NMaterial", "#id": {"$bytes": struct.pack("<Q", 2).hex()},
                 "parentMaterialKey": 1, "textures": {"baseColorMap": "instance.tex"},
                 "properties": {"pbrUvScale": material_property(0.25, 0.25)},
                 "flags": {"PBR_LIGHTMAP": 0}, "enabledPresets": {"AlphaTest": False}}
        scene = {"#dataNodes": [parent, child]}
        mat = MaterialLibrary(scene, instance_overrides=True).resolve(2)
        self.assertEqual(mat["textures"], {"baseColorMap": "instance.tex", "baseNormalMap": "normal.tex"})
        self.assertEqual(mat["properties"], child["properties"])
        self.assertEqual(mat["flags"], child["flags"])
        self.assertEqual(mat["presets"], child["enabledPresets"])
        self.assertEqual(mat["fxName"], parent["fxName"])
        self.assertEqual(MaterialLibrary(scene).resolve(2)["textures"], parent["textures"])

    def test_ultra_template_selects_pbr_shader_and_its_alpha_threshold(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            (root / "template.material").write_text(
                "MaterialTemplate:\n    HIGH: high.material\n    ULTRA: ultra.material\n", encoding="utf-8")
            (root / "ultra.material").write_text(
                "Material:\n    Shader: Shaders/pbr\n    UniqueDefines: [PBR_TEXTURE_SET]\n"
                "    Presets:\n        AlphaTest:\n            UniqueDefines: [ALPHATEST, ALPHATESTVALUE]\n",
                encoding="utf-8")
            mat = {"fxName": "~res:/template.material", "presets": {"AlphaTest": True}}
            shader, defines = forward_material(root, mat)
            self.assertTrue(uses_pbr_textures(shader, defines))
            glb = GlbBuilder()
            garage_material(glb, root, root, mat, shader, defines, None, None, set())
            self.assertEqual(glb.materials[0]["alphaCutoff"], 0.0)
            mat["properties"] = {"alphatestThreshold": material_property(0.25)}
            garage_material(glb, root, root, mat, shader, defines, None, None, set())
            self.assertEqual(glb.materials[1]["alphaCutoff"], 0.25)


if __name__ == "__main__":
    unittest.main()
