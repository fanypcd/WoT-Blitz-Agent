"""Compile a visibility-gated, finite state change from the unmodified source graph."""
from collections import Counter, defaultdict
from dataclasses import dataclass
import hashlib
import json

from attachment_preview_actions import (attachment_actions, component_actions, preview_events,
                                       unmapped_action_targets)
from attachment_preview_scenario import unique_script_ids
from attachment_scenario_trace import ScenarioSession
from export_attachment_motion import playback_clock, read_attachment_clip
from export_attachment_particles import EffectStart
from export_tank_camouflage import visit
from export_tank_glb import entity_components, nested


@dataclass
class Branch:
    switches: dict
    motions: dict
    fades: dict
    particles: dict
    resting: set
    clocks: dict

    def bind(self, scene, starts, motions, timelines, fades):
        """Commit only after the direct Added commands and particle starts agree."""
        actors = {e["id"]: e for e, _, _ in visit(scene)}
        initial = {id(actors[i]): [{"at": 0., "repeats": -1}] for i in self.resting}
        if (timelines or fades or motions != initial
                or starts != {id(actors[i]): v for i, v in self.particles.items()}):
            return False
        for owner, keys in self.switches.items():
            switch = entity_components(actors[owner])["StateSwitcherComponent"]
            switch["ssc.activeState"] = keys[0][1]
            timelines[id(switch)] = keys
        motions.update({id(actors[i]): track for i, track in self.motions.items()})
        fades.update({id(actors[i]): track for i, track in self.fades.items()})
        return True

    def exported(self, scene, records, animations, nodes, roots, extras):
        """Check final names, skin ownership, branch placement and every fade batch."""
        actors = {e["id"]: e for e, _, _ in visit(scene)}
        lookup = {id(actors[i]): i for i in self.motions}
        if not extras or len(records) != len(lookup) or {r["sourceEntity"] for r in records} != lookup.keys():
            return False
        owners = {r["skin"]: lookup[r["sourceEntity"]] for r in records}
        if len(owners) != len(records) or not self._clips(owners, records, animations, extras):
            return False
        visible = _descendants(nodes, roots)
        if not visible or not all(r["node"] in visible for r in records):
            return False
        batches = [nodes[i] for i in visible if nodes[i].get("skin") in owners]
        if {row["skin"] for row in batches} != owners.keys():
            return False
        for row in batches:
            cues = self.fades.get(owners[row["skin"]])
            expected = {"schema": 1, "cues": cues} if cues else None
            if row.get("extras", {}).get("wotbMaterialFade") != expected:
                return False
        for owner, keys in self.switches.items():
            switch = entity_components(actors[owner])["StateSwitcherComponent"]
            for state in {i for _, i in keys if i >= 0}:
                name = switch[f"ssc.state{state}"]
                matches = [i for i in visible if nodes[i].get("name") == name]
                if len(matches) != 1:
                    return False
                timeline = nodes[matches[0]].get("extras", {}).get("wotbAttachmentVisibility")
                inside = _descendants(nodes, matches)
                members = {owners[r["skin"]] for r in records if r["node"] in inside}
                if timeline != [[t, i == state] for t, i in keys] or members != _actors(actors[owner], state):
                    return False
        return True

    def _clips(self, owners, records, animations, extras):
        schedules = extras.get("wotbAttachmentMotion", {})
        if len(animations) != len(schedules) or {c["name"] for c in animations} != schedules.keys():
            return False
        joints = {r["skin"]: set(r["joints"].values()) for r in records}
        seen = set()
        for clip in animations:
            binding = clip["extras"]["wotbMotionBinding"]
            if binding["schema"] != 2 or binding["unboundOwners"] or binding["owners"] != len(binding["skins"]):
                return False
            targets = {c["target"]["node"] for c in clip["channels"]}
            for skin in binding["skins"]:
                if (skin not in owners or skin in seen or not targets.intersection(joints[skin])
                        or schedules[clip["name"]] != self.motions[owners[skin]]
                        or clip["extras"]["wotbMotionClock"] != self.clocks[owners[skin]]):
                    return False
                seen.add(skin)
        return seen == owners.keys()


def _descendants(nodes, roots):
    pending = list(roots)
    seen = set()
    while pending:
        index = pending.pop()
        if index in seen or not 0 <= index < len(nodes):
            return set()
        seen.add(index)
        pending.extend(nodes[index].get("children", ()))
    return seen


