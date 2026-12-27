"""Bound the first pass and one closed repeat of an attachment's own relay."""
from math import isfinite

from export_tank_camouflage import visit


def _closed_tracks(scene, actions, event, owner, period):
    motions = set()
    for node, components, _ in visit(scene):
        if "ScenarioComponent" in components or "ParticleEffectComponent" in components:
            return False
        if "MotionComponent" in components:
            motions.add(id(node))
    starts = {"": {}, event: {}}
    switches = {"": {}, event: {}}
    for action in actions:
        if action.event not in starts or (action.event and action.owner != owner):
            return False
        if (action.ambiguous or action.activation or action.finish_owner or action.start_owner
                or action.restart_frame is not None or action.frame_offset is not None):
            return False
        if action.relay:
            continue
        if action.delay >= period or len(action.targets) != 1:
            return False
        target = action.targets[0]
        if action.kind == 6:
            group = starts[action.event]
            if id(target) in group:
                return False
            group[id(target)] = (action.delay, action.repeats)
        elif action.kind == 8 and action.switch_index >= 0:
            track = switches[action.event].setdefault(id(target), {})
            if action.delay in track:
                return False
            track[action.delay] = action.switch_index
            if not action.delay and action.switch_index != target.get("ssc.activeState"):
                return False
        else:
            return False

    # All clocks are restarted in the same phase. A switch set only on
    # Added keeps its final state, including across subsequent repeats.
    if not motions or starts[""].keys() != motions or starts[""] != starts[event]:
        return False
    for key, track in switches[event].items():
        if 0. not in track or key not in switches[""]:
            return False
        if {at: index for at, index in track.items() if at} != switches[""][key]:
            return False
    return True


def motion_relay(scene, actions, pending, mapped):
    """Unroll Added → Custom → same Custom once. Never infer a period from clip length."""
    relays = [a for a in actions if a.relay]
    if pending or len(relays) != 2:
        return actions, None
    first, again = sorted(relays, key=lambda a: a.event)
    period = first.delay
    if (first.event or first.owner is None or first.owner != again.owner
            or again.event != first.relay or again.relay != first.relay or first.relay in mapped
            or not 0 < period == again.delay or not isfinite(2 * period)):
        return actions, None
    if not _closed_tracks(scene, actions, first.relay, first.owner, period):
        return actions, None
    return [a for a in actions if a is not again], period
