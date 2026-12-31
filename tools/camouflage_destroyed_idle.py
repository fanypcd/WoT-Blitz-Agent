"""One explicit mounted idle choice during the isolated destruction preview.

An authored random call is still missing at the first alarm. Enumerate its
whole domain to prove only the prefix ending at the return to the idle state.
Neither that enumeration nor the explicit first choice is a replay reading.
"""
from collections import Counter
from math import isfinite

from attachment_preview_actions import component_actions
from attachment_relay import _bound_clip
from attachment_rest_preview import _clip
from attachment_scenario_trace import ScenarioSession
from camouflage_static_scenario import _catalog, _slots
from export_tank_camouflage import visit
from export_tank_glb import entity_components, nested


_DEAD = ("TankDeadInBattle", "TankDeadInHangar")


def _require(ok):
    if not ok:
        raise ValueError("unproved destroyed idle preview")


def _ports(row):
    """Only the wired inputs and outputs of this proved script family."""
    kind, node = row["type"], row["node"]
    action = {"exec": "exec", "entity": "entity"}
    if kind == "ScenarioEventNode":
        return {}, {"event": "exec"}
    if kind == "ScenarioBranchNode":
        return {"exec": "exec", "condition": "bool"}, {"true": "exec", "false": "exec"}
    if kind == "ScenarioSetAlarmClockNode":
        return action, {}
    if kind == "ScenarioSceneInfoNode":
        _require(node["scenarioSceneInfoNode.infoKind"] == "GetCurrentEntity")
        return {}, {"entity": "entity"}
    if kind == "ScenarioGetMemberNode":
        _require(node["scenarioGetMemberNode.className"] == "Entity")
        field = node["scenarioGetMemberNode.fieldName"]
        return {"object": "entity"}, {field: {"parent": "entity", "stateSwitcherVisibility": "bool"}[field]}
    _require(kind == "ScenarioFunctionNode")
    return {
        ("Random", "Random"): ({}, {"result": "int64"}),
        ("int64", "=="): ({"a": "int64"}, {"result": "bool"}),
        ("Entity", "FindChildByName"): ({"entity": "entity"}, {"result": "entity"}),
        ("Entity", "ActivateState"): (action, {"exit": "exec"}),
        ("Entity", "StartAnimation"): (action, {"exit": "exec"}),
    }[node["scenarioFunctionNode.className"], node["scenarioFunctionNode.functionName"]]


def _check_edges(nodes):
    # pinIn names the local pin in both archive directions. A reciprocal
    # record alone says nothing about whether that pin exists or can drive
    # the opposite input. Literal-only parameters must stay disconnected.
    ports = {key: _ports(row) for key, row in nodes.items()}
    edges = Counter((k, edge["pinIn"], edge["pinOut"], edge["target"])
                    for k, row in nodes.items() for edge in row["connections"].values())
    counts = Counter()
    for (a, u, v, b), count in edges.items():
        _require(a != b and count == edges[b, v, u, a] == 1)
        inputs, outputs = ports[a]
        if u in inputs:
            _require(ports[b][1].get(v) == inputs[u])
        else:
            _require(ports[b][0].get(v) == outputs[u])
        counts[a, u] += 1
    for key, (inputs, outputs) in ports.items():
        for pin, kind in inputs.items():
            _require(counts[key, pin] >= 1 if kind == "exec" else counts[key, pin] == 1)
        for pin, kind in outputs.items():
            if kind == "exec":
                _require(counts[key, pin] <= 1)


def _events(script):
    nodes = script["nodes"]
    _check_edges(nodes)
    result = {}
    for key, row in nodes.items():
        if row["type"] != "ScenarioEventNode":
            continue
        node = row["node"]
        kind = node["ScenarioEventNode.eventName"]
        _require(kind not in result)
        if kind == "Custom":
            _require(node["defaults"] == {"Event Name": {"any.type": "String", "any.value": "OnShoot"}})
        elif kind != "State Activated":
            _require(not node.get("defaults"))
        result[kind] = key
    return result


