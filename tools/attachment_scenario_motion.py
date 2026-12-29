"""File-backed finish callbacks shared by offline Scenario host replays."""
from collections import defaultdict
import hashlib
import json
from math import isfinite

from export_attachment_motion import playback_clock
from export_tank_glb import entity_components


def read_scene_clips(scene_path, index_path):
    # Only use entries of the explicitly supplied index. Never open a path
    # provided by the scene or a referenced clip.
    raw = index_path.read_bytes()
    manifest = json.loads(raw)
    relative = scene_path.resolve().relative_to(index_path.resolve().parent).as_posix()
    if manifest["schema"] != 1:
        raise ValueError("unsupported effects manifest")
    scene, = [row for row in manifest["scenes"].values() if row["sceneData"] == relative]
    clips = {name: manifest["clips"][ref]["duration"] for name, ref in scene["references"].items()
             if ref in manifest["clips"]}
    return clips, hashlib.sha256(raw).hexdigest()


def effective_rate(entity, multiplier):
    # WGC 0x6f07ca and 0x6f07dd multiply the immutable component rate by
    # the latest motion speed. This value is local to the callback clock.
    motion = entity_components(entity)["MotionComponent"]
    base = motion.get("motion.playbackRate", 1.)
    if type(base) not in (float, int) or not isfinite(base) or base <= 0:
        raise ValueError("invalid component playback rate")
    rate = base * multiplier
    if not isfinite(rate) or (multiplier != 0 and rate == 0):
        raise ValueError("invalid effective motion rate")
    return rate


def action_loop(components):
    """One self-start on Added followed by a frame-set and a single restart."""
    actions = components.get("ActionComponent", {})
    edges = [a for _, a in sorted(actions.items()) if isinstance(a, dict)
             and a.get("act.event") in (1, 3, 8)]
    starts = [a for a in edges if a.get("act.event") == 1]
    ends = [a for a in edges if a.get("act.event") != 1]
    if (len(starts) != 1 or len(ends) != 2 or ends[0]["act.event"] != ends[1]["act.event"]
            or [a.get("act.type") for a in (*starts, *ends)] != [6, 15, 6]
            or any(a.get("act.entityName") != "*** Self ***" or a.get("act.delay") != 0
                   or a.get("act.delayVariation", 0) or a.get("act.stateActivated", -1) != -1 for a in edges)
            or starts[0].get("act.stopAfterNRepeats") != 1 or ends[1].get("act.stopAfterNRepeats") != 1):
        return None
    frame = ends[0].get("act.motionFrameTime")
    if type(frame) not in (int, float) or not isfinite(frame) or frame < 0:
        raise ValueError("invalid action frame")
    return frame


class BoundActions:
    """Route authored actions to this exact scene instance and event."""
    def __init__(self, session, actions):
        self.requests = {}
        self.groups = defaultdict(list)
        self.delayed = {}
        expected = defaultdict(int)
        for owner, entity in session.owners.items():
            if any(k.startswith("ActionComponent/") for k in session.bindings.get(owner, {}).get("nodes", {})):
                raise ValueError("reserved action key in Scenario")
            for row in entity_components(entity).get("ActionComponent", {}).values():
                if not isinstance(row, dict) or "act.type" not in row:
                    continue
                event = {1: "Added", 2: "Custom", 4: "Motion Fragment Start", 11: "State Activated"}.get(row.get("act.event"))
                if event:
                    arg = row.get("act.userEventId") if event == "Custom" else (
                        row.get("act.stateActivated") if event == "State Activated" else None)
                    expected[owner, event, arg] += 1
        for action in actions:
            if action.ambiguous or action.finish_owner is not None:
                continue
            owner = session.targets[action.owner]
            if action.activation:
                key = owner, "State Activated", action.activation[1]
            elif action.start_owner is not None:
                key = owner, "Motion Fragment Start", None
            elif action.event:
                key = owner, "Custom", action.event
            else:
                key = owner, "Added", None
            self.groups[key].append(action)
        self.unsupported = set()
        for index, (key, count) in enumerate(expected.items()):
            if len(self.groups[key]) != count:
                self.unsupported.add(key)
            self.requests[key] = f"ActionComponent/receive/{index}"
        self.by_name = {token: key for key, token in self.requests.items()}

    def _fire(self, tx, action):
        if action.relay:
            tx.pending.append((tx.owner, "Custom", action.relay, 0.))
            return
        for obj in action.targets:
            if action.kind == 8:
                tx.switch(obj, action.switch_index)
            elif action.fade is not None:
                tx.commands.append((action.kind, obj, list(action.fade)))
            elif action.kind in (1, 4, 6, 7):
                tx.commands.append((action.kind, obj, action.repeats if action.kind in (1, 6) else 0))
            else:
                raise ValueError("unsupported component action")

    def execute(self, tx, name):
        if name in self.delayed:
            owner, action = self.delayed[name]
            if tx.owner != owner:
                raise ValueError("foreign action receiver")
            self._fire(tx, action)
            return True
        key = self.by_name.get(name)
        if key is None:
            return False
        if key in self.unsupported or key[0] != tx.owner:
            raise ValueError("unsupported or ambiguous component action")
        for index, action in enumerate(self.groups[key]):
            if not action.delay:
                self._fire(tx, action)
                continue
            token = name + "/" + str(index)
            self.delayed[token] = tx.owner, action
            guard = action.activation[0] if action.activation else action.start_owner
            tx.delayed.append((token, action.delay, guard))
        return True


