"""Full client camouflage asset export used by export_tank_camouflage.py."""
from __future__ import annotations

from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import xml.etree.ElementTree as ET
import yaml

from PIL import Image

from export_tank_camouflage import (
    LOOKS, PARTS, REGISTRATION, appearance_for, appearance_text, decoded, declared_path, eligible,
    export_preset, order_picker_items, scene_at, visit, write_json,
)
from export_tank_camouflage_media import (
    export_animation_mask_previews, export_media, export_pattern_mipmaps, write_inventory,
)
from export_tank_glb import MaterialLib, TexStore, prop_floats


def scene_path(root: Path, tank: dict) -> Path:
    params = f"3d/Tanks/Parameters/{tank['nation']}/{tank['stem']}.yaml"
    text = decoded(root, params).decode("utf-8")
    match = re.search(r'^\s*blitzModelPath:\s*"([^"]+)"\s*$', text, re.MULTILINE)
    if match is None:
        raise ValueError(f"No blitzModelPath in {params}")
    return root / ("3d/" + match[1] + ".dvpl")


def texture_transform(root: Path, tank: dict) -> dict:
    """Tank params `textureTransform` per part.

    The client's CamouflageSettings keeps the material's authored
    `decalTileCoordScale` and `0x86cf00` multiplies the camouflage scale by the
    tank's per-part transform (IS-4 hull/turret/gun carry 1.4). The viewer
    therefore needs both the material scale and this per-part scale. The
    remaining affine fields are exported for the pending client-verified
    composition, but are not applied yet.
    """
    params = f"3d/Tanks/Parameters/{tank['nation']}/{tank['stem']}.yaml"
    data = yaml.safe_load(decoded(root, params).decode("utf-8")) or {}
    transforms = data.get("textureTransform") or {}
    out = {}
    for part, value in transforms.items():
        if not isinstance(value, dict):
            continue
        scale = value.get("scale")
        if not (isinstance(scale, (list, tuple)) and len(scale) == 2
                and all(isinstance(v, (int, float)) for v in scale)):
            continue
        shear = value.get("shear")
        offset = value.get("offset")
        rotation = value.get("rotation", 0.0)
        out[part] = {
            "scale": [float(scale[0]), float(scale[1])],
            "shear": [float(shear[0]), float(shear[1])]
            if isinstance(shear, (list, tuple)) and len(shear) == 2
            and all(isinstance(v, (int, float)) for v in shear) else [0.0, 0.0],
            "rotation": float(rotation) if isinstance(rotation, (int, float)) else 0.0,
            "offset": [float(offset[0]), float(offset[1])]
            if isinstance(offset, (list, tuple)) and len(offset) == 2
            and all(isinstance(v, (int, float)) for v in offset) else [0.0, 0.0],
            "enabled": bool(value.get("enabled", True)),
        }
    return out


def resource_strings(value):
    """Resource paths stored as strings by SceneFileV2 and its component archives."""
    if isinstance(value, dict):
        for key, item in value.items():
            if (key == "name" and value.get("##name") == "Entity"
                or key == "act.entityName" or key.startswith("ssc.state")
                or (key == "defaults" and value.get("scenarioFunctionNode.className") == "String"
                    and value.get("scenarioFunctionNode.functionName") == "Compare")):
                continue
            yield from resource_strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from resource_strings(item)
    elif isinstance(value, str) and value.lower().endswith(
        (".tex", ".sc2", ".anim", ".yaml", ".material", ".sl", ".slh", ".psd", ".png", ".webp")
    ):
        yield value


