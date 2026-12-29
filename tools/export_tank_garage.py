#!/usr/bin/env python3
"""Export the installed client's garage scenes for the armor viewer."""
from __future__ import annotations

import argparse
from collections import Counter
import io
import json
import math
from pathlib import Path
import struct
import sys

import numpy as np
from PIL import Image, ImageChops
import yaml

_TOOLS_DIR = Path(__file__).resolve().parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

from common_io import atomic_output_dir  # noqa: E402

from export_map_glb import (
    GlbBuilder, MaterialLibrary, _prop_floats, component_by_type, components_of,
    compute_normals, decode_bytes, decode_dds, decode_group_uvs, decode_polygon_indices,
    decode_polygon_normals, decode_polygon_positions, decode_pvr3,
    iter_entities_recursive, load_payload, read_sc2, read_scg, world_transform,
)
from export_map_lighting import sun_direction_from_quaternion
from export_map_ambient_sprites import export_scene_ambient_sprites
from export_map_mesh_particles import MapMeshParticleExporter
from export_map_motion import collect_map_motion, collect_inline_animations, write_map_motion, write_inline_animations
from forward_material import forward_material
from export_tank_camouflage import decoded, write_json
from export_tank_camouflage_media import write_inventory
from export_tank_glb import _prep_texture, decode_dds as decode_tank_dds, default_game_data, ka_id
from wotb_cube import apply_ibl_response, cube_to_equirect, decode_dds_cube


DEFAULT_GARAGE = "hangar_main_2022"
GARAGE_NAMES = {
    "hangar": {"en": "Classic Garage", "zh-Hans": "经典车库"},
    "hangar_main_2022": {"en": "Main Garage", "zh-Hans": "主车库"},
    "hangar_platoon22": {"en": "Platoon Garage", "zh-Hans": "组队车库"},
    "hangar_halloween_2026": {"en": "Halloween Garage", "zh-Hans": "万圣节车库"},
    "hangar_collab_2026": {"en": "Collaboration Garage", "zh-Hans": "联动车库"},
    "ny_2027": {"en": "Holiday Garage", "zh-Hans": "节日车库"},
}
STATIC_OBJECTS = {"Mesh", "SkinnedMesh", "SpeedTreeObject"}
TEXTURE_SUFFIXES = (".dx11.dds.dvpl", ".dds.dvpl", ".dx11.pvr.dvpl", ".pvr.dvpl")


def viewer_vector(x, y, z):
    return [x, z, -y]


def viewer_transform(transform: dict, *, native_mesh=False) -> dict:
    x, y, z, w = transform["rotation"]
    if native_mesh:
        # The motion writer and inverse binds use DAVA coordinates. Apply
        # the basis once above the joints, leaving local vertices unchanged.
        half = math.sqrt(.5)
        return {"translation": viewer_vector(*transform["translation"]),
                "rotation": [half * v for v in (x - w, y + z, z - y, w + x)],
                "scale": transform["scale"]}
    sx, sy, sz = transform["scale"]
    return {
        "translation": viewer_vector(*transform["translation"]),
        # Conjugation by the basis rotation maps the quaternion's vector part.
        "rotation": [x, z, -y, w],
        "scale": [sx, sz, sy],
    }


def spawn_points(scene: dict, garage_id: str) -> list[dict]:
    points = []
    for path, entity in iter_entities_recursive(scene):
        custom = component_by_type(entity, "CustomPropertiesComponent") or {}
        archive = custom.get("cpc.properties.archive", {})
        if archive.get("type") == "spawnpoint" and component_by_type(entity, "UserComponent"):
            points.append({"pointNumber": archive.get("pointNumber", 1), "source": path,
                           **viewer_transform(world_transform(entity))})
    if garage_id == "hangar" and not points:
        # The legacy lobby loads hv1 directly and provides no authored spawn marker.
        # The armor viewer uses its scene origin as the documented fallback.
        return [{"pointNumber": 1, "source": "scene-origin",
                 "translation": [0, 0, 0], "rotation": [0, 0, 0, 1], "scale": [1, 1, 1]}]
    ids = [point["pointNumber"] for point in points]
    if any(type(number) is not int for number in ids) or len(set(ids)) != len(ids) or 1 not in ids:
        raise ValueError(f"{garage_id}: missing or ambiguous authored garage spawnpoint {ids!r}")
    return sorted(points, key=lambda point: point["pointNumber"])


