"""Prove a signed, resumable turret-angle motion for one mounted part.

The asset supplies a polling graph, never the host's angle history. Exporting
the driver must not remove the preview's incomplete-action diagnostic.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from math import isfinite
from typing import NamedTuple

from attachment_preview_actions import apply_attachment_preview, attachment_actions
from attachment_preview_scenario import unique_script_ids
from attachment_relay import _bound_clip
from attachment_scenario_trace import ScenarioSession
from export_tank_glb import entity_components, nested, state_keep_children


def _require(ok):
    if not ok:
        raise ValueError("unsupported turret motion")


def _driver(nodes):
    """Walk both execution and data pins. Account for every edge, in both directions."""
    edges = Counter((key, e["pinIn"], e["pinOut"], e["target"])
                    for key, node in nodes.items() for e in node["connections"].values())
    expected = set()

    def link(key, pin, out, kind):
        target, = [e["target"] for e in nodes[key]["connections"].values()
                   if e["pinIn"] == pin and e["pinOut"] == out]
        expected.add((key, pin, out, target))
        expected.add((target, out, pin, key))
        _require(nodes[target]["type"] == "Scenario" + kind + "Node")
        return target

    def current(key):
        info = link(key, "entity", "entity", "SceneInfo")
        _require(nodes[info]["node"]["scenarioSceneInfoNode.infoKind"] == "GetCurrentEntity")

    def function(key, pin, out, group, name):
        target = link(key, pin, out, "Function")
        data = nodes[target]["node"]
        _require(data["scenarioFunctionNode.className"] == group
                 and data["scenarioFunctionNode.functionName"] == name)
        if group == "Entity":
            current(target)
        return target

    def literal(key, pin, kind="float32"):
        data = nodes[key]["node"]["defaults"][pin]
        value = data["any.value"]
        expected_type = {"float32": float, "int64": int, "String": str}[kind]
        _require(data["any.type"] == kind and type(value) is expected_type)
        return value

    def alarm(key, pin):
        clock = link(key, pin, "exec", "SetAlarmClock")
        current(clock)
        _require(set(nodes[clock]["node"]["defaults"]) == {"delay"})
        return clock, literal(clock, "delay")

    triggers, entries, receivers = set(), set(), []
    for key, row in nodes.items():
        if row["type"] != "ScenarioEventNode":
            continue
        data = row["node"]
        if data["ScenarioEventNode.eventName"] == "Custom":
            event = literal(key, "Event Name", "String")
            _require(event and event not in triggers and set(data["defaults"]) == {"Event Name"})
            triggers.add(event)
            entries.add(function(key, "event", "exec", "Entity", "MotionUpdateSpeed"))
        else:
            _require(data["ScenarioEventNode.eventName"] == "Alarm Clock" and not data.get("defaults"))
            receivers.append(key)

    initial, = entries
    receiver, = receivers
    start = function(initial, "exit", "exec", "Entity", "StartAnimation")
    _require(literal(initial, "speed") == -1 and literal(start, "repeats", "int64") == 1)
    first, period = alarm(start, "exit")
    _require(isfinite(period) and period > 0)

    branch = link(receiver, "event", "exec", "Branch")
    either = function(branch, "condition", "result", "bool", "Or")
    high = function(either, "a", "result", "float32", ">=")
    low = function(either, "b", "result", "float32", "<=")
    threshold = literal(high, "b")
    _require(0 < threshold <= 180 and literal(low, "b") == -threshold)
    angle, = {function(test, "a", "result", "TankComponent", "GetTurretAngle") for test in (high, low)}
    function(angle, "tank", "result", "Entity", "FindParentTankComponent")

    clocks = {first}
    for pin, speed in (("true", 1), ("false", -1)):
        clock, delay = alarm(branch, pin)
        _require(clock not in clocks and delay == period)
        clocks.add(clock)
        update = function(clock, "exit", "exec", "Entity", "MotionUpdateSpeed")
        _require(literal(update, "speed") == speed)
        function(update, "exit", "exec", "Entity", "MotionResume")
    _require(edges == Counter(expected) and {edge[0] for edge in expected} == set(nodes))
    return triggers, {"period": period, "thresholdDeg": threshold}


def turret_motion(scene, actions, events, pending):
    """Require a fresh preview that activates the timer owner exactly once."""
    if not {"", "Alarm Clock"} <= pending or not pending.intersection(events):
        return None
    try:
        _require(unique_script_ids(scene))
        session = ScenarioSession(scene, ())
        _require(len(session.bindings) == 2)
        for entity in session.owners.values():
            # entity_components collapses duplicate type names.
            types = [c["comp.typename"] for c in entity.get("components", {}).values() if isinstance(c, dict)]
            _require(len(types) == len(set(types)))
        owner, = [session.owners[key] for key in session.bindings
                  if "MotionComponent" in entity_components(session.owners[key])]
        selector = session.parents[id(owner)]
        switch = entity_components(selector)["StateSwitcherComponent"]
        parent = session.bindings[selector["id"]]
        script = session.bindings[owner["id"]]
        _require(all(not s["variables"] and s["version"] == 0 for s in (script, parent)))
        triggers, driver = _driver(script["nodes"])
        event, = [name for name in events if name in triggers]
        _require(pending == {"", "Alarm Clock", *triggers})
        # Only direct state selection and independent child animations may
        # coexist. No additional timers, senders or motion callbacks.
        receivers = set()
        for row in parent["nodes"].values():
            data = row["node"]
            if row["type"] == "ScenarioFunctionNode":
                _require(data["scenarioFunctionNode.className"] == "Entity"
                         and data["scenarioFunctionNode.functionName"] in
                         ("FindChildByName", "ActivateState", "StartAnimation"))
            elif row["type"] == "ScenarioEventNode":
                kind = data["ScenarioEventNode.eventName"]
                _require(kind in ("Added", "Custom"))
                signal = ""
                if kind == "Custom":
                    name = data["defaults"]["Event Name"]
                    signal = name["any.value"]
                    _require(name["any.type"] == "String" and isinstance(signal, str) and signal)
                _require(signal not in receivers)
                receivers.add(signal)
            else:
                _require(row["type"] == "ScenarioSceneInfoNode"
                         and data["scenarioSceneInfoNode.infoKind"] == "GetCurrentEntity")
        _require(triggers <= receivers)
        active, kept = state_keep_children(switch, [child["name"] for child in nested(selector)])
        _require(active and kept and owner["name"] in kept and "ActionComponent" not in entity_components(owner))
        selected = []
        for action in actions:
            _require(not (action.relay or action.ambiguous or action.activation or action.finish_owner
                          or action.start_owner or any(target is owner for target in action.targets)))
            if action.kind == 8:
                _require(action.targets[0] is switch and action.owner is None and not action.delay and action.event)
                if action.event in events:
                    selected.append(action)
        command, = selected
        _require(command.event == event and command.switch_index == switch["ssc.activeState"]
                 and switch[f"ssc.state{command.switch_index}"] == owner["name"])

        # Pending keys are a set. Exclude collisions with unsupported commands
        # from other entities by compiling again without just this receiver.
        memo = {}
        probe = deepcopy(scene, memo)
        components = memo[id(owner)]["components"]
        key, = [k for k, v in components.items()
                if isinstance(v, dict) and v.get("comp.typename") == "ScenarioComponent"]
        del components[key]
        if "count" in components:
            components["count"] -= 1
        _require(not attachment_actions(probe, report_unsupported=True)[1])
        motion = entity_components(owner)["MotionComponent"]
        _require(type(motion["motion.playbackRate"]) is float and motion["motion.playbackRate"] == 1
                 and motion["simpleMotion.rewindOnFinish"] is False)
        return id(owner), motion["motion.filepath"], driver
    except (KeyError, ValueError, TypeError, IndexError, AttributeError, RecursionError):
        return None


class SignedTurret(NamedTuple):
    owner: int
    parent: int
    state: int

    def check(self, session, batch, custom):
        # A single actor, one activation, and no completion listeners:
        # the only subsequent events can be the actor's own alarm.
        (tx, commands), = batch
        if session.blocked or tx.draws or tx.ignored or tx.delayed:
            raise ValueError("incomplete signed motion history")
        if not session.events:
            clocks = {row[0] for row in session.motion.clocks(session)}
            targets = {target for _, target, _ in commands[1:]}
            if (not custom or tx.owner != self.parent or commands[:1] != [(8, self.parent, self.state)]
                    or len(targets) != len(commands) - 1 or targets.intersection((self.owner, self.parent))
                    or not targets <= clocks or any(kind != 6 or not count or count >= 2**53
                                                    for kind, _, count in commands[1:])):
                raise ValueError("unproven signed motion selector")
        elif len(session.events) == 1:
            if (custom != session.events[0]["custom"] or not tx.signed
                    or commands != [("MotionUpdateSpeed", self.owner, -1), (6, self.owner, 1)]):
                raise ValueError("invalid signed motion start")
        elif (custom is not None or not tx.signed or len(tx.observations) != 1 or not commands
              or commands[0] not in (("MotionUpdateSpeed", self.owner, 1), ("MotionUpdateSpeed", self.owner, -1))
              or commands[1:] != [("MotionResume", self.owner, 1)]):
            raise ValueError("invalid signed motion alarm")


def signed_trace(session, inputs):
    """Prove one selector/actor activation; subsequent alarms are internal only."""
    if (len(inputs) != 2 or not session.motion or session.motion.invalid
            or any(session.motion.callbacks.values())):
        return None
    first, second = inputs
    signal = first.get("custom")
    if (not signal or signal != second.get("custom") or first.get("at") != second.get("at")
            or any(type(row.get("owner")) is not int or not 0 < row["owner"] < 2**53 for row in inputs)):
        return None
    try:
        actor = session.owners[second["owner"]]
        parent = session.parents[id(actor)]
        _require(parent["id"] == first["owner"] and parent is not actor)
        _require(all((row["owner"], "Custom", signal) not in session.motion.bound.requests for row in inputs))
        ancestor = parent
        while id(ancestor) in session.parents:
            ancestor = session.parents[id(ancestor)]
            _require("StateSwitcherComponent" not in entity_components(ancestor))
        # The preview proof expects the selected state. Apply only this
        # signal to a private copy, never changing the trace's initial pose.
        memo = {}
        scene = deepcopy(session.scene, memo)
        actions, pending = attachment_actions(scene, report_unsupported=True)
        _, limited = apply_attachment_preview(scene, actions, (signal,), motion_starts={})
        _require(not limited)
        proof = turret_motion(scene, actions, (signal,), pending)
        _require(proof and proof[0] == id(memo[id(actor)]))
        duration = session.motion.clips[proof[1]]
        _require(type(duration) in (int, float) and isfinite(duration) and duration > 0)
        switch = entity_components(memo[id(parent)])["StateSwitcherComponent"]
        return SignedTurret(actor["id"], parent["id"], switch["ssc.activeState"])
    except (KeyError, ValueError, TypeError, IndexError, AttributeError, RecursionError):
        return None


def bind_turret_motion(candidate, records, clips, extras):
    """Bind only the final, uniquely owned clip. Other skins retain their normal schedules."""
    try:
        owner, path, driver = candidate
        record, = [r for r in records if r["sourceEntity"] == owner]
        skin = record["skin"]
        _require(path and record["motion"] == path and type(skin) is int and skin >= 0)
        clip, = [c for c in clips if skin in c["extras"]["wotbMotionBinding"]["skins"]]
        name = clip["name"]
        clock = clip["extras"]["wotbMotionClock"]
        proof = clip["extras"]["wotbMotionBinding"]
        _require(name and name not in extras.get("wotbAttachmentMotion", {})
                 and sum(c["name"] == name for c in clips) == 1
                 and sum(r["skin"] == skin for r in records) == 1
                 and clock["playbackRate"] == 1 and clock["rewindOnFinish"] is False
                 and isfinite(clock["duration"]) and clock["duration"] > 0
                 and all(t["targets"] and not t.get("nonFiniteOutside") for t in proof["tracks"])
                 and _bound_clip(clip, None, {skin: record}))
        extras.setdefault("wotbTurretMotion", {"schema": 1, "bindings": {}})["bindings"][name] = driver
    except (KeyError, ValueError, TypeError, IndexError, AttributeError):
        return
