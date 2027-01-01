#!/usr/bin/env python3
"""Export independent customization sets and exact per-vehicle slot placements."""
from __future__ import annotations

import argparse
from collections import defaultdict
from copy import deepcopy
from functools import cache
import hashlib
import json
from pathlib import Path, PurePosixPath
import posixpath
import sys
import xml.etree.ElementTree as ET

import numpy as np
import yaml

_TOOLS_DIR = Path(__file__).resolve().parent
if str(_TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(_TOOLS_DIR))

from common_io import atomic_output_dir  # noqa: E402
from export_attachment_effects import AttachmentEffectExport, declared_attachment_parts
from export_attachment_motion import (HOLIDAY_MAGIC, add_attachment_animation, add_holiday_magic_motion,
                                        holiday_magic_states)
from export_attachment_particles import EffectStart, export_attachment_particles
from attachment_particle_visibility import retiring_branch, static_preview
from attachment_particle_exchange import particle_exchange
from attachment_particle_target import ignored_added_particle, resolve_added_leaves
from attachment_relay import motion_relay, relay_exported
from attachment_activation_prefix import bind_activation_prefix
from attachment_initial_speed import apply_initial_speed
from attachment_idle_choice import idle_choice
from attachment_idle_alarm import idle_alarm_preview, bind_idle_alarm
from attachment_rest_preview import rest_preview
from attachment_visibility_preview import visibility_previews
from attachment_preview_actions import (PREVIEW_EVENTS, apply_attachment_preview, attachment_actions,
                                        preview_events, preview_states, unmapped_action_targets)
from export_tank_camouflage import (
    appearance_for, appearance_locales, appearance_text, declared_path, decoded, eligible,
    load_catalog, order_picker_items, scene_at, visit, write_json,
)
from export_tank_camouflage_media import write_inventory
from export_tank_camouflage_pack import scene_path
from export_tank_glb import (
    Glb, TexStore, compose_static, default_game_data, entity_components, export_visual, is_pose_node, nested,
)

EMO_BOX = "~res:/3d/Tanks/Customization/EmoBox.sc2"
TESLA = "~res:/3d/Tanks/Customization/TeslaGun.sc2"
TESLA_PREVIEW_EVENTS = {
    "garage": ("TankIsShownInNewScreen",),
    "battle": ("TankAliveInBattle",),
    "kill": ("TankAliveInBattle", "KillEnemy"),
    "ammo-bay": ("TankAliveInBattle", "KillEnemyAmmoBayDestroyed"),
    "ram": ("TankAliveInBattle", "KillEnemyRam"),
    "destroyed": ("TankAliveInBattle", "TankDeadInBattle"),
}


def attachment_default_switch(scene: dict):
    """Select a named client entry state when the SC2 starts with its model hidden."""
    matches = []
    for entity, components, _ in visit(scene):
        switch = components.get("StateSwitcherComponent")
        if not switch or switch.get("ssc.activeState") != -1:
            continue
        actions = components.get("ActionComponent") or {}
        for event in ("TankIsShownInNewScreen", "VehicleHasNoLeague", "TankAliveInBattle"):
            indices = [action.get("act.switchIndex") for action in actions.values()
                       if isinstance(action, dict) and action.get("act.type") == 8
                       and action.get("act.event") == 2 and action.get("act.userEventId") == event
                       and action.get("act.entityName") == "*** Self ***"
                       and action.get("act.delay") == 0 and action.get("act.delayVariation", 0) == 0]
            if len(indices) != 1 or not isinstance(indices[0], int):
                continue
            child = switch.get(f"ssc.state{indices[0]}")
            if child and sum(c.get("name") == child for c in nested(entity)) == 1:
                matches.append((switch, indices[0]))
                break
    if len(matches) == 1:
        return matches[0]
    return None