def _actors(session):
    # The source loader has verified the absent binding on the static
    # state. Its private projection may have a gap in component numbering.
    _catalog(session.scene)
    parts = {key: entity_components(node) for key, node in session.owners.items()}
    for key, node in session.owners.items():
        raw = node["components"]
        _require(0 < key < 2**53 and len(raw) - 1 == len(parts[key]) == raw["count"]
                 and len(nested(node)) == len(node.get("#hierarchy", ())))
    owner, = [key for key, c in parts.items() if "StateSwitcherComponent" in c]
    switch = parts[owner]["StateSwitcherComponent"]
    control = session.owners[owner]
    roots = nested(session.scene)
    other, = [node["id"] for node in roots if node is not control]
    _require(len(roots) == 2 and type(switch["ssc.statesCount"]) is int and switch["ssc.statesCount"] == 3)
    states = [switch[f"ssc.state{i}"] for i in range(switch["ssc.statesCount"])]
    children = {node["name"]: node["id"] for node in nested(control)}
    _require(len(set(states)) == len(nested(control)) == len(children) and set(states) == set(children))
    # The general interpreter accepts invariant visibility across same-name
    # descendants. The mounted proof must identify a unique state node.
    names = Counter(node.get("name") for node, _, _ in visit(control))
    _require(all(isinstance(name, str) and name and names[name] == 1 for name in states))
    initial = switch["ssc.activeState"]
    _require(type(initial) is int and 0 <= initial < len(states))
    idle = children[states[initial]]
    shot, = [key for key, kind, signal in session.motion.bound.requests if signal == "OnShoot"]
    branch, = [key for key in children.values() if key not in (idle, shot)]
    _require(session.bindings.keys() == {owner, branch, shot, other})
    _require({key for key, c in parts.items() if "MotionComponent" in c} == {branch, shot, other})
    _require(all(c.get("MotionComponent", {}).get("simpleMotion.repeatsCount", 0) == 0 for c in parts.values()))
    events = {key: _events(script) for key, script in session.bindings.items()}
    _require(events[owner].keys() == {"Added", "Alarm Clock", "Custom", "State Activated"}
             and events[other].keys() == {"Custom"}
             and all(events[key].keys() == {"Motion Fragment Stop"} for key in (branch, shot)))
    nodes = session.bindings[owner]["nodes"]
    activated = nodes[events[owner]["State Activated"]]["node"]["defaults"]["State"]
    _require(activated["any.type"] == "int64" and type(activated["any.value"]) is int
             and activated["any.value"] == initial)
    random, = [k for k, row in nodes.items() if row["node"].get("scenarioFunctionNode.className") == "Random"]
    limit = nodes[random]["node"]["defaults"]["n"]
    n = limit["any.value"]
    _require(limit["any.type"] == "int64" and type(n) is int and 1 <= n <= 16)
    alarm, = [row for row in nodes.values() if row["type"] == "ScenarioSetAlarmClockNode"]
    delay = alarm["node"]["defaults"]["delay"]
    period = delay["any.value"]
    _require(delay["any.type"] == "float32" and type(period) is float and isfinite(period) and period > 0.)
    draw = dict(owner=owner, entry=events[owner]["Added"], ordinal=0, node=random, n=n, value=n)
    return events, draw, period, initial, states.index(session.owners[branch]["name"]), idle, branch, shot, other


def _action_rows(node):
    """Read the actual numbered slots, including stops and dormant shot starts."""
    raw = entity_components(node)["ActionComponent"]
    keys = _slots(raw, "ac.actionCount")
    _require(keys and raw.keys() == keys | {"comp.typename", "ac.actionCount"})
    rows = []
    for key in sorted(keys):
        row = raw[key]
        _require(isinstance(row, dict) and all(k.startswith("act.") for k in row))
        _require(all(type(row[k]) is int for k in ("act.event", "act.type", "act.stopAfterNRepeats",
                                                   "act.stateActivated")))
        _require(all(type(row[k]) in (int, float) and row[k] == 0 for k in ("act.delay", "act.delayVariation")))
        signal = row["act.userEventId"]
        _require(signal in ("", "OnShoot", *_DEAD)
                 and row["act.event"] == (2 if signal else 1)
                 and row["act.type"] == (4 if signal in _DEAD else 1)
                 and row["act.stopAfterNRepeats"] == (1 if signal else -1)
                 and row["act.stateActivated"] == -1 and row["act.stopWhenEmpty"] is False
                 and row["act.eventToTrigger"] == "")
        path = row["act.entityName"].split("->")
        _require(1 <= len(path) <= 2)
        target = node
        for name in path:
            target, = [child for child in nested(target) if name and child.get("name") == name]
        _require("ParticleEffectComponent" in entity_components(target) and not target.get("#hierarchy"))
        rows.append(row.copy())
    return rows


def mounted_actions(root, entry, proof):
    """Capture the source mount, independently of the compiled stop groups."""
    identity = dict(source=entry["path"].relative_to(root).as_posix(), item=entry["item"], slot=entry["slot"])
    _require(all(isinstance(value, str) and value and proof[k] == value for k, value in identity.items()))
    seen = set()

    def capture(node):
        key, name = node["id"], node["name"]
        _require(type(key) is int and 0 < key < 2**53 and key not in seen and isinstance(name, str) and name)
        seen.add(key)
        components = entity_components(node)
        result = dict(id=key, name=name, particle="ParticleEffectComponent" in components,
                      children=[capture(child) for child in node.get("#hierarchy", [])])
        if "ActionComponent" in components:
            result["actions"] = _action_rows(node)
        return result

    return dict(schema=1, **identity, roots=[capture(node) for node in entry["scene"]["#hierarchy"]])


