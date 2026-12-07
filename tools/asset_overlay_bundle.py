#!/usr/bin/env python3
"""Transfer a verified asset delta against one immutable origin manifest."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import quote, urlsplit
from urllib.request import urlopen
import zipfile

_TOOLS_DIR = Path(__file__).resolve().parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

from common_io import sha256_file as digest  # noqa: E402


def read_entries(manifest: dict) -> dict[str, dict]:
    rows = {}
    for entry in manifest["files"]:
        relative = entry["path"]
        path = PurePosixPath(relative)
        if (path.is_absolute() or path.as_posix() != relative or not path.parts
                or ".." in path.parts or ":" in relative or "\\" in relative
                or relative in rows or relative in {"manifest.json", "delta.json", "version.json"}):
            raise ValueError(f"Invalid manifest entry: {relative}")
        rows[relative] = entry
    return rows


def prepare(base_manifest: Path, overlay: Path, bundle: Path, *, complete: bool) -> None:
    base_doc = json.loads(base_manifest.read_bytes())
    previous = read_entries(base_doc)
    if complete:
        manifest_bytes = (overlay / "manifest.json").read_bytes()
        manifest = json.loads(manifest_bytes)
        proposed = read_entries(manifest)
    else:
        proposed = dict(previous)
        for path in sorted(overlay.rglob("*")):
            if path.is_file():
                relative = path.relative_to(overlay).as_posix()
                proposed[relative] = {"path": relative, "bytes": path.stat().st_size, "sha256": digest(path)}
        manifest = {**base_doc, "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "files": [proposed[name] for name in sorted(proposed)]}
        read_entries(manifest)
        manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=1).encode("utf-8")
    changed = sorted(name for name, entry in proposed.items() if entry != previous.get(name))
    with zipfile.ZipFile(bundle, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=1) as output:
        output.writestr("base.sha256", digest(base_manifest))
        output.writestr("manifest.json", manifest_bytes)
        for name in changed:
            path = overlay / name
            if path.stat().st_size != proposed[name]["bytes"] or digest(path) != proposed[name]["sha256"]:
                raise ValueError(f"Candidate manifest mismatch: {name}")
            output.write(path, f"payload/{name}")
    print(f"Bundle: {len(changed)} added or changed, {len(previous.keys() - proposed.keys())} removed")


def materialize(base: Path, bundle: Path, out: Path) -> None:
    if out.exists():
        raise ValueError(f"Release already exists: {out}")
    old_manifest = base / "manifest.json"
    with zipfile.ZipFile(bundle) as source:
        old_hash = source.read("base.sha256").decode("ascii")
        if digest(old_manifest) != old_hash:
            raise ValueError("Origin baseline manifest changed")
        candidate = source.read("manifest.json")
        old = read_entries(json.loads(old_manifest.read_bytes()))
        new = read_entries(json.loads(candidate))
        wanted = {f"payload/{name}" for name, entry in new.items() if entry != old.get(name)}
        expected = wanted | {"base.sha256", "manifest.json"}
        if len(source.namelist()) != len(expected) or set(source.namelist()) != expected:
            raise ValueError("Bundle entries differ from the declared manifest delta")
        with tempfile.TemporaryDirectory(prefix=f".{out.name}-", dir=out.parent) as temp:
            staged = Path(temp) / "pack"
            staged.mkdir()
            for name, entry in new.items():
                path = staged / name
                path.parent.mkdir(parents=True, exist_ok=True)
                if f"payload/{name}" in wanted:
                    with source.open(f"payload/{name}") as input_file, path.open("xb") as output_file:
                        shutil.copyfileobj(input_file, output_file)
                    if path.stat().st_size != entry["bytes"] or digest(path) != entry["sha256"]:
                        raise ValueError(f"Downloaded delta mismatch: {name}")
                else:
                    os.link(base / name, path)
            (staged / "manifest.json").write_bytes(candidate)
            if digest(old_manifest) != old_hash:
                raise ValueError("Origin baseline manifest changed while staging")
            staged.rename(out)
    print(f"Staged {out} with {len(new)} files")


def verify_origin(url: str, release: str, bundle: Path, jobs: int, resolve_ip: str | None = None) -> None:
    url = url.rstrip("/")

    @contextmanager
    def fetch(relative: str):
        target = f"{url}/{quote(relative)}"
        if not resolve_ip:
            with urlopen(target, timeout=60) as response:
                yield response
            return
        endpoint = urlsplit(url)
        mapping = f"{endpoint.hostname}:{endpoint.port or 443}:{resolve_ip}"
        command = ["curl", "--fail", "--silent", "--show-error", "--max-time", "180",
                   "--resolve", mapping, target]
        with subprocess.Popen(command, stdout=subprocess.PIPE) as process:
            try:
                yield process.stdout
            finally:
                process.stdout.close()
            if process.wait():
                raise ValueError(f"Could not read {target}")
    with zipfile.ZipFile(bundle) as source:
        expected_manifest = source.read("manifest.json")
        entries = read_entries(json.loads(expected_manifest))
        paths = [name.removeprefix("payload/") for name in source.namelist() if name.startswith("payload/")]
    with fetch("version.json") as response:
        version = json.load(response)
    if version.get("release") != release or version.get("manifest_sha256") != hashlib.sha256(expected_manifest).hexdigest():
        raise ValueError(f"Public version metadata at {url} does not match {release}")
    with fetch("manifest.json") as response:
        if response.read() != expected_manifest:
            raise ValueError(f"Public manifest at {url} does not match {release}")

    def verify_file(name: str) -> None:
        with fetch(name) as response:
            actual = hashlib.file_digest(response, "sha256").hexdigest()
        if actual != entries[name]["sha256"]:
            raise ValueError(f"Public asset hash mismatch: {name}")

    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for _ in pool.map(verify_file, paths):
            pass
    print(f"Public readback PASS: {release}, {len(paths)} changed files")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    subcommand = parser.add_subparsers(dest="command", required=True)
    build = subcommand.add_parser("prepare")
    build.add_argument("--base-manifest", type=Path, required=True)
    build.add_argument("--overlay", type=Path, required=True)
    build.add_argument("--bundle", type=Path, required=True)
    build.add_argument("--complete", action="store_true", help="Use an already rebuilt candidate manifest")
    stage = subcommand.add_parser("materialize")
    stage.add_argument("--base", type=Path, required=True)
    stage.add_argument("--bundle", type=Path, required=True)
    stage.add_argument("--out", type=Path, required=True)
    verify = subcommand.add_parser("verify-origin")
    verify.add_argument("--url", required=True)
    verify.add_argument("--release", required=True)
    verify.add_argument("--bundle", type=Path, required=True)
    verify.add_argument("--jobs", type=int, default=12)
    verify.add_argument("--resolve-ip", help="Query the production HTTPS virtual host through a specific origin IP")
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args.base_manifest, args.overlay, args.bundle, complete=args.complete)
    elif args.command == "materialize":
        materialize(args.base, args.bundle, args.out)
    else:
        verify_origin(args.url, args.release, args.bundle, args.jobs, args.resolve_ip)


if __name__ == "__main__":
    main()
