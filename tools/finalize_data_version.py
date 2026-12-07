#!/usr/bin/env python3
"""Complete an unstamped dataset with same-client UI, track damage and viewer assets."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

TOOLS = Path(__file__).resolve().parent
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

from glb_buffer_views import track_scene  # noqa: E402
from camouflage_pack import export_files, inventory_files, read_json, validate_version  # noqa: E402
from check_asset_coverage import authored_track_absences, require_coverage  # noqa: E402
from export_ui_elements import client_version  # noqa: E402
from pack_incremental import overlay_bytes, overlay_file, sha256_file, sync_tree  # noqa: E402

VIEWER = ("camouflage", "attachments", "garage")


def run(*arguments: str | Path) -> None:
    subprocess.run([sys.executable, "-X", "utf8", *map(str, arguments)], check=True)


def required_viewer_exports(plan: dict) -> set[str]:
    changed = {path for row in plan["planes"].values() for kind in ("added", "changed", "removed")
               for path in row.get("files", {}).get(kind, [])}
    required = set()
    if any(path.startswith(("Materials/", "Materials.custom/")) for path in changed):
        return set(VIEWER)
    if any(path.startswith(("3d/Maps/hangar", "3d/Maps/00_shared_content/hangar_customization/",
                            "3d/Configs/Presets/hangars/")) for path in changed):
        required.add("garage")
    if any("camouflage" in path.casefold() for path in changed):
        required.add("camouflage")
    if any(path.startswith(("3d/Tanks/Customization/", "3d/Customization.yaml", "3d/FX/")) for path in changed):
        required.update(("camouflage", "attachments"))
    if any({"vehicle-model", "vehicle-textures", "vehicle-xml"} & set(row["kinds"])
           for row in plan.get("tanks", {}).values()):
        required.update(("camouflage", "attachments"))
    return required


def finalize(args: argparse.Namespace) -> None:
    pack = args.pack.resolve()
    data = args.game_data.resolve()
    if (pack / "version.json").exists() or not (pack / "data/tanks.pb").is_file():
        raise ValueError("Expected an unstamped candidate with data/tanks.pb")
    os.environ["WOTB_CLIENT_SNAPSHOT"] = "1"
    version = read_json(pack / "data/data_version.json")
    actual_build = client_version(data)
    if not actual_build or version.get("game_version") not in actual_build.split():
        raise ValueError(f"Client snapshot {actual_build!r} differs from the candidate's game version")
    pinned = version.get("client_build")
    if pinned and pinned != actual_build:
        raise ValueError(f"Client snapshot {actual_build!r} differs from pin {pinned!r}")
    version["client_build"] = actual_build
    if plan_sha := version.get("source_plan_sha256"):
        if not args.plan or sha256_file(args.plan) != plan_sha:
            raise ValueError("Provide the exact strict plan used by apply_data_version.py")
        plan = read_json(args.plan)
        planned_source = Path(plan["new"])
        if planned_source.is_dir() and planned_source.resolve() != data:
            raise ValueError(f"Client snapshot differs from the planned Data root: {planned_source}")
        required = required_viewer_exports(plan)
        missing = [f"--{name}-dir" for name in sorted(required) if not getattr(args, f"{name}_dir")]
        if missing:
            raise ValueError(f"Source assets changed and require new exports: {', '.join(missing)}")
    sources = {}
    for name in VIEWER:
        source = getattr(args, f"{name}_dir") or pack / name
        source = source.resolve()
        validate_version(read_json(source / "index.json"), version, name)
        if source != pack / name:
            files = export_files(source) if name == "camouflage" else inventory_files(source, name)
            hashes = {row["path"]: row["sha256"] for row in read_json(source / "inventory.json")["files"]}
            sources[name] = (source, files, hashes)

    with tempfile.TemporaryDirectory(prefix=".finalize-", dir=pack.parent) as temp:
        stage = Path(temp)
        ui = stage / "ui"
        models = stage / "models"
        run(TOOLS / "export_ui_elements.py", "--all", "--data-root", data, "--out", ui)
        run(TOOLS / "export_tank_glb.py", "--track-damage-only", "--all", "--game-data", data,
            "--pb", pack / "data/tanks.pb", "--out", models, "--jobs", str(args.jobs))
        status = models / "_export_status.json"
        rows = read_json(status)["results"]
        absent = authored_track_absences(status)
        roster = {path.parent.name for path in (pack / "glb").glob("*/model.glb")}
        if {str(row["tank_id"]) for row in rows} != roster:
            raise ValueError("Tank roster differs between the GLBs and the same-client track export")
        missing_phases = sorted(tank for tank in roster if not (pack / "glb" / tank / "phase.json").is_file())
        if missing_phases:
            raise ValueError(f"Missing same-model camo phases: {missing_phases}")
        for tank in sorted(roster):
            relative = f"glb/{tank}/track_damage.glb"
            embedded, scene = track_scene(pack / "glb" / tank / "model.glb")
            if embedded and (scene is None) != (tank in absent):
                raise ValueError(f"Embedded track damage differs from client coverage: {tank}")
            if embedded or tank in absent:
                (pack / relative).unlink(missing_ok=True)
            else:
                overlay_file(pack, relative, models / tank / "track_damage.glb")
        for group in read_json(ui / "_export_status.json")["groups"]:
            sync_tree(pack, f"ui/{group}", ui / group)
        require_coverage(pack / "glb", pack / "ui", absent)
        for name, (source, files, hashes) in sources.items():
            keep = {file.relative_to(source).as_posix() for file in files}
            for file in files:
                relative = file.relative_to(source).as_posix()
                target = f"{name}/{relative}"
                destination = pack / target
                if not destination.is_file() or relative not in hashes or sha256_file(destination) != hashes[relative]:
                    overlay_file(pack, target, file)
            for file in (pack / name).rglob("*"):
                if file.is_file() and file.relative_to(pack / name).as_posix() not in keep:
                    file.unlink()
        if absent:
            version["no_authored_track_damage"] = sorted(absent)
        else:
            version.pop("no_authored_track_damage", None)
        overlay_bytes(pack, "data/data_version.json", (json.dumps(version, ensure_ascii=False, indent=1) + "\n").encode())
        run(TOOLS.parent / "scripts/export_asset_pack.py", "--out", pack, "--data", pack / "data", "--refresh-manifest")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", type=Path, required=True)
    parser.add_argument("--game-data", type=Path, required=True)
    parser.add_argument("--plan", type=Path, help="Strict source plan used by the incremental apply")
    parser.add_argument("--jobs", type=int, default=4)
    for namespace in VIEWER:
        parser.add_argument(f"--{namespace}-dir", type=Path, help="New same-client namespace export")
    args = parser.parse_args()
    try:
        finalize(args)
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
