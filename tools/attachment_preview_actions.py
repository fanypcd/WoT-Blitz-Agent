"""Resolve direct client attachment actions for isolated armor viewer previews."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace
from pathlib import Path

from export_tank_glb import entity_components, nested
from export_tank_camouflage import visit
from export_attachment_particles import EffectStart
from attachment_preview_scenario import cosmetic_scenario_actions
from attachment_action_queue import schedule_actions
from attachment_motion_cues import preview_frames


# User-event ids as stored in the ActionComponent archive. A preview always
# starts from scene Added; menu entries replay just one subsequent event group.
PREVIEW_EVENTS = {
    "garage": ("TankAliveInHangar", "TankIsShownInNewScreen"),
    "battle": ("TankAliveInBattle", "onBattleStart", "BattleStartWithNoLeague"),
    "idle": ("State Activated",),
    "alarm-clock": ("Alarm Clock",),
    "kill": ("KillEnemy",),
    "ammo-bay": ("KillEnemyAmmoBayDestroyed",),
    "ram": ("KillEnemyRam",),
    "destroyed": ("TankDeadInBattle", "TankDeadInHangar"),
    "hit": ("AttackerDamagedEnemy",),
    "no-penetration": ("AttackerDidNotPierceEnemy",),
    "ricochet": ("AttackerRichochetEmeny",),
    "damaged": ("PlayerHasDamageFromEnemy",),
    "shoot": ("OnShoot",),
    "reload": ("ReloadFinished",),
    "left-track": ("LeftTrackRestored",),
    "right-track": ("RightTrackRestored",),
    "consumable": ("ConsumableUsedAfterburning",),
    "no-league": ("VehicleHasNoLeague",),
    "bronze": ("VehicleHasBronzeLeague",),
    "silver": ("VehicleHasSilverLeague",),
    "gold": ("VehicleHasGoldLeague",),
    "platinum": ("VehicleHasPlatinumLeague",),
    "diamond": ("VehicleHasDiamondLeague",),
}
LEAGUE_STATES = ("no-league", "bronze", "silver", "gold", "platinum", "diamond")


def preview_states(*scenes: dict, preset=None) -> tuple[str, ...]:
    """States with at least one resolvable action event in any supplied scene.

    Camouflage presets embed the tank scene plus every `customEntities` part,
    so a skin can animate from either the body or one of its mounted parts.
    Only resolved actions create a state; pending events stay diagnostics.
    """
    events = set()
    for index, scene in enumerate(scenes):
        scope = preset if index == 0 else None
        actions, _ = attachment_actions(scene, preset=scope)
        # A preset-only switch is often reasserted on several host events.
        # Repeating Added cannot by itself require a separate GLB scene.
        static = {}
        if scope is not None and all(a.kind == 8 and not a.delay and not a.ambiguous
                                     and a.activation is None and a.finish_owner is None for a in actions):
            static = {id(a.targets[0]): a.switch_index for a in actions if not a.event}
        for action in actions:
            if action.event and not action.ambiguous and not (
                    static and static.get(id(action.targets[0])) == action.switch_index):
                events.add(action.event)
    if not events:
        return ()
    return tuple(state for state, group in PREVIEW_EVENTS.items()
                 if state in ("garage", "battle") or events.intersection(group))


def preview_events(state: str | None, actions: list[Action]) -> tuple[str, ...]:
    """Events replayed for one preview state, including the client's battle prefix."""
    events = PREVIEW_EVENTS.get(state, ()) if state is not None else ()
    if state not in (None, "garage", "battle", "idle", "alarm-clock") and state not in LEAGUE_STATES:
        events = ("TankAliveInBattle", *events)
    if state in ("garage", "battle") and any(action.event == "VehicleHasNoLeague"
                                             for action in actions):
        events = ("VehicleHasNoLeague", *events)
    return events


