"""Validation and installation of a version-matched camouflage asset tree."""
from __future__ import annotations

import json
from pathlib import Path, PurePosixPath
import shutil
import tempfile

from pack_incremental import sha256_file


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def validate_version(index: dict, version: dict, namespace: str = "camouflage") -> None:
    label = index.get("gameVersion")
    tokens = label.split() if isinstance(label, str) else []
    # SmartDLC pins belong to the plan provenance. The client version file and
    # appearance exporters still report the underlying build string.
    source = version.get("client_build") or version.get("new_game_version")
    expected = source.split() if isinstance(source, str) else []
    release = version.get("game_version")
    if (index.get("schema") != 1 or not isinstance(release, str) or release not in tokens
        or (expected and tokens[:len(expected)] != expected)):
        raise ValueError(f"{namespace} version {label!r} does not match asset data version {source or release!r}")


def export_files(source: Path, version: dict | None = None) -> list[Path]:
    index = read_json(source / "index.json")
    if version is not None:
        validate_version(index, version)
    profile = index.get("profile", "full")
    if index.get("schema") != 1 or profile not in ("full", "runtime"):
        raise ValueError("Unsupported camouflage export schema or profile")
    files = inventory_files(source, "camouflage")
    expected = {file.relative_to(source).as_posix() for file in files}
    required = {"index.json", "catalog.json", "patterns.json", "masks.json", "icons.json"}
    if profile == "full":
        required.add("resources.json")
    elif (index.get("resources") is not None or "resources.json" in expected
          or any(rel.startswith("source/") for rel in expected)):
        raise ValueError("Runtime camouflage export contains client source resources")
    if not required <= expected:
        raise ValueError("Camouflage inventory has missing files")
    return files


def inventory_files(source: Path, namespace: str) -> list[Path]:
    inventory = source / "inventory.json"
    entries = read_json(inventory)["files"]
    files = {}
    for entry in entries:
        rel = entry["path"]
        path = PurePosixPath(rel)
        if (path.is_absolute() or rel != path.as_posix() or not path.parts
            or any(part == ".." or ":" in part or "\\" in part for part in path.parts)
            or path.name in ("manifest.json", "version.json", "delta.json", "inventory.json")
            or rel.casefold() in files):
            raise ValueError(f"Invalid or duplicate {namespace} inventory path: {rel}")
        file = source.joinpath(*path.parts)
        if (not file.is_file() or not file.resolve().is_relative_to(source.resolve())
            or file.stat().st_size != entry["bytes"] or sha256_file(file) != entry["sha256"]):
            raise ValueError(f"{namespace} inventory mismatch: {rel}")
        files[rel.casefold()] = file
    expected = {file.relative_to(source).as_posix() for file in files.values()}
    actual = {file.relative_to(source).as_posix()
              for file in source.rglob("*") if file.is_file() and file != inventory}
    if actual != expected or "index.json" not in expected:
        raise ValueError(f"{namespace} inventory has missing or unlisted files")
    return sorted(files.values()) + [inventory]


def install_tree(source: Path, out: Path, files: list[Path], namespace: str = "camouflage") -> list[Path]:
    destination = out / namespace
    if destination.exists():
        raise ValueError(f"{namespace} already installed in {out}")
    with tempfile.TemporaryDirectory(prefix=f".{namespace}-", dir=out.parent) as tmp:
        staging = Path(tmp) / "tree"
        for file in files:
            target = staging / file.relative_to(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, target)
        staging.rename(destination)
    return [destination / file.relative_to(source) for file in files]
