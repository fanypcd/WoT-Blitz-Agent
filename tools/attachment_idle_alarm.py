"""One explicit, timed idle alternative for an isolated state activation."""
from copy import deepcopy
from math import isfinite
from pathlib import PurePosixPath

from attachment_preview_scenario import unique_script_ids
from attachment_rest_preview import _child, _clip
from attachment_scenario_trace import ScenarioSession
from export_tank_camouflage import visit
from export_tank_glb import entity_components, nested


def _require(condition):
    if not condition:
        raise ValueError("unproven idle alarm")


def _event(nodes, name):
    key, = (k for k, row in nodes.items() if row["type"] == "ScenarioEventNode"
            and row["node"]["ScenarioEventNode.eventName"] == name)
    return key


def _role(root, state, clips):
    actor = _child(root, state)
    group = [actor, *(child for child, _, _ in visit(actor))]
    _require(1 <= len(group) <= 8)
    refs = set()
    for node in group:
        parts = entity_components(node)
        _require(not {"ParticleEffectComponent", "StateSwitcherComponent", "ScenarioComponent"}.intersection(parts))
        _require("SkeletonComponent" in parts and "RenderComponent" in parts)
        refs.add(parts["MotionComponent"]["motion.filepath"])
    ref, = refs
    return dict(entity=actor["id"], state=state, members=[e["id"] for e in group],
                clip=PurePosixPath(ref).name, duration=clips[ref])


def _play(role, repeats):
    return [(6, target, repeats) for target in role["members"]]


def _run(scene, inputs, clips, draws):
    session = ScenarioSession(scene, draws, clips=clips)
    _require(not (session.motion.invalid or session.motion.loops or session.motion.bound.unsupported))
    # Stop at the next missing observation. Do not fill a stream or borrow
    # another receiver's draw. Each trial starts from an untouched instance.
    result = session.run(inputs, 360.)
    failure, = result["blocked"]
    _require(not (session.queue or result["unused"] or result["unusedHost"]))
    _require(failure["required"]["kind"] == "draw" and result["used"] == len(draws))
    events = result["events"]
    _require(not any(row.get("ignored") for row in events))
    return events, failure["at"], failure["required"]


def _compile(scene, source):
    root, = nested(scene)
    owner = root["id"]
    parts = entity_components(root)
    switch = parts["StateSwitcherComponent"]
    initial = switch["ssc.activeState"]
    _require(type(initial) is int and unique_script_ids(scene))
    _require(not {"MotionComponent", "ParticleEffectComponent", "RenderComponent"}.intersection(parts))
    host = ScenarioSession(scene, ())
    _require(list(host.bindings) == [owner])
    nodes = host.bindings[owner]["nodes"]
    entry = _event(nodes, "State Activated")
    alarm = _event(nodes, "Alarm Clock")
    state_pin = nodes[entry]["node"]["defaults"]["State"]
    _require(type(state_pin["any.value"]) is int and state_pin == {"any.type": "int64", "any.value": initial})
    _require(not nodes[alarm]["node"].get("defaults"))
    _require(not any(row["type"] == "ScenarioEventNode" and
                     row["node"]["ScenarioEventNode.eventName"] == "Added" for row in nodes.values()))
    clips, effects = {}, {}
    for entity, components, _ in visit(scene):
        table = entity["components"]
        _require(abs(entity["id"]) < 2**53 and type(table["count"]) is int
                 and len(components) == table["count"] == len(table) - 1
                 and set(table) == {"count", *(f"{i:04d}" for i in range(table["count"]))})
        actions = components.get("ActionComponent")
        if actions:
            count = actions["ac.actionCount"]
            _require(type(count) is int and 0 <= count == len(actions) - 2)
            for index in range(count):
                event = actions[f"{index:04d}"]["act.event"]
                _require(type(event) is int and event in (2, 3, 8, 11))
        if "ParticleEffectComponent" in components:
            effects[id(entity)] = None
        if "MotionComponent" in components:
            ref, duration = _clip(entity, source)
            _require(clips.setdefault(ref, duration) == duration)
    idle = _role(root, initial, clips)
    inputs = [dict(owner=owner, at=0., entry=entry)]
    prefix, delay, need = _run(scene, inputs, clips, [])
    first, = prefix
    _require(first == dict(owner=owner, at=0., entry=entry, ordinal=0, draws=[], commands=_play(idle, -1)))
    _require(isfinite(delay) and 0 < delay <= 120 and need["owner"] == owner
             and need["entry"] == alarm and need["ordinal"] == 0
             and type(need["n"]) is int and 1 <= need["n"] <= 16)
    branch = None
    for value in range(need["n"] + 1):
        draw = {k: v for k, v in need.items() if k != "kind"}
        draw["value"] = value
        rows, end, next_need = _run(scene, inputs, clips, [draw])
        _require(rows[0] == first and next_need == dict(need, ordinal=1))
        action = rows[1]
        _require(action["at"] == delay and action["owner"] == owner and action["entry"] == alarm
                 and action["ordinal"] == 0 and action["draws"] == [dict(node=draw["node"], n=draw["n"], value=value)])
        if value < need["n"]:
            _require(len(rows) == 2 and action["commands"] == [] and end == delay + delay)
            continue
        _, _, finish, restart = rows
        state = action["commands"][0][2]
        _require(type(state) is int and state != initial)
        branch = _role(root, state, clips)
        _require(branch["clip"] != idle["clip"] and action["commands"] == [(8, owner, state), *_play(branch, 1)])
        back = delay + branch["duration"]
        _require(finish["at"] == back and finish["owner"] == branch["entity"] and not finish["draws"]
                 and finish["entry"].startswith("ActionComponent/") and finish["commands"] == [(8, owner, initial)])
        _require(restart == dict(first, at=back, ordinal=1) and end == back + delay)
    _require(branch is not None)
    starts = {}
    for role, cues in ((idle, [dict(at=0., repeats=-1), dict(at=back, repeats=-1)]),
                       (branch, [dict(at=delay, repeats=1)])):
        for member in role["members"]:
            starts[id(host.owners[member])] = cues
    timeline = {id(switch): [(0., initial), (delay, state), (back, initial)]}
    proof = dict(schema=1, owner=owner, entry=entry, draw=dict(draw, at=delay), idle=idle,
                 branch=branch, returnAt=back, nextDrawAt=end)
    return scene, effects, starts, timeline, proof