@dataclass(frozen=True)
class Action:
    targets: tuple[dict, ...]
    kind: int
    event: str
    delay: float
    repeats: int
    switch_index: int | None = None
    owner: int | None = None
    relay: str | None = None
    ambiguous: bool = False
    activation: tuple[int, int] | None = None
    finish_owner: int | None = None
    start_owner: int | None = None
    fade: tuple[float, float, float] | None = None
    frame_offset: float | None = None
    restart_frame: float | None = None


def unmapped_action_targets(actions: list[Action]) -> set[int]:
    """Targets with no action reachable from Added or a mapped preview event."""
    groups = {(event, None) for event in {"", *(event for group in PREVIEW_EVENTS.values() for event in group)}}
    queued = list(groups)
    controlled = set()
    for event, owner in queued:
        for action in actions:
            if (action.activation is not None or action.start_owner is not None or action.finish_owner is not None or action.event != event
                    or (owner is not None and action.owner != owner)):
                continue
            if action.relay:
                relay = (action.relay, action.owner)
                if relay not in groups:
                    groups.add(relay)
                    queued.append(relay)
            elif not action.ambiguous:
                controlled.update(id(target) for target in action.targets)
    return {id(target) for action in actions if not action.ambiguous and action.activation is None
            and action.finish_owner is None and action.start_owner is None
            for target in action.targets} - controlled


def _resolve_targets(owner: dict, path: str) -> list[dict]:
    if path == "*** Self ***":
        return [owner]
    names = path.split("->")
    # Relative paths encode each direct child. Bare names refer to one
    # unambiguous descendant of the ActionComponent's owner.
    search = [n for n, _, _ in visit(owner) if n is not owner] if len(names) == 1 else nested(owner)
    matches = [node for node in search if node.get("name") == names[0]]
    for name in names[1:]:
        matches = [child for node in matches for child in nested(node) if child.get("name") == name]
    return matches


def fade_settings(components, kind):
    # MaterialAnimationSystem resets the component clock to -startDelay.
    name = "fadeIn" if kind == 13 else "fadeOut"
    comp = components.get("FadeInComponent" if kind == 13 else "FadeOutComponent", {})
    delay, duration = comp.get(name + ".startDelay"), comp.get(name + ".duration")
    hold = comp.get("fadeOut.afterFinishDuration") if kind == 14 else 0.
    if (kind == 13 and comp.get("fadeIn.initialAlpha") != 0
            or not all(type(x) in (float, int) and 0 <= x < float("inf") for x in (delay, duration, hold))
            or not duration):
        return None
    return delay, duration, hold


