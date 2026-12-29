"""Resolve a uniquely owned State Switcher visibility channel for offline traces."""

from math import isfinite

from attachment_preview_scenario import unique_script_ids
from export_tank_glb import entity_components, nested


def _source(nodes, node, pin, output):
    edges = [edge for edge in node.get("connections", {}).values() if edge["pinIn"] == pin]
    if len(edges) != 1 or edges[0]["pinOut"] != output:
        raise ValueError("unresolved visibility input")
    return nodes[edges[0]["target"]]


def _literal(node, pin, kind):
    value = node["node"]["defaults"][pin]
    if value["any.type"] != kind or any(edge["pinIn"] == pin for edge in node["connections"].values()):
        raise ValueError("dynamic visibility input")
    return value["any.value"]


def _subject(nodes, node, session):
    channel = _literal(node, "arg1", "int64")
    if type(channel) is not int or channel != 1:
        return None
    find = _source(nodes, node, "arg0", "result")
    if (find["type"] != "ScenarioFunctionNode" or find["node"]["scenarioFunctionNode.className"] != "Entity"
            or find["node"]["scenarioFunctionNode.functionName"] != "FindChildByName"):
        return None
    origin = _source(nodes, find, "entity", "entity")
    if (origin["type"] != "ScenarioSceneInfoNode"
            or origin["node"]["scenarioSceneInfoNode.infoKind"] != "GetCurrentEntity"):
        return None
    name = _literal(find, "name", "String")
    if not isinstance(name, str) or not name:
        return None
    target, = (e for e in session.owners.values() if e.get("name") == name)
    return target


def _visible(entity):
    # WGC 11.22.0.30: 0x17b5 registers State Switcher as channel 1.
    # Entity.GetVisibility (0x990040) tests only that channel's hidden bit.
    mask = entity["visibility"]
    if type(mask) is not int or not 0 <= mask < 1 << 64:
        raise ValueError("missing visibility mask")
    return not (mask & 2)


def _controller(session, root, target):
    path = []
    while target is not root:
        path.append(target)
        target = session.parents[id(target)]
    path.append(root)
    controllers = [(i, component) for i, entity in enumerate(path)
                   for component in entity.get("components", {}).values()
                   if isinstance(component, dict) and component.get("comp.typename") == "StateSwitcherComponent"]
    (index, switch), = controllers
    if index == 0 or not all(_visible(entity) for entity in path[index:]):
        return None
    children = nested(path[index])
    count = switch["ssc.statesCount"]
    active = switch["ssc.activeState"]
    if (type(count) is not int or count != len(children) or type(active) is not int
            or not -1 <= active < count):
        return None
    states = [switch[f"ssc.state{i}"] for i in range(count)]
    if (not all(isinstance(name, str) and name for name in states) or len(set(states)) != count
            or set(states) != {child["name"] for child in children}):
        return None
    selected = states[active] if active >= 0 else None
    branch = states.index(path[index - 1]["name"])
    if any(_visible(child) != (child["name"] == selected) for child in children):
        return None
    if any(_visible(entity) != (branch == active) for entity in path[:index]):
        return None
    return switch, branch


def _neutral_initializer(session, owner, key):
    """Prove an omitted entry only reasserts initial switches and idle loops.

    Run one isolated entry without inference or observations. Never enqueue
    this probe into the actual history, or assume a missing input value.
    """
    if session.motion is None:
        return False
    probe = type(session)(session.scene, (), clips=session.motion.clips)
    result = probe.run([dict(at=0., owner=owner, entry=key)], 0.)
    if (result["status"] != "ok" or probe.queue or len(result["events"]) != 1
            or any(probe.variables.values())):
        return False
    event, = result["events"]
    if event.get("ignored"):
        return False
    for kind, actor, value in event["commands"]:
        if kind == 8:
            switch = entity_components(probe.owners[actor])["StateSwitcherComponent"]
            if switch["ssc.activeState"] != value:
                return False
        elif kind != 6 or value != -1 or probe.motion.callbacks.get(actor):
            return False
    return True


