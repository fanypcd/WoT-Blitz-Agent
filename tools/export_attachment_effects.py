"""Export the complete client-side dependency graph for attachment effects."""
from __future__ import annotations

from collections import Counter
import io
import math
from pathlib import Path, PurePosixPath
import struct
import zlib

from PIL import Image

from export_tank_camouflage import declared_path, flatten_entities, scene_at, visit, write_json
from export_tank_camouflage_pack import SourceExport
from export_tank_glb import Geometry, decode_dvpl, ka_id
from export_map_ambient_sprites import _extr


SPRITE_FLAGS = {
    "spritePath": None,
    "flowmapPath": "enableFlow",
    "maskSpritePath": "enableMask",
    "noisePath": "enableNoise",
    "vertexAnimationPath": "enableVertexAnimation",
}


def declared_attachment_parts(look: dict):
    for _, spec in flatten_entities(look.get("customEntities", {})):
        if not isinstance(spec, dict) or not isinstance(spec.get("item"), str):
            raise ValueError(f"Invalid attachment declaration: {spec!r}")
        if spec["item"] != "set_empty_dummy":
            yield spec["item"]
    for override in look.get("override", {}).values():
        yield from declared_attachment_parts(override)


def animation_clip(payload: bytes) -> dict:
    if len(payload) < 24:
        raise ValueError("Truncated animation clip")
    magic, version, crc, length, duration, tracks = struct.unpack_from("<4sIIIfI", payload)
    if (magic != b"DVAF" or version not in (1, 2) or length != len(payload) - 16
            or crc != zlib.crc32(payload[16:]) or not math.isfinite(duration) or duration < 0):
        raise ValueError("Invalid DVAF version, size, CRC or duration")
    return {"duration": duration, "trackCount": tracks}


def emitter_layers(emitter: dict):
    for layer in emitter.get("layers", []):
        yield layer
        if inner := layer.get("innerEmitter"):
            yield from emitter_layers(inner)


def sprite_bindings(layers) -> dict[str, bool]:
    bindings = {}
    for layer in layers:
        for field, flag in SPRITE_FLAGS.items():
            if reference := layer.get(field):
                if not isinstance(reference, str) or not reference.startswith("~res:/Gfx/Particles/"):
                    raise ValueError(f"Unsupported particle sprite path: {reference!r}")
                bindings[reference] = bindings.get(reference, False) or flag is None or layer.get(flag) is not False
    return bindings


