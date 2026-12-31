"""Offer two finite examples at the first missing idle-completion draw."""
from dataclasses import dataclass
from math import isfinite

from attachment_activation_prefix import _bound_clip, _single_signal
from attachment_preview_scenario import unique_script_ids
from attachment_scenario_trace import ScenarioSession
from export_attachment_motion import read_attachment_clip
from export_tank_glb import entity_components, nested


@dataclass
class IdleChoice:
    timeline: dict
    roles: dict
    durations: dict
    proof: dict

    def finish(self, stats, nodes, animations, extras):
        """Bind by entity identity and real skin, then hide the optional track by default."""
        records = stats.get("attachmentSkins", ())
        if (not extras or len(records) != 3 or len(animations) != 3 or stats.get("unresolved_attachment_switch")
                or stats.get("attachment_animation_unbound") or stats.get("attachment_unbound_skins")):
            raise ValueError("incomplete idle preview binding")
        schedule = extras["wotbAttachmentMotion"]
        transitions, = self.timeline.values()
        proof = dict(self.proof)
        for role, (actor, state) in self.roles.items():
            name, motion, duration = _bound_clip(actor, records, animations)
            expected = dict(at=transitions[1][0] if role == "idle" else 0., repeats=0 if role == "branch" else 1)
            if self.durations[motion] != duration or schedule.get(name) != [expected]:
                raise ValueError("changed idle preview clock or cue")
            target = nodes[stats["attachmentParticleBranches"][id(actor)]]["extras"]
            if target["wotbAttachmentVisibility"] != [[t, index == state] for t, index in transitions]:
                raise ValueError("changed idle preview visibility")
            target["wotbIdleRole"] = role
            target["wotbAttachmentVisibility"] = ([[0., False]] if role == "branch"
                                                  else target["wotbAttachmentVisibility"][:2])
            proof[role] = dict(entity=actor["id"], state=state, clip=name)
        if len({proof[role]["clip"] for role in self.roles}) != 3:
            raise ValueError("shared idle preview animation")
        extras["wotbIdlePreview"] = proof


def _trace(scene, clips, inputs, draws, until):
    result = ScenarioSession(scene, draws, clips=clips).run(inputs, until)
    failure, = result["blocked"]
    if (result["unused"] or result["unusedHost"] or any(e.get("ignored") for e in result["events"])
            or failure["required"]["kind"] != "draw"):
        raise ValueError("unproven idle outcome")
    commands = [(e["at"], e["owner"], e["commands"]) for e in result["events"]]
    return commands, failure["at"], failure["required"]


def _choice(original, scene, events, timelines, starts, source):
    root, = nested(scene)
    before, = nested(original)
    switch = entity_components(root)["StateSwitcherComponent"]
    (start, opening), (at, idle) = timelines[id(switch)]
    if ("ParticleEffectComponent" in entity_components(root) or not unique_script_ids(original)
            or start != 0 or opening == idle or root["id"] != before["id"] or abs(root["id"]) >= 2**53
            or switch["ssc.activeState"] != opening
            or entity_components(before)["StateSwitcherComponent"]["ssc.activeState"] != idle):
        return None
    actors = nested(root)
    if not 3 <= len(actors) <= 16 or len(actors) != switch["ssc.statesCount"]:
        return None
    states = {actor["name"]: actor for actor in actors}
    ordered = [states[switch[f"ssc.state{i}"]] for i in range(len(actors))]
    if len({id(a) for a in ordered}) != len(actors) or min(opening, idle) < 0:
        return None
    clips, lengths = {}, {}
    for actor in actors:
        parts = entity_components(actor)
        motion = parts["MotionComponent"]
        if (nested(actor) or "ParticleEffectComponent" in parts or "StateSwitcherComponent" in parts
                or type(actor["id"]) is not int or abs(actor["id"]) >= 2**53
                or motion.get("motion.playbackRate", 1.) != 1 or motion.get("simpleMotion.rewindOnFinish", False)):
            return None
        ref = motion["motion.filepath"]
        path = (source.parent / (ref + ".dvpl")).resolve()
        if not path.is_relative_to(source.parents[2].resolve()):
            return None
        if ref not in clips:
            duration, _ = read_attachment_clip(path)
            if not isfinite(duration) or not 0 < duration <= 120:
                return None
            clips[ref] = duration
        lengths[actor["id"]] = clips[ref]
    owner, first, rest = root["id"], ordered[opening]["id"], ordered[idle]["id"]
    signal = _single_signal(ScenarioSession(original, (), clips=clips), events)
    if (not signal or signal[0] != owner or lengths[first] != at
            or starts.get(id(ordered[opening])) != [{"at": 0., "repeats": 1}]
            or any(starts.get(id(a)) for a in actors if a is not ordered[opening])):
        return None
    inputs = [dict(owner=owner, at=0., custom=signal[1])]
    draw_at = at + lengths[rest]
    prefix, stop, required = _trace(original, clips, inputs, (), draw_at)
    if (stop != draw_at or required["owner"] != rest or required["ordinal"] != 0
            or type(required["n"]) is not int or not 1 <= required["n"] <= 16
            or not required["entry"] or not required["node"]
            or prefix != [(0., owner, [(8, owner, opening), (6, first, 1)]),
                          (at, first, [(8, owner, idle)]), (at, owner, [(6, rest, 1)])]):
        return None
    # The endpoints are example inputs, not probabilities or recovered draws.
    # Both must reach the same next unresolved call without unrelated work.
    draw = {k: v for k, v in required.items() if k != "kind"}
    until = draw_at + max(lengths.values()) + lengths[rest] + 1
    normal, end, again = _trace(original, clips, inputs, [dict(draw, value=0)], until)
    if (normal != prefix + [(draw_at, rest, [(6, rest, 1)])]
            or end != draw_at + lengths[rest] or again != dict(required, ordinal=1)):
        return None
    value = draw["n"]
    special, end, again = _trace(original, clips, inputs, [dict(draw, value=value)], until)
    branch = special[len(prefix)][2][0][2]
    if type(branch) is not int or branch < 0 or branch in (opening, idle):
        return None
    other = ordered[branch]["id"]
    back = draw_at + lengths[other]
    if (special != prefix + [(draw_at, rest, [(8, owner, branch), (6, other, 1)]),
                             (back, other, [(8, owner, idle)]), (back, owner, [(6, rest, 1)])]
            or end != back + lengths[rest] or again != dict(required, ordinal=1)):
        return None
    roles = dict(opening=(ordered[opening], opening), idle=(ordered[idle], idle), branch=(ordered[branch], branch))
    visual = {id(switch): [(0., opening), (at, idle), (draw_at, branch), (back, idle)]}
    return IdleChoice(visual, roles, clips,
                      dict(schema=1, owner=owner, signal=signal[1], draw=draw, repeat=0, alternate=value))


def idle_choice(original, scene, events, timelines, starts, source):
    """Keep the old prefix if either outcome cannot be proved before GLB generation."""
    if len(timelines) != 1 or not starts:
        return None
    try:
        plan = _choice(original, scene, events, timelines, starts, source)
    except (KeyError, TypeError, ValueError, IndexError, OSError, OverflowError, AttributeError, RecursionError):
        return None
    if plan:
        transitions, = plan.timeline.values()
        starts[id(plan.roles["idle"][0])] = [dict(at=transitions[1][0], repeats=1)]
        starts[id(plan.roles["branch"][0])] = [dict(at=0., repeats=0)]
    return plan