class SourceExport:
    def __init__(self, root: Path, out: Path):
        self.root = root
        self.out = out
        self.files: dict[str, str] = {}
        self.scenes: dict[str, dict] = {}

    def relative(self, path: Path) -> str:
        return path.resolve().relative_to(self.root).as_posix()

    def copy(self, path: Path) -> str | None:
        key = self.relative(path)
        if key in self.files:
            return self.files[key]
        if not path.is_file():
            return None
        output = f"source/{key}"
        target = self.out / output
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
        self.files[key] = output
        return output

    def texture_path(self, owner: Path, reference: str) -> Path:
        if reference.startswith("~res:/"):
            return self.root / declared_path(reference)
        if reference.startswith("~/"):
            raise ValueError(f"Unsupported resource root: {reference}")
        return Path(os.path.normpath(owner.parent / reference))

    def link(self, owner: Path, reference: str) -> str | None:
        target = self.texture_path(owner, reference)
        if target.suffix.lower() == ".tex":
            for suffix in (".dx11.dds.dvpl", ".dds.dvpl", ".dx11.pvr.dvpl", ".tex.dvpl"):
                path = target.with_suffix(suffix)
                if output := self.copy(path):
                    return output
            return None
        path = Path(f"{target}.dvpl")
        if target.suffix.lower() == ".sc2" and path.is_file():
            return self.scene(path)["file"]
        return self.copy(path)

    def scene(self, path: Path, parsed: dict | None = None) -> dict:
        key = self.relative(path)
        if key in self.scenes:
            return self.scenes[key]
        record = {"file": self.copy(path)}
        self.scenes[key] = record
        if not record["file"]:
            return record
        mesh = path.with_name(path.name.removesuffix(".sc2.dvpl") + ".scg.dvpl")
        record["geometry"] = self.copy(mesh)
        parsed = scene_at(path) if parsed is None else parsed
        references = sorted(set(resource_strings(parsed)))
        bindings = {}
        for reference in references:
            try:
                bindings[reference] = self.link(path, reference)
            except ValueError:
                bindings[reference] = None
        record["references"] = bindings
        return record


def vehicle_data(root: Path, resources: SourceExport, tank_id: str,
                 tank: dict, needs_skin: bool, *, model: Path | None = None) -> dict:
    nation, stem = tank["nation"], tank["stem"]
    model = scene_path(root, tank) if model is None else model
    scene = scene_at(model)
    xml = ET.fromstring(decoded(root, f"XML/item_defs/vehicles/{nation}/{stem}.xml"))
    tiling = [{"owner": node.tag, "values": node.findtext("camouflage/tiling").split()}
              for node in xml.iter() if node.findtext("camouflage/tiling") is not None]
    materials = MaterialLib(scene)
    bindings = []
    for mid in sorted(materials.by_id):
        material = materials.resolve(mid)
        textures = material["textures"]
        masks = {}
        for name in ("decalmask", "maskMap"):
            if reference := textures.get(name):
                masks[name] = {"reference": reference, "file": resources.link(model, reference)}
        if masks:
            bindings.append({"materialId": mid, "name": material["materialName"], "masks": masks,
                             "baseColor": textures.get("baseColorMap") or textures.get("albedo"),
                             "decalTileCoordScale": list(
                                 prop_floats(material, "decalTileCoordScale", (1.0, 1.0))[:2])})
    slots = []
    for node, _components, _ in visit(scene):
        for component in (node.get("components") or {}).values():
            if not isinstance(component, dict):
                continue
            typename = component.get("comp.typename")
            if typename == "NewSlotComponent":
                slots.extend({"node": node["name"], **slot} for slot in component.get("slots", {}).values())
            elif typename == "SlotComponent":
                slots.append({"node": node["name"], **component})
    return {"tankId": int(tank_id), "vehicle": f"{nation}:{stem}", "model": resources.relative(model),
            "baseAsset": f"glb/{tank_id}/model.glb", "vehicleTiling": tiling,
            "textureTransform": texture_transform(root, tank),
            "masks": bindings, "slots": slots if needs_skin else [],
            "sourceScene": resources.scene(model, scene)["file"] if needs_skin else None}


def preview_entry(out: Path, folder: Path, result: dict) -> dict:
    """Viewer index entry for one preset; state variants are relative pack paths."""
    entry = {"file": (folder / "model.glb").relative_to(out).as_posix()}
    if "source" in result:
        entry["source"] = result["source"]
    if states := result.get("previewStates"):
        entry["states"] = states
    elif result.get("partial"):
        entry["partial"] = True
    return entry


