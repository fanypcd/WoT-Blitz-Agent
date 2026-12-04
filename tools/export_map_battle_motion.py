"""Resolve authored battle-start fragment completion into a static map state switch."""

from __future__ import annotations

from dataclasses import dataclass
import math

from attachment_preview_actions import _resolve_targets


@dataclass(frozen=True)
class FragmentSwitch:
    delay: float
    before: frozenset[str]
    after: frozenset[str]


@dataclass(frozen=True)
class BattleMotionSwitch:
    delay: float
    before: frozenset[str]
    after: frozenset[str]
    motion_path: str | None


def collect_battle_motion_switches(entities, component):
    """Find battle-start commands for a static branch or a paired branch motion."""
    by_path = dict(entities)
    paths = {id(entity): path for path, entity in by_path.items()}
    result = {}
    for path, entity in entities:
        switch = component(entity, "StateSwitcherComponent") or {}
        original, count = switch.get("ssc.activeState"), switch.get("ssc.statesCount")
        if type(count) is not int or type(original) is not int or not 0 <= original < count:
            continue
        actions = [a for a in (component(entity, "ActionComponent") or {}).values()
                   if isinstance(a, dict) and a.get("act.event") == 2
                   and a.get("act.userEventId") == "onBattleStart"]
        selectors = [a for a in actions if a.get("act.type") in (8, 9)]
        starts = [a for a in actions if a.get("act.type") == 6]
        if len(selectors) != 1 or len(starts) > 1:
            continue
        selector = selectors[0]
        state, at = selector.get("act.switchIndex"), selector.get("act.delay")
        if (selector.get("act.entityName") != "*** Self ***" or selector.get("act.delayVariation") != 0
                or type(state) is not int or not 0 <= state < count or state == original
                or type(at) not in (float, int) or not 0 <= at < math.inf):
            continue
        motion_path = None
        if starts:
            name, start_at = starts[0].get("act.entityName"), starts[0].get("act.delay")
            if not isinstance(name, str) or type(start_at) not in (float, int) or not at <= start_at < math.inf:
                continue
            target = _resolve_targets(entity, name)
            if len(target) != 1 or not component(target[0], "MotionComponent"):
                continue
            motion_path = paths[id(target[0])]
        branches = []
        for index in (original, state):
            branch_name = switch.get(f"ssc.state{index}")
            matches = [k for k in by_path if k.rsplit(".#hierarchy", 1)[0] == path
                       and by_path[k].get("name") == branch_name]
            if not isinstance(branch_name, str) or len(matches) != 1:
                break
            branch = matches[0]
            members = [k for k in by_path if k == branch or k.startswith(branch + ".#hierarchy")]
            if any(component(by_path[k], "StateSwitcherComponent") for k in members):
                break
            render_paths = frozenset(k for k in members if component(by_path[k], "RenderComponent"))
            branches.append(render_paths)
        if len(branches) != 2 or not all(branches):
            continue
        if motion_path is not None:
            if branches[1] != {motion_path}:
                continue
        elif any(component(by_path[k], "MotionComponent") for k in branches[0] | branches[1]):
            continue
        result[motion_path or path] = BattleMotionSwitch(at, *branches, motion_path)
    return result


def write_battle_motion_visibility(glb, switches, mounts, state_nodes, expected_counts, skipped):
    rows = []
    for path, switch in switches.items():
        before = [index for key in switch.before for index in state_nodes.get(key, ())]
        after = [index for key in switch.after for index in state_nodes.get(key, ())]
        mount = mounts.get(switch.motion_path)
        expected_before, expected_after = expected_counts[path]
        if ((switch.motion_path is not None and mount is None) or not before or len(before) != expected_before
                or not after or len(after) != expected_after):
            glb.inactive_nodes.update([mount] if mount is not None else after)
            skipped.setdefault(path, "battle switch is missing a branch batch or its motion")
            continue
        for children, initial in ((before, True), ([mount] if mount is not None else after, False)):
            name = f"wotb-map-visibility-{len(glb.nodes)}"
            extras = {"mapVisibilityTarget": True}
            if not initial:
                extras["mapInitiallyHidden"] = True
            glb.nodes.append({"name": name, "extras": extras, "children": sorted(children)})
            for index in children:
                glb.nodes[index].setdefault("extras", {})["mapMotion"] = True
            rows.append({"node": name, "at": switch.delay, "before": initial, "after": not initial})
    return rows