def _particles(session, owners, shot):
    """Each Added emitter must be stopped independently by both death signals."""
    bound = session.motion.bound
    _require(not session.motion.invalid and not bound.unsupported
             and not component_actions(session.scene, report_unsupported=True)[1])
    _require({key for key, node in session.owners.items() if "ActionComponent" in entity_components(node)}
             == {*owners, shot})
    groups = {(shot, "Custom", "OnShoot")}
    particles = {key for key, entity in session.owners.items() if "ParticleEffectComponent" in entity_components(entity)}
    expected = {}
    stops = []
    for owner in (*owners, shot):
        node = session.owners[owner]
        _action_rows(node)
        targets = {child["id"] for child, c, _ in visit(node) if "ParticleEffectComponent" in c}
        _require(targets and targets <= particles)
        particles -= targets
        if owner != shot:
            stops.append(dict(owner=owner, targets=sorted(targets)))
        for signal in (("OnShoot",) if owner == shot else (None, *_DEAD)):
            group = owner, "Custom" if signal else "Added", signal
            groups.add(group)
            commands = []
            for action in bound.groups[group]:
                target, = action.targets
                _require(not action.delay and not action.ambiguous and action.kind == (4 if signal in _DEAD else 1)
                         and (action.kind == 4 or action.repeats == (1 if signal else -1)))
                commands.append((action.kind, target["id"], 0 if signal in _DEAD else action.repeats))
            _require(len(commands) == len(targets) and {cmd[1] for cmd in commands} == targets)
            expected[group] = commands
    _require(not particles and groups == bound.requests.keys() == bound.groups.keys())
    return stops, expected


def _prove(scene, source):
    template = ScenarioSession(scene, (), clips={})
    events, draw, period, initial, selected, idle, branch, shot, other = _actors(template)
    owner = draw["owner"]
    stops, expected = _particles(template, sorted((idle, branch, other)), shot)
    clips = dict(_clip(template.owners[key], source) for key in (branch, shot, other))
    motion = entity_components(template.owners[branch])["MotionComponent"]["motion.filepath"]
    duration = clips[motion]
    _require(period < duration < 2 * period)
    alarm = events[owner]["Alarm Clock"]
    request = {**draw, "entry": alarm}
    del request["value"]
    inputs, component_events = [], []
    for signal in (None, *_DEAD):
        for key in template.owners:
            group = key, "Custom" if signal else "Added", signal
            if key == owner and signal is None:
                inputs.append(dict(owner=key, at=0., added=True))
            if group in expected:
                inputs.append(dict(owner=key, at=0., **({"custom": signal} if signal else {"added": True})))
                component_events.append(dict(owner=key, at=0., entry=template.motion.bound.requests[group],
                                             commands=expected[group], draws=[], ordinal=0,
                                             **({"custom": signal} if signal else {})))

    def trace(draws, until, missing=None):
        session = ScenarioSession(scene, draws, clips=clips)
        result = session.run(inputs, until)
        _require(not result["unused"] and not result["unusedHost"] and result["used"] == len(draws))
        if missing:
            blocked, = result["blocked"]
            _require(blocked["at"] == until and blocked["required"] == dict(kind="draw", **missing))
        else:
            _require(result["status"] == "ok")
        rows = result["events"]
        _require([e for e in rows if e["entry"].startswith("ActionComponent/")] == component_events)
        return session, [e for e in rows if not e["entry"].startswith("ActionComponent/")]

    def event(key, entry, at, commands, value=None):
        draws = [] if value is None else [dict(node=draw["node"], n=draw["n"], value=value)]
        return dict(owner=key, entry=entry, at=at, commands=commands, draws=draws, ordinal=0)

    def alarms(session, times):
        _require(sorted((t, k, keys) for t, _, k, keys, *_ in session.queue)
                 == [(t, owner, (alarm,)) for t in times])

    absent = {k: v for k, v in draw.items() if k != "value"}
    session, rows = trace([], 0., absent)
    _require(not rows and not session.queue)
    for value in range(draw["n"]):
        session, rows = trace([{**draw, "value": value}], 0.)
        _require(rows == [event(owner, draw["entry"], 0., [], value)])
        alarms(session, [period])

    opening = event(owner, draw["entry"], 0., [(8, owner, selected), (6, branch, 1)], draw["value"])
    session, rows = trace([draw], period, request)
    _require(rows == [opening])
    # Missing at the alarm stays missing. All possible results leave the
    # active motion alone until its original DVAF deadline. Future timers
    # differ and must not be interpreted as a common continuation.
    for value in range(draw["n"] + 1):
        session, rows = trace([draw, {**request, "value": value}], duration)
        _require(rows == [opening, event(owner, alarm, period, [], value),
                          event(branch, events[branch]["Motion Fragment Stop"], duration, [(8, owner, initial)]),
                          event(owner, events[owner]["State Activated"], duration, [])])
        alarms(session, ([2 * period] if value != draw["n"] else []) + [duration + period])
    return dict(schema=1, draw=draw, idle=dict(entity=idle, state=initial),
                branch=dict(entity=branch, state=selected, motion=motion, duration=duration),
                signals=list(_DEAD), stops=stops, nextDraw=dict(at=period, **request), equivalentUntil=duration)