def component_actions(scene: dict, *, report_unsupported: bool = False, restarts=None) -> tuple[list[Action], set[str]]:
    """Resolve ActionComponent targets independently of the Scenario evaluator."""
    actions = []
    pending = set()
    parents = {id(child): parent for parent, _, _ in visit(scene) for child in nested(parent)}
    for owner, components, _ in visit(scene):
        frames = preview_frames(components) if restarts is not None else None
        if frames and frames.restart is not None:
            restarts[id(owner)] = frames.restart
        for action in (components.get("ActionComponent") or {}).values():
            if frames and id(action) in frames.skip:
                continue
            if not isinstance(action, dict) or "act.type" not in action:
                continue
            trigger, kind = action.get("act.event"), action["act.type"]
            # Steam 11.22.0 dispatches both codes to the same switch handler.
            if kind == 9:
                kind = 8
            event = "" if trigger in (1, 4) else action.get("act.userEventId", "")
            if (kind not in (1, 4, 6, 7, 8, 10, 13, 14)
                    or kind in (13, 14) and fade_settings(components, kind) is None):
                if report_unsupported:
                    pending.add(event)
                continue
            delay, path = action.get("act.delay"), action.get("act.entityName")
            repeats = action.get("act.stopAfterNRepeats") if kind in (1, 6, 10) else -1
            state = action.get("act.stateActivated", -1)
            switch = components.get("StateSwitcherComponent")
            activation = None
            start_owner = id(owner) if (trigger == 4 and "MotionComponent" in components
                                        and kind in (1, 6, 13, 14)) else None
            # The client registers 3 as Fragment Finish and 8 as Sequence Finish.
            # A one-shot file-backed clip reaches both at the same duration.
            completion = (trigger in (3, 8) and kind == 8 and "MotionComponent" in components)
            if trigger == 11 and switch and type(state) is int and state >= 0 and switch.get(f"ssc.state{state}"):
                activation = (id(switch), state)
                if kind not in (1, 4, 6, 7, 8):
                    pending.add(event)
                    continue
            if ((trigger not in (1, 2) and activation is None and start_owner is None and not completion) or (trigger == 2 and not event)
                    or not isinstance(path, str)
                    or type(delay) not in (int, float) or not 0 <= delay < float("inf")
                    or action.get("act.delayVariation", 0) != 0
                    or type(repeats) is not int or repeats == 0 or repeats < -1
                    or (kind in (1, 4) and action.get("act.stopWhenEmpty", False))):
                pending.add(event)
                continue
            targets = _resolve_targets(owner, path)
            if completion and not targets:
                parent = parents.get(id(owner))
                while parent is not None and parent.get("name") != path:
                    parent = parents.get(id(parent))
                if parent is not None:
                    targets = [parent]
            if len(targets) != 1:
                pending.add(event)
                if kind == 1:
                    effects = tuple(node for target in targets
                                    for node in (target, *(node for node, _, _ in visit(target)))
                                    if "ParticleEffectComponent" in entity_components(node))
                    actions.append(Action(effects, kind, event, delay, repeats,
                                          owner=id(owner), ambiguous=True, activation=activation))
                continue
            target = targets[0]
            if kind == 8:
                switch = entity_components(target).get("StateSwitcherComponent", {})
                index = action.get("act.switchIndex")
                if not switch or not isinstance(index, int) or (index != -1 and switch.get(f"ssc.state{index}") is None):
                    pending.add(event)
                    continue
                actions.append(Action((switch,), kind, event, delay, repeats, index, owner=id(owner),
                                      activation=activation, finish_owner=id(owner) if completion else None))
            elif kind in (13, 14):
                fade = fade_settings(components, kind)
                if target is not owner or fade is None:
                    pending.add(event)
                    continue
                actions.append(Action((target,), kind, event, delay, repeats, owner=id(owner),
                                      fade=fade, start_owner=start_owner))
            elif kind in (6, 7):
                if "MotionComponent" in entity_components(target):
                    positioned = frames and frames.positioned_loop and id(action) in frames.offsets
                    actions.append(Action((target,), kind, event, delay, 1 if positioned else repeats, owner=id(owner),
                                          activation=activation, start_owner=start_owner,
                                          frame_offset=frames.offsets.get(id(action)) if frames else None,
                                          restart_frame=0. if positioned else None))
                else:
                    pending.add(event)
            elif kind == 10:
                relay = action.get("act.eventToTrigger")
                # WGC 0x77bb7b dispatches one event. The -1 default is not
                # a request for infinite dispatches (the clip handler reads it).
                if target is owner and isinstance(relay, str) and relay and repeats in (1, -1):
                    actions.append(Action((), kind, event, delay, repeats, owner=id(owner), relay=relay))
                else:
                    pending.add(event)
            else:
                effects = tuple(node for node in (target, *(node for node, _, _ in visit(target)))
                                if "ParticleEffectComponent" in entity_components(node))
                if effects:
                    actions.append(Action(effects, kind, event, delay, repeats, owner=id(owner),
                                          activation=activation, start_owner=start_owner))
                else:
                    pending.add(event)
    return actions, pending