def consolidate_previews(items: list, out: Path) -> dict:
    """Point byte-identical preset GLBs at one file and drop the extra copies.

    The client registers the same skin visual once per auction lot (and some
    twin presets), so the export would otherwise carry the identical GLB once
    per registration. Scene indices stay valid for every sharer because the
    bytes are identical by definition.
    """
    groups: dict[str, list[Path]] = {}
    previews = [p["preview"] for item in items for p in item.get("presets", {}).values()
                if p["preview"].get("file")]
    by_rel: dict[str, list[dict]] = {}
    for preview in previews:
        by_rel.setdefault(preview["file"], []).append(preview)
        file = out / preview["file"]
        digest = hashlib.sha256(file.read_bytes()).hexdigest()
        groups.setdefault(digest, []).append(file)
    saved = 0
    for files in groups.values():
        if len(files) < 2:
            continue
        canonical = min(files)
        canonical_rel = canonical.relative_to(out).as_posix()
        for file in files:
            if file == canonical:
                continue
            rel = file.relative_to(out).as_posix()
            for preview in by_rel.get(rel, ()):
                preview["file"] = canonical_rel
            if not file.exists():
                continue
            saved += file.stat().st_size
            file.unlink()
            (file.parent / "model.json").unlink(missing_ok=True)
            try:
                file.parent.rmdir()
            except OSError:
                # A folder with unexpected extra files keeps them; the
                # inventory still lists whatever survives on disk.
                pass
            print(f"[camouflage] shared preview {file.parent.name} -> {canonical.parent.name}", flush=True)
    return {"sharedPreviews": sum(len(files) - 1 for files in groups.values() if len(files) > 1),
            "sharedPreviewBytes": saved}


def preview_task(task: tuple) -> tuple[str, str, dict]:
    root, out, model, tank_id, key, look, parts = task
    folder = out / "models" / tank_id / key
    folder.mkdir(parents=True)
    try:
        result = export_preset(root, folder, model, scene_at(model), look, parts)
        write_json(folder / "model.json", result)
        return tank_id, key, preview_entry(out, folder, result)
    except (KeyError, ValueError, OSError) as exc:
        (folder / "model.glb").unlink(missing_ok=True)
        (folder / "model.json").unlink(missing_ok=True)
        folder.rmdir()
        return tank_id, key, {"error": f"{type(exc).__name__}: {exc}"}


