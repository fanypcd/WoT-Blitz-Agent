"""Compile an isolated battle preview with three explicitly simulated zero observations."""
from copy import deepcopy
from math import isfinite
from pathlib import PurePosixPath

from attachment_preview_scenario import unique_script_ids
from attachment_scenario_trace import ScenarioSession
from export_attachment_motion import read_attachment_clip
from export_attachment_particles import EffectStart
from export_tank_camouflage import visit
from export_tank_glb import entity_components, nested


_SIGNAL = "TankAliveInBattle"
_INPUTS = {"GetGunAngle", "GetTurretAngle", "GetSpeed"}


def _require(condition):
    if not condition:
        raise ValueError("unproved rest preview")


def _observations(owner, entry, script):
    """Prove the conjunction and its player-tank origin, not just three matching names."""
    nodes = script["nodes"]

    def links(key, pin):
        return [edge for edge in nodes[key]["connections"].values() if edge["pinIn"] == pin]

    def follow(key, pin, other):
        edge, = links(key, pin)
        target = edge["target"]
        _require(edge["pinOut"] == other and sum(
            e["pinOut"] == pin and e["target"] == key for e in links(target, other)) == 1)
        return target

    def function(key, group):
        node = nodes[key]
        _require(node["type"] == "ScenarioFunctionNode" and node["node"]["scenarioFunctionNode.className"] == group)
        return node["node"]["scenarioFunctionNode.functionName"]

    def branch(key):
        _require(nodes[key]["type"] == "ScenarioBranchNode" and not links(key, "false"))
        return follow(key, "true", "exec")

    key = follow(entry, "event", "exec")
    if nodes[key]["type"] == "ScenarioSetVarNode":
        variable = nodes[key]["node"]["scenarioSetVarNode.varPath"]
        _require(not links(key, "set") and nodes[key]["node"]["defaults"]["set"] ==
                 {"any.type": "bool", "any.value": True})
        gate = follow(key, "exit", "exec")
        read = nodes[follow(gate, "condition", "value")]
        _require(read["type"] == "ScenarioGetVarNode" and read["node"]["scenarioGetVarNode.varPath"] == variable)
        key = branch(gate)
    requests = []
    for _ in range(len(_INPUTS)):
        test = follow(key, "condition", "result")
        literal = nodes[test]["node"]["defaults"]["b"]
        _require(function(test, "float32") == "==" and not links(test, "b")
                 and literal["any.type"] == "float32" and type(literal["any.value"]) is float
                 and literal["any.value"] == 0.)
        sensor = follow(test, "a", "result")
        tank = follow(sensor, "tank", "result")
        scene = nodes[follow(tank, "scene", "scene")]
        _require(function(tank, "Scene") == "GetPlayerTankComponent" and scene["type"] == "ScenarioSceneInfoNode"
                 and scene["node"]["scenarioSceneInfoNode.infoKind"] == "GetCurrentScene")
        requests.append(dict(at=0., owner=owner, entry=entry, ordinal=0, node=sensor,
                             function=function(sensor, "TankComponent"), value=0.))
        key = branch(key)
    _require({r["function"] for r in requests} == _INPUTS)
    _require(function(key, "Entity") == "ActivateState")
    return requests


def _receivers(scene):
    _require(unique_script_ids(scene))
    root, = nested(scene)
    receivers = []
    for entity, parts, _ in visit(scene):
        components = [c for c in entity.get("components", {}).values() if isinstance(c, dict)]
        _require(len(parts) == len(components) == entity.get("components", {}).get("count", len(components))
                 and len(nested(entity)) == len(entity.get("#hierarchy", ())))
        table = parts.get("ActionComponent", {})
        rows = [a for a in table.values() if isinstance(a, dict)]
        _require(len(rows) == table.get("ac.actionCount", 0))
        for row in rows:
            _require(type(row["act.event"]) is int and type(row["act.type"]) is int)
            # The scene can have an outer, unresolved Self start on a node
            # without a motion. It is not part of this explicit host signal
            # and is never used to dismiss the original Added diagnostic.
            if row["act.event"] == 1:
                _require(entity is root and row["act.type"] == 6 and row["act.entityName"] == "*** Self ***"
                         and "MotionComponent" not in parts)
            else:
                _require(row["act.event"] == 11 and row["act.type"] == 1 and "StateSwitcherComponent" in parts)
    template = ScenarioSession(scene, ())
    for owner, script in template.bindings.items():
        for key, node in script["nodes"].items():
            if node["type"] != "ScenarioEventNode":
                continue
            data = node["node"]
            event = data["ScenarioEventNode.eventName"]
            _require(event != "Added")
            if event == "Custom" and data["defaults"]["Event Name"]["any.value"] == _SIGNAL:
                _require(data["defaults"]["Event Name"]["any.type"] == "String")
                receivers.append(dict(owner=owner, entry=key, at=0.))
    selector, controller = receivers
    _require(selector["owner"] != controller["owner"])
    return template, receivers