def _clocks(scene, source):
    clips, clocks = {}, {}
    directory = (source.parent.parent / "Animations").resolve()
    for entity, components, _ in visit(scene):
        motion = components.get("MotionComponent")
        if not motion:
            continue
        ref = motion["motion.filepath"]
        path = (source.parent / (ref + ".dvpl")).resolve()
        if not path.is_relative_to(directory) or not ref.endswith(".anim"):
            raise ValueError("unbound branch animation")
        if ref not in clips:
            clips[ref] = read_attachment_clip(path)[0]
        clock = playback_clock(clips[ref], motion.get("motion.playbackRate", 1.),
                               motion.get("simpleMotion.rewindOnFinish", False))
        clocks[entity["id"]] = clock
    return clips, clocks


def _subscriptions(host):
    """One gated Scenario receiver per signal. Component subscribers run too."""
    added = set()
    signals = defaultdict(set)
    for owner, event, name in host.motion.bound.requests:
        if event == "Added":
            added.add(owner)
        elif event == "Custom":
            signals[name].add(owner)
        else:
            raise ValueError("additional event source")
    gates = set()
    for owner, script in host.bindings.items():
        nodes = script["nodes"]
        for node in nodes.values():
            if node["type"] != "ScenarioEventNode":
                continue
            event = node["node"]["ScenarioEventNode.eventName"]
            if event == "Added":
                added.add(owner)
            elif event == "Custom":
                name = node["node"]["defaults"]["Event Name"]["any.value"]
                edge, = node["connections"].values()
                branch = nodes[edge["target"]]
                condition, = [nodes[r["target"]] for r in branch["connections"].values()
                              if r["pinIn"] == "condition" and r["pinOut"] == "result"]
                if (name in gates or branch["type"] != "ScenarioBranchNode"
                        or condition["node"].get("scenarioFunctionNode.className") != "Entity"
                        or condition["node"].get("scenarioFunctionNode.functionName") != "GetVisibility"):
                    raise ValueError("unproven visibility gate")
                gates.add(name)
                signals[name].add(owner)
            elif event not in ("Motion Fragment Stop", "Motion Sequence Stop"):
                raise ValueError("independent Scenario receiver")
    return added, signals, gates


def _actors(container, state):
    names = entity_components(container)["StateSwitcherComponent"]
    name = names[f"ssc.state{state}"]
    branch, = (child for child in nested(container) if child.get("name") == name)
    return {e["id"] for e, _, _ in [(branch, None, None), *visit(branch)]
            if "MotionComponent" in entity_components(e)}


def _branch(host, initial, commands, final, durations, particles, clocks):
    # Both arms must be complete. No last-writer rule for simultaneous
    # receivers: only a verified Added idle followed by its stop is folded.
    switches = {e["id"]: c["StateSwitcherComponent"]["ssc.activeState"]
                for e, c, _ in visit(host.scene) if "StateSwitcherComponent" in c}
    primary, = (key for key, state in switches.items() if state >= 0)
    overlay, = (key for key, state in switches.items() if state == -1)
    for key in (primary, overlay):
        obj = host.owners[key]
        if (host.parents[id(obj)] is not nested(host.scene)[0]
                or any("ParticleEffectComponent" in c for _, c, _ in visit(obj))):
            raise ValueError("dependent branch")
    opening = {owner: value for kind, owner, value in commands if kind == 8}
    if opening[primary] == switches[primary] or min(opening.values()) < 0:
        raise ValueError("not a complete branch exchange")
    idle = _actors(host.owners[primary], switches[primary])
    active = _actors(host.owners[primary], opening[primary])
    actor, = _actors(host.owners[overlay], opening[overlay])
    if not idle or not active:
        raise ValueError("missing branch motion")
    reset = [(8, primary, switches[primary]), (8, overlay, -1), *((6, i, -1) for i in idle)]
    start = [(8, primary, opening[primary]), (8, overlay, opening[overlay]), (6, actor, 1),
             *((6, i, 1) for i in active), *((7, i, 0) for i in idle)]
    fade = [[0., kind, *value] for kind, owner, value in commands if kind in (13, 14) and owner == actor]
    other = [row for row in commands if row[0] not in (13, 14) or row[1] != actor]
    if (Counter(initial) != Counter(reset) or Counter(other) != Counter(start)
            or [r[1] for r in fade] != [13, 14]):
        raise ValueError("conflicting branch commands")
    finish = final[-1]
    at = finish["at"]
    if (finish["owner"] not in active or at != durations[finish["owner"]]
            or Counter(finish["commands"]) != Counter(reset)):
        raise ValueError("unproven return to idle")
    hide = at
    if len(final) > 1:
        first, _ = final
        hide = first["at"]
        if (first["owner"] != actor or not 0 < hide < at or hide != durations[actor]
                or first["commands"] != [(8, overlay, -1)]):
            raise ValueError("unproven actor retirement")
    tracks = {i: [{"at": 0., "repeats": 1}] for i in active | {actor}}
    tracks.update({i: [{"at": 0., "repeats": 0}, {"at": at, "repeats": -1}] for i in idle})
    return Branch({primary: [(0., opening[primary]), (at, switches[primary])],
                   overlay: [(0., opening[overlay]), (hide, -1)]}, tracks, {actor: fade}, particles, idle, clocks)


