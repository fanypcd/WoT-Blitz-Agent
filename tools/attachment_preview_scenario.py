"""Read deterministic cosmetic preview actions from a client Scenario graph."""
from __future__ import annotations

from dataclasses import dataclass

from attachment_scenario_links import index_links
from export_tank_camouflage import visit
from export_tank_glb import entity_components, nested, state_keep_children


class ChildLookupError(ValueError):
    """Keep a failed query separate from a missing external observation."""
    def __init__(self, node, method, root, name, count):
        super().__init__(f"{'ambiguous' if count else 'missing'} child {name}")
        self.node = node
        self.root = root
        self.method = method
        self.name = name
        self.count = count


@dataclass
class PresetScope:
    """Only supplied on the body of the configured preview vehicle."""
    config: str
    mounts: dict[int, set[str]]

    def contains(self, root, name):
        if not isinstance(name, str) or not name:
            raise ValueError("Invalid child name")
        return name in self.mounts.get(id(root), ()) or any(
            node.get("name") == name or name in self.mounts.get(id(node), ())
            for node, _, _ in visit(root))


def unique_script_ids(scene):
    """Check before flattening scene components can hide a duplicate script."""
    seen = set()
    for component in scene["#sceneComponents"].values():
        if not isinstance(component, dict):
            continue
        scripts = component.get("ssc.scripts", {})
        if not isinstance(scripts, dict) or not seen.isdisjoint(scripts):
            return False
        seen.update(scripts)
    return True


def scenario_parents(scene):
    # The scene owns its top-level hierarchy. It may scope a child search but
    # has no entity id and cannot itself receive commands.
    parents = {id(child): scene for child in nested(scene)}
    parents.update((id(child), parent) for parent, _, _ in visit(scene) for child in nested(parent))
    return parents


def cosmetic_scenario_actions(scene: dict, events: tuple[str, ...], *, finishes=None, preset=None, alarms=None):
    """Return direct state/motion commands and events with unsupported graphs."""
    scripts = {key: script for component in scene.get("#sceneComponents", {}).values()
               if isinstance(component, dict) for key, script in component.get("ssc.scripts", {}).items()}
    parents = scenario_parents(scene)
    commands = []
    pending = set()
    for owner, components, _ in visit(scene):
        binding = components.get("ScenarioComponent")
        if not binding:
            continue
        script = scripts.get(binding.get("scenario.scriptId"), {})
        nodes = script.get("nodes", {}) if isinstance(script, dict) else {}
        if not nodes:
            pending.add("")
            continue
        context = {"parents": parents, "variables": script.get("variables", {}), "preset": preset}
        for key, entry in nodes.items():
            if entry.get("type") != "ScenarioEventNode":
                continue
            event = entry["node"].get("ScenarioEventNode.eventName")
            defaults = entry["node"].get("defaults", {})
            activation = None
            if event in ("Motion Fragment Stop", "Motion Sequence Stop"):
                # Only compile unconditional state returns. Runtime conditions
                # cannot be decided from the original scene's visibility.
                if finishes is None or "MotionComponent" not in components:
                    continue
                try:
                    result = _commands(nodes, owner, entry, alarm=False, static_finish=True, **context)
                except (KeyError, ValueError, TypeError, RecursionError):
                    continue
                if len(result) == 1 and result[0][0] == 8:
                    _, switch, index = result[0]
                    finishes.append((id(owner), switch, index))
                continue
            if event == "Added":
                name = ""
            elif event == "Custom":
                name = defaults.get("Event Name", {}).get("any.value")
            elif event == "State Activated":
                switch = components.get("StateSwitcherComponent", {})
                index = defaults.get("State", {}).get("any.value")
                if type(index) is not int or index < 0 or switch.get(f"ssc.state{index}") is None:
                    pending.add(event)
                    continue
                name = event
                activation = (id(switch), index)
            elif event == "Alarm Clock":
                name = event
                # A manual preview cannot prove the producer chain. The
                # offline queue can prove a finite, isolated custom event.
                if alarms is None:
                    pending.add("")
                else:
                    alarms.add((owner.get("id"), key))
            else:
                continue
            if name not in events and event != "Added":
                continue
            try:
                result = _commands(nodes, owner, entry, alarm=False, activation=activation, **context)
                if event == "Alarm Clock":
                    alternative = _commands(nodes, owner, entry, alarm=True, **context)
                    if result and alternative and result != alternative:
                        raise ValueError("Alarm Clock has more than one animated outcome")
                    result = result or alternative
            except (KeyError, ValueError, TypeError, RecursionError):
                pending.add(name)
            else:
                # Only the initially active branch can be requested directly.
                # Other branches still subscribe to their activation edge.
                direct = None if activation and activation[1] != switch.get("ssc.activeState") else name
                commands.extend((direct, kind, target, value, activation) for kind, target, value in result)
    return commands, pending