def _child(entity, state):
    switch = entity_components(entity)["StateSwitcherComponent"]
    _require(type(state) is int and 0 <= state < switch["ssc.statesCount"])
    children = nested(entity)
    names = [switch[f"ssc.state{i}"] for i in range(switch["ssc.statesCount"])]
    _require(len(set(names)) == len(names) == len(children) and set(names) == {c["name"] for c in children})
    target, = [c for c in children if c["name"] == names[state]]
    return target


def _clip(entity, source):
    motion = entity_components(entity)["MotionComponent"]
    ref = motion["motion.filepath"]
    _require(isinstance(ref, str) and ref.endswith(".anim") and ":" not in ref and "\\" not in ref)
    path = PurePosixPath(ref)
    _require(not path.is_absolute() and ".." not in path.parts[1:])
    _require(bool(path.name) and path.name != ".anim")
    directory = source.parent.resolve()
    asset = (directory / (ref + ".dvpl")).resolve()
    _require(asset.is_relative_to(directory.parent) and asset != directory.parent)
    rate = motion.get("motion.playbackRate", 1.)
    _require(type(rate) in (float, int) and rate == 1. and motion.get("simpleMotion.rewindOnFinish", False) is False)
    duration, _ = read_attachment_clip(asset)
    _require(isfinite(duration) and 0 < duration <= 120)
    return ref, duration


def _initial(scene, template, receivers, inputs, observations):
    first, second = receivers
    selector = template.owners[first["owner"]]
    controller = template.owners[second["owner"]]
    start = ScenarioSession(scene, (), observations)
    result = start.run(inputs, 0.)
    _require(result["status"] == "ok" and not start.queue)
    a, b = result["events"]
    _require(all(e["owner"] == row["owner"] and e["entry"] == row["entry"] and not e.get("ignored")
                 for e, row in zip((a, b), receivers, strict=True)))
    (select,), (change, play) = a["commands"], b["commands"]
    _require(select[:2] == (8, first["owner"]) and change[:2] == (8, second["owner"]))
    branch = _child(selector, select[2])
    _require(branch is controller or any(n is controller for n, _, _ in visit(branch)))
    opening = _child(controller, change[2])
    switch = entity_components(controller)["StateSwitcherComponent"]
    initial = switch["ssc.activeState"]
    idle = _child(controller, initial)
    _require(opening is not idle and play == (6, opening["id"], 1))
    return selector, controller, opening, idle, select[2], change[2], initial, result["events"]


def _reject_moving(scene, observations, inputs, clips, prefix):
    # The first nonzero reading must suppress the entire opening,
    # including state-activation particles and any delayed commands.
    a, b = prefix
    for i, observation in enumerate(observations):
        bad = [*observations[:i], {**observation, "value": 1.}]
        probe = ScenarioSession(scene, (), bad, clips=clips)
        opposite = probe.run(inputs, 0.)
        _require(opposite["status"] == "ok" and not probe.queue and opposite["events"] == [a, {**b, "commands": []}])

def _active_effects(scene, outer, selected, control, opening, idle):
    # Inspect only the two proven states of the controlled switch. A
    # separate active particle or clock cannot be suppressed by this plan.
    frontier = [(node, None) for node in nested(scene)]
    allowed = {}
    while frontier:
        node, branch = frontier.pop()
        parts = entity_components(node)
        if node is opening or node is idle:
            branch = node
        if "MotionComponent" in parts:
            _require(node is opening or node is idle)
        if "ParticleEffectComponent" in parts:
            _require(branch is not None)
            allowed[id(node)] = branch is opening
        if node is outer:
            children = [_child(node, selected)]
        elif node is control:
            children = [opening, idle]
        else:
            _require("StateSwitcherComponent" not in parts)
            children = nested(node)
        frontier.extend((child, branch) for child in children)
    return allowed


