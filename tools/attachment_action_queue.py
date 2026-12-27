"""Resolve finite activation / clip-finish chains before building preview tracks."""
from __future__ import annotations

from collections import defaultdict
from heapq import heappop, heappush
from itertools import count
from math import isfinite

from export_tank_glb import entity_components


def schedule_actions(actions, events, source, particle_loop_times):
    """Stable event order within the supplied preview. Never synthesize random input."""
    from export_attachment_motion import playback_clock, read_attachment_clip

    direct, activated, finished = defaultdict(list), defaultdict(list), defaultdict(list)
    started = defaultdict(list)
    for index, action in enumerate(actions):
        if action.ambiguous:
            continue
        if action.activation is not None:
            activated[action.activation].append(index)
        elif action.start_owner is not None:
            started[action.start_owner].append(index)
        elif action.finish_owner is not None:
            finished[action.finish_owner].append(index)
        else:
            direct[action.event].append(index)

    queue, selected = [], []
    serial = count()
    partial = False

    def enqueue(index, at, order, path, guard=None):
        nonlocal partial
        when = at + actions[index].delay
        if not isfinite(when) or len(path) >= 256 or len(queue) + len(selected) >= 8192:
            partial = True
            return
        heappush(queue, (when, order, index, next(serial), path, guard))

    for order, name in enumerate(dict.fromkeys(("", *events))):
        for index in direct[name]:
            enqueue(index, 0., order, ())

    generations = defaultdict(int)
    revisions = defaultdict(int)
    active = {}
    durations = {}
    steps = 0
    while queue:
        steps += 1
        if steps > 8192:
            partial = True
            break
        time, order, index, _, path, guard = heappop(queue)
        action = actions[index]
        if guard is not None:
            owner, generation, switch, revision = guard
            if owner is not None and generations[owner] != generation:
                continue  # Stopped or restarted before the fragment finished.
            if switch is not None and revisions[switch] != revision:
                partial |= owner is not None
                continue
        if index in path:
            partial = True
            continue
        chain = (*path, index)
        if action.relay:
            targets = [i for i in direct[action.relay] if actions[i].owner == action.owner]
            if not targets:
                partial = True
                continue
            if any(i in chain for i in targets):
                participants = {actions[i].owner for i in direct[action.relay]}
                if (particle_loop_times is not None and time > 0 and participants == {action.owner}
                        and not particle_loop_times and actions[chain[0]].event == action.relay):
                    particle_loop_times.append(time)
                else:
                    partial = True
                continue
            for target in targets:
                enqueue(target, time, order, chain)
            continue

        selected.append((time, order, index, action))
        if action.kind == 8:
            switch = id(action.targets[0])
            # The serialized selection is a requested state, not evidence
            # that its initial activation has already run (WGC 0x9ac2c5).
            if active.get(switch, -1) == action.switch_index:
                continue
            active[switch] = action.switch_index
            revisions[switch] += 1
            for target in activated[switch, action.switch_index]:
                enqueue(target, time, order, chain, (None, 0, switch, revisions[switch]))
        if action.kind not in (6, 7):
            continue
        for entity in action.targets:
            owner = id(entity)
            generations[owner] += 1
            if action.kind == 7:
                continue
            for target in started[owner]:
                enqueue(target, time, order, chain, (owner, generations[owner], None, 0))
            if not finished[owner]:
                continue
            motion = entity_components(entity)["MotionComponent"]
            if source is None or action.repeats != 1:
                partial = True
                continue
            try:
                file = source.parent / (motion["motion.filepath"] + ".dvpl")
                if file not in durations:
                    durations[file], _ = read_attachment_clip(file)
                clock = playback_clock(durations[file], motion.get("motion.playbackRate", 1.),
                                       motion.get("simpleMotion.rewindOnFinish", False))
                duration = clock["duration"] / clock["playbackRate"]
            except (KeyError, OSError, TypeError, ValueError):
                partial = True
                continue
            for target in finished[owner]:
                switch = id(actions[target].targets[0])
                enqueue(target, time + duration, order, chain,
                        (owner, generations[owner], switch, revisions[switch]))
    return selected, partial