def visible_entities(parent: dict):
    children = parent.get("#hierarchy") or []
    for entity in children:
        if entity.get("visibility", 0) & 3:
            continue
        switcher = component_by_type(entity, "StateSwitcherComponent")
        if switcher is None:
            yield entity, 0
            yield from visible_entities(entity)
            continue
        active = switcher["ssc.activeState"]
        if active < 0:
            continue
        declared = {switcher[f"ssc.state{i}"] for i in range(switcher["ssc.statesCount"])}
        active_name = switcher[f"ssc.state{active}"]
        selected = [child for child in entity.get("#hierarchy", []) if child.get("name") == active_name]
        if len(selected) != 1:
            raise ValueError(f"Ambiguous active garage state {entity.get('name')!r}: {active_name!r}")
        active_children = [child for child in entity.get("#hierarchy", [])
                           if child.get("name") == active_name or child.get("name") not in declared]
        yield entity, active
        yield from visible_entities({"#hierarchy": active_children})


def resource_path(game: Path, directory: Path, reference: str) -> Path:
    if reference.startswith("~res:/"):
        path = game / reference.removeprefix("~res:/")
    else:
        path = directory / reference
    path = path.resolve()
    if not path.is_relative_to(game):
        raise ValueError(f"Garage resource path leaves client Data: {reference!r}")
    return path


def garage_lightmap_slot(shader: str, defines: set[str]) -> str | None:
    if shader == "pbr" and "PBR_LIGHTMAP" in defines:
        return "pbrLightmap"
    if shader == "materials":
        if "MATERIAL_DECAL" in defines:
            return "decal"
        if "MATERIAL_LIGHTMAP" in defines:
            return "lightmap"
    return None


def garage_lightmap_uvs(uvs: list, desc: dict, slot: str | None) -> list:
    # pbr-vp.sl and materials-vp.sl declare independent atlas transforms.
    # MATERIAL_DECAL samples the mesh's original UV1 in the base variant.
    if slot == "pbrLightmap":
        scale, offset = "pbrUvScale", "pbrUvOffset"
    elif slot == "lightmap":
        scale, offset = "uvScale", "uvOffset"
    else:
        return uvs
    sx, sy = _prop_floats(desc, scale, (0.0, 0.0))
    ox, oy = _prop_floats(desc, offset, (0.0, 0.0))
    return [(u * sx + ox, v * sy + oy) for u, v in uvs]


def texture_payload(game: Path, directory: Path, reference: str) -> bytes | None:
    path = resource_path(game, directory, reference).with_suffix("")
    file = next((Path(str(path) + suffix) for suffix in TEXTURE_SUFFIXES
                 if Path(str(path) + suffix).is_file()), None)
    return load_payload(file) if file is not None else None


def apply_alpha_mask(image: Image.Image, payload: bytes | None, reference: str) -> Image.Image:
    # materials-fp.sl multiplies the source albedo alpha by FP_A8(alphamask).
    if not payload or payload[:4] != b"PVR\x03" or payload[8:16] != b"a\0\0\0\x08\0\0\0":
        raise ValueError(f"Unsupported garage A8 alpha mask: {reference}")
    mask = decode_pvr3(payload)
    if mask is None or mask.size != image.size:
        raise ValueError(f"Garage A8 alpha mask does not match the base color: {reference}")
    rgba = image.convert("RGBA")
    top_down_alpha = mask.getchannel("A").transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    rgba.putalpha(ImageChops.multiply(rgba.getchannel("A"), top_down_alpha))
    return rgba


def texture_index(glb: GlbBuilder, game: Path, directory: Path, reference: str,
                  alpha: bool, missing: set[str], role: str = "color",
                  *, alpha_mask: str | None = None) -> int | None:
    key = ("garage", reference, alpha, role, alpha_mask)
    if key in glb._tex_by_key:
        return glb._tex_by_key[key]
    diagnostic = f"{role}:{reference}"
    if diagnostic in missing:
        return None
    payload = texture_payload(game, directory, reference)
    image = None
    if payload is not None:
        if role in ("pbrLightmap", "normal", "roughnessMetallic", "roughnessAO"):
            array, kind = decode_tank_dds(payload)
            packed = kind in ("DXT5nm", "DX10/dxgi82", "DX10/dxgi83", "DX10/dxgi84")
            if array is not None:
                if role == "pbrLightmap" and packed:
                    # DAVA FP_SWIZZLE gives (directional, AO). glTF AO samples R;
                    # the viewer reads directional shadow from the paired G channel.
                    image = Image.fromarray(array[..., [1, 0, 2]])
                elif role == "normal":
                    image = Image.fromarray(_prep_texture(array, "normal", packed_pair=packed))
                elif role == "roughnessMetallic" and packed:
                    image = Image.fromarray(_prep_texture(array, "metallicRoughness", packed_pair=True))
                elif role == "roughnessAO" and packed:
                    image = Image.fromarray(array[..., [1, 0, 2]])
        else:
            image = decode_dds(payload) if payload.startswith(b"DDS ") else decode_pvr3(payload)
            if image is not None:
                # Map decoders return bottom-up rows. The tank DDS decoder
                # above already preserves source row order for glTF UVs.
                image = image.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    if image is None:
        missing.add(diagnostic)
        return None
    if alpha_mask is not None:
        image = apply_alpha_mask(image, texture_payload(game, directory, alpha_mask), alpha_mask)
    buffer = io.BytesIO()
    image.convert("RGBA" if alpha else "RGB").save(buffer, "PNG", compress_level=3)
    return glb.add_texture(key, buffer.getvalue(), "image/png")