def _preview(scene, source):
    template, receivers = _receivers(scene)
    requests = [dict(owner=r["owner"], custom=_SIGNAL, at=0.) for r in receivers]
    second = receivers[1]
    owner = second["owner"]
    observations = _observations(owner, second["entry"], template.bindings[owner])
    outer, control, opening, idle, selected, active, returned, prefix = _initial(
        scene, template, receivers, requests, observations)
    first, duration = _clip(opening, source)
    last, period = _clip(idle, source)
    _require(PurePosixPath(first).name != PurePosixPath(last).name)
    clips = {first: duration, last: period}
    _reject_moving(scene, observations, requests, clips, prefix)
    session = ScenarioSession(scene, (), observations, clips=clips)
    result = session.run(requests, duration)
    _require(result["status"] == "ok" and result["events"][:2] == prefix)
    alarm, = session.queue
    deadline, _, receiver, entries = alarm[:4]
    _require(receiver == owner and deadline > duration and len(entries) == 1 and
             session.bindings[owner]["nodes"][entries[0]]["node"]["ScenarioEventNode.eventName"] == "Alarm Clock")
    end = session.seek(deadline)
    blocked, = end["blocked"]
    missing = blocked["required"]
    _require(end["events"] == result["events"] and missing["kind"] == "draw" and missing["owner"] == owner
             and missing["entry"] == entries[0] and missing["ordinal"] == 0 and 0 < missing["n"] <= 16
             and blocked["at"] == deadline and not session.queue)
    next_draw = {k: v for k, v in missing.items() if k != "kind"}

    particles, changes = [], []
    effects = {id(e): None for e, c, _ in visit(scene) if "ParticleEffectComponent" in c}
    for event in result["events"][2:]:
        _require(not event["draws"] and not event.get("ignored"))
        for kind, target, value in event["commands"]:
            if kind != 1:
                changes.append((event["at"], event["owner"], kind, target, value))
                continue
            obj = template.owners[target]
            _require(value == 1 and event["owner"] == owner and effects[id(obj)] is None)
            tick = event["at"]
            effects[id(obj)] = EffectStart(tick, True, 1)
            particles.append(dict(entity=target, at=tick, repeats=1))
    _require(changes == [(duration, opening["id"], 8, owner, returned), (duration, owner, 6, idle["id"], -1)])
    active_effects = _active_effects(scene, outer, selected, control, opening, idle)
    _require(len(particles) == len(active_effects))
    for key, intro in active_effects.items():
        start = effects[key]
        _require(start and (start.delay < duration if intro else start.delay == duration))

    entity_components(outer)["StateSwitcherComponent"]["ssc.activeState"] = selected
    switch = entity_components(control)["StateSwitcherComponent"]
    switch["ssc.activeState"] = active
    timelines = {id(switch): [(0., active), (duration, returned)]}
    starts = {id(opening): [dict(at=0., repeats=1)], id(idle): [dict(at=duration, repeats=-1)]}

    def binding(actor, state, ref, length, at, repeats):
        return dict(owner=owner, state=state, entity=actor["id"], at=at, repeats=repeats,
                    clip=PurePosixPath(ref).name, duration=length)

    proof = dict(schema=1, signal=_SIGNAL, receivers=receivers, observations=observations,
                 selector=dict(owner=outer["id"], state=selected),
                 opening=binding(opening, active, first, duration, 0., 1),
                 idle=binding(idle, returned, last, period, duration, -1),
                 particles=particles, nextDraw=dict(next_draw, at=deadline))
    return scene, effects, starts, timelines, proof


def rest_preview(scene, source):
    """Never mutate the raw scene or supply observations to a replay session."""
    try:
        return _preview(deepcopy(scene), source)
    except (KeyError, ValueError, TypeError, IndexError, AttributeError, OSError, RecursionError, OverflowError):
        return None