def idle_alarm_preview(scene, source):
    """A failed proof leaves all ordinary previews unchanged."""
    try:
        return _compile(deepcopy(scene), source)
    except (ValueError, TypeError, KeyError, IndexError, OSError, AttributeError, OverflowError, RecursionError):
        return None


def bind_idle_alarm(proof, scene, stats, nodes, animations, extras):
    """Ensure both states were actually exported with the proven cues and skin owners."""
    support = extras["wotbPreviewSupport"]
    _require(not (stats.get("unresolved_attachment_switch") or stats.get("attachment_unbound_skins")
                  or support["unboundChannels"] or support["particles"]))
    _require(len(animations) == len(extras["wotbAttachmentMotion"]) == 2)
    actors = {entity["id"]: entity for entity, _, _ in visit(scene)}
    records = stats["attachmentSkins"]
    skins = {row["sourceEntity"]: row["skin"] for row in records}
    _require(len(skins) == len(records) == len(set(skins.values())) ==
             len(proof["idle"]["members"]) + len(proof["branch"]["members"]))
    at, back = proof["draw"]["at"], proof["returnAt"]
    for role in ("idle", "branch"):
        row = proof[role]
        is_idle = role == "idle"
        cues = ([dict(at=0., repeats=-1), dict(at=back, repeats=-1)] if is_idle else [dict(at=at, repeats=1)])
        _require(extras["wotbAttachmentMotion"][row["clip"]] == cues)
        clip, = (c for c in animations if c["name"] == row["clip"])
        clock = clip["extras"]["wotbMotionClock"]
        binding = clip["extras"]["wotbMotionBinding"]
        _require(clock["duration"] == row["duration"] and clock["playbackRate"] == 1.
                 and clock["rewindOnFinish"] is False and binding["schema"] == 2
                 and binding["owners"] == len(row["members"]) and not binding["unboundOwners"]
                 and set(binding["skins"]) == {skins[id(actors[k])] for k in row["members"]})
        actor = actors[row["entity"]]
        index = stats["attachmentParticleBranches"][id(actor)]
        tag = nodes[index]["extras"]
        _require(tag["wotbAttachmentVisibility"] == [[0., is_idle], [at, not is_idle], [back, is_idle]])
        tag["wotbIdleAlarmRole"] = role
    support["requiresIdleAlarmInput"] = True
    extras["wotbIdleAlarm"] = proof
