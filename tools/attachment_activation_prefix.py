"""Recover the first known clip on a return to an initially selected state."""
from math import isfinite

from attachment_preview_scenario import unique_script_ids
from attachment_scenario_trace import ScenarioSession
from export_attachment_motion import playback_clock
from export_tank_camouflage import visit
from export_tank_glb import entity_components, nested


def _bound_clip(actor, records, animations):
    """Use the actual bound skin's validated DVAF clock, not a basename."""
    record, = [r for r in records if r["sourceEntity"] == id(actor)]
    clip, = [a for a in animations if a["extras"]["wotbMotionBinding"].get("skins") == [record["skin"]]]
    binding = clip["extras"]["wotbMotionBinding"]
    motion = entity_components(actor)["MotionComponent"]
    clock = clip["extras"]["wotbMotionClock"]
    playback_clock(clock["duration"], clock["playbackRate"], clock["rewindOnFinish"])
    if (binding["schema"] != 2 or binding["owners"] != 1 or binding["unboundOwners"]
            or motion["motion.filepath"] != record["motion"]
            or motion.get("motion.playbackRate", 1.) != clock["playbackRate"]
            or motion.get("simpleMotion.rewindOnFinish", False) != clock["rewindOnFinish"]):
        raise ValueError("unproven clip owner or clock")
    return clip["name"], record["motion"], clock["duration"]


def _single_signal(session, events):
    """No implicit Added, alarms, other producers or competing host inputs."""
    if session.motion.invalid or session.motion.bound.requests or session.motion.loops:
        return None
    selected = []
    for owner, script in session.bindings.items():
        for entry in script["nodes"].values():
            if entry["type"] == "ScenarioSetAlarmClockNode":
                return None
            if entry["type"] != "ScenarioEventNode":
                continue
            node = entry["node"]
            event = node["ScenarioEventNode.eventName"]
            if event == "Custom":
                signal = node["defaults"]["Event Name"]["any.value"]
                if signal in events:
                    selected.append((owner, signal))
            elif event not in ("State Activated", "Motion Fragment Stop", "Motion Sequence Stop"):
                return None
    return selected[0] if len(selected) == 1 else None


def _prefix(original, scene, events, timelines, stats, animations, schedule):
    root, = nested(scene)
    switch = entity_components(root)["StateSwitcherComponent"]
    (start, opening), (at, returned) = timelines[id(switch)]
    if start != 0 or not 0 < at <= 120 or not isfinite(at) or opening == returned:
        return None
    old_root, = nested(original)
    if (root["id"] != old_root["id"] or switch["ssc.activeState"] != opening
            or entity_components(old_root)["StateSwitcherComponent"]["ssc.activeState"] != returned):
        return None
    if any("ParticleEffectComponent" in c for _, c, _ in visit(scene)):
        return None
    actors, clips, names = [], {}, []
    for state in (opening, returned):
        actor, = [child for child in nested(root) if child["name"] == switch[f"ssc.state{state}"]]
        name, motion, duration = _bound_clip(actor, stats["attachmentSkins"], animations)
        if name in names or (motion in clips and clips[motion] != duration):
            return None
        actors.append(actor["id"])
        clips[motion] = duration
        names.append(name)
    if schedule != {names[0]: [{"at": 0., "repeats": 1}]}:
        return None

    # The export copy has already selected the opening branch. Evaluate
    # from the untouched source so the Custom event sees its real inputs.
    if not unique_script_ids(original):
        return None
    session = ScenarioSession(original, (), clips=clips)
    owner = root["id"]
    signal = _single_signal(session, events)
    if not signal or signal[0] != owner:
        return None
    result = session.run([{"owner": owner, "at": 0., "custom": signal[1]}], at)
    if result["blocked"] or any(e.get("ignored") for e in result["events"]):
        return None
    first, last = actors
    expected = [(0., owner, [(8, owner, opening), (6, first, 1)]),
                (at, first, [(8, owner, returned)]), (at, owner, [(6, last, 1)])]
    if [(e["at"], e["owner"], e["commands"]) for e in result["events"]] != expected:
        return None
    return names[1], [{"at": at, "repeats": 1}]


def bind_activation_prefix(original, scene, events, timelines, stats, animations, extras):
    """Add only a proved first activation. Leave the unresolved tail partial."""
    if (len(timelines) != 1 or len(animations) != 2 or len(stats.get("attachmentSkins", ())) != 2
            or stats.get("unresolved_attachment_switch") or stats.get("attachment_animation_unbound")
            or stats.get("attachment_unbound_skins") or not extras):
        return
    try:
        schedule = extras["wotbAttachmentMotion"]
        cue = _prefix(original, scene, events, timelines, stats, animations, schedule)
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError, OverflowError):
        return
    if cue:
        schedule[cue[0]] = cue[1]