def garage_material(glb: GlbBuilder, game: Path, directory: Path, desc: dict,
                    shader: str, defines: set[str], albedo: str | None,
                    lightmap_slot: str | None, missing: set[str], *, alpha_mask: str | None = None) -> int:
    textures = desc.get("textures") or {}
    sky = shader == "skyobject-materials"
    alpha_mode = ("BLEND" if "ALPHABLEND" in defines else
                  "MASK" if "ALPHATEST" in defines else "OPAQUE")
    pbr = {"metallicFactor": 0.0, "roughnessFactor": 1.0}
    tint_property = ("baseColorFactor" if shader == "pbr" else
                     "flatColor" if {"FLATCOLOR", "FLATALBEDO"} & defines else None)
    if tint_property and tint_property in (desc.get("properties") or {}):
        tint = _prop_floats(desc, tint_property, (1.0, 1.0, 1.0, 1.0))
        pbr["baseColorFactor"] = [min(max(x, 0.0), 1.0) for x in tint]
    material = {"name": desc.get("materialName") or "Material", "pbrMetallicRoughness": pbr,
                "alphaMode": alpha_mode, "doubleSided": True,
                "extras": {"wotbGarageReceivesShadow": "SHADOW_RECEIVER" in defines and not sky}}
    if alpha_mode == "MASK":
        material["alphaCutoff"] = (_prop_floats(desc, "alphatestThreshold", (0.0,))[0]
                                   if "ALPHATESTVALUE" in defines else 0.5)
    if albedo is not None:
        tex = texture_index(glb, game, directory, albedo, alpha_mode != "OPAQUE", missing, alpha_mask=alpha_mask)
        if tex is not None:
            pbr["baseColorTexture"] = {"index": tex}
            if sky:
                material["emissiveTexture"] = pbr.pop("baseColorTexture")
                pbr["baseColorFactor"] = [0.0, 0.0, 0.0, 1.0]
                material["emissiveFactor"] = [1.0, 1.0, 1.0]
    if albedo is not None and "baseNormalMap" in textures and uses_pbr_textures(shader, defines):
        normal = textures["baseNormalMap"]
        tex = texture_index(glb, game, directory, normal, False, missing, "normal")
        if tex is not None:
            material["normalTexture"] = {"index": tex}
            if "normalScale" in (desc.get("properties") or {}):
                material["normalTexture"]["scale"] = _prop_floats(desc, "normalScale", (1.0,))[0]
    foliage_surface = None
    if albedo is not None and uses_pbr_textures(shader, defines):
        slot, role = ("baseRMMap", "roughnessMetallic") if shader == "pbr" else ("roughnessAOMap", "roughnessAO")
        reference = textures.get(slot)
        if reference:
            index = texture_index(glb, game, directory, reference, False, missing, role)
            if index is not None:
                pbr["metallicRoughnessTexture"] = {"index": index}
                if shader == "pbr":
                    roughness, metallic = _prop_floats(desc, "roughnessMetallicFactor", (1.0, 1.0))
                    pbr["metallicFactor"] = min(max(metallic, 0.0), 1.0)
                    pbr["roughnessFactor"] = min(max(roughness, 0.0), 1.0)
                else:
                    foliage_surface = index
    lightmap = textures.get(lightmap_slot)
    if lightmap:
        role = "pbrLightmap" if lightmap_slot == "pbrLightmap" else "legacyLightmap"
        tex = texture_index(glb, game, directory, lightmap, False, missing, role)
        if tex is not None:
            material["occlusionTexture"] = {"index": tex, "texCoord": 1}
            material["extras"]["wotbGarageLightmap"] = role
    if foliage_surface is not None and "occlusionTexture" not in material:
        material["occlusionTexture"] = {"index": foliage_surface}
    glb.materials.append(material)
    return len(glb.materials) - 1


