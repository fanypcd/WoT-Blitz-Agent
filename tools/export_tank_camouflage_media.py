"""Browser-readable projection masks and inventory icons for a camouflage export."""
from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import struct
import xml.etree.ElementTree as ET

from PIL import Image
import yaml

from camouflage_pack import export_files, inventory_files, read_json
from export_tank_camouflage import (
    LOOKS, REGISTRATION, appearance_locales, appearance_picker, appearance_text, decoded, declared_path,
    order_picker_items, pvr3_mask_channel, write_json,
)
from export_tank_glb import decode_dds, decode_dvpl, decode_pvr
from pack_incremental import sha256_file


def _iter_appearance_layers(catalog: dict):
    for item in catalog["items"]:
        look = item.get("appearance") or {}
        for nation in ({}, *look.get("override", {}).values()):
            for vehicle in ({}, *nation.get("override", {}).values()):
                layers = (look, nation, vehicle)
                fields = {key: value for layer in layers for key, value in layer.items()}
                yield layers, fields, fields.get("general", {})


def export_pattern_mipmaps(root: Path, out: Path, catalog: dict, patterns: dict) -> int:
    """Preserve authored DDS mip levels for client-declared animated projections."""
    references = set()
    for layers, fields, general in _iter_appearance_layers(catalog):
        for part in ("hull", "turret", "gun", "mask"):
            part_fields = fields.get(part, {})
            animation = {key: value for layer in (*layers, general, part_fields)
                         for key, value in layer.get("animation", {}).items()}
            if animation.get("isAnimated") is not True:
                continue
            effective = {**fields, **general, **part_fields}
            for key in ("texture", "textureGun", "textureTurret", "textureMask",
                        "colorMap", "colorMapGun", "colorMapTurret", "colorMapMask",
                        "normalMap", "rmMap"):
                if isinstance(effective.get(key), str):
                    references.add(effective[key])
    count = 0
    for reference in sorted(references):
        entry = patterns[reference]
        source = entry["source"]
        if not source.endswith(".dds.dvpl"):
            continue
        raw = decode_dvpl((root / source).read_bytes())
        if len(raw) < 128 or raw[:4] != b"DDS ":
            raise ValueError(f"Invalid DDS pattern {reference}")
        flags, = struct.unpack_from("<I", raw, 8)
        levels, = struct.unpack_from("<I", raw, 28)
        if not (flags & 0x20000) or levels <= 1:
            continue
        width, height = entry["size"]
        if levels != max(width, height).bit_length():
            # WebGL requires a complete mip chain for mip-filtered textures.
            # Do not supply a mix of authored and generated mip levels.
            raise ValueError(f"Incomplete DDS mip chain for {reference}: {levels} levels")
        files = []
        for level in range(1, levels):
            array, decoder = decode_dds(raw, level=level)
            if array is None or decoder != entry["decoder"]:
                raise ValueError(f"DDS mip {level} for {reference}: {decoder}")
            path = PurePosixPath("pattern-mips", f"{reference}.{level}.png")
            target = out / path
            target.parent.mkdir(parents=True, exist_ok=True)
            Image.fromarray(array).save(target, compress_level=3)
            files.append(path.as_posix())
        entry["mipFiles"] = files
        count += 1
    return count


def projection_image(path: Path):
    raw = decode_dvpl(path.read_bytes())
    if raw[:4] == b"DDS ":
        array, decoder = decode_dds(raw)
        legacy = "A"
        pbr = ("R" if decoder in {"DXT5nm", "DX10/dxgi82", "DX10/dxgi83", "DX10/dxgi84"}
               else None)
    elif raw[:4] == b"PVR\x03":
        array, decoder = decode_pvr(raw)
        pixel_format = struct.unpack_from("<Q", raw, 8)[0]
        legacy = pvr3_mask_channel(pixel_format)
        if legacy is None:
            raise ValueError(f"Unknown PVR3 camouflage-mask layout 0x{pixel_format:x} for {path.name}")
        pbr = None
    else:
        raise ValueError(f"Unsupported projection mask container: {path.name}")
    if array is None:
        raise ValueError(f"Cannot decode projection mask {path.name}: {decoder}")
    return array, decoder, legacy, pbr