def tesla_preview(scene: dict, events: tuple[str, ...]) -> tuple[dict[int, EffectStart], dict[str, int]]:
    """Replay the selected authored action groups as independent previews."""
    groups = defaultdict(list)
    for entity, components, _ in visit(scene):
        for action in (components.get("ActionComponent") or {}).values():
            if isinstance(action, dict) and action.get("act.userEventId") in events:
                groups[action["act.userEventId"]].append((entity, components, action))

    def effect_targets(entity):
        if "ParticleEffectComponent" in entity_components(entity):
            yield id(entity)
        for child in nested(entity):
            yield from effect_targets(child)

    effects, motions = {}, {}
    for event in events:
        if event not in groups:
            raise ValueError(f"Missing Tesla action group: {event}")
        for entity, components, action in groups[event]:
            kind, delay = action.get("act.type"), action.get("act.delay")
            if (action.get("act.entityName") != "*** Self ***" or action.get("act.event") not in (1, 2)
                    or action.get("act.delayVariation", 0) != 0 or not isinstance(delay, (int, float))
                    or not np.isfinite(delay) or delay < 0):
                raise ValueError(f"Unsupported Tesla action target or delay: {event}/{entity.get('name')}")
            if kind in (1, 4):
                repeats = action.get("act.stopAfterNRepeats")
                if kind == 1 and (repeats not in (-1, 1) or action.get("act.stopWhenEmpty", False)):
                    raise ValueError(f"Unsupported Tesla particle playback: {event}/{entity.get('name')}")
                for target in effect_targets(entity):
                    if kind == 1:
                        effects[target] = EffectStart(float(delay), repeats == 1)
                    else:
                        effects.pop(target, None)
            elif kind == 6 and "MotionComponent" in components:
                repeats = action.get("act.stopAfterNRepeats")
                if repeats not in (-1, 1) or delay != 0:
                    raise ValueError(f"Unsupported Tesla motion playback: {event}/{entity.get('name')}")
                motions[entity["name"]] = repeats
            else:
                raise ValueError(f"Unsupported Tesla action: {event}/{kind}")
    return effects, motions


def collect_slots(scene: dict) -> dict:
    slots = defaultdict(list)

    def register(anchor, matrix, name, config, position, rotation, scale):
        if not name:
            return
        values = None
        if position is not None and rotation is not None and scale is not None:
            transform = compose_static(matrix, {"tc.localTranslation": position,
                                                "tc.localRotation": rotation, "tc.localScale": scale})
            if transform is None:
                transform = np.eye(4)
            values = tuple(transform.T.ravel())
        entry = (anchor, config, values)
        if entry not in slots[name]:
            slots[name].append(entry)

    def visit(parent, anchor=None, matrix=None, root=False):
        for entity in nested(parent):
            name = entity.get("name") or ""
            components = entity_components(entity)
            if is_pose_node(name):
                owner, local = name, None
            else:
                owner = anchor
                local = matrix if root else compose_static(matrix, components.get("TransformComponent"))
            # Several legacy SlotComponents can live on one entity. Do not collapse them by type.
            for component in (entity.get("components") or {}).values():
                if not isinstance(component, dict):
                    continue
                if component.get("comp.typename") == "SlotComponent":
                    register(owner, local, component.get("sc.slotName"), component.get("sc.configFilePath"),
                             component.get("sc.attachmentTranslation"), component.get("sc.attachmentRotation"),
                             component.get("sc.attachmentScale"))
                if component.get("comp.typename") == "NewSlotComponent":
                    for slot in component.get("slots", {}).values():
                        trs = slot["transform"]
                        register(owner, local, slot["name"], slot.get("configFilePath"),
                                 trs.get("position"), trs.get("quaternion"), trs.get("scale"))
            visit(entity, owner, local)

    visit(scene, root=True)
    return dict(slots)