def export_all(root: Path, out: Path, catalog: dict, rows: dict, looks: dict,
               bridge: dict, locales: dict, workers: int) -> dict:
    root = root.resolve()
    resources = SourceExport(root, out)
    for resource in (REGISTRATION, LOOKS, PARTS, "version.txt", "customization_quality.yaml",
                     "Materials/Shaders/Default/pbr-fp.sl", "Materials/Shaders/Default/pbr-vp.sl",
                     "Materials/Shaders/Default/lit-materials-fp.sl",
                     "Materials/Shaders/Default/lit-materials-vp.sl"):
        resources.copy(root / f"{resource}.dvpl")
    tile_store = TexStore(root / "3d/Tanks/Camouflages", 0)
    textures = {}
    pattern_dir = out / "patterns"
    pattern_dir.mkdir()
    for reference, source in catalog["tiles"].items():
        array, decoder, _ = tile_store.load(reference)
        tile_store.cache.clear()
        if array is None:
            raise ValueError(f"Texture {reference}: {decoder}")
        name = PurePosixPath(reference + ".png").as_posix()
        target = pattern_dir / name
        target.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(array).save(target, compress_level=3)
        textures[reference] = {"file": f"patterns/{name}", "decoder": decoder,
                               "source": source, "size": [array.shape[1], array.shape[0]]}
    if catalog["unresolved"]["tiles"]:
        raise ValueError(f"Unresolved shared textures: {catalog['unresolved']['tiles']}")
    export_animation_mask_previews(out, catalog, textures)
    mip_patterns = export_pattern_mipmaps(root, out, catalog, textures)
    print(f"[camouflage] {len(textures)} shared textures decoded", flush=True)

    by_id = {key: tank for key, tank in sorted(bridge.items(), key=lambda item: int(item[0]))}
    rosters = {nation: ET.fromstring(decoded(root, f"XML/item_defs/vehicles/{nation}/list.xml"))
               for nation in {tank["nation"] for tank in by_id.values()}}
    vehicles = {key: (f"{tank['nation']}:{tank['stem']}", rosters[tank["nation"]].find(tank["stem"]))
                for key, tank in by_id.items()}
    if any(row is None for _, row in vehicles.values()):
        raise ValueError("Vehicle bridge does not match the selected client roster")
    tasks = []
    parts = catalog["parts"]
    items = []
    skin_tanks = set()
    scene_paths: dict[str, Path] = {}

    def tank_scene_path(tank_id: str) -> Path:
        if tank_id not in scene_paths:
            scene_paths[tank_id] = scene_path(root, by_id[tank_id])
        return scene_paths[tank_id]

    (out / "covers").mkdir()
    part_paths = {}
    for entry in catalog["items"]:
        key = entry["key"]
        row, look = rows[key], looks.get(key) or {}
        kind = row.findtext("kind").split()
        item = {"key": key, "id": entry["id"], "group": row.findtext("group"), "kind": kind}
        item.update(appearance_text(row, look, locales))
        if icon := look.get("iconBig"):
            stem = str(PurePosixPath(declared_path(icon)).with_suffix(""))
            raw = decoded(root, stem + "@2x.packed.webp")
            name = f"covers/{hashlib.sha256(raw).hexdigest()}.webp"
            if not (out / name).is_file():
                (out / name).write_bytes(raw)
            item["cover"] = name
        if not {"customization", "voiceover"}.intersection(kind):
            applicable = [tank_id for tank_id, (identity, roster) in vehicles.items()
                          if eligible(row, identity, roster)]
            item["tankIds"] = [int(tank_id) for tank_id in applicable]
            presets = {}
            for tank_id in applicable if look.get("type") == 1 or "preset" in look else ():
                tank = by_id[tank_id]
                appearance = appearance_for(look, tank["nation"], tank["stem"])
                if preset := appearance.get("preset"):
                    skin_tanks.add(tank_id)
                    presets[tank_id] = {"preset": preset}
                    tasks.append((root, out, tank_scene_path(tank_id), tank_id, key, appearance, parts))
            if presets:
                item["presets"] = presets
        for value in sorted(set(attachment_names(look))):
            if value in part_paths:
                continue
            part = parts.get(value)
            part_paths[value] = (resources.scene(root / (declared_path(part["Path"]) + ".dvpl"))["file"]
                                 if part else None)
        items.append(item)
    print(f"[camouflage] {len(items)} registrations, {len(tasks)} named material presets", flush=True)

    (out / "vehicles").mkdir()
    vehicle_errors = {}
    for tank_id, tank in by_id.items():
        try:
            info = vehicle_data(root, resources, tank_id, tank, tank_id in skin_tanks,
                                model=tank_scene_path(tank_id))
        except (KeyError, ValueError, OSError) as exc:
            vehicle_errors[tank_id] = f"{type(exc).__name__}: {exc}"
            continue
        write_json(out / "vehicles" / f"{tank_id}.json", info)
    write_json(out / "resources.json", {"scenes": resources.scenes, "attachments": part_paths,
                                         "sourceFiles": resources.files})
    write_json(out / "patterns.json", textures)
    print(f"[camouflage] {len(by_id) - len(vehicle_errors)} vehicle bindings, "
          f"{len(resources.files)} source files", flush=True)

    item_by_key = {item["key"]: item for item in items}
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for count, (tank_id, key, result) in enumerate(pool.map(preview_task, tasks), 1):
            item_by_key[key]["presets"][tank_id]["preview"] = result
            if count % 25 == 0:
                print(f"[camouflage] {count}/{len(tasks)} preset previews attempted", flush=True)
    shared = consolidate_previews(items, out)
    status = Counter("ready" if p["preview"].get("file") else "unresolved"
                     for item in items for p in item.get("presets", {}).values())
    media = export_media(root, out, out)
    order_picker_items(items, rows, catalog["picker"])
    index = {"schema": 1, "gameVersion": catalog["gameVersion"],
             "counts": {"items": len(items), "patterns": len(textures), "mipPatterns": mip_patterns,
                        "vehicles": len(by_id) - len(vehicle_errors),
                        "sourceFiles": len(resources.files), "staticPreviews": dict(status),
                        **shared, **media},
             "catalog": "catalog.json", "patterns": "patterns.json",
             "masks": "masks.json", "icons": "icons.json",
             "resources": "resources.json", "items": items, "picker": catalog["picker"],
             "vehicleErrors": vehicle_errors}
    write_json(out / "index.json", index)
    write_inventory(out)
    return index["counts"]


def attachment_names(node):
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "item" and isinstance(value, str):
                yield value
            elif isinstance(value, dict):
                yield from attachment_names(value)