def export_animation_mask_previews(out: Path, catalog: dict, patterns: dict) -> int:
    """Write opaque picker swatches where the client uses alpha for its pulse."""
    references = set()
    for layers, fields, general in _iter_appearance_layers(catalog):
        animation = {key: value for layer in (*layers, general)
                     for key, value in layer.get("animation", {}).items()}
        if animation.get("isAnimated") is True and animation.get("aniMask") is True:
            effective = {**fields, **general}
            reference = effective.get("colorMap") or effective.get("texture")
            if reference:
                references.add(reference)
    for reference in sorted(references):
        entry = patterns[reference]
        file = PurePosixPath(entry["file"])
        preview = PurePosixPath("pattern-previews", *file.parts[1:])
        target = out / preview
        target.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(out / file) as source:
            source.convert("RGB").save(target, compress_level=3)
        entry["opaquePreviewFile"] = preview.as_posix()
    return len(references)


def crop_icon(raw: bytes) -> tuple[bytes, list[int] | None, list[int] | None]:
    """Trim the transparent canvas around a client inventory card.

    ``CamouflagesShop`` stores each card in the top-left of a 256² sprite
    canvas. Shipping the whole canvas makes the card look ~29% smaller in a
    square slot, so return the content box and its provenance. Lossless WebP
    keeps the original pixels; images without padding pass through byte-exact.
    """
    image = Image.open(io.BytesIO(raw)).convert("RGBA")
    source_size = list(image.size)
    crop = image.getchannel("A").getbbox()
    if not crop or crop == (0, 0, image.width, image.height):
        return raw, None, source_size
    image = image.crop(crop)
    encoded = io.BytesIO()
    image.save(encoded, "WEBP", lossless=True, method=6)
    return encoded.getvalue(), list(crop), source_size


def export_media(game_data: Path, assets: Path, out: Path) -> dict:
    sources = {}
    for vehicle in sorted((assets / "vehicles").glob("*.json")):
        doc = json.loads(vehicle.read_text(encoding="utf-8"))
        for material in doc["masks"]:
            for slot, mask in material["masks"].items():
                if mask["file"]:
                    sources.setdefault(mask["file"], set()).add(slot)
    masks = {}
    for ref, slots in sorted(sources.items()):
        array, decoder, legacy, pbr = projection_image(assets / ref)
        key = hashlib.sha256(array.tobytes()).hexdigest()
        # Dimensions are part of the key, since equal byte streams can be differently shaped.
        name = f"masks/{array.shape[1]}x{array.shape[0]}-{key}.png"
        target = out / name
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            Image.fromarray(array).save(target, compress_level=3)
        masks[ref] = {"file": name, "decoder": decoder, "size": [array.shape[1], array.shape[0]],
                      "pngChannels": {slot: legacy if slot == "decalmask" else pbr
                                      for slot in sorted(slots)}}
    write_json(out / "masks.json", masks)

    icons = {}
    xml = ET.fromstring(decoded(game_data, REGISTRATION)).find("camouflages")
    for row in xml:
        reference = (row.findtext("icon") or "").strip()
        if not reference:
            continue
        stem = str(PurePosixPath(declared_path(reference)).with_suffix(""))
        source = stem + "@2x.packed.webp"
        if not (game_data / (source + ".dvpl")).is_file():
            icons[row.tag] = {"reference": reference, "file": None}
            continue
        raw = decoded(game_data, source)
        if raw[:4] != b"RIFF" or raw[8:12] != b"WEBP":
            raise ValueError(f"Invalid inventory icon: {source}")
        raw, crop, source_size = crop_icon(raw)
        name = f"icons/{hashlib.sha256(raw).hexdigest()}.webp"
        target = out / name
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        entry = {"reference": reference, "file": name}
        if crop:
            entry.update({"sourceSize": source_size, "crop": crop})
        icons[row.tag] = entry
    write_json(out / "icons.json", icons)
    return {"maskReferences": len(masks), "maskImages": len({entry["file"] for entry in masks.values()}),
            "iconReferences": sum(bool(entry["file"]) for entry in icons.values()),
            "iconImages": len({entry["file"] for entry in icons.values() if entry["file"]})}


