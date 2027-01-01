"""Validate the archive pins used by Scenario previews and bound dispatch."""
from collections import Counter, defaultdict


# Local input names of the operations understood by the interpreter. Output
# names are checked separately, e.g. a SetVar reads 'set' and writes 'get'.
_INPUTS = {
    "ScenarioSetVarNode": ("set",),
    "ScenarioSetAlarmClockNode": ("entity", "delay"),
    "ScenarioBranchNode": ("condition",),
    "ScenarioGetMemberNode": ("object",),
}
_ARGUMENTS = {
    "Random": ("n",), "Add": ("a", "b"), "Multiply": ("a", "b"),
    "==": ("a", "b"), ">=": ("a", "b"), "<=": ("a", "b"),
    "And": ("a", "b"), "Or": ("a", "b"), "Not": ("a",),
    "Merge": ("Separator", "Postfix", "Suffix"), "Compare": ("1", "2"),
    "GetVisibility": ("arg0", "arg1"),
    "GetPlayerTankComponent": ("scene",),
    "GetAppliedSkinMaterialConfigName": ("tank",),
    "GetGunAngle": ("tank",), "GetTurretAngle": ("tank",), "GetSpeed": ("tank",),
    "FindChildByName": ("entity", "name"), "FindChildByPath": ("entity", "path"),
    "TriggerCustomEvent": ("entity", "event name"),
    "ActivateState": ("entity", "state"), "RotateAroundAxis": ("self", "axis", "angle"),
    "StartParticles": ("entity", "repeats", "stop when empty"),
    "StartAnimation": ("entity", "repeats"), "StopAnimation": ("entity",),
    "MotionResume": ("entity",), "MotionSetFrame": ("entity", "timeElapsed"),
    "MotionUpdateSpeed": ("entity", "speed"),
}
_FLOW = {
    "ScenarioEventNode": ("event",), "ScenarioBranchNode": ("true", "false"),
    "ScenarioFunctionNode": ("exit",), "ScenarioSetVarNode": ("exit",),
    "ScenarioSetAlarmClockNode": ("exit",),
}


def _output(row):
    kind, data = row["type"], row["node"]
    if kind == "ScenarioFunctionNode":
        return "result"
    if kind == "ScenarioGetMemberNode":
        return data.get("scenarioGetMemberNode.fieldName")
    if kind == "ScenarioSceneInfoNode":
        return {"GetCurrentEntity": "entity", "GetCurrentScene": "scene"}.get(data.get("scenarioSceneInfoNode.infoKind"))
    if kind == "ScenarioGetVarNode":
        return "value"
    if kind == "ScenarioSetVarNode":
        return "get"
    if kind == "ScenarioEventNode" and data.get("ScenarioEventNode.eventName") == "Engine Tick":
        return "Delta Time"
    return None


def _ports(node):
    kind = node["type"]
    if kind == "ScenarioFunctionNode":
        inputs = _ARGUMENTS.get(node["node"].get("scenarioFunctionNode.functionName"), ())
    else:
        inputs = _INPUTS.get(kind, ())
    return inputs, _FLOW.get(kind, ()), _output(node)


def index_links(nodes):
    # Both ends record their own pin first. Losing the consumer record must
    # not turn a connected input into a literal default.
    ports = {key: _ports(row) for key, row in nodes.items()}
    by_pin = defaultdict(list)
    counts = Counter()
    invalid = set()
    for key, node in nodes.items():
        # An unrelated event must remain runnable even if an unused
        # connection is malformed. Keep all identifiable endpoints tainted.
        edges = node.get("connections", {})
        if not isinstance(edges, dict):
            invalid.add(id(node))
            continue
        for edge in edges.values():
            if not isinstance(edge, dict):
                invalid.add(id(node))
                continue
            local, target, remote = edge.get("pinIn"), edge.get("target"), edge.get("pinOut")
            if not all(isinstance(v, str) and v for v in (local, target, remote)):
                invalid.add(id(node))
                if isinstance(target, str) and target in nodes:
                    invalid.add(id(nodes[target]))
                continue
            by_pin[id(node), local].append((target, remote))
            counts[key, local, target, remote] += 1

    for (key, local, target, remote), count in counts.items():
        if count != 1 or counts[target, remote, key, local] != 1:
            invalid.add(id(nodes[key]))
            if target in nodes:
                invalid.add(id(nodes[target]))
            continue
        inputs, flow, output = ports[key]
        other_inputs, other_flow, other_output = ports[target]
        if not ((local == "exec" and remote in other_flow)
                or (local in flow and remote == "exec")
                or (local in inputs and remote == other_output)
                or (local == output and remote in other_inputs)):
            invalid.add(id(nodes[key]))

    def links(node, pin, expected=None):
        if id(node) in invalid:
            raise ValueError(f"Inconsistent Scenario connection at {pin}")
        result = []
        for target, remote in by_pin.get((id(node), pin), ()):
            other = nodes[target]
            output = expected if expected is not None else ports[target][2]
            if not output or remote != output:
                raise ValueError(f"Invalid Scenario connection at {pin}")
            result.append(other)
        return result
    return links