def compiled_alarm_events(scene, groups, *, reached=None):
    """Compile closed, finite Custom → alarm graphs into the existing action queue.

    Only handle isolated previews. A state-activation or motion-finish subscriber
    already has its own queue and must never be compiled a second time.
    """
    from attachment_scenario_trace import ScenarioSession

    scripts = [s for c in scene.get("#sceneComponents", {}).values() if isinstance(c, dict)
               for s in c.get("ssc.scripts", {}).values()]
    if not any(n.get("type") == "ScenarioSetAlarmClockNode" for s in scripts if isinstance(s, dict)
               for n in s.get("nodes", {}).values()):
        return {}, set()
    try:
        template = ScenarioSession(scene, ())
    except (KeyError, TypeError, ValueError):
        return {}, set()
    added = []
    subscribers = defaultdict(list)
    for owner, script in template.bindings.items():
        for key, node in script["nodes"].items():
            if node["type"] != "ScenarioEventNode":
                continue
            event = node["node"]["ScenarioEventNode.eventName"]
            if event == "Added":
                added.append(dict(owner=owner, entry=key, at=0.))
            elif event == "Custom":
                name = node["node"].get("defaults", {}).get("Event Name", {}).get("any.value")
                if not isinstance(name, str):
                    return {}, set()
                if owner not in subscribers[name]:
                    subscribers[name].append(owner)
            elif event != "Alarm Clock":
                return {}, set()
    # Added is compiled separately by the direct preview. Only an independent
    # initial animation is safe to omit from this pass.
    if added:
        state = template.run(added, 0)
        if (state["blocked"] or template.queue or any(template.variables.values())
                or len(state["events"]) != len(added)
                or any(kind != 6 for e in state["events"] for kind, _, _ in e["commands"])):
            return {}, set()
    names = set(subscribers)
    mapped = set().union(*groups)
    completed = set()
    mixed = set().union(*(group & names for group in groups if len(group & names) > 1))
    compiled, pending = {}, set()
    for name, owners in subscribers.items():
        if name in mixed:
            pending.add(name)
            continue
        session = ScenarioSession(scene, ())
        state = session.run([dict(owner=owner, custom=name, at=0.) for owner in owners], 120.)
        if state["blocked"] or session.queue:
            pending.add(name)
            continue
        actions = []
        for event in state["events"]:
            for kind, target, value in event["commands"]:
                if kind not in (1, 6, 7, 8):
                    pending.add(name)
                    break
                entity = session.owners[target]
                obj = entity_components(entity)["StateSwitcherComponent"] if kind == 8 else entity
                actions.append((kind, obj, value, event["at"]))
        if name not in pending:
            compiled[name] = actions
            if name in mapped:
                completed.update((e["owner"], e["entry"]) for e in state["events"])
    if reached is not None and not pending:
        reached.update(completed)
    return compiled, pending


def attachment_actions(scene: dict, *, report_unsupported: bool = False, preset=None) -> tuple[list[Action], set[str]]:
    """Return resolvable actions and named events that need other client semantics."""
    restarts = {}
    actions, pending = component_actions(scene, report_unsupported=report_unsupported, restarts=restarts)
    finishes = []
    alarms, reached = set(), set()
    commands, scenario_pending = cosmetic_scenario_actions(scene, tuple(
        dict.fromkeys(event for group in PREVIEW_EVENTS.values() for event in group)), finishes=finishes, preset=preset, alarms=alarms)
    for owner, switch, index in finishes:
        if not any(a.finish_owner == owner and a.targets[0] is switch and a.switch_index == index for a in actions):
            actions.append(Action((switch,), 8, "", 0., -1, switch_index=index, finish_owner=owner))
    compiled = {}
    if not any(a.kind in (8, 10) or a.activation is not None for a in actions):
        groups = [set(preview_events(state, actions)) for state in PREVIEW_EVENTS]
        compiled, failed = compiled_alarm_events(scene, groups, reached=reached)
        pending.update(failed)
    # An alarm receiver must have been visited by this exact owner and
    # entry in a drained, mapped preview. Never clear unrelated Added
    # failures or the manual Alarm Clock path on this evidence.
    if alarms - reached:
        pending.add("")
    pending.update(scenario_pending.difference(compiled))

    def append(event, kind, target, value, delay=0., activation=None):
        repeats = value if kind in (1, 6) else -1
        index = value if kind == 8 else None
        actions.append(Action((target,), kind, event, delay, repeats, switch_index=index, activation=activation))

    for event, kind, target, value, activation in commands:
        if event is not None and event not in compiled:
            append(event, kind, target, value)
        if activation is not None:
            append("", kind, target, value, activation=activation)
    for event, rows in compiled.items():
        for row in rows:
            append(event, *row)
    for owner, frame in restarts.items():
        starts = [i for i, a in enumerate(actions) if a.kind == 6 and any(id(t) == owner for t in a.targets)]
        if (not starts or any(actions[i].repeats != 1 for i in starts)
                or any(a.finish_owner == owner or a.start_owner == owner for a in actions)):
            pending.add("")
            continue
        for i in starts:
            actions[i] = replace(actions[i], restart_frame=frame)
    return actions, pending