def write_inventory(out: Path) -> None:
    files = sorted(path for path in out.rglob("*") if path.is_file() and path != out / "inventory.json")
    write_json(out / "inventory.json", {"files": [
        {"path": path.relative_to(out).as_posix(), "bytes": path.stat().st_size, "sha256": sha256_file(path)}
        for path in files]})


def refresh_picker_catalogs(root: Path, source: Path, out: Path,
                            overlays: list[Path] | None = None) -> dict:
    """Rebuild picker metadata without re-exporting the models or images."""
    version = decoded(root, "version.txt").decode().strip()
    registration = ET.fromstring(decoded(root, REGISTRATION))
    rows = {row.tag: row for row in registration.find("camouflages")}
    picker = appearance_picker(root, registration)
    looks = yaml.safe_load(decoded(root, LOOKS))
    locales = appearance_locales(root, overlays)
    summaries = {}
    for namespace in ("camouflage", "attachments"):
        base = source / namespace
        index = read_json(base / "index.json")
        if (index.get("schema") != 1 or index.get("gameVersion") != version
            or (namespace == "camouflage" and index.get("profile") != "runtime")):
            raise ValueError(f"{namespace} must be a same-client viewer export")
        expected = {key: int(row.findtext("id")) for key, row in rows.items()
                    if namespace == "camouflage" or "customization" in row.findtext("kind").split()}
        items = index["items"]
        if len(items) != len(expected) or {item["key"]: item["id"] for item in items} != expected:
            raise ValueError(f"{namespace} registrations do not match the client")
        for item in items:
            row = rows[item["key"]]
            look = looks.get(item["key"], {}) if namespace == "camouflage" else {}
            item.update(appearance_text(row, look, locales))
        order_picker_items(items, rows, picker)
        index["picker"] = picker
        destination = out / namespace
        destination.mkdir()
        for file in inventory_files(base, namespace):
            rel = file.relative_to(base)
            if rel.as_posix() in ("index.json", "inventory.json"):
                continue
            target = destination / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.link(file, target)
            except OSError:
                shutil.copyfile(file, target)
        write_json(destination / "index.json", index)
        write_inventory(destination)
        summaries[namespace] = len(items)
    return summaries


def export_runtime(source: Path, out: Path) -> dict:
    index = read_json(source / "index.json")
    if index.get("profile", "full") != "full":
        raise ValueError("--runtime-from requires a full camouflage export")
    files = export_files(source)
    masks = read_json(source / "masks.json")
    if any(not path.startswith("source/") for path in masks):
        raise ValueError("Full camouflage mask IDs must identify client source files")
    images = {p.relative_to(source).as_posix() for p in files if p.is_relative_to(source / "masks")}
    if any(entry["file"] not in images for entry in masks.values()):
        raise ValueError("Camouflage mask index references an unverified image")
    for file in files:
        rel = file.relative_to(source)
        if rel.parts[0] == "source" or rel.as_posix() in {
            "index.json", "inventory.json", "masks.json", "resources.json",
        }:
            continue
        target = out / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if rel.parts[0] == "vehicles":
            vehicle = read_json(file)
            vehicle.pop("sourceScene")
            for material in vehicle["masks"]:
                for slot, entry in material["masks"].items():
                    if raw := entry["file"]:
                        decoded_mask = masks[raw]
                        entry.update(source=raw.removeprefix("source/"), file=decoded_mask["file"],
                                     pngChannel=decoded_mask["pngChannels"][slot])
            write_json(target, vehicle)
        else:
            shutil.copyfile(file, target)
    write_json(out / "masks.json", {raw.removeprefix("source/"): entry for raw, entry in masks.items()})
    index.pop("resources")
    index["counts"].pop("sourceFiles")
    index["profile"] = "runtime"
    write_json(out / "index.json", index)
    write_inventory(out)
    return index["counts"]
