"""Scope unreachable, self-contained motion alarms in isolated part previews."""
from __future__ import annotations

from copy import deepcopy

from attachment_preview_actions import attachment_actions
from attachment_preview_scenario import cosmetic_scenario_actions, unique_script_ids
from attachment_scenario_trace import ScenarioSession
from export_tank_glb import entity_components, nested, state_keep_children


def _self_target(node, nodes):
    link, = (v for v in node["connections"].values() if v["pinIn"] == "entity")
    target = nodes[link["target"]]
    return (link["pinOut"] == "entity" and target["type"] == "ScenarioSceneInfoNode"
            and target["node"]["scenarioSceneInfoNode.infoKind"] == "GetCurrentEntity")


def _arms_timer(event, nodes):
    # A receiver alone does not prove a producer. Require an unambiguous
    # execution chain from the alternate Custom input to its local timer.
    node, pin = event, "event"
    for _ in range(min(256, len(nodes))):
        link, = (v for v in node["connections"].values() if v["pinIn"] == pin and v["pinOut"] == "exec")
        node = nodes[link["target"]]
        if node["type"] == "ScenarioSetAlarmClockNode":
            return True
        if node["type"] != "ScenarioFunctionNode":
            return False
        pin = "exit"
    return False


def _local_alarm(nodes):
    """Accept only Custom → self motion/timer and its private timer callback."""
    triggers = set()
    receiver = False
    for node in nodes.values():
        kind, data = node["type"], node["node"]
        if kind == "ScenarioEventNode":
            event = data["ScenarioEventNode.eventName"]
            if event == "Alarm Clock" and not data.get("defaults") and not receiver:
                receiver = True
            elif event == "Custom":
                name = data["defaults"]["Event Name"]
                if name["any.type"] != "String" or not isinstance(name["any.value"], str) or not name["any.value"]:
                    return None
                if name["any.value"] in triggers or not _arms_timer(node, nodes):
                    return None
                triggers.add(name["any.value"])
            else:
                return None
        elif kind == "ScenarioSetAlarmClockNode":
            if not _self_target(node, nodes):
                return None
        elif kind == "ScenarioFunctionNode":
            group, fn = data["scenarioFunctionNode.className"], data["scenarioFunctionNode.functionName"]
            if group == "Entity":
                if fn not in ("MotionResume", "MotionUpdateSpeed", "StartAnimation", "FindParentTankComponent"):
                    return None
                if not _self_target(node, nodes):
                    return None
            elif (group, fn) not in {("TankComponent", "GetTurretAngle"), ("TankComponent", "GetGunAngle"),
                                     ("TankComponent", "GetSpeed"), ("float32", ">="), ("float32", "<="),
                                     ("bool", "Or"), ("bool", "And"), ("bool", "Not")}:
                return None
        elif kind == "ScenarioSceneInfoNode":
            if data["scenarioSceneInfoNode.infoKind"] != "GetCurrentEntity":
                return None
        elif kind != "ScenarioBranchNode":
            return None
    return triggers if receiver else None


def _selector_only(nodes):
    for node in nodes.values():
        kind, data = node["type"], node["node"]
        if kind == "ScenarioFunctionNode":
            if (data["scenarioFunctionNode.className"] != "Entity"
                    or data["scenarioFunctionNode.functionName"] != "ActivateState" or not _self_target(node, nodes)):
                return False
        elif kind == "ScenarioEventNode":
            if data["ScenarioEventNode.eventName"] != "Custom":
                return False
        elif kind != "ScenarioSceneInfoNode":
            return False
    return True


def _hidden(scene, actions, events, pending):
    if not unique_script_ids(scene):
        return False
    session = ScenarioSession(scene, ())
    if len(session.bindings) != 2:
        return False
    # One selector and its immediate motion leaf, with no outside sender,
    # no Added handler on the receiver and no deferred switch command.
    selector, = [session.owners[k] for k, s in session.bindings.items() if _selector_only(s["nodes"])]
    owner, = [node for node in nested(selector) if node.get("id") in session.bindings]
    switch = entity_components(selector)["StateSwitcherComponent"]
    if (nested(owner) or "MotionComponent" not in entity_components(owner)
            or "ActionComponent" in entity_components(owner)):
        return False
    triggers = _local_alarm(session.bindings[owner["id"]]["nodes"])
    if not triggers or triggers.intersection(events) or pending != {"", "Alarm Clock", *triggers}:
        return False

    names = [child["name"] for child in nested(selector)]
    active, kept = state_keep_children(switch, names)
    if not active or not kept or owner["name"] in kept or names.count(owner["name"]) != 1:
        return False
    selected = set()
    for action in actions:
        if (action.relay or action.ambiguous or action.activation or action.finish_owner or action.start_owner
                or any(target is owner for target in action.targets)):
            return False
        if action.kind == 8 and action.targets[0] is switch:
            if action.delay or not action.event:
                return False
            if action.event in events:
                # Both receivers see the same input. Their writes conflict
                # even when both request the currently selected index.
                if action.event in selected or action.switch_index != switch["ssc.activeState"]:
                    return False
                selected.add(action.event)
    # The selector may also receive a non-menu Custom event. Its name
    # must demonstrably select this same branch, never an unknown route.
    commands, _ = cosmetic_scenario_actions(scene, tuple(triggers), alarms=set())
    starts = {event for event, kind, target, value, _ in commands
              if kind == 8 and target is switch and switch.get(f"ssc.state{value}") == owner["name"]}
    if not selected or starts != triggers:
        return False

    # Recompile diagnostics without just that binding. Pending names are a
    # set: an unrelated failure can use the same empty string as the alarm.
    memo = {}
    probe = deepcopy(scene, memo)
    components = memo[id(owner)]["components"]
    key, = [k for k, v in components.items() if isinstance(v, dict) and v.get("comp.typename") == "ScenarioComponent"]
    del components[key]
    if "count" in components:
        components["count"] -= 1
    return not attachment_actions(probe, report_unsupported=True)[1]


def unreachable_motion_alarm(scene, actions, events, pending):
    if not events or not {"", "Alarm Clock"} <= pending or pending.intersection(events):
        return False
    try:
        return _hidden(scene, actions, events, pending)
    except (KeyError, ValueError, TypeError, IndexError, AttributeError, RecursionError):
        return False