def export_attachment_part(root: Path, out: Path, path: str) -> dict:
    part_id = hashlib.sha256(path.encode()).hexdigest()[:24]
    source = root / (declared_path(path) + ".dvpl")
    scene = scene_at(source)
    holiday = path == HOLIDAY_MAGIC
    switch, states = holiday_magic_states(scene) if holiday else (None, tuple(TESLA_PREVIEW_EVENTS) if path == TESLA else (None,))
    direct = not holiday and path != TESLA
    if direct:
        states = preview_states(scene) or (None,)
    exported_events = {""}.union(*(PREVIEW_EVENTS[state] for state in states if direct and state is not None))
    base_scene = scene
    branches = visibility_previews(base_scene, source, states) if direct else {}
    rest = rest_preview(base_scene, source) if direct and "battle" in states else None
    if rest:
        states = (*states, "battle-rest")
    alarm = idle_alarm_preview(base_scene, source) if direct and {"idle", "alarm-clock"} <= set(states) else None
    if alarm:
        states = (*states, "idle-alternate")
    variants = []
    scenes = []
    available_states = []
    glb = Glb(share_payloads=True)
    textures = TexStore(source.parent, 0)
    for state in states:
        action_partial = False
        branch = branches.get(state)
        effect_starts = None
        motion_starts = {}
        root_hide_times = []
        particle_loop_times = []
        relay_period = None
        switch_timelines = {}
        particle_switches = []
        ignored = None
        particle_proof = None
        fades = {}
        rest_proof = alarm_proof = None
        if state == "idle-alternate":
            scene, effect_starts, motion_starts, switch_timelines, alarm_proof = alarm
            actions, pending = (), set()
            action_partial = True
        elif state == "battle-rest":
            scene, effect_starts, motion_starts, switch_timelines, rest_proof = rest
            actions, pending = (), set()
            action_partial = True
        elif direct:
            scene = deepcopy(base_scene)
            actions, pending = attachment_actions(scene, report_unsupported=True)
            actions, relay_period = motion_relay(scene, actions, pending, exported_events)
            events = preview_events(state, actions)
            ignored = ignored_added_particle(scene, actions, pending)
            if state is None and not (ignored or branch or relay_period):
                actions, particle_proof = resolve_added_leaves(scene, actions, pending)
            limited = bool(pending.intersection(("", *events)) or pending.difference(exported_events))
            action_partial = (limited and ignored is None and particle_proof is None) or bool(unmapped_action_targets(actions))
            if actions:
                effect_starts, preview_partial = apply_attachment_preview(
                    scene, actions, events, motion_starts=motion_starts, root_hide_times=root_hide_times,
                    particle_loop_times=particle_loop_times, switch_timelines=switch_timelines, source=source,
                    material_fades=fades)
                action_partial |= preview_partial
                if (action_partial and not preview_partial and pending.intersection(events)
                        and switch is None and not (branch or relay_period or ignored or switch_timelines
                                                   or particle_loop_times or root_hide_times or fades)
                        and not any(a.finish_owner in motion_starts and motion_starts[a.finish_owner] for a in actions)):
                    apply_initial_speed(scene, events, motion_starts)
                if (branch and not (preview_partial or root_hide_times or particle_loop_times or relay_period or ignored)
                        and scene == base_scene and branch.bind(scene, effect_starts, motion_starts, switch_timelines, fades)):
                    action_partial = False
                for entity, components, _ in visit(scene):
                    timeline = switch_timelines.get(id(components.get("StateSwitcherComponent")))
                    if timeline and any(index < 0 for _, index in timeline):
                        if any("ParticleEffectComponent" in c for _, c, _ in visit(entity)):
                            particle_switches.append((entity, timeline))
            elif initial := attachment_default_switch(scene):
                initial[0]["ssc.activeState"] = initial[1]
        choice = None
        if (direct and actions and action_partial and not preview_partial and pending == {"State Activated"}
                and not (effect_starts or relay_period or fades or root_hide_times or particle_loop_times
                         or branch or particle_switches)):
            choice = idle_choice(base_scene, scene, events, switch_timelines, motion_starts, source)
        first_node = len(glb.nodes)
        first_animation = len(glb.animations)
        if switch is not None:
            switch["ssc.activeState"] = state
        roots, stats = [], {}
        if source.with_name(source.name.replace(".sc2.dvpl", ".scg.dvpl")).is_file():
            roots, stats, _ = export_visual(source, glb, textures, "semantic", source.stem, scene=scene,
                                            authored_pose=True, image_format="png", require_lod_component=False,
                                            texture_motion=True, skip_missing_base=True,
                                            attachment_skin=not holiday,
                                            attachment_switches=choice.timeline if choice else switch_timelines,
                                            attachment_fades=fades)
            action_partial |= bool(stats.get("unresolved_attachment_switch"))
        retiring = False
        opening = None
        if (not action_partial and len(particle_switches) == len(switch_timelines) == 2
                and not (root_hide_times or particle_loop_times or fades or relay_period)):
            exchange = particle_exchange(scene, particle_switches, effect_starts, motion_starts, stats, glb.nodes, roots)
            if exchange:
                opening = exchange[0]
                stats.setdefault("attachmentParticleBranches", {}).update(exchange)
                particle_switches = []
        for entity, timeline in particle_switches:
            binding = (retiring_branch(entity, timeline, effect_starts, stats, glb.nodes)
                       if len(switch_timelines) == 1 and any(entity is n for n in nested(scene)) else None)
            if binding is None:
                action_partial = True
            else:
                retiring = True
                child, index = binding
                stats.setdefault("attachmentParticleBranches", {})[child] = index
        if path == TESLA:
            effect_starts, motions = tesla_preview(scene, TESLA_PREVIEW_EVENTS[state])
            stats["attachmentSkins"] = [r for r in stats["attachmentSkins"] if r["entity"] in motions]
            if {r["entity"] for r in stats["attachmentSkins"]} != motions.keys():
                raise ValueError(f"Unbound Tesla motion: {state}")
        motion_data = stats
        if motion_starts:
            records = []
            for record in stats.get("attachmentSkins", ()):
                schedule = motion_starts.get(record["sourceEntity"])
                if schedule == [] and path != EMO_BOX:
                    continue
                records.append({**record, "schedule": schedule,
                                "showDuringMotion": path == EMO_BOX and record["entity"] != "Box_base"})
            motion_data = {**stats, "attachmentSkins": records}
        delays = None
        if direct and state is None and action_partial and pending == {""} and not (
                switch or branch or relay_period or root_hide_times or particle_loop_times or switch_timelines or fades):
            from attachment_preview_delay import preview_delay_records

            delays = preview_delay_records(scene, roots, motion_data.get("attachmentSkins", []))
            if delays:
                motion_data = {**motion_data, "attachmentSkins": delays}
        extras = (add_holiday_magic_motion(glb, scene, source, first_node=first_node) if holiday
                  else add_attachment_animation(glb, source, motion_data, initial_clip_pose=path == EMO_BOX))
        action_partial |= bool(motion_data.get("attachment_animation_unbound")
                               or motion_data.get("attachment_unbound_skins"))
        if branch and not action_partial:
            action_partial = not branch.exported(scene, motion_data.get("attachmentSkins", ()),
                                                glb.animations[first_animation:], glb.nodes, roots, extras)
        if choice:
            choice.finish(motion_data, glb.nodes, glb.animations[first_animation:], extras)
        elif direct and actions and action_partial and not preview_partial and pending == {"State Activated"}:
            bind_activation_prefix(base_scene, scene, events, switch_timelines, motion_data,
                                   glb.animations[first_animation:], extras)
        if root_hide_times:
            extras = {**(extras or {}), "wotbAttachmentHideAt": min(root_hide_times)}
        if relay_period is not None:
            if action_partial or not relay_exported(actions, relay_period, motion_data.get("attachmentSkins", ()),
                                                    glb.animations[first_animation:], extras):
                action_partial = True
            else:
                extras = {**extras, "wotbAttachmentRelayPeriod": relay_period}
        if particle_loop_times:
            extras = {**(extras or {}), "wotbAttachmentParticleLoop": particle_loop_times[0]}
        if path == TESLA:
            once = [Path(r["motion"]).name for r in stats["attachmentSkins"] if motions[r["entity"]] == 1]
            extras = {**(extras or {}), "wotbAttachmentOnce": once}
        joint_nodes = {record["sourceEntity"]: record["joints"] for record in stats.get("attachmentSkins", ())}
        mesh_particles, stripes, rates, speed_rates = [], [], [], []
        path_stripes, detached_rates, detached_meshes = [], [], []
        # An unrelated retiring branch is not required to establish a
        # stationary pose. Still demand the independent socket proof below.
        single_clock = direct and not (action_partial or pending or ignored or switch_timelines
                                      or relay_period or particle_loop_times or root_hide_times or fades)
        stationary = single_clock and static_preview(scene, motion_starts)
        detached = direct and switch is None and state is not None and not (
            action_partial or branch or switch_timelines or particle_loop_times or root_hide_times or relay_period or fades)
        sparse = {}
        if (direct and state is not None and motion_starts and not (
                relay_period or particle_loop_times or root_hide_times or fades
                or motion_data.get("attachment_animation_unbound") or motion_data.get("attachment_unbound_skins"))):
            from attachment_sparse_mesh import sparse_joints

            sparse = sparse_joints(glb, roots, motion_data.get("attachmentSkins", ()),
                                   glb.animations[first_animation:], (extras or {}).get("wotbAttachmentMotion"))
        particles, sprites, particle_stats = export_attachment_particles(
            scene, source, glb, root, effect_starts=effect_starts, joint_nodes=joint_nodes,
            motion_starts=motion_starts, live_socket_rates=True, retiring_switch=retiring, opening_branch=opening,
            stationary_preview=stationary, moving_preview=single_clock and not stationary,
            mesh_entries=mesh_particles, allow_legacy_approximation=direct,
            branch_nodes=stats.get("attachmentParticleBranches"), stripe_entries=stripes,
            speed_rate_entries=(speed_rates if (switch is None and state is not None)
                                and not (particle_loop_times or root_hide_times or relay_period) else None),
            detached_rate_entries=detached_rates if detached else None,
            detached_mesh_entries=detached_meshes if detached else None, sparse_mesh_joints=sparse,
            nested_rate_entries=rates, path_stripe_entries=path_stripes,
            rest_sources={id(e): e['id'] for e, _, _ in visit(scene)} if rest_proof else None)
        if opening and not glb.nodes[opening[1]]["extras"].get("ambientParticles"):
            action_partial = True
        drawable = (roots or particles or sprites or mesh_particles or stripes or rates or speed_rates
                    or detached_rates or detached_meshes or path_stripes)
        if not drawable and state is None:
            raise ValueError(f"No drawable geometry or supported particle layers: {particle_stats}")
        if (direct and state not in (None, "garage", "battle", "destroyed")
                and not (drawable or action_partial or particle_stats)):
            # A user event declared only in another switch branch does not
            # create a preview in the current context. Keep failed exports
            # visible through their diagnostics rather than presenting them as
            # an intentionally empty preview.
            continue
        if stats.get("required_tex_fail") and not stats.get("skipped_missing_base"):
            raise ValueError("Missing material textures: " + ", ".join(stats["required_tex_fail"]))
        if particles:
            extras = {**(extras or {}), "ambientParticles": particles}
        if sprites:
            extras = {**(extras or {}), "ambientSprites": sprites}
        if mesh_particles:
            extras = {**(extras or {}), "ambientMeshParticles": mesh_particles}
        if stripes:
            extras = {**(extras or {}), "attachmentStripes": stripes}
        if rates:
            extras = {**(extras or {}), "wotbNestedRates": {"schema": 1, "layers": rates}}
        if detached_meshes:
            extras = {**(extras or {}), "wotbDetachedMeshes": {"schema": 1, "layers": detached_meshes}}
        if detached_rates:
            extras = {**(extras or {}), "wotbDetachedRates": {"schema": 1, "layers": detached_rates}}
        if speed_rates:
            extras = {**(extras or {}), "wotbSpeedRates": {"schema": 1, "layers": speed_rates}}
        if path_stripes:
            extras = {**(extras or {}), "wotbPathStripes": {"schema": 1, "layers": path_stripes}}
        partial = action_partial or any(count for key, count in particle_stats.items() if not key.startswith("rendered"))
        # Export decisions are distinct from runtime execution and draw calls.
        extras = {**(extras or {}), "wotbPreviewSupport": {
            "schema": 1, "source": path, "partial": partial, "actionPartial": action_partial,
            "unboundChannels": motion_data.get("attachment_animation_unbound", 0),
            "particles": dict(sorted(particle_stats.items())),
        }}
        if alarm_proof:
            bind_idle_alarm(alarm_proof, scene, motion_data, glb.nodes, glb.animations[first_animation:], extras)
        if rest_proof:
            if (stats.get("unresolved_attachment_switch") or motion_data.get("attachment_animation_unbound")
                    or motion_data.get("attachment_unbound_skins")):
                raise ValueError("unbound stationary preview")
            schedule = extras.get("wotbAttachmentMotion")
            expected = {m["clip"]: [dict(at=m["at"], repeats=m["repeats"])]
                        for m in (rest_proof["opening"], rest_proof["idle"])}
            if len(expected) != 2 or schedule != expected:
                raise ValueError("invalid stationary preview clips")
            extras["wotbRestPreview"] = rest_proof
            extras["wotbPreviewSupport"]["requiresRestInputs"] = True
        if choice:
            extras["wotbPreviewSupport"]["requiresIdleInput"] = True
        if particle_proof:
            extras["wotbPreviewSupport"]["particleTargetProof"] = particle_proof
        if delays:
            count = sum("wotbPreviewDelay" in clip["extras"] for clip in glb.animations[first_animation:])
            if count:
                extras["wotbPreviewSupport"]["requiresDelayInputs"] = count
        if ignored:
            extras["wotbPreviewSupport"].update(rawPending=sorted(pending), ignoredActions=[ignored])
        variants.append({"scene": len(scenes), "partial": partial,
                         **({"idlePreview": True} if choice else {}),
                         **({"speedPreview": True} if speed_rates else {})})
        scenes.append(glb.preview_scene(roots, extras, first_animation) if len(states) > 1
                      else {**({"nodes": roots} if roots else {}), **({"extras": extras} if extras else {})})
        available_states.append(state)
    if not scenes:
        raise ValueError("No available attachment preview")
    rel = f"parts/{part_id}.glb"
    (out / rel).write_bytes(glb.finish([], "wotb attachment inspection", preview_scenes=scenes))
    asset = {"source": path, "file": rel}
    if path == TESLA or (direct and states[0] is not None):
        asset["states"] = dict(zip(available_states, variants, strict=True))
    elif len(variants) > 1:
        asset["variantScenes"] = [row["scene"] for row in variants]
    if (variants[0]["partial"] if "states" in asset else any(row["partial"] for row in variants)):
        asset["partial"] = True
    return asset