def destroyed_idle(root, plan):
    """Resolve exactly one installed source in this vehicle's battle scope."""
    active = [entry for entry in plan if not entry["garage"]]
    try:
        candidates = []
        for entry in active:
            if not entry["companion"] or not entry["ignored"]:
                continue
            if not any("StateSwitcherComponent" in c for _, c, _ in visit(entry["scene"])):
                continue
            candidates.append(entry)
        entry, = candidates
        target, = entry["targets"]
        path = entry["path"]
        _require(path.resolve().parent == root.resolve() / "3d/Tanks/Customization"
                 and sum(e["path"].resolve() == path.resolve() for e in active) == 1
                 and sum(t[0] is target[0] for e in active for t in e["targets"]) == 1)
        proof = _prove(entry["scene"], path)
        ignored, = entry["ignored"]
        _require(ignored["owner"] == proof["idle"]["entity"] and ignored["reason"] == "unboundScriptPlaceholder")
        proof.update(source=path.relative_to(root).as_posix(), item=entry["item"], slot=entry["slot"])
        return entry, proof
    except (AttributeError, IndexError, KeyError, OSError, OverflowError, RecursionError, TypeError, ValueError):
        return None


def apply_destroyed_idle(scene, proof, starts, tracks, switches):
    """Project only the chosen clip onto the fresh destroyed copy."""
    actors = {node["id"]: node for node, _, _ in visit(scene)}
    branch = actors[proof["branch"]["entity"]]
    idle = actors[proof["idle"]["entity"]]
    switch = entity_components(actors[proof["draw"]["owner"]])["StateSwitcherComponent"]
    _require(not switches and switch["ssc.activeState"] == proof["idle"]["state"]
             and starts == {id(node): None for node in actors.values() if "ParticleEffectComponent" in entity_components(node)}
             and tracks == {id(node): [] for node in actors.values() if "MotionComponent" in entity_components(node)})
    switch["ssc.activeState"] = proof["branch"]["state"]
    switches[id(switch)] = [(0., proof["branch"]["state"]), (proof["equivalentUntil"], proof["idle"]["state"])]
    tracks[id(branch)] = [{"at": 0., "repeats": 1}]
    return {"branch": id(branch), "idle": id(idle)}


def bind_destroyed_idle(proof, roles, glb, stats, clips, extras):
    """Reject a missing drawable branch or an animation on a different skin."""
    clip, = clips
    name = clip["name"]
    record, = [r for r in stats["attachmentSkins"] if r["sourceEntity"] == roles["branch"]]
    schedule = [{"at": 0., "repeats": 1}]
    remaining = {record["skin"]: {**record, "schedule": schedule}}
    _require(_bound_clip(clip, schedule, remaining) and not remaining
             and extras["wotbAttachmentMotion"][name] == schedule
             and record["motion"] == proof["branch"]["motion"]
             and clip["extras"]["wotbMotionClock"] == dict(duration=proof["equivalentUntil"],
                                                          playbackRate=1., rewindOnFinish=False))
    for role, identity in roles.items():
        index = stats["attachmentParticleBranches"][identity]
        node = glb.nodes[index]
        visible = role == "branch"
        meshes = [glb.nodes[child] for child in node["children"] if "mesh" in glb.nodes[child]]
        _require(meshes and (not visible or any(mesh.get("skin") == record["skin"] for mesh in meshes)))
        _require(node["extras"]["wotbAttachmentVisibility"] == [[0., visible], [proof["equivalentUntil"], not visible]]
                 and (not visible or index == record["node"]))
        node["extras"]["wotbDestroyedRole"] = role
        proof[role]["node"] = index
    proof["branch"]["clip"] = name
    extras["wotbDestroyedIdle"] = proof