def uses_pbr_textures(shader: str, defines: set[str]) -> bool:
    return ((shader == "pbr" and "PBR_TEXTURE_SET" in defines)
            or (shader == "speedtree-materials" and "PBR_SPEEDTREE" in defines))


def garage_particle_fog(scene: dict, directory: Path) -> dict | None:
    """Only the default scene's static, distance-only vertex fog."""
    config = [c for c in scene["#sceneComponentSets"]["Default"]
              if c.get("comp.typename") == "SceneRenderConfigComponent"]
    if len(config) != 1:
        return None
    row, = config
    if row.get("VERTEX_FOG") is False:
        return {"mode": "off"}
    if (row.get("VERTEX_FOG") is not True or row.get("FOG_ATMOSPHERE", False) is not False
            or row.get("FOG_HALFSPACE", False) is not False or any(directory.rglob("dynamic_fog.yaml*"))):
        return None

    def finite(value):
        return type(value) in (float, int) and math.isfinite(value)

    # vp-fog-props.slh:7 supplies the default limit. The RGB uniform is
    # the original scene value, without a texture transfer function.
    color, limit = row.get("fogColor"), row.get("fogLimit", 1.)
    if (not isinstance(color, list) or len(color) != 4 or not all(map(finite, color))
            or not finite(limit) or not 0 <= limit <= 1):
        return None
    if row.get("FOG_LINEAR") is True:
        start, end = row.get("fogStart"), row.get("fogEnd")
        if finite(start) and finite(end) and 0 <= start < end:
            return dict(mode="linear", color=color[:3], limit=limit, start=start, end=end)
    elif row.get("FOG_LINEAR", False) is False:
        density = row.get("fogDensity")
        if finite(density) and density >= 0:
            return dict(mode="exponential", color=color[:3], limit=limit, density=density)
    return None


