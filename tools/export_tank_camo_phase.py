#!/usr/bin/env python3
"""Generate verified per-batch native-camouflage phase rows for the armor viewer.

The client aniCamo wave reads `input.position.y` before any static transform
(wotblitz pbr-vp.sl 276). The viewer's base tank GLBs bake some static node
matrices into vertices, so the exported local Y differs from the native one on
those batches. `export_visual(capture_phase=True)` records the second row of the
inverse static matrix per part node (batches of one part share the matrix; the
armor-viewer part names are unique per tank); this tool re-exports each tank, proves
the result byte-identical to the shipped `model.glb` (same exporter, geometry
unchanged), and only then writes `glb/<tank>/phase.json` with the rows. Tanks
whose re-export does not match the shipped bytes get no file (fail closed).
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
from pathlib import Path
import sys
import time

_TOOLS_DIR = Path(__file__).resolve().parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

from common_io import atomic_write_json  # noqa: E402
from export_tank_glb import TexStore, export_vehicle_model, resolve_tank, default_game_data  # noqa: E402
from glb_buffer_views import track_scene  # noqa: E402

PHASE_SCHEMA = 1
IDENTITY_ROW = [0.0, 1.0, 0.0, 0.0]


def phase_for_tank(game_data: Path, tank_id: int, nation: str, stem: str,
                   candidate: Path) -> dict:
    """Re-export one tank with capture_phase and verify it against the shipped GLB."""
    out = {"tank_id": tank_id, "stem": stem}
    shipped = candidate / "glb" / str(tank_id) / "model.glb"
    if not shipped.is_file():
        return {**out, "status": "missing_model"}
    try:
        resolved = resolve_tank(game_data, nation, stem)
        if not resolved["model_sc2"].exists():
            return {**out, "status": "missing_sc2"}
        embedded, _ = track_scene(shipped)
        tex = TexStore(resolved["tex_roots"], 0)
        data, stats, _ = export_vehicle_model(resolved["model_sc2"], tex, "semantic", stem,
                                               embed_track_damage=embedded,
                                               scg_path=resolved["model_scg"])
    except Exception as error:  # noqa: BLE001
        return {**out, "status": "export_failed", "error": f"{type(error).__name__}: {error}"}
    if hashlib.sha256(data).hexdigest() != hashlib.sha256(shipped.read_bytes()).hexdigest():
        return {**out, "status": "mismatch"}
    phase = stats.get("nativeCamoPhase") or {}
    rows = {str(node): [float(value) for value in row] for node, row in phase.items()}
    return {**out, "status": "ok", "rows": rows,
            "animated_batches": sum(1 for row in rows.values() if row != IDENTITY_ROW)}


def phase_for_sources(sources: tuple[Path, ...], tank_id: int, nation: str, stem: str,
                      candidate: Path) -> dict:
    """Use the primary input, or require byte-matching fallback sources to agree."""
    primary = phase_for_tank(sources[0], tank_id, nation, stem, candidate)
    if primary["status"] in ("ok", "missing_model"):
        return primary

    verified = None
    for index, root in enumerate(sources[1:], 1):
        alternative = phase_for_tank(root, tank_id, nation, stem, candidate)
        if alternative["status"] != "ok":
            continue
        if verified is None:
            verified = {**alternative, "fallbackSource": index}
        elif verified["rows"] != alternative["rows"]:
            return {"tank_id": tank_id, "stem": stem, "status": "ambiguous_phase",
                    "error": f"Byte-matching fallback inputs {verified['fallbackSource']} and {index} disagree"}
    return verified if verified is not None else primary


def _worker(payload: tuple) -> dict:
    sources, tank_id, nation, stem, candidate = payload
    return phase_for_sources(sources, tank_id, nation, stem, candidate)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game-data", type=Path, default=None)
    parser.add_argument("--fallback-game-data", type=Path, action="append", default=[],
                        help="Additional client Data root to try for a byte-identical model; repeatable")
    parser.add_argument("--bridge", type=Path, default=Path("data/tank_id_bridge.json"))
    parser.add_argument("--candidate", type=Path, required=True,
                        help="Candidate dataset root holding glb/<tank_id>/model.glb")
    parser.add_argument("--jobs", type=int, default=6)
    args = parser.parse_args()

    bridge = json.loads(args.bridge.read_bytes())
    game_data = args.game_data or default_game_data()
    sources = (game_data, *args.fallback_game_data)
    for root in sources:
        if not root.is_dir():
            print(f"!! Client Data dir missing: {root}", file=sys.stderr)
            return 2
    targets = [(sources, int(tank_id), tank["nation"], tank["stem"], args.candidate)
               for tank_id, tank in sorted(bridge.items(), key=lambda item: int(item[0]))]
    print(f"client: {game_data}\ncandidate: {args.candidate}\ntanks: {len(targets)}", flush=True)

    verified = unverified = 0
    unverified_ids = []
    fallback_ids = []
    started = time.time()
    with concurrent.futures.ProcessPoolExecutor(max_workers=args.jobs) as pool:
        for index, result in enumerate(pool.map(_worker, targets), 1):
            if result["status"] == "ok":
                verified += 1
                rows = result["rows"]
                target = args.candidate / "glb" / str(result["tank_id"]) / "phase.json"
                atomic_write_json(target, {"schema": PHASE_SCHEMA, "batches": rows},
                                  indent=None, trailing_newline=True)
                if source := result.get("fallbackSource"):
                    fallback_ids.append({"tank_id": result["tank_id"], "fallbackSource": source})
                if result["animated_batches"]:
                    print(f"[phase] {result['tank_id']} {result['stem']}: "
                          f"{result['animated_batches']} non-identity rows", flush=True)
            else:
                unverified += 1
                unverified_ids.append({"tank_id": result["tank_id"], "status": result["status"],
                                       **({"error": result["error"]} if result.get("error") else {})})
            if index % 50 == 0:
                print(f"  {index}/{len(targets)} ({time.time() - started:.0f}s)", flush=True)
    summary = {"schema": PHASE_SCHEMA, "verified": verified, "unverified": unverified,
               "unverifiedIds": unverified_ids}
    if args.fallback_game_data:
        summary["fallbackIds"] = fallback_ids
    atomic_write_json(args.candidate / "glb" / "_phase_summary.json", summary, indent=1, trailing_newline=True)
    print(f"verified: {verified}  unverified: {unverified}  ({time.time() - started:.0f}s)", flush=True)
    return 0 if unverified == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
