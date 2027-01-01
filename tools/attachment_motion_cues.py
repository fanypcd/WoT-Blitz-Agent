"""Validate and sample local, isolated ActionComponent frame/restart pairs."""
from __future__ import annotations

from dataclasses import dataclass, field
from math import floor, isfinite


@dataclass
class FramePlan:
    skip: set[int] = field(default_factory=set)
    offsets: dict[int, float] = field(default_factory=dict)
    restart: float | None = None
    positioned_loop: bool = False


def _pair(edges, *, positioned_loop=False):
    if len(edges) != 2 or [e.get("act.type") for e in edges] != ([6, 15] if positioned_loop else [15, 6]):
        return None
    if any(e.get("act.entityName") != "*** Self ***" or e.get("act.delay") != 0
           or e.get("act.delayVariation", 0) or e.get("act.stateActivated", -1) != -1 for e in edges):
        return None
    start, seek = edges if positioned_loop else reversed(edges)
    frame = seek.get("act.motionFrameTime")
    if start.get("act.stopAfterNRepeats") != (-1 if positioned_loop else 1):
        return None
    if type(frame) not in (int, float) or not isfinite(frame) or frame < 0:
        return None
    return frame


def ordered_action_rows(components):
    """Use the archive slot number, never JSON insertion order, for actions and receipt IDs."""
    table = components.get("ActionComponent") or {}

    def order(key):
        name = str(key)
        return (0, int(name), name) if name.isascii() and name.isdecimal() else (1, 0, name)

    for key in sorted(table, key=order):
        if isinstance(table[key], dict):
            yield table[key]


def preview_frames(components):
    """Fold isolated, ordered seek and start instructions into preview cues.

    A start may be delivered by an ancestor, so the restart belongs to the
    target entity, not to the ActionComponent that issues the initial cue.
    """
    empty = FramePlan()
    if "MotionComponent" not in components or "ScenarioComponent" in components:
        return empty
    edges = [a for a in ordered_action_rows(components) if "act.type" in a]
    if not any(a["act.type"] == 15 for a in edges) or any(a.get("act.event") not in (1, 2, 3, 8) for a in edges):
        return empty
    # Added can first start an infinite clip, then seek inside that live
    # clip. Only the first pass is shortened. Later passes start at zero.
    if all(edge["act.event"] == 1 for edge in edges):
        frame = _pair(edges, positioned_loop=True)
        if frame is not None:
            return FramePlan(skip={id(edges[1])}, offsets={id(edges[0]): frame}, positioned_loop=True)
    plan = FramePlan()
    finish = [a for a in edges if a["act.event"] in (3, 8)]
    if finish:
        plan.restart = _pair(finish)
        if plan.restart is None or finish[0]["act.event"] != finish[1]["act.event"]:
            return empty
        plan.skip.update(id(a) for a in finish)
    for key in (a for a in edges if a["act.type"] == 15 and a["act.event"] in (1, 2)):
        group = [a for a in edges if a["act.event"] == key["act.event"] and (
            a["act.event"] == 1 or a.get("act.userEventId") == key.get("act.userEventId"))]
        frame = _pair(group)
        if frame is None:
            return empty
        plan.skip.add(id(key))
        plan.offsets[id(group[1])] = frame
    return plan


def cue_key(cue, duration):
    for key in ("frameOffset", "restartFrame"):
        if key in cue:
            value = cue[key]
            if type(value) not in (int, float) or not 0 <= value < duration or cue["repeats"] != 1:
                raise ValueError(f"Invalid motion {key}")
    return cue["at"], cue["repeats"], cue.get("frameOffset"), cue.get("restartFrame")


def motion_time(cue, time, duration, rate, rewind):
    """Sample in clip seconds. Action 15 alone must never start the clock."""
    at, repeats, offset, restart = cue_key(cue, duration)
    offset = offset or 0.
    if repeats == 0 or time < at:
        return None
    deadline = at + (duration * repeats - offset) / rate
    if repeats > 0 and time >= deadline:
        if restart is None:
            return 0. if rewind else duration
        period = (duration - restart) / rate
        cycle = floor((time - deadline) / period)
        if deadline + cycle * period > time:
            cycle -= 1
        elif deadline + (cycle + 1) * period <= time:
            cycle += 1
        return restart + (time - (deadline + cycle * period)) * rate
    frame = offset + (time - at) * rate
    return min(frame, duration) if repeats == 1 else frame % duration
