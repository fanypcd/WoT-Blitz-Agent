#!/usr/bin/env python3
"""Check the source-defined vehicle and UI coverage of a release candidate."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from export_ui_elements import BATTLE_DAMAGE_SPRITES, GROUP_DIRS
from glb_buffer_views import track_scene


def track_coverage(models: Path, absent: set[str] | None = None) -> tuple[set[str], set[str]]:
    roster = {path.parent.name: path for path in models.glob("*/model.glb")}
    actual = {path.parent.name for path in models.glob("*/track_damage.glb") if path.stat().st_size}
    for tank, model in roster.items():
        embedded, scene = track_scene(model)
        if not embedded:
            continue
        if tank in actual:
            raise ValueError(f"Embedded and standalone track damage both present: {tank}")
        if scene is not None:
            actual.add(tank)
    roster = set(roster)
    expected = roster - (absent or set())
    return expected - actual, actual - expected


def authored_track_absences(status: Path) -> set[str]:
    if not status.is_file():
        return set()
    document = json.loads(status.read_text(encoding="utf-8"))
    if not document.get("finished") or document.get("failed") or document.get("done") != document.get("total"):
        raise ValueError(f"Incomplete model export: {status}")
    return {str(item["tank_id"]) for item in document["results"] if item.get("track_damage_bytes") == 0 or item.get("track_damage_embedded") is False}


def require_coverage(models: Path, ui: Path, absent: set[str] | None = None) -> None:
    if not any(models.glob("*/model.glb")):
        raise ValueError(f"No vehicles in {models}")
    missing, orphaned = track_coverage(models, absent)
    groups = [group for group in GROUP_DIRS if not any((ui / group).rglob("*.webp"))]
    sprites = [name for name in BATTLE_DAMAGE_SPRITES
               if not (ui / "battle-damage" / f"{name}.webp").is_file()]
    errors = []
    if missing or orphaned:
        errors.append(f"track_damage.glb missing={sorted(missing)} unexpected={sorted(orphaned)}")
    if groups or sprites:
        errors.append(f"UI groups missing={groups}; battle-damage sprites missing={sorted(sprites)}")
    if errors:
        raise ValueError("; ".join(errors))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pack", type=Path, required=True)
    parser.add_argument("--model-status", type=Path,
                        help="Same-export status for vehicles without authored crash geometry")
    args = parser.parse_args()
    try:
        version = args.pack / "data/data_version.json"
        absent = set()
        if args.model_status:
            absent = authored_track_absences(args.model_status)
        elif version.is_file():
            metadata = json.loads(version.read_text(encoding="utf-8"))
            absent = set(metadata.get("no_authored_track_damage", []))
        require_coverage(args.pack / "glb", args.pack / "ui", absent)
    except ValueError as error:
        parser.error(str(error))
    print(f"Asset coverage PASS: {args.pack}")


if __name__ == "__main__":
    main()
