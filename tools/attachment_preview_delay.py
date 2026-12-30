"""Explicit display inputs for independent, self-started, infinitely looping clips."""
import math
import struct

from export_tank_glb import entity_components, nested


def _float(value):
    return struct.unpack("<f", struct.pack("<f", value))[0]


def _display_fraction(owner):
    # Base-two radical inverse. A reproducible preview input, never replay evidence.
    return int(f"{owner:024b}"[::-1], 2) / 2**24


def _start(entity):
    components = entity_components(entity)
    if (set(components) != {"ActionComponent", "MotionComponent", "SkeletonComponent",
                            "RenderComponent", "TransformComponent"} or nested(entity)
            or entity["components"].get("count") != 5):
        return None
    owner = entity.get("id")
    actions = components["ActionComponent"]
    if (type(owner) is not int or not 0 < owner < 2**24
            or type(actions.get("ac.actionCount")) is not int or actions["ac.actionCount"] != 1
            or set(actions) != {"comp.typename", "ac.actionCount", "0000"}):
        return None
    row = actions["0000"]
    if not isinstance(row, dict) or not isinstance(components["MotionComponent"].get("motion.filepath"), str):
        return None
    delay, spread = row.get("act.delay"), row.get("act.delayVariation")
    if (any(type(row.get(key)) is not int or row[key] != value for key, value in (
            ("act.event", 1), ("act.type", 6), ("act.stopAfterNRepeats", -1)))
            or row.get("act.entityName") != "*** Self ***" or row.get("act.eventToTrigger")
            or row.get("act.userEventId") or row.get("act.stopWhenEmpty") is not False
            or not all(type(v) in (int, float) and math.isfinite(v) and 0 <= v <= 60
                       and _float(v) == v for v in (delay, spread))):
        return None
    return owner, delay, spread


def preview_delay_records(scene, roots, records):
    """All owners must be isolated. Never let one missing schedule start a sibling."""
    entities = nested(scene)
    if (scene.get("#sceneComponents") != {"count": 0} or not 1 <= len(entities) <= 64
            or len(entities) != len(roots) or len(records) != len(roots)
            or len(set(roots)) != len(roots)):
        return None
    changes = []
    owners, skins = set(), set()
    for entity, node, record in zip(entities, roots, records, strict=True):
        start = _start(entity)
        skin = record.get("skin")
        if (not start or start[0] in owners or type(skin) is not int or skin < 0 or skin in skins
                or record.get("sourceEntity") != id(entity) or record.get("node") != node
                or not record.get("joints") or not record.get("motion")
                or record.get("motion") != entity_components(entity)["MotionComponent"].get("motion.filepath")):
            return None
        owner, delay, spread = start
        owners.add(owner)
        skins.add(skin)
        if not spread:
            if record.get("schedule") != [{"at": delay, "repeats": -1}]:
                return None
            changes.append(record)
            continue
        if record.get("schedule") is not None:
            return None
        fraction = _display_fraction(owner)
        at = _float(delay + _float(fraction * spread))
        proof = dict(schema=1, owner=owner, skin=skin, delay=delay, variation=spread, previewFraction=fraction)
        changes.append({**record, "previewDelay": proof, "schedule": [{"at": at, "repeats": -1}]})
    return changes if any("previewDelay" in r for r in changes) else None