def export_all(root: Path, bridge: dict, out: Path, overlays: list[Path] | None = None) -> dict:
    catalog, rows, looks = load_catalog(root)
    locales = appearance_locales(root, overlays)
    rosters = {nation: ET.fromstring(decoded(root, f"XML/item_defs/vehicles/{nation}/list.xml"))
               for nation in {tank["nation"] for tank in bridge.values()}}
    vehicles = {}
    for tank_id, tank in sorted(bridge.items(), key=lambda item: int(item[0])):
        nation, stem = tank["nation"], tank["stem"]
        roster = rosters[nation].find(stem)
        if roster is None:
            raise ValueError(f"Vehicle bridge tank {tank_id} is absent from the selected client roster")
        vehicles[tank_id] = (nation, stem, roster)

    @cache
    def vehicle_slots(tank_id: str):
        model = scene_path(root, bridge[tank_id])
        return model, collect_slots(scene_at(model))

    @cache
    def registry(path: str):
        entries = {}
        for entry in yaml.safe_load(decoded(root, path)):
            name = entry["Name"]
            if name in entries and entries[name] != entry:
                raise ValueError(f"Ambiguous registry entry {name} in {path}")
            entries[name] = entry
        return entries

    @cache
    def export_part(path: str):
        try:
            return export_attachment_part(root, out, path)
        except (KeyError, OSError, ValueError) as error:
            return {"source": path, "error": str(error)}

    def placements(model: Path, slots: dict, entities: dict, effect_sources: set[str]) -> dict:
        parts = []
        errors = []
        for name, declaration in entities.items():
            # A set can declare different named slots for the same family of vehicles.
            # Only a vehicle's own SC2 supplies its mount and module.
            if name not in slots:
                continue
            item = declaration.get("item") if isinstance(declaration, dict) else None
            if not isinstance(item, str):
                errors.append(f"Unsupported declaration at {name}")
                continue
            if item == "set_empty_dummy":
                continue
            matches = slots[name]
            if len({anchor for anchor, _, _ in matches}) != len(matches):
                errors.append(f"Ambiguous transforms for {name} on the same module")
                continue
            for anchor, config, matrix in matches:
                if not config or matrix is None:
                    errors.append(f"{name}/{item}: Missing authored registry or transform")
                    continue
                base = model.parent.relative_to(root).as_posix()
                registry_path = (declared_path(config) if config.startswith("~res:/")
                                 else posixpath.normpath(posixpath.join(base, config)))
                try:
                    if (PurePosixPath(registry_path).is_absolute()
                            or ".." in PurePosixPath(registry_path).parts
                            or not registry_path.endswith(".yaml")):
                        raise ValueError(f"Unexpected slot registry {registry_path}")
                    part = registry(registry_path)[item]
                    effect_sources.add(part["Path"])
                    asset = export_part(part["Path"])
                except (KeyError, OSError, ValueError) as error:
                    errors.append(f"{name}/{item}: {error}")
                    continue
                if "error" in asset:
                    errors.append(f"{name}/{item}: {asset['error']}")
                    continue
                parts.append({"slot": name, "item": item, "anchor": anchor, "matrix": list(matrix),
                              "hangarOnly": declaration.get("hangarOnly", False), **asset})
        if not parts:
            return {"parts": [], "error": "; ".join(errors) or "No authored placement in vehicle scene"}
        if errors:
            return {"parts": parts, "partial": True, "warnings": errors}
        return {"parts": parts}

    (out / "parts").mkdir()
    items = []
    sources = {}
    for row in catalog["items"]:
        key = row["key"]
        registration = rows[key]
        if "customization" not in registration.findtext("kind").split():
            continue
        sources[key] = effects = {catalog["parts"][part]["Path"] for part in declared_attachment_parts(looks[key])}
        options = {}
        for tank_id, (nation, stem, roster) in vehicles.items():
            if eligible(registration, f"{nation}:{stem}", roster):
                look = appearance_for(looks[key], nation, stem)
                model, slots = vehicle_slots(tank_id)
                options[tank_id] = placements(model, slots, look.get("customEntities", {}), effects)
        items.append({"key": key, "id": row["id"], **appearance_text(registration, {}, locales),
                      "tankIds": list(map(int, options)),
                      "placements": options})
    pairs = [placement for item in items for placement in item["placements"].values()]
    counts = {"items": len(items), "models": len(list((out / "parts").glob("*.glb"))),
              "placements": sum(bool(entry["parts"]) for entry in pairs),
              "unresolved": sum("error" in entry for entry in pairs)}
    order_picker_items(items, rows, catalog["picker"])
    counts["effects"] = AttachmentEffectExport(root, out / "effects").export(sources, catalog["gameVersion"])
    write_json(out / "index.json", {"schema": 1, "gameVersion": catalog["gameVersion"],
                                   "axis": "DAVA_Z_UP", "counts": counts, "items": items,
                                   "picker": catalog["picker"], "effects": "effects/index.json"})
    write_inventory(out)
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game-data", type=Path, default=default_game_data())
    parser.add_argument("--bridge", type=Path, default=Path("data/tank_id_bridge.json"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--localizations", type=Path, action="append", default=[],
                        help="Same-client localization cache directory, first fallback wins")
    args = parser.parse_args()
    if args.out.exists():
        parser.error(f"Output already exists: {args.out}")
    bridge = json.loads(args.bridge.read_bytes())
    with atomic_output_dir(args.out) as staging:
        counts = export_all(args.game_data.resolve(), bridge, staging, args.localizations)
    print(json.dumps(counts))


if __name__ == "__main__":
    main()