def collect_fragment_switches(entities, component):
    """Only accept unambiguous finite self-starts followed by one authored state switch."""
    by_path = dict(entities)
    paths = {id(entity): path for path, entity in by_path.items()}
    owners = []
    selectors = {}
    for path, entity in by_path.items():
        actions = [a for a in (component(entity, "ActionComponent") or {}).values() if isinstance(a, dict)]
        start = [a for a in actions if a.get("act.type") == 6 and a.get("act.event") == 2
                 and a.get("act.userEventId") == "onBattleStart" and a.get("act.entityName") == "*** Self ***"]
        if len(start) == 1 and start[0].get("act.stopAfterNRepeats") == 1:
            finish = [a for a in actions if a.get("act.type") in (8, 9) and a.get("act.event") == 3]
            if len(finish) == 1:
                owners.append((path, entity, finish[0]))
        for action in actions:
            target = action.get("act.entityName")
            if action.get("act.type") not in (8, 9) or not isinstance(target, str):
                continue
            for match in _resolve_targets(entity, target):
                selectors.setdefault(id(match), []).append((entity, action))

    out = {}
    claimed = set()
    for path, owner, action in owners:
        name = action.get("act.entityName")
        delay = action.get("act.delay")
        state = action.get("act.switchIndex")
        if (not isinstance(name, str) or type(delay) not in (int, float) or not 0 <= delay < math.inf
                or action.get("act.delayVariation") != 0 or type(state) is not int or state < 0):
            continue
        targets = _resolve_targets(owner, name)
        if len(targets) != 1:
            continue
        target = targets[0]
        if target is owner or not paths[id(target)].startswith(path + ".#hierarchy"):
            continue
        # The client's separate restart hook may request the same target state.
        # This contract is the first battle only. Other writers require an event fold.
        if any(a is not action and (entity is not owner or a.get("act.event") != 2
                   or a.get("act.userEventId") != "onBattleRestart" or a.get("act.switchIndex") != state)
               for entity, a in selectors[id(target)]):
            continue
        switch = component(target, "StateSwitcherComponent") or {}
        count, original = switch.get("ssc.statesCount"), switch.get("ssc.activeState")
        if type(count) is not int or type(original) is not int or not 0 <= original < count or not 0 <= state < count or original == state:
            continue
        target_path = paths[id(target)]
        child_paths = [k for k in by_path if k.rsplit(".#hierarchy", 1)[0] == target_path]
        branches = []
        for index in (original, state):
            branch_name = switch.get(f"ssc.state{index}")
            matches = [k for k in child_paths if by_path[k].get("name") == branch_name]
            if not isinstance(branch_name, str) or len(matches) != 1:
                break
            branch = matches[0]
            members = [k for k in by_path if k == branch or k.startswith(branch + ".#hierarchy")]
            if any(component(by_path[k], "StateSwitcherComponent") for k in members):
                break
            branches.append(frozenset(k for k in members if component(by_path[k], "RenderComponent")))
        if len(branches) != 2 or not branches[1] or claimed.intersection(branches[0] | branches[1]):
            continue
        out[path] = FragmentSwitch(delay, *branches)
        claimed.update(branches[0] | branches[1])
    return out


def write_fragment_visibility(glb, crashes, schedules_by_path, state_nodes, expected_counts, skipped=None):
    entries = []
    for path, crash in crashes.items():
        before = [index for k in crash.before for index in state_nodes.get(k, ())]
        after = [index for k in crash.after for index in state_nodes.get(k, ())]
        schedule = schedules_by_path.get(path)
        if not schedule or schedule["repeats"] != 1 or not after or len(after) != expected_counts[path]:
            glb.inactive_nodes.update(after)
            if skipped is not None:
                skipped.setdefault(path, "fragment switch is missing its finite clip or one or more authored render batches")
            continue
        at = schedule["delay"] + schedule["duration"] / schedule["playbackRate"] + crash.delay
        if not math.isfinite(at):
            glb.inactive_nodes.update(after)
            continue
        for children, initial in ((before, True), (after, False)):
            if not children:
                continue
            name = f"wotb-map-visibility-{len(glb.nodes)}"
            extras = {"mapVisibilityTarget": True}
            if not initial:
                extras["mapInitiallyHidden"] = True
            glb.nodes.append({"name": name, "extras": extras, "children": sorted(children)})
            for index in children:
                glb.nodes[index].setdefault("extras", {})["mapMotion"] = True
            entries.append({"node": name, "at": at, "before": initial, "after": not initial})
    return entries