def _effect_action(previous, target, time, action):
    # ActionComponent::OnActionParticleEffectStop calls Stop(!stopWhenEmpty).
    # Draining stops do not enter this path. Preserve the exact half-open
    # windows, including a delayed stop before any start or a repeated stop.
    if action.kind == 4:
        if time == 0 or previous is None:
            return None
        current = previous if isinstance(previous, EffectStart) else EffectStart(0., False)
        return current.cue(time, False)
    start = EffectStart(time, action.repeats == 1, None if action.repeats < 1 else action.repeats)
    if not isinstance(previous, EffectStart) or previous == start:
        return start
    effect = entity_components(target).get("ParticleEffectComponent", {})
    # ActionComponent sets the repeat count, stops, then starts. Before
    # the first emission only the last ordered start matters. Do not fold
    # script starts or finite source limits into this one-window contract.
    if (action.owner is not None and time == previous.delay and not previous.cues
            and effect.get("pe.repeatsCount") == 0xFFFFFFFF):
        return start
    if effect.get("pe.clearOnRestart") is not True or previous.repeats != start.repeats:
        raise ValueError("Restart requires particle history or a different repeat count")
    return previous.cue(time, True)


def apply_attachment_preview(scene: dict, actions: list[Action], events: tuple[str, ...],
                             *, motion_starts=None, root_hide_times=None, particle_loop_times=None,
                             switch_timelines=None, source: Path | None = None, material_fades=None):
    """Play Added and the selected authored events; report switches that change later."""
    controlled = {id(node) for action in actions if action.kind == 1 for node in action.targets}
    starts = {id(node): None if id(node) in controlled else 0.0 for node, c, _ in visit(scene)
              if "ParticleEffectComponent" in c}
    selected, partial = schedule_actions(actions, events, source, particle_loop_times)
    if motion_starts is not None:
        motion_starts.update((id(target), []) for action in actions if action.kind in (6, 7) for target in action.targets)
    roots = list(nested(scene))
    root_switch = entity_components(roots[0]).get("StateSwitcherComponent") if len(roots) == 1 else None
    for time, _, _, action in selected:
        for target in action.targets:
            if action.kind in (1, 4):
                try:
                    starts[id(target)] = _effect_action(starts.get(id(target)), target, time, action)
                except ValueError:
                    partial = True
            elif action.kind in (6, 7):
                if motion_starts is not None:
                    track = motion_starts[id(target)]
                    cue = {"at": time, "repeats": action.repeats if action.kind == 6 else 0}
                    if action.frame_offset is not None:
                        cue["frameOffset"] = action.frame_offset
                    if action.restart_frame is not None:
                        cue["restartFrame"] = action.restart_frame
                    if not track or track[-1] != cue:
                        track.append(cue)
            elif action.kind in (13, 14) and action.fade is not None and material_fades is not None:
                material_fades.setdefault(id(target), []).append([time, action.kind, *action.fade])
            elif action.kind == 8 and not time:
                target["ssc.activeState"] = action.switch_index
            elif action.kind == 8 and action.switch_index == -1 and target is root_switch and root_hide_times is not None:
                root_hide_times.append(time)
            elif action.kind == 8 and switch_timelines is not None:
                timeline = switch_timelines.setdefault(id(target), [(0., target.get("ssc.activeState", 0))])
                if timeline[-1][0] == time:
                    timeline[-1] = (time, action.switch_index)
                else:
                    timeline.append((time, action.switch_index))
            else:
                partial = True
    return starts, partial