def garage_scene_lighting(glb: GlbBuilder, game: Path, directory: Path, scene: dict,
                          environment_out: Path | None = None) -> dict:
    components = {entry["comp.typename"]: entry for entry in scene["#sceneComponentSets"]["Default"]}
    directional = components["DirectionalLightComponent"]
    sun = directional["light"]
    orientation = directional["transformNode"]["transform"]["quaternion"]
    shadow = components["DirectionalShadowComponent"]["shadowConfigHigh"]["directionalShadowConfig"]
    probe = components["IBLComponent"]
    lighting = {
        "version": 1,
        "direction": viewer_vector(*sun_direction_from_quaternion(orientation)),
        "color": [sun[f"color.{ch}"] for ch in "rgb"],
        "intensity": sun["intensity"],
        "shadowRange": shadow["ranges.x"],
    }
    fog = garage_particle_fog(scene, directory)
    if fog is not None:
        lighting["particleFog"] = fog
    if probe["ibl.enableIBL"]:
        reference = probe["ibl.specular"]
        payload = texture_payload(game, directory, reference)
        cube = decode_dds_cube(payload) if payload is not None else None
        if cube is None:
            raise ValueError(f"Invalid garage IBL cube: {reference}")
        size, _, faces = cube
        gamma = probe.get("ibl.environmentGamma", 1.0)
        ground_factor = probe.get("ibl.environmentGroundFactor", 0.0)
        if not all(isinstance(value, (int, float)) and math.isfinite(value)
                   for value in (gamma, ground_factor)):
            raise ValueError(f"Invalid garage IBL response in {reference}")
        # Replay maps use (-x,z,y); garages use (x,z,-y). Their panorama bases
        # differ by a half-turn about viewer Y.
        width = size * 8
        panorama = apply_ibl_response(cube_to_equirect(faces, width), float(gamma), float(ground_factor))
        panorama = ImageChops.offset(panorama, width // 2, 0)
        # Three samples north at v=1 for equirectangular environment lookup.
        # GLTFLoader leaves embedded image rows in upload order (flipY=false).
        panorama = panorama.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
        buffer = io.BytesIO()
        panorama.save(buffer, "PNG", compress_level=3)
        lighting["environment"] = glb.add_texture(("garageIBL", reference), buffer.getvalue(), "image/png")
        if environment_out is not None:
            # A lossless standalone copy lets the stage reuse the authored
            # garage probe without loading the (large) scene GLB.
            environment_out.parent.mkdir(parents=True, exist_ok=True)
            panorama.save(environment_out, "WEBP", lossless=True, method=4)
        lighting["environmentIntensity"] = probe["ibl.environmentMultiplier"]
        lighting["environmentGamma"] = gamma
        lighting["environmentGroundFactor"] = ground_factor
    return lighting


def height_grid(payload: bytes) -> np.ndarray:
    if len(payload) < 8:
        raise ValueError("Truncated garage heightmap header")
    size, tile = struct.unpack_from("<II", payload)
    if tile != 16 or size not in (32, 512, 2048) or len(payload) != 8 + 2 * size * size:
        raise ValueError(f"Unsupported garage heightmap layout {size}x{size}, tile {tile}")
    blocks = size // tile
    return (np.frombuffer(payload, dtype="<u2", offset=8)
            .reshape(blocks, blocks, tile, tile).transpose(0, 2, 1, 3).reshape(size, size))


def add_pbr_terrain(glb: GlbBuilder, game: Path, directory: Path, desc: dict,
                    defines: set[str], material: dict, missing: set[str]) -> None:
    unsupported = defines & {"LANDSCAPE_USE_RELAXMAP", "LANDSCAPE_HAS_METALLIC_AND_EMISSION", "GLOBAL_PBR_TINT"}
    if unsupported:
        raise ValueError(f"Unsupported garage landscape defines: {sorted(unsupported)}")
    textures = desc["textures"]

    def bound_texture(slot, role):
        reference = textures[slot]
        index = texture_index(glb, game, directory, reference, role != "pbrLightmap", missing, role)
        if index is None:
            raise ValueError(f"Cannot decode garage landscape {slot}: {reference}")
        return index

    def layers(slot, format_tag):
        paths = textures[slot]["arrayPaths"]
        if len(paths) != 4:
            raise ValueError(f"Expected four garage landscape layers for {slot}: {paths}")
        images = []
        for reference in paths:
            payload = texture_payload(game, directory, reference)
            image, kind = decode_tank_dds(payload) if payload is not None else (None, None)
            if image is None or kind != format_tag:
                raise ValueError(f"Unsupported garage landscape layer {reference}: {kind}")
            images.append(image)
        return images

    def embed(slot, layer, pixels):
        buffer = io.BytesIO()
        Image.fromarray(pixels).save(buffer, "PNG", compress_level=3)
        return glb.add_texture(("garageTerrain", textures["tileAlbedoHeightArray"]["basePath"], slot, layer),
                               buffer.getvalue(), "image/png")

    albedo = layers("tileAlbedoHeightArray", "DX10/dxgi78")  # BC3_UNORM_SRGB, alpha is linear height.
    normal = layers("tileNormalArray", "DXT5nm")
    roughness_ao = layers("tileRoughnessAOArray", "DXT5nm")
    surface = []
    for layer, (color, xy, ra) in enumerate(zip(albedo, normal, roughness_ao, strict=True)):
        if color.shape != xy.shape or color.shape != ra.shape:
            raise ValueError(f"Garage landscape layer {layer} has mismatched texture dimensions")
        # Both wrapped BC3 arrays have already been decoded in native channel order.
        surface.append(embed("surface", layer, np.concatenate((xy[..., :2], ra[..., :2]), axis=2)))

    prop = lambda name, default: _prop_floats(desc, name, default)
    material["extras"]["wotbGarageTerrain"] = {
        "version": 1,
        "albedoHeight": [embed("albedoHeight", i, color) for i, color in enumerate(albedo)],
        "surface": surface,
        "mask": bound_texture("tileMaskHeightBlend", "terrainMask"),
        "modulation": bound_texture("pbrAlbedoRoughnessMap", "terrainModulation"),
        "tiling": prop("textureTiling", (50.0, 50.0)),
        "scales": [prop(f"tileScale{i}", (1.0,))[0] for i in range(4)],
        "heightScale": prop("heightMapScaleColor", (0.0,) * 4),
        "heightOffset": prop("heightMapOffsetColor", (0.0,) * 4),
        "heightSoftness": prop("heightMapSoftnessColor", (0.0,) * 4),
        "maskWeight": prop("tilemaskWeight", (0.15,))[0],
    }
    # The Landscape shader samples its bake with the same base coordinates as
    # the terrain mask, independent of mesh PBR_LIGHTMAP atlas transforms.
    material["occlusionTexture"] = {"index": bound_texture("pbrLandscapeLightmap", "pbrLightmap"), "texCoord": 0}
    material["extras"]["wotbGarageLightmap"] = "pbrLightmap"


def triangle_indices(group: dict, render_class: str) -> list[int]:
    indices = decode_polygon_indices(group)
    width = group["primitiveCount"] * 3
    if group["rhi_primitiveType"] != 1 or width <= 0:
        raise ValueError("Unsupported garage primitive declaration")
    if len(indices) == width:
        return indices
    if render_class == "SpeedTreeObject" and len(indices) == 8 * width:
        # The eight sorted draw ranges describe the same oriented triangles.
        def triangles(data):
            return Counter(zip(data[::3], data[1::3], data[2::3]))

        first = triangles(indices[:width])
        if all(triangles(indices[start:start + width]) == first
               for start in range(width, len(indices), width)):
            return indices[:width]
    raise ValueError("Garage index buffer does not match its declared triangle count")


def add_landscape(glb: GlbBuilder, game: Path, directory: Path, entity: dict, ro: dict,
                  materials: MaterialLibrary, missing: set[str]) -> None:
    path = resource_path(game, directory, ro["hmap"])
    grid = height_grid(load_payload(Path(str(path) + ".dvpl")))
    size = grid.shape[0]
    xmin, ymin, zmin, xmax, ymax, zmax = struct.unpack("<6f", decode_bytes(ro["bbox"]))
    t = np.arange(size) / size
    u, v = np.meshgrid(t, t)
    height = zmin + grid * ((zmax - zmin) / 65535)
    positions = np.stack((xmin + u * (xmax - xmin), height, -(ymin + v * (ymax - ymin))), axis=-1)
    uv = np.stack((u, 1.0 - v), axis=-1)
    base = (np.arange(size - 1)[:, None] * size + np.arange(size - 1)[None, :])
    indices = np.stack((base, base + 1, base + size, base + 1, base + size + 1, base + size), axis=-1)
    dzdy, dzdx = np.gradient(height, (ymax - ymin) / size, (xmax - xmin) / size)
    normals = np.stack((-dzdx, np.ones_like(height), dzdy), axis=-1)
    normals /= np.linalg.norm(normals, axis=-1, keepdims=True)
    mat = materials.resolve(ro["matname"])
    shader, defines = forward_material(game, mat)
    material = garage_material(glb, game, directory, mat, shader, defines,
                               mat["textures"]["colorTexture"], None, missing)
    exported = glb.materials[material]
    exported["doubleSided"] = False
    if shader == "tilemask" and "LANDSCAPE_PBR" in defines:
        add_pbr_terrain(glb, game, directory, mat, defines, exported, missing)
    mesh = glb.add_shared_mesh(None, positions.reshape(-1, 3), indices.ravel(), uv.reshape(-1, 2),
                               normals.reshape(-1, 3), material)
    glb.add_node(mesh, viewer_transform(world_transform(entity)), entity["name"])


def garage_batches(ro, active):
    for index, batch in sorted((ro.get("ro.batches") or {}).items()):
        if (ro.get(f"rb{int(index)}.lodIndex", -1) in (-1, 0)
                and ro.get(f"rb{int(index)}.switchIndex", -1) in (-1, active)):
            yield batch["rb.datasource"], batch.get("rb.nmatname")


def garage_motions(directory, scene, entities, active, groups):
    instances = []
    for path, entity in entities:
        ro = (component_by_type(entity, "RenderComponent") or {}).get("rc.renderObj")
        if ro and ro.get("##name") == "SkinnedMesh":
            instances.extend((None, None, data, mat, path, "SkinnedMesh")
                             for data, mat in garage_batches(ro, active[id(entity)]))
    motions, skipped = collect_map_motion(directory, entities, instances, groups, component_by_type, {})
    inline, errors = collect_inline_animations(entities, component_by_type, scene.get("#dataNodes", []), {})
    skipped.update(errors)
    for path in motions.keys() & inline.keys():
        del motions[path], inline[path]
        skipped[path] = "competing motion and animation controllers"
    # There is no replay clock or destructible host in a vehicle preview.
    for table, index in ((motions, 3), (inline, 1)):
        for path, row in list(table.items()):
            if row[index].get("startEvent") or "destructibleId" in row[index]:
                del table[path]
                skipped[path] = "requires a battle host"
    return motions, inline, skipped


def garage_effects(glb, game, geometry, scene, entities):
    meshes = MapMeshParticleExporter(game, geometry, glb)
    entries = export_scene_ambient_sprites(
        game, scene, entities, component_by_type, world_transform, glb,
        variant_label=lambda _entity: None, mesh_particles=meshes)
    layers = {}
    for row in [*entries, *meshes.entries]:
        if row.get("startEvent") or "destructibleId" in row:
            continue
        key = ("ambientMeshParticles" if "mesh" in row else
               "ambientParticles" if row.pop("particles", False) else "ambientSprites")
        layers.setdefault(key, []).append(row)
    if layers:
        half = math.sqrt(.5)
        glb.nodes.append({"name": "garage-effects", "rotation": [-half, 0., 0., half], "extras": layers})
    return {key: len(rows) for key, rows in layers.items()}


def export_garage(game: Path, scene_path: Path, out: Path) -> dict:
    directory = scene_path.parent
    garage_id = directory.name
    scene = read_sc2(load_payload(scene_path))
    geometry = scene_path.with_name(scene_path.name.replace(".sc2.dvpl", ".scg.dvpl"))
    groups = {ka_id(group.get("#id")): group for group in read_scg(load_payload(geometry))["polygonGroups"]}
    materials = MaterialLibrary(scene, instance_overrides=True)
    points = spawn_points(scene, garage_id)
    glb = GlbBuilder()
    meshes = {}
    material_ids = {}
    missing: set[str] = set()
    skipped: Counter = Counter()
    all_entities = list(iter_entities_recursive(scene))
    component_counts = Counter(comp["comp.typename"] for _, e in all_entities
                               for comp in components_of(e) if "comp.typename" in comp)
    selections = {id(entity): index for entity, index in visible_entities(scene)}
    entities = [(path, entity) for path, entity in all_entities if id(entity) in selections]
    motions, inline, rejected = garage_motions(directory, scene, entities, selections, groups)
    node_ids = {}
    for path, entity in entities:
        render = component_by_type(entity, "RenderComponent") or {}
        ro = render.get("rc.renderObj")
        if not ro or not ro.get("ro.flags", 1) & 1 or ro.get("ro.notShadowOnly") is False:
            continue
        kind = ro.get("##name")
        if kind == "Landscape":
            add_landscape(glb, game, directory, entity, ro, materials, missing)
            continue
        if kind not in STATIC_OBJECTS:
            skipped[kind] += 1
            continue
        animated = path in motions or path in inline
        for data_id, material_id in garage_batches(ro, selections[id(entity)]):
            mat = materials.resolve(material_id)
            if Path(mat.get("fxName") or "").name == "ShadowVolume.material":
                skipped["ShadowVolume"] += 1
                continue
            key = data_id, material_id, animated
            if key not in meshes:
                group = groups.get(data_id)
                if group is None:
                    raise ValueError(f"{garage_id}: SCG has no polygon group {data_id} for {entity.get('name')}")
                positions = decode_polygon_positions(group)
                if not animated:
                    positions = [viewer_vector(*p) for p in positions]
                indices = triangle_indices(group, kind)
                if not positions or not indices or min(indices) < 0 or max(indices) >= len(positions):
                    raise ValueError(f"{garage_id}: invalid indexed geometry in group {data_id}")
                normals = decode_polygon_normals(group)
                if not animated:
                    normals = [viewer_vector(*n) for n in normals]
                if not normals:
                    normals = compute_normals(positions, indices)
                uv, uv1, channel = decode_group_uvs(group) or (None, None, None)
                if channel == 4:
                    uv, uv1 = None, uv
                shader, defines = forward_material(game, mat)
                lightmap_slot = garage_lightmap_slot(shader, defines) if uv1 is not None else None
                if uv1 is not None:
                    uv1 = garage_lightmap_uvs(uv1, mat, lightmap_slot)
                albedo_slot = "baseColorMap" if uses_pbr_textures(shader, defines) else "albedo"
                albedo = mat["textures"].get(albedo_slot) if uv is not None else None
                alpha_mask = None
                if shader == "materials" and "ALPHA_MASK" in defines and {"ALPHATEST", "ALPHABLEND"} & defines:
                    alpha_mask = mat["textures"].get("alphamask")
                    if not albedo or not alpha_mask or uv != uv1:
                        raise ValueError(f"{garage_id}: A8 alpha mask requires base color and matching UVs for {entity['name']}")
                mat_key = (material_id, uv is not None, uv1 is not None)
                if mat_key not in material_ids:
                    material_ids[mat_key] = garage_material(
                        glb, game, directory, mat, shader, defines, albedo, lightmap_slot, missing,
                        alpha_mask=alpha_mask)
                meshes[key] = glb.add_shared_mesh(key, positions, indices, uv, normals,
                                                  material_ids[mat_key], uvs1=uv1)
            if animated:
                node_ids.setdefault(path, []).append(len(glb.nodes))
            glb.add_node(meshes[key], viewer_transform(world_transform(entity), native_mesh=animated), entity["name"])
    if not glb.meshes:
        raise ValueError(f"{garage_id}: no static render meshes")
    rel = f"{garage_id}/scene.glb"
    target = out / rel
    target.parent.mkdir()
    environment_file = out / garage_id / "environment.webp"
    lighting = garage_scene_lighting(glb, game, directory, scene, environment_file)
    schedules = write_map_motion(glb, motions, node_ids, rejected)
    schedules.extend(write_inline_animations(glb, inline, node_ids, rejected))
    effects = garage_effects(glb, game, geometry, scene, entities)
    target.write_bytes(glb.finish("wotb-agent export_tank_garage", {
        "garageId": garage_id, "anchor": points[0], "wotbGarageLighting": lighting,
        **({"mapMotions": schedules} if schedules else {}),
    }))
    record = {
        "id": garage_id, "names": GARAGE_NAMES.get(garage_id, {"en": garage_id}), "file": rel,
        "source": scene_path.relative_to(game).as_posix(), "anchor": points[0], "spawnPoints": points,
        "meshCount": len(glb.meshes), "nodeCount": len(glb.nodes), "textureCount": len(glb.textures),
        "triangles": glb.total_tris, "missingTextures": sorted(missing),
        "unsupportedObjects": dict(skipped), "sourceComponents": dict(sorted(component_counts.items())),
        "scenePlayback": {"clips": len(schedules), "effects": effects, "rejected": rejected,
                          "visibleMotions": sum(component_by_type(e, "MotionComponent") is not None
                                                for _, e in entities)},
        # The stage reuses the authored light and probe without loading the scene
        # GLB; the glTF texture index is only meaningful inside that GLB.
        "lighting": {key: value for key, value in lighting.items() if key != "environment"},
    }
    if environment_file.is_file():
        record["environmentFile"] = environment_file.relative_to(out).as_posix()
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game-data", type=Path, default=default_game_data())
    parser.add_argument("--out", type=Path, required=True, help="New output directory")
    parser.add_argument("--preview-dir", type=Path, help="Directory of rendered garage WebP thumbnails")
    args = parser.parse_args()
    if args.out.exists():
        parser.error(f"Output already exists: {args.out}")
    game = args.game_data.resolve()
    maps = game / "3d/Maps"
    sources = []
    for directory in sorted(maps.glob("hangar*")):
        if not directory.is_dir() or directory.name == "hangars":
            continue
        files = sorted(directory.glob("*.sc2.dvpl"))
        if len(files) != 1:
            raise ValueError(f"{directory.name}: expected one root scene, got {files!r}")
        sources.append(files[0])
    # Seasonal garages have their own preset directory and live under Maps/hangars.
    for preset in sorted((game / "3d/Configs/Presets/hangars").glob("*/presets.yaml.dvpl")):
        garage = preset.parent.name
        directory = maps / "hangars" / garage
        if not directory.is_dir():
            continue
        scene = directory / f"hangar_{garage}.sc2.dvpl"
        if not scene.is_file():
            raise ValueError(f"{garage}: missing seasonal garage root scene {scene}")
        sources.append(scene)
    if DEFAULT_GARAGE not in {path.parent.name for path in sources}:
        raise ValueError(f"{DEFAULT_GARAGE}: default garage missing")
    with atomic_output_dir(args.out, subdir="export") as staging:
        scenes = []
        for path in sources:
            scene = export_garage(game, path, staging)
            if args.preview_dir:
                thumbnail = args.preview_dir / (scene["id"] + ".webp")
                preview = thumbnail.read_bytes()
                with Image.open(io.BytesIO(preview)) as image:
                    if image.format != "WEBP" or image.size != (480, 270):
                        raise ValueError(f"Unexpected thumbnail format or dimensions: {thumbnail}")
                    image.verify()
                target = staging / scene["id"] / "preview.webp"
                target.write_bytes(preview)
                scene["preview"] = target.relative_to(staging).as_posix()
            scenes.append(scene)
            print(f"{scene['id']}: {scene['nodeCount']} nodes, {scene['textureCount']} textures, "
                  f"{len(scene['missingTextures'])} unresolved textures", flush=True)
        write_json(staging / "index.json", {
            "schema": 1, "gameVersion": decoded(game, "version.txt").decode().strip(),
            "default": DEFAULT_GARAGE, "scenes": scenes,
        })
        write_inventory(staging)
    print(json.dumps({"scenes": len(scenes), "out": str(args.out)}))


if __name__ == "__main__":
    main()
