"""Bound the first pass and one closed repeat of an attachment's own relay."""
from math import isfinite

from export_tank_camouflage import visit
from export_tank_glb import entity_components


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


def _bound_clip(clip, schedule, remaining):
    # Schema 2 means the encoder verified each owner against the actual
    # ordered GLB skin. One shared DVAF must contribute to *every* owner.
    proof = clip.get("extras", {}).get("wotbMotionBinding", {})
    owners = proof.get("skins", ())
    if (proof.get("schema") != 2 or not owners or len(owners) != proof.get("owners")
            or proof.get("unboundOwners") != 0):
        return False
    joints = []
    for skin in owners:
        record = remaining.pop(skin, None)
        if not record or record["schedule"] != schedule:
            return False
        joints.append(record["joints"])
    expected = set()
    for track in proof.get("tracks", ()):
        uid = track["uid"]
        targets = [group[uid] for group in joints if uid in group]
        if track.get("targets") != targets:
            return False
        expected.update((node, path) for node in targets for path in track["paths"])
    bound = {node for node, _ in expected}
    if not all(bound.intersection(group.values()) for group in joints):
        return False
    channels = clip.get("channels", ())
    emitted = {(c["target"]["node"], c["target"]["path"]) for c in channels}
    return len(emitted) == len(channels) and emitted == expected


def relay_exported(actions, period, records, clips, extras):
    """Require a one-to-one path from each source restart to a bound, scheduled skin."""
    schedules = (extras or {}).get("wotbAttachmentMotion", {})
    if not clips or len(schedules) != len(clips) or set(schedules) != {c["name"] for c in clips}:
        return False

    # Derive the two cues from the source, not from the mutable schedules
    # shared by the skin records and the serialized scene extras.
    starts = {id(a.targets[0]): a for a in actions if a.kind == 6 and not a.event}
    skins = {}
    for record in records:
        action = starts.pop(record["sourceEntity"], None)
        skin = record.get("skin")
        if not action or skin is None or skin in skins or not record.get("motion"):
            return False
        component = entity_components(action.targets[0])["MotionComponent"]
        if record["motion"] != component.get("motion.filepath"):
            return False
        again = period + action.delay
        if again >= 2 * period or record.get("schedule") != [
                {"at": action.delay, "repeats": action.repeats}, {"at": again, "repeats": action.repeats}]:
            return False
        skins[skin] = record
    if starts:
        return False
    return all(_bound_clip(clip, schedules[clip["name"]], skins) for clip in clips) and not skins