def _evaluate(host, added, owners, name, clocks, reached):
    durations = {eid: c["duration"] / c["playbackRate"] for eid, c in clocks.items()}
    inputs = [dict(owner=i, added=True, at=0.) for i in host.owners if i in added]
    inputs.extend(dict(owner=i, custom=name, at=0.) for i in host.owners if i in owners)
    report = host.run(inputs, max(durations.values()))
    if report["status"] != "ok" or host.queue:
        raise ValueError("incomplete branch execution")
    initial, commands, final, particles = [], [], [], {}
    for event in report["events"]:
        key = event["entry"]
        receiver = host.motion.bound.by_name.get(key)
        if receiver:
            reached.add(receiver)
        if event.get("ignored") or event["ordinal"]:
            raise ValueError("unhandled or repeated receiver")
        if event["at"]:
            final.append(event)
            continue
        kind = receiver[1] if receiver else host.bindings[event["owner"]]["nodes"][key]["node"]["ScenarioEventNode.eventName"]
        for op, target, value in event["commands"]:
            if op != 1:
                (initial if kind == "Added" else commands).append((op, target, value))
                continue
            start = EffectStart(0., value == 1, None if value == -1 else value)
            if particles.setdefault(target, start) != start:
                raise ValueError("competing simultaneous particle starts")
    return _branch(host, initial, commands, final, durations, particles, clocks)


def visibility_previews(scene, source, states):
    """Fail closed as a unit if any gate or existing diagnostic is unaccounted for."""
    try:
        if not unique_script_ids(scene):
            return {}
        if not any(
                n.get("node", {}).get("scenarioFunctionNode.functionName") == "GetVisibility"
                for component in scene["#sceneComponents"].values() if isinstance(component, dict)
                for script in component.get("ssc.scripts", {}).values() for n in script["nodes"].values()):
            return {}
        actions, pending = attachment_actions(scene, report_unsupported=True)
        if not pending or "" in pending:
            return {}
        component, rejected = component_actions(scene, report_unsupported=True)
        if rejected or any(a.ambiguous or a.delay or a.relay or a.activation or a.start_owner
                           or not (a.kind in (1, 13, 14) or a.kind == 8 and a.finish_owner) for a in component):
            return {}
        clips, clocks = _clocks(scene, source)
        raw = json.dumps(scene, allow_nan=False).encode()
        trace = {"schema": 1, "sceneSha256": hashlib.sha256(raw).hexdigest()}
        def session():
            return ScenarioSession.from_trace(raw, trace, clips=clips)
        host = session()
        if host.motion.invalid or host.motion.loops or host.motion.bound.unsupported:
            return {}
        added, signals, gates = _subscriptions(host)
        if gates != pending:
            return {}
        plans, reached, selected = {}, set(), set()
        for state in states:
            name, = (n for n in preview_events(state, actions) if n in signals)
            if name not in gates:
                return {}
            selected.add(name)
            plans[state] = _evaluate(session(), added, signals[name], name, clocks, reached)
        faded = {i for plan in plans.values() for i in plan.fades}
        actors = {e["id"]: e for e, _, _ in visit(scene)}
        if (selected != gates or reached != host.motion.bound.requests.keys()
                or {id(actors[i]) for i in faded} != unmapped_action_targets(actions)):
            return {}
        return plans
    except (KeyError, ValueError, TypeError, OSError, IndexError, AttributeError, OverflowError, RecursionError):
        return {}
