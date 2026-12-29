"""Prove a single already-started clip's speed at the preview origin."""

from attachment_preview_scenario import unique_script_ids
from attachment_scenario_motion import effective_rate
from attachment_scenario_trace import ScenarioSession
from export_tank_glb import entity_components, nested
from export_tank_camouflage import visit


def _selected(script, events):
    return [n["node"].get("defaults", {}).get("Event Name", {}).get("any.value")
            for n in script["nodes"].values() if n["type"] == "ScenarioEventNode"
            and n["node"].get("ScenarioEventNode.eventName") == "Custom"
            and n["node"].get("defaults", {}).get("Event Name", {}).get("any.value") in events]


def _one_start(session, root, event):
    result = session.run([dict(owner=root, at=0., added=True),
                          dict(owner=root, at=0., custom=event)], 0.)
    if result["blocked"] or session.queue or len(result["events"]) != 2:
        return None
    added, update = result["events"]
    if (added["owner"] != root or update["owner"] != root or update.get("custom") != event
            or any(kind not in (6, 8) for kind, _, _ in added["commands"])):
        return None
    starts = [(target, value) for kind, target, value in added["commands"] if kind == 6]
    if len(starts) != 1 or starts[0][1] != 1:
        return None
    target = starts[0][0]
    speeds = {}
    for kind, actor, value in update["commands"]:
        if kind != "MotionUpdateSpeed" or actor in speeds or value <= 0:
            return None
        speeds[actor] = effective_rate(session.owners[actor], value)
    if target not in speeds:
        return None
    return session.owners[target], speeds[target], update["entry"]


def _exclusive_scope(session, root, event, events):
    # A repeated child binding is safe only when the very first speed
    # target must be missing in its own subtree. Never borrow a sibling.
    script = session.bindings[root]
    others = [session.owners[owner] for owner, binding in session.bindings.items()
              if owner != root and _selected(binding, events)]
    if not others:
        return True
    if any(session.bindings[entity["id"]] is not script for entity in others):
        return False
    nodes = script["nodes"]

    def linked(node, pin):
        link, = [c for c in node["connections"].values() if c["pinIn"] == pin]
        return nodes[link["target"]]

    first = linked(nodes[event], "event")
    lookup = linked(first, "entity")
    source = linked(lookup, "entity")
    if (first["node"].get("scenarioFunctionNode.functionName") != "MotionUpdateSpeed"
            or lookup["node"].get("scenarioFunctionNode.functionName") != "FindChildByName"
            or source["node"].get("scenarioSceneInfoNode.infoKind") != "GetCurrentEntity"
            or any(c["pinIn"] == "name" for c in lookup["connections"].values())):
        return False
    name = lookup["node"]["defaults"]["name"]["any.value"]
    return all(child.get("name") != name for entity in others for child, _, _ in visit(entity))


def apply_initial_speed(scene, events, motion_starts):
    """Fold once into the isolated state copy. Never clear unresolved actions."""
    if not events or not motion_starts:
        return False
    try:
        roots = nested(scene)
        if len(roots) != 1 or not unique_script_ids(scene):
            return False
        root = roots[0]["id"]
        session = ScenarioSession(scene, ())
        binding = session.bindings[root]
        names = _selected(binding, events)
        if len(names) != 1:
            return False
        proof = _one_start(session, root, names[0])
        if not proof:
            return False
        target, rate, entry = proof
        if not _exclusive_scope(session, root, entry, events):
            return False
        if {key: cues for key, cues in motion_starts.items() if cues} != {id(target): [{"at": 0., "repeats": 1}]}:
            return False
        motion = entity_components(target)["MotionComponent"]
    except (KeyError, IndexError, TypeError, ValueError, OverflowError, RecursionError):
        return False
    motion["motion.playbackRate"] = rate
    return True