class AttachmentEffectExport(SourceExport):
    """Keep SC2/SCG, parsed scene archives, DVAF and sprite dependencies together."""

    def __init__(self, root: Path, out: Path):
        super().__init__(root, out)
        self.clips: dict[str, dict] = {}
        self.sprites: dict[str, dict | None] = {}
        self.atlases: dict[str, tuple[str, tuple[int, int]]] = {}

    def animation(self, file: str) -> dict:
        if file not in self.clips:
            path = PurePosixPath(file.removeprefix("source/")).with_suffix("")
            data = decode_dvpl((self.out / file).read_bytes())
            metadata = animation_clip(data)
            output = PurePosixPath("animations", *path.parts)
            target = self.out / output
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            self.clips[file] = {"file": output.as_posix(), **metadata}
        return self.clips[file]

    def particle_sprite(self, reference: str) -> dict | None:
        if reference in self.sprites:
            return self.sprites[reference]
        stem = self.root / declared_path(reference)
        packed = Path(f"{stem}.packed.webp.dvpl")
        plain = Path(f"{stem}.txt.dvpl")
        if packed.is_file():
            payload = decode_dvpl(packed.read_bytes())
            descriptor = _extr(payload).splitlines()
            if descriptor[:2] != ["1", ""]:
                raise ValueError(f"Invalid embedded sprite descriptor: {reference}")
            atlas = self.copy(packed)
            pages = [atlas]
            result = self.sprite_frames(reference, descriptor[2:], pages)
            result["sourceDescriptor"] = atlas
        elif plain.is_file():
            descriptor = decode_dvpl(plain.read_bytes()).decode("utf-8-sig").splitlines()
            pages = int(descriptor[0])
            names = descriptor[1:1 + pages]
            if pages < 1 or len(names) != pages or any(PurePosixPath(name).name != name for name in names):
                raise ValueError(f"Invalid sprite atlas pages: {reference}")
            atlases = [self.copy(plain.parent / (name + ".dvpl")) for name in names]
            if not all(atlases):
                return None
            result = self.sprite_frames(reference, descriptor[1 + pages:], atlases)
            result["sourceDescriptor"] = self.copy(plain)
        else:
            result = None
        self.sprites[reference] = result
        return result

    def sprite_frames(self, reference: str, descriptor: list[str], files: list[str]) -> dict:
        atlases = []
        sizes = []
        for file in files:
            if file not in self.atlases:
                path = PurePosixPath(file.removeprefix("source/")).with_suffix("")
                output = PurePosixPath("atlases", *path.parts)
                payload = decode_dvpl((self.out / file).read_bytes())
                with Image.open(io.BytesIO(payload)) as image:
                    size = image.size
                    image.verify()
                target = self.out / output
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(payload)
                self.atlases[file] = output.as_posix(), size
            path, size = self.atlases[file]
            atlases.append(path)
            sizes.append(size)
        width, height = map(int, descriptor[0].split())
        frames = []
        if min(width, height) <= 0 or len(descriptor) != 2 + int(descriptor[1]):
            raise ValueError(f"Invalid sprite frame count or size: {reference}")
        for row in descriptor[2:]:
            *coords, name = row.split(maxsplit=7)
            x, y, w, h, trim_x, trim_y, page = map(int, coords)
            if (not 0 <= page < len(sizes) or min(x, y, trim_x, trim_y) < 0 or min(w, h) <= 0
                    or x + w > sizes[page][0] or y + h > sizes[page][1]
                    or trim_x + w > width or trim_y + h > height):
                raise ValueError(f"Invalid sprite frame {name}: {reference}")
            frames.append({"name": name, "page": page, "rect": [x, y, w, h], "trim": [trim_x, trim_y]})
        return {"sourceAtlases": files, "atlases": atlases, "size": [width, height], "frames": frames}

    def export(self, sources: dict[str, set[str]], game_version: str) -> dict:
        counts = Counter()
        for reference in sorted(set().union(*sources.values())):
            path = self.root / (declared_path(reference) + ".dvpl")
            if not self.scene(path)["file"]:
                raise ValueError(f"Missing attachment scene {reference}")
        for relative, record in sorted(self.scenes.items()):
            path = self.root / relative
            reference = f"~res:/{relative.removesuffix('.dvpl')}"
            scene = scene_at(path)
            for binding, source in record["references"].items():
                if binding.endswith(".anim"):
                    if not source:
                        raise ValueError(f"Missing motion clip {binding} in {reference}")
                    self.animation(source)
            emitters = [node for node in scene.get("#dataNodes", []) if node.get("##name") == "ParticleEmitterNode"]
            layers = [layer for emitter in emitters for layer in emitter_layers(emitter)]
            nodes = list(visit(scene))
            emitter_ids = {ka_id(emitter["#id"]) for emitter in emitters}
            bound_ids = {quality["emitter.id"] for _, components, _ in nodes
                         for instance in components.get("ParticleEffectComponent", {}).get("pe.emitters", [])
                         for quality in instance["emitter.data"]}
            bound_ids.update(emitter["reference.id"] for emitter in emitters if emitter.get("clone"))
            if missing_ids := bound_ids - emitter_ids:
                raise ValueError(f"Unresolved particle emitter IDs in {reference}: {sorted(missing_ids)}")
            mesh_ids = {layer["meshGeometryId"] for layer in layers if layer["layerType"] == "mesh"}
            if mesh_ids:
                geometry = Geometry(self.out / record["geometry"])
                if missing_meshes := mesh_ids - geometry.groups.keys():
                    raise ValueError(f"Unresolved particle mesh IDs in {reference}: {sorted(missing_meshes)}")
            bindings = sprite_bindings(layers)
            for sprite, required in bindings.items():
                if self.particle_sprite(sprite) is None and required:
                    raise ValueError(f"Missing active particle sprite {sprite} in {reference}")
            # The full scene preserves off-by-default variants, quality picks, action order,
            # skeleton and mesh IDs, nested emitters and every authored layer property.
            output = PurePosixPath("scenes", declared_path(reference) + ".json")
            target = self.out / output
            target.parent.mkdir(parents=True, exist_ok=True)
            write_json(target, scene)
            record["sceneData"] = output.as_posix()
            record["particleSprites"] = bindings
            counts.update(layer["layerType"] for layer in layers)
            counts.update(kind for _, comps, _ in nodes for kind in comps
                          if kind in {"MotionComponent", "SkeletonComponent", "ParticleEffectComponent", "ScenarioComponent"})
        summary = {"items": len(sources), "scenes": len(self.scenes), "clips": len(self.clips),
                   "atlases": len(self.atlases),
                   "sprites": sum(row is not None for row in self.sprites.values()), "features": dict(counts)}
        write_json(self.out / "index.json", {"schema": 1, "gameVersion": game_version, "counts": summary,
                   "items": {key: sorted(paths) for key, paths in sorted(sources.items())},
                   "scenes": self.scenes, "clips": self.clips, "sprites": self.sprites})
        return summary
