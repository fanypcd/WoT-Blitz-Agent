#!/usr/bin/env python3
"""Regression checks for asset coverage and immutable origin reconstruction."""
from pathlib import Path
import json
import os
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from asset_overlay_bundle import digest, materialize, prepare
from check_asset_coverage import BATTLE_DAMAGE_SPRITES, GROUP_DIRS, require_coverage
from data_version_handlers import Context, VehicleAssetsHandler
from finalize_data_version import required_viewer_exports


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def assert_fails(message, operation, *args):
    try:
        operation(*args)
    except ValueError as error:
        assert message in str(error), str(error)
    else:
        raise AssertionError(f"Expected failure: {message}")


def test_coverage(root):
    models, ui = root / "models", root / "ui"
    write(models / "1/model.glb", b"model")
    for group in GROUP_DIRS:
        if group != "battle-damage":
            write(ui / group / "test.webp", b"UI")
    for name in BATTLE_DAMAGE_SPRITES:
        write(ui / "battle-damage" / f"{name}.webp", b"UI")
    assert_fails("track_damage.glb missing=['1']", require_coverage, models, ui)
    require_coverage(models, ui, {"1"})
    write(models / "1/track_damage.glb", b"track")
    require_coverage(models, ui)
    (ui / "battle-damage" / "tracks-destroyed.webp").unlink()
    assert_fails("tracks-destroyed", require_coverage, models, ui)


def test_overlay(root):
    base, candidate, out = root / "base", root / "candidate", root / "new"
    base_files = {"glb/1/model.glb": b"old", "ui/remove.webp": b"obsolete", "same": b"same"}
    for name, data in base_files.items():
        write(base / name, data)
    write(candidate / "glb/1/model.glb", b"new")
    write(candidate / "glb/1/track_damage.glb", b"track")
    write(candidate / "same", b"same")
    for pack, files in ((base, base_files), (candidate, ("glb/1/model.glb", "glb/1/track_damage.glb", "same"))):
        rows = [{"path": name, "bytes": (pack / name).stat().st_size, "sha256": digest(pack / name)} for name in files]
        write(pack / "manifest.json", json.dumps({"version": 1, "files": rows}).encode())
    bundle = root / "delta.zip"
    prepare(base / "manifest.json", candidate, bundle, complete=True)
    original = (base / "manifest.json").read_bytes()
    write(base / "manifest.json", original + b"\n")
    assert_fails("baseline manifest changed", materialize, base, bundle, out)
    assert not out.exists()
    write(base / "manifest.json", original)
    materialize(base, bundle, out)
    assert (base / "glb/1/model.glb").read_bytes() == b"old"
    assert (out / "glb/1/model.glb").read_bytes() == b"new"
    assert (out / "glb/1/track_damage.glb").read_bytes() == b"track"
    assert not (out / "ui/remove.webp").exists()
    assert os.path.samefile(base / "same", out / "same")


def test_new_roster_and_viewer_exports(root):
    context = Context(base=root / "base", out=root / "candidate", game_data=root / "Data",
                      plan={"planes": {"vehicle-roster": {"changed": ["list.xml"]}}, "tanks": {}},
                      bridge=root / "bridge.json", map_index=root / "maps.json", work=root / "work",
                      agent_bin=root / "agent", pb_dir=root / "new-pb", dry_run=True)
    with patch("data_version_handlers.read_tank_table", side_effect=[{1: {}}, {1: {}, 2: {}}]), \
            patch("data_version_handlers._run") as run:
        VehicleAssetsHandler().run(context)
    commands = [call.args[1] for call in run.call_args_list]
    glb = next(command for command in commands if any(str(arg).endswith("export_tank_glb.py") for arg in command))
    assert glb[-2:] == ["--tank", "2"]
    assert required_viewer_exports({"planes": {"map-client": {"changed": 1, "files": {"changed": [
        "3d/Maps/hangars/ny_2027/hangar_ny_2027.sc2.dvpl"]}}}}) == {"garage"}


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        test_coverage(Path(temp))
        test_overlay(Path(temp))
        test_new_roster_and_viewer_exports(Path(temp))
    print("asset publication tests: PASS")