def _commands(nodes: dict, owner: dict, entry: dict, *, alarm: bool, parents=None, variables=None,
              activation=None, execution=None, static_finish=False, preset: PresetScope | None = None):
    # Isolated previews cannot borrow values from previous events.
    assigned = {} if execution is None else execution.assigned
    variables = variables or {}
    parents = parents or {}

    if execution is None:
        links = index_links(nodes)
    else:
        indices = execution.session.link_indices
        if id(nodes) not in indices:
            indices[id(nodes)] = index_links(nodes)
        links = indices[id(nodes)]

    def input_node(node, pin, output=None):
        source, = links(node, pin)
        if output is not None and not links(node, pin, output):
            raise ValueError(f"Invalid output for {pin}")
        return source

    def variable(node, kind):
        name = node["node"]["scenarioGetVarNode.varPath"]
        declared = variables[name]
        if declared["any.type"] != kind:
            raise ValueError("Mismatched Scenario variable type")
        if execution is None and name not in assigned and any(n.get("node", {}).get("scenarioSetVarNode.varPath") == name
                                        for n in nodes.values()):
            raise ValueError("Variable depends on previous graph execution")
        return assigned[name] if name in assigned else declared["any.value"]

    def literal(node, pin, kind):
        sources = links(node, pin)
        if sources:
            ref, = sources
            if static_finish:
                raise ValueError("Dynamic finish parameter")
            if execution is not None:
                return execution.read(ref, kind, literal)
            if ref["type"] != "ScenarioGetVarNode":
                raise ValueError(f"Unsupported Scenario input {pin}")
            return variable(ref, kind)
        value = node["node"]["defaults"][pin]
        if value["any.type"] != kind:
            raise ValueError(f"Mismatched Scenario input {pin}")
        return value["any.value"]

    def function(node, group="Entity"):
        if node["type"] != "ScenarioFunctionNode":
            return None
        data = node["node"]
        if data.get("scenarioFunctionNode.className") == group:
            return data.get("scenarioFunctionNode.functionName")
        return None

    def entity(node, *, visibility=False):
        if (node["type"] == "ScenarioSceneInfoNode"
                and node["node"].get("scenarioSceneInfoNode.infoKind") == "GetCurrentEntity"):
            return owner
        if node["type"] == "ScenarioGetMemberNode" and (
                node["node"].get("scenarioGetMemberNode.className") == "Entity"
                and node["node"].get("scenarioGetMemberNode.fieldName") == "parent"):
            parent = parents.get(id(entity(input_node(node, "object"))))
            if parent is None:
                raise ValueError("missing external parent entity")
            return parent
        if function(node) in ("FindChildByName", "FindChildByPath"):
            root = entity(input_node(node, "entity"))
            if function(node) == "FindChildByName":
                name = literal(node, "name", "String")
                matches = [child for child, _, _ in visit(root) if child.get("name") == name]
            else:
                name = literal(node, "path", "String")
                matches = [child for child in nested(root) if child.get("name") == name]
            if visibility and matches:
                # A read can be invariant across ambiguous names. Never use
                # this relaxation to pick an entity for a write or traversal.
                values = {visible(match) for match in matches}
                if len(values) == 1:
                    return values.pop()
            if len(matches) != 1:
                raise ChildLookupError(node, function(node), root, name, len(matches))
            return matches[0]
        raise ValueError("Unsupported Scenario entity reference")

    overrides = {} if execution is None else execution.switches
    if activation:
        overrides[activation[0]] = activation[1]


    def visible(target):
        while id(target) in parents:
            parent = parents[id(target)]
            switch = entity_components(parent).get("StateSwitcherComponent")
            if switch:
                key = id(switch)
                if execution is not None:
                    execution.reads.add(("switch", key))
                if key in overrides:
                    switch = {**switch, "ssc.activeState": overrides[key]}
                active, names = state_keep_children(switch, [child.get("name") for child in nested(parent)])
                if not active or (names is not None and target.get("name") not in names):
                    return False
            target = parent
        return True

    def boolean(node, visiting=frozenset()):
        if id(node) in visiting or len(visiting) >= 64:
            raise ValueError("Cyclic or excessive Scenario data chain")
        if id(node) not in evaluated:
            evaluated[id(node)] = evaluate(node, visiting)
        return evaluated[id(node)]

    def evaluate(node, visiting):
        data = node["node"]
        if preset is not None and function(node) == "FindChildByName":
            root = entity(input_node(node, "entity"))
            return preset.contains(root, literal(node, "name", "String"))
        if preset is not None and function(node, "String") == "Compare":
            config = input_node(node, "1", "result")
            tank = input_node(config, "tank", "result")
            scene = input_node(tank, "scene", "scene")
            if (function(config, "TankComponent") != "GetAppliedSkinMaterialConfigName"
                    or function(tank, "Scene") != "GetPlayerTankComponent"
                    or scene["type"] != "ScenarioSceneInfoNode"
                    or scene["node"].get("scenarioSceneInfoNode.infoKind") != "GetCurrentScene"
                    or links(node, "2")):
                raise ValueError("Unsupported preset source")
            expected = literal(node, "2", "String")
            if not isinstance(expected, str):
                raise ValueError("Invalid preset name")
            return preset.config == expected
        if node["type"] == "ScenarioGetVarNode":
            if execution is not None:
                execution.reads.add(("var", data["scenarioGetVarNode.varPath"]))
            value = variable(node, "bool")
            if type(value) is not bool:
                raise ValueError("Invalid Scenario boolean")
            return value
        if (node["type"] == "ScenarioGetMemberNode" and data.get("scenarioGetMemberNode.className") == "Entity"
                and data.get("scenarioGetMemberNode.fieldName") == "stateSwitcherVisibility"):
            target = input_node(node, "object")
            if function(target) in ("FindChildByName", "FindChildByPath"):
                return entity(target, visibility=True)
            return visible(entity(target))
        if node["type"] == "ScenarioFunctionNode" and data.get("scenarioFunctionNode.className") == "bool":
            op = data.get("scenarioFunctionNode.functionName")
            path = visiting | {id(node)}
            a = boolean(input_node(node, "a"), path)
            if op == "Not":
                return not a
            if op in ("Or", "And"):
                b = boolean(input_node(node, "b"), path)
                return (a or b) if op == "Or" else (a and b)
        if execution is not None and node["type"] == "ScenarioFunctionNode":
            return execution.read(node, "bool", literal)
        raise ValueError("Unsupported Scenario branch condition")

    evaluated = {}

    def branch(node):
        evaluated.clear()
        condition = input_node(node, "condition")
        data = condition["node"]
        if execution is None and entry["node"].get("ScenarioEventNode.eventName") == "Alarm Clock" and (
                condition["type"] == "ScenarioFunctionNode"
                and data.get("scenarioFunctionNode.className") == "int64"
                and data.get("scenarioFunctionNode.functionName") == "=="):
            random = input_node(condition, "a")
            signature = random["node"]
            if (random["type"] == "ScenarioFunctionNode"
                    and signature.get("scenarioFunctionNode.className") == "Random"
                    and signature.get("scenarioFunctionNode.functionName") == "Random"
                    and literal(random, "n", "int64") == literal(condition, "b", "int64")):
                return "true" if alarm else "false"
        return "true" if boolean(condition) else "false"

    result = [] if execution is None else execution.commands
    seen = set()
    queue = links(entry, "event", "exec")
    while queue:
        node = queue.pop(0)
        if id(node) in seen:
            raise ValueError("Cyclic or converging Scenario execution")
        seen.add(id(node))
        if static_finish and function(node) != "ActivateState":
            raise ValueError("Conditional finish")
        if node["type"] == "ScenarioBranchNode":
            queue[0:0] = links(node, branch(node), "exec")
            continue
        if execution is not None and node["type"] == "ScenarioSetAlarmClockNode":
            execution.alarm(entity(input_node(node, "entity")), literal(node, "delay", "float32"))
            queue[0:0] = links(node, "exit", "exec")
            continue
        if node["type"] == "ScenarioSetAlarmClockNode" and not links(node, "exit", "exec"):
            # An isolated state preview has a single time origin.
            continue
        if node["type"] == "ScenarioSetVarNode":
            name = node["node"]["scenarioSetVarNode.varPath"]
            kind = variables[name]["any.type"]
            value = literal(node, "set", kind)
            if type(value) is not {"bool": bool, "int64": int}[kind]:
                raise ValueError("Invalid Scenario assignment")
            assigned[name] = value
            if execution is not None:
                execution.writes.add(("var", name))
                execution.remember(node, value)
            queue[0:0] = links(node, "exit", "exec")
            continue
        kind = function(node)
        if execution is not None and kind in (
                "MotionUpdateSpeed", "MotionSetFrame", "MotionResume", "TriggerCustomEvent", "RotateAroundAxis"):
            target = entity(input_node(node, "self" if kind == "RotateAroundAxis" else "entity"))
            execution.control(kind, target, node, literal)
            queue[0:0] = links(node, "exit", "exec")
            continue
        if kind not in ("ActivateState", "StartAnimation", "StopAnimation", "StartParticles"):
            raise ValueError("Unsupported Scenario command")
        target = entity(input_node(node, "entity"))
        components = entity_components(target)
        if kind == "ActivateState":
            value = literal(node, "state", "int64")
            if type(value) is not int or not -1 <= value < (1 << 31):
                raise ValueError("Invalid Scenario switch index")
            if "StateSwitcherComponent" not in components:
                # WGC Entity.ActivateState (0x76a440) checks the returned
                # component. This does not license a missing entity lookup.
                if execution is None or id(target) not in execution.session.targets:
                    raise ValueError("missing state switch on target entity")
                execution.ignored.append({"kind": kind, "target": target["id"], "reason": "no switch"})
                queue[0:0] = links(node, "exit", "exec")
                continue
            switch = components["StateSwitcherComponent"]
            if value != -1 and switch.get(f"ssc.state{value}") is None:
                raise ValueError("Invalid Scenario switch index")
            changed = overrides.get(id(switch), switch.get("ssc.activeState")) != value
            overrides[id(switch)] = value
            if execution is not None and changed:
                execution.activate(target, value)
            result.append((8, switch, value))
        elif kind == "StopAnimation":
            if "MotionComponent" not in components:
                raise ValueError("Missing motion target")
            result.append((7, target, 0))
        elif kind == "StartParticles":
            value = literal(node, "repeats", "int64")
            if ("ParticleEffectComponent" not in components or type(value) is not int or value < -1
                    or value == 0 or literal(node, "stop when empty", "bool") is not False):
                raise ValueError("Unsupported particle start")
            result.append((1, target, value))
        else:
            value = literal(node, "repeats", "int64")
            if "MotionComponent" not in components or type(value) is not int or value < -1 or value == 0:
                raise ValueError("Invalid Scenario animation start")
            result.append((6, target, value))
        queue[0:0] = links(node, "exit", "exec")
    return result