class MotionCallbacks:
    """Accept a completion only while this playback and its containing states are current."""
    def __init__(self, session, clips):
        from attachment_preview_actions import component_actions

        self.clips = clips
        self.callbacks = defaultdict(list)
        self.actions = {}
        self.loops = {}
        self.invalid = set()
        finishes = {}
        for owner, entity in session.owners.items():
            comps = entity_components(entity)
            if "MotionComponent" not in comps:
                continue
            script = session.bindings.get(owner, {})
            for key, node in script.get("nodes", {}).items():
                if (node["type"] == "ScenarioEventNode" and node["node"]["ScenarioEventNode.eventName"]
                        in ("Motion Fragment Stop", "Motion Sequence Stop")):
                    if node["node"].get("defaults"):
                        self.invalid.add(owner)
                    self.callbacks[owner].append(key)
            if len(self.callbacks[owner]) == 2:
                a, b = [script["nodes"][k] for k in self.callbacks[owner]]
                # A single fragment may feed both stop signals into the
                # very same unconditional exec chain. Only coalesce a
                # side-effect-equivalent state reset, never a random graph.
                if (a["node"]["ScenarioEventNode.eventName"] != b["node"]["ScenarioEventNode.eventName"]
                        and a["connections"] == b["connections"] and self._shared_stop(script)):
                    self.callbacks[owner].pop()
            raw = [a for a in comps.get("ActionComponent", {}).values()
                   if isinstance(a, dict) and a.get("act.event") in (3, 8)]
            if raw:
                frame = action_loop(comps)
                if (frame is not None and not self.callbacks[owner]
                        and not any(key.startswith("ActionComponent/") or n["node"].get("ScenarioEventNode.eventName") == "Added"
                                    for key, n in script.get("nodes", {}).items())):
                    self.loops[owner] = frame
                    self.callbacks[owner].append("ActionComponent/loop")
                else:
                    finishes[owner] = raw
        actions, _ = component_actions(session.scene)
        self.bound = BoundActions(session, actions)
        by_owner = defaultdict(list)
        for action in actions:
            if action.finish_owner is not None:
                by_owner[action.finish_owner].append(action)
        for owner, rows in finishes.items():
            entity = session.owners[owner]
            actions = by_owner[id(entity)]
            if len(rows) != 1 or len(actions) != 1 or actions[0].delay:
                self.invalid.add(owner)
                continue
            raw = entity_components(entity)["ActionComponent"]
            key = "ActionComponent/" + next(name for name, row in raw.items() if row is rows[0])
            self.callbacks[owner].append(key)
            self.actions[owner, key] = actions[0]

    def clocks(self, session):
        clocks = []
        for owner, obj in session.owners.items():
            motion = entity_components(obj).get("MotionComponent")
            if not motion:
                continue
            duration = self.clips.get(motion.get("motion.filepath"))
            if duration is None:
                continue
            rate = motion.get("motion.playbackRate", 1.)
            rewind = motion.get("simpleMotion.rewindOnFinish", False)
            playback_clock(duration, rate, rewind)
            clocks.append([owner, duration, rate, rewind])
        return clocks

    @staticmethod
    def _shared_stop(script):
        allowed = {"FindChildByName", "FindChildByPath", "ActivateState", "StartAnimation"}
        for node in script["nodes"].values():
            if node["type"] == "ScenarioFunctionNode":
                if (node["node"].get("scenarioFunctionNode.className") != "Entity"
                        or node["node"].get("scenarioFunctionNode.functionName") not in allowed):
                    return False
            elif node["type"] not in ("ScenarioSceneInfoNode", "ScenarioGetMemberNode", "ScenarioEventNode"):
                return False
        return True

    def execute(self, tx, key, finishing, batch):
        owner = tx.owner
        obj = tx.session.owners[owner]
        if self.bound.execute(tx, key):
            return True
        if owner in self.loops:
            if finishing and key == "ActionComponent/loop":
                tx.commands.append(("MotionSetFrame", obj, self.loops[owner]))
            elif finishing or key != "ActionComponent/added":
                return False
            tx.commands.append((6, obj, 1))
            return True
        action = self.actions.get((owner, key)) if finishing else None
        if not action:
            return False
        switch = action.targets[0]
        # A bound component reset can accompany a scripted finish. Collapse
        # only a single identical request and only if no receiver read it.
        # All other writes go through the normal transactional conflict check.
        writes = [value for prev, _ in batch for kind, target, value in prev.commands
                  if kind == 8 and target is switch]
        if writes == [action.switch_index] and not any(("switch", id(switch)) in prev.reads for prev, _ in batch):
            tx.ignored.append({"kind": "ActivateState", "target": tx.session.targets[id(switch)],
                               "reason": "identical finish"})
        else:
            tx.switch(switch, action.switch_index)
        return True

    def _deadlines(self, session, owner, events, at, revisions, clocks):
        obj = session.owners[owner]
        motion = entity_components(obj)["MotionComponent"]
        duration = self.clips.get(motion["motion.filepath"])
        rate = motion.get("motion.playbackRate", 1.)
        playback_clock(duration, rate, motion.get("simpleMotion.rewindOnFinish", False))
        last, frame, rate, live, guard, held_seek = clocks.get(owner, (at, 0., rate, False, (), False))
        ended = False
        if live:
            live = all(revisions.get(i, 0) == stamp for i, stamp in guard)
            if rate and at >= last + (duration - frame) / rate:
                frame = duration
                live = False
                ended = True
            else:
                frame += (at - last) * rate
        sought = held_seek
        for kind, value in events:
            if kind == "MotionUpdateSpeed":
                rate = value
            elif kind == "MotionSetFrame":
                frame, sought = min(value, duration), True
            elif kind == 7:
                live, sought, frame = False, False, 0.
            else:
                if value != 1:
                    raise ValueError("unsupported repeat count for finish event")
                live, frame = True, frame if sought else 0.
                sought = False
        if live and frame >= duration:
            raise ValueError("restart has no remaining duration")
        # A speed update exactly at the deadline leaves the queued completion intact.
        if not ended or any(kind != "MotionUpdateSpeed" for kind, _ in events):
            revisions[("clock", owner)] = revisions.get(("clock", owner), 0) + 1
        ids = [("clock", owner)]
        while id(obj) in session.parents:
            obj = session.parents[id(obj)]
            switch = entity_components(obj).get("StateSwitcherComponent")
            if switch:
                ids.append(id(switch))
        guard = tuple((i, revisions.get(i, 0)) for i in ids)
        clocks[owner] = at, frame, rate, live, guard, sought and not live
        if live and rate:
            when = at + (duration - frame) / rate
            if not isfinite(when) or when <= at:
                raise ValueError("invalid finish time")
            yield when, owner, tuple(self.callbacks[owner]), None, (), None, guard

    def plan(self, session, batch, at):
        revisions, clocks = session.revisions.copy(), session.clocks.copy()
        events = defaultdict(list)
        for tx, commands in batch:
            for (kind, obj, value), (_, owner, _) in zip(tx.commands, commands, strict=True):
                if kind == 8:
                    if session.switches.get(id(obj), obj.get("ssc.activeState")) != value:
                        revisions[id(obj)] = revisions.get(id(obj), 0) + 1
                elif kind in (6, 7, "MotionSetFrame", "MotionUpdateSpeed"):
                    if owner in self.invalid and kind != 7:
                        raise ValueError("ambiguous or unsupported motion finish")
                    if kind in (6, 7):
                        # Changing the clock replaces its finish deadline, not
                        # particle requests already armed by this clip start.
                        revisions[id(obj)] = revisions.get(id(obj), 0) + 1
                    # Validate also when this clip has no finish listener.
                    # Preserve the original multiplier in the trace commands.
                    if kind == "MotionUpdateSpeed":
                        value = effective_rate(obj, value)
                    if self.callbacks.get(owner):
                        events[owner].append((kind, value))
        following = []
        for owner, commands in events.items():
            following.extend(self._deadlines(session, owner, commands, at, revisions, clocks))
        for tx, _ in batch:
            for token, delay, bound in tx.delayed:
                if not isfinite(at + delay) or at + delay <= at:
                    raise ValueError("invalid delayed action deadline")
                guard = ((bound, revisions.get(bound, 0)),) if bound is not None else ()
                following.append((at + delay, tx.owner, (token,), None, (), None, guard))
        return revisions, clocks, following