def _scenario_history(session):
    """A dispatched ordinal alone can still be in an uncommitted batch."""
    required = [(owner, key) for owner, script in session.bindings.items()
                for key, node in script["nodes"].items()
                if node["type"] == "ScenarioEventNode" and node["node"]["ScenarioEventNode.eventName"] == "Added"
                and node["connections"]]
    if not required:
        return True
    committed = {(e["owner"], e["entry"]) for e in session.events}
    for owner, key in required:
        if (owner, key) in committed:
            continue
        if (owner, key) not in session.neutral_added:
            session.neutral_added[owner, key] = _neutral_initializer(session, owner, key)
        if not session.neutral_added[owner, key]:
            return False
    return True


def switch_visibility(tx, node):
    """Unknown includes a queued switch without proof of a completed step."""
    session = tx.session
    try:
        root, = nested(session.scene)
        if root is not session.owners[tx.owner] or not unique_script_ids(session.scene) or session.blocked:
            return None
        # entity_components keeps only the last component of a given type.
        # An earlier script could also write this channel.
        for entity in session.owners.values():
            components = [c for c in entity.get("components", {}).values() if isinstance(c, dict)]
            kinds = [c.get("comp.typename") for c in components]
            if any(kinds.count(kind) > 1 for kind in ("ScenarioComponent", "ActionComponent", "StateSwitcherComponent")):
                return None
            for component in components:
                if component.get("comp.typename") != "ActionComponent":
                    continue
                for key, row in component.items():
                    if not isinstance(row, dict):
                        continue
                    event = row.get("act.event")
                    # Added may write indirectly via a forwarded Custom or
                    # a motion callback. Only visual-only starts/stops and
                    # fades are independent of the switch history.
                    indirect = event == 1 and row.get("act.type") not in (1, 4, 13, 14)
                    if indirect or row.get("act.type") in (8, 9):
                        if (session.motion is None or session.motion.invalid or session.motion.bound.unsupported
                                or event not in (1, 2, 3, 4, 8, 11)):
                            return None
                        owner = entity["id"]
                        if event in (3, 8) and (owner, "ActionComponent/" + key) not in session.motion.actions:
                            return None
                        if event == 1:
                            receiver = session.motion.bound.requests.get((owner, "Added", None))
                            if not receiver or not any(e["owner"] == owner and e["entry"] == receiver
                                                       for e in session.events):
                                return None
        if any(n["node"].get("scenarioFunctionNode.functionName") == "SetVisibility"
               or n["type"] == "ScenarioSetMemberNode" for script in session.bindings.values()
               for n in script["nodes"].values()):
            return None
        # A stop callback can switch a sibling or ancestor, including by
        # forwarding an event. Checking just the queried entity misses
        # those writers when the session has no bound completion clocks.
        for owner, script in session.bindings.items():
            if not any(n["type"] == "ScenarioEventNode" and n["node"].get("ScenarioEventNode.eventName")
                       in ("Motion Fragment Stop", "Motion Sequence Stop") for n in script["nodes"].values()):
                continue
            source = entity_components(session.owners[owner]).get("MotionComponent")
            if source is not None and (session.motion is None or owner in session.motion.invalid
                                       or source.get("motion.filepath") not in session.motion.clips):
                return None
        if not _scenario_history(session):
            return None
        target = _subject(tx.script["nodes"], node, session)
        if target is None or target is root:
            return None
        result = _controller(session, root, target)
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    if result is None:
        return None
    switch, branch = result
    key = id(switch)
    tx.reads.add(("switch", key))
    # ActivateState queues its update (0x9c8b90 -> 0x6f2f20). The switch
    # system updates descendants (0x7010b7) before notifying subscribers.
    if any(kind == 8 and target is switch for kind, target, _ in tx.commands):
        return None
    changed = session.switch_times.get(key)
    if changed is not None:
        step = tx.delta
        if not (type(step) in (int, float) and 0 < step <= session.time and isfinite(step)
                and changed < changed + step <= session.time):
            return None
        if session.motion is None and "MotionComponent" in entity_components(target):
            return None
    return tx.switches.get(key, switch["ssc.activeState"]) == branch
