#!/usr/bin/env python3
"""Export the client camouflage catalog and selected, offline inspection samples."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import struct
import tempfile
import xml.etree.ElementTree as ET

from PIL import Image
import yaml

from export_tank_glb import (
    Glb, MaterialLib, TexStore, compose_static, decode_dvpl, default_game_data,
    entity_components, export_visual, is_pose_node, nested, read_sc2,
)


REGISTRATION = "XML/item_defs/vehicles/common/camouflages.xml"
LOOKS = "camouflages.yaml"
PARTS = "3d/Customization.yaml"
PICKER_SORT = "camoSort_configuration.yaml"
TILES = "3d/Tanks/Camouflages"
TILE_FIELD = re.compile(r"(?:texture|colorMap|normalMap|rmMap)(?:Gun|Turret|Mask)?")


def decoded(root: Path, rel: str) -> bytes:
    return decode_dvpl(root.joinpath(*PurePosixPath(rel + ".dvpl").parts).read_bytes())


def appearance_locales(root: Path, overlays: list[Path] | None = None) -> dict:
    """Display dictionaries from the client's language files and explicit same-client caches."""
    locales = {}
    for lang in ("zh-Hans", "en", "ru"):
        table = yaml.safe_load(decoded(root, f"Strings/{lang}.yaml"))
        for directory in overlays or ():
            path = directory / f"{lang}.yaml"
            if path.is_file():
                extra = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
                if not isinstance(extra, dict):
                    raise ValueError(f"Invalid client localization table: {path}")
                for key, value in extra.items():
                    if isinstance(value, str) and value:
                        table.setdefault(key, value)
        locales[lang] = table
    return locales


def appearance_text(row: ET.Element, look: dict, locales: dict) -> dict:
    # Inventory uses CamouflageItem.name (XML userString). The two YAML
    # strings name the equipped vehicle and are kept as separate fields.
    keys = {"name": row.findtext("userString"), "description": row.findtext("description"),
            "vehicle": look.get("userString"), "shortVehicle": look.get("shortUserString")}
    return {"localizationKeys": keys,
            "names": {lang: {field: table[key] for field, key in keys.items()
                             if isinstance(table.get(key), str) and table[key]}
                      for lang, table in locales.items()}}


def appearance_picker(root: Path, registration: ET.Element) -> dict:
    groups = registration.find("groups")
    if groups is None:
        raise ValueError("Missing camouflage picker groups")
    return {"ordering": ["rarity-desc", "id-asc"],
            "groups": {group.tag: {"rarity": int(group.findtext("rarity")),
                                  "nameKey": group.findtext("userString")}
                       for group in groups},
            "sortingParams": yaml.safe_load(decoded(root, PICKER_SORT))["sortingParams"]}


def order_picker_items(items: list[dict], rows: dict, picker: dict) -> None:
    # Inventory's GetCamouflages sorts groups by rarity and emits each
    # account-filtered group in storage's ascending camouflage ID order.
    for item in items:
        item["group"] = rows[item["key"]].findtext("group")
    items.sort(key=lambda item: (-picker["groups"][item["group"]]["rarity"], item["id"]))


def scene_at(path: Path) -> dict:
    return read_sc2(decode_dvpl(path.read_bytes()))


def write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def xml_fields(node: ET.Element):
    if len(node):
        return [{child.tag: xml_fields(child)} for child in node]
    return (node.text or "").strip()


def tile_refs(fields: dict, prefix: tuple[str, ...] = ()):
    for field, value in fields.items():
        path = (*prefix, field)
        if isinstance(value, dict):
            yield from tile_refs(value, path)
        elif TILE_FIELD.fullmatch(field) and isinstance(value, str):
            yield path, value


def load_catalog(root: Path) -> tuple[dict, dict[str, ET.Element], dict]:
    registration = ET.fromstring(decoded(root, REGISTRATION))
    definitions = registration.find("camouflages")
    if definitions is None:
        raise ValueError("Missing camouflage registration")
    rows = {row.tag: row for row in definitions}
    looks = yaml.safe_load(decoded(root, LOOKS))
    part_rows = yaml.safe_load(decoded(root, PARTS))
    ids = {key: int(row.findtext("id")) for key, row in rows.items()}
    if len(rows) != len(definitions) or len(set(ids.values())) != len(rows):
        raise ValueError("Duplicate camouflage key or ID")
    if extras := looks.keys() - rows.keys():
        raise ValueError(f"Unregistered appearance keys: {sorted(extras)}")
    parts = {}
    for part in part_rows:
        name = part["Name"]
        if name in parts and parts[name] != part:
            raise ValueError(f"Conflicting customization rows: {name}")
        parts[name] = part
    tiles = TexStore(root / TILES, 0)
    references = sorted({ref for look in looks.values() for _, ref in tile_refs(look)})
    tile_files = {}
    for ref in references:
        path = tiles.resolve(ref)
        for suffix in (".dx11.dds.dvpl", ".dds.dvpl", ".dx11.pvr.dvpl"):
            source = Path(str(path) + suffix)
            if source.is_file():
                tile_files[ref] = source.relative_to(root).as_posix()
                break

    unresolved = []
    for key, look in looks.items():
        for slot, entity in look.get("customEntities", {}).items():
            item = entity.get("item") if isinstance(entity, dict) else None
            if item not in parts:
                unresolved.append({"key": key, "slot": slot, "item": item, "declaration": entity})
    catalog = {
        "gameVersion": decoded(root, "version.txt").decode().strip(),
        "sourceSha256": {rel: hashlib.sha256((root / (rel + ".dvpl")).read_bytes()).hexdigest()
                         for rel in (REGISTRATION, LOOKS, PARTS, PICKER_SORT)},
        "groups": xml_fields(registration.find("groups")),
        "picker": appearance_picker(root, registration),
        "invisibility": xml_fields(registration.find("invisibility")),
        "items": [{"key": key, "id": ids[key], "registration": xml_fields(row),
                   "appearance": looks.get(key)}
                  for key, row in sorted(rows.items(), key=lambda item: ids[item[0]])],
        "parts": parts,
        "tiles": tile_files,
        "unresolved": {"appearanceKeys": sorted(rows.keys() - looks.keys()),
                       "tiles": sorted(set(references) - tile_files.keys()),
                       "attachments": unresolved},
    }
    return catalog, rows, looks


def eligible(row: ET.Element, vehicle: str, roster: ET.Element) -> bool:
    """Evaluate the explicit rule shapes observed on 11.22 terrain camouflages."""
    nation = vehicle.split(":", 1)[0]
    tag_entries = roster.findall("tags")
    tags = set((tag_entries[-1].text or "").split()) if tag_entries else set()

    def matches(rule: ET.Element) -> bool:
        if len(rule) != 1:
            raise ValueError(f"Unsupported combined filter: {ET.tostring(rule, encoding='unicode')}")
        child = rule[0]
        if child.tag == "nations":
            return nation in (child.text or "").split()
        if child.tag == "vehicle":
            if len(child) == 1 and child[0].tag == "name":
                return vehicle == child[0].text.strip()
            if len(child) == 1 and child[0].tag == "tags" and len(child[0].text.split()) == 1:
                return child[0].text.strip() in tags
            if [part.tag for part in child] == ["minLevel", "maxLevel"]:
                return int(child[0].text) <= int(roster.findtext("level")) <= int(child[1].text)
        raise ValueError(f"Unsupported filter: {ET.tostring(rule, encoding='unicode')}")

    rule = row.find("vehicleFilter")
    if rule is None or {part.tag for part in rule} - {"include", "exclude"}:
        raise ValueError(f"Unsupported vehicle filter for {row.tag}")
    includes = [matches(part) for part in rule.findall("include")]
    excludes = [matches(part) for part in rule.findall("exclude")]
    return (not includes or any(includes)) and not any(excludes)


def appearance_for(look: dict, nation: str, stem: str) -> dict:
    nation_fields = look.get("override", {}).get(nation, {})
    vehicle_fields = nation_fields.get("override", {}).get(stem, {})
    # Each layer is a set of explicitly declared fields. Preserve nested objects intact.
    return {key: value for layer in (look, nation_fields, vehicle_fields)
            for key, value in layer.items() if key != "override"}


def visit(scene: dict, parent_transform=None):
    for node in nested(scene):
        components = entity_components(node)
        transform = compose_static(parent_transform, components.get("TransformComponent"))
        yield node, components, transform
        yield from visit(node, transform)


def scenario_states(scene: dict, preset: str, installed: set[str]) -> dict:
    """Follow the client's Added event and supported state-switch branches."""
    scripts = {}
    components = scene.get("#sceneComponents") or {}
    for component in components.values():
        if isinstance(component, dict):
            scripts.update(component.get("ssc.scripts") or {})
    states = {}
    for node, components, _ in visit(scene):
        switch = components.get("StateSwitcherComponent")
        scenario = components.get("ScenarioComponent")
        if not switch or not scenario:
            continue
        name = node["name"]
        script = scripts[scenario["scenario.scriptId"]]["nodes"]

        def connection(entry: dict, pin_in: str, pin_out: str | None = None) -> dict:
            links = [link for link in entry["connections"].values()
                     if link["pinIn"] == pin_in and (pin_out is None or link["pinOut"] == pin_out)]
            if len(links) != 1:
                raise ValueError(f"Ambiguous {pin_in} connection in {name}")
            return script[links[0]["target"]]

        def function(entry: dict) -> str | None:
            signature = entry["node"]
            return signature.get("scenarioFunctionNode.functionName")

        def default(entry: dict, pin: str):
            return entry["node"]["defaults"][pin]["any.value"]

        added = [entry for entry in script.values() if entry["type"] == "ScenarioEventNode"
                 and entry["node"].get("ScenarioEventNode.eventName") == "Added"]
        if len(added) != 1:
            raise ValueError(f"Unsupported state script: {name}")
        action = connection(added[0], "event", "exec")
        if any(function(entry) not in (None, "FindChildByName", "Compare", "ActivateState",
                                       "GetAppliedSkinMaterialConfigName", "GetPlayerTankComponent")
               for entry in script.values()):
            raise ValueError(f"Unsupported state script functions: {name}")
        visited = set()
        while action["type"] == "ScenarioBranchNode":
            if id(action) in visited:
                raise ValueError(f"Cyclic state script: {name}")
            visited.add(id(action))
            condition = connection(action, "condition", "result")
            if function(condition) == "FindChildByName":
                active = default(condition, "name") in installed
            elif (function(condition) == "Compare" and
                  function(connection(condition, "1", "result")) == "GetAppliedSkinMaterialConfigName"):
                active = preset == default(condition, "2")
            else:
                raise ValueError(f"Unsupported state condition: {name}")
            action = connection(action, "true" if active else "false", "exec")
        target = connection(action, "entity")
        is_target = (function(target) == "FindChildByName" and default(target, "name") == name
                     or target["node"].get("scenarioSceneInfoNode.infoKind") == "GetCurrentEntity")
        if function(action) != "ActivateState" or not is_target:
            raise ValueError(f"Unsupported state target: {name}")
        value = default(action, "state")
        switch["ssc.activeState"] = value
        states[name] = value
    return states


def declared_path(path: str) -> str:
    if not path.startswith("~res:/"):
        raise ValueError(f"Expected a client resource URI: {path}")
    return path.removeprefix("~res:/")


def slot_records(node: dict, transform):
    """Yield every authored mount slot on one entity.

    DAVA scenes keep slots in two component shapes: NewSlotComponent stores a
    ``slots`` map, while SlotComponent stores one ``sc.slotName`` plus its
    ``sc.attachment*`` local transform. Iterate the raw component list because
    ``entity_components`` collapses same-typename components (a node can carry
    several SlotComponent instances).
    """
    for component in (node.get("components") or {}).values():
        if not isinstance(component, dict):
            continue
        slots = component.get("slots")
        if isinstance(slots, dict):
            for slot in slots.values():
                if isinstance(slot, dict) and isinstance(slot.get("name"), str):
                    yield slot["name"], slot, transform
            continue
        name = component.get("sc.slotName")
        if not isinstance(name, str) or not name:
            continue
        yield name, {
            "name": name,
            "template": component.get("sc.template") or None,
            "transform": {
                "position": component.get("sc.attachmentTranslation") or [0.0, 0.0, 0.0],
                "quaternion": component.get("sc.attachmentRotation") or [0.0, 0.0, 0.0, 1.0],
                "scale": component.get("sc.attachmentScale") or [1.0, 1.0, 1.0],
            },
        }, transform


def pose_anchors(scene: dict, inherited: str | None = None):
    for node in nested(scene):
        name = node.get("name") or ""
        anchor = name if is_pose_node(name) else inherited
        yield id(node), anchor
        yield from pose_anchors(node, anchor)


def flatten_entities(entities: dict):
    """Yield ``(slot, spec)`` pairs, descending quality wrappers such as ``Low``."""
    for name, spec in entities.items():
        if not isinstance(spec, dict):
            yield name, spec
        elif "item" in spec or "hangarOnly" in spec:
            yield name, spec
        else:
            yield from flatten_entities(spec)


def resolve_slot_candidates(slots: dict, name: str):
    """Find every physical mount for one logical customEntities slot.

    Exact names first. Some authored scenes expose only the ``_mask`` mount
    (or omit the suffix) and several configurations repeat a slot on every
    turret/gun-mask node; mount the item on each candidate so the active
    configuration picks its own copy. Old-style SlotComponent ``sc.template``
    is the last exact-name fallback.
    """
    exact = slots.get(name)
    if exact:
        return exact
    alternates = [name + "_mask"] if not name.endswith("_mask") else [name[:-5]]
    for alternate in alternates:
        if slots.get(alternate):
            return slots[alternate]
    return [row for rows in slots.values() for row in rows
            if row[0].get("template") == name]


def stable_source_entities(result: dict) -> dict:
    """Serialize deterministic entity keys in the diagnostic model.json.

    ``sourceEntity`` correlates skin records with motion schedules inside one
    export run; it is a Python object id and changes between runs. Replace it
    with the record's position so a re-export is byte-identical.
    """
    body = result.get("body")
    skins = body.get("attachmentSkins") if isinstance(body, dict) else None
    for index, record in enumerate(skins or ()):
        record["sourceEntity"] = index
    return result


def export_preset(root: Path, out: Path, model: Path, scene: dict, look: dict,
                  parts: dict) -> dict:
    from copy import deepcopy

    from attachment_preview_actions import (PREVIEW_EVENTS, apply_attachment_preview,
                                            attachment_actions, preview_events, preview_states,
                                            unmapped_action_targets)
    from export_attachment_motion import add_attachment_animation
    from export_attachment_particles import export_attachment_particles

    preset = look["preset"]
    if not any(cfg.get("configName") == preset for node in scene["#dataNodes"]
               for key, cfg in node.items() if key.startswith("configArchive_")):
        raise ValueError(f"No material preset {preset} in {model.name}")
    entities = dict(flatten_entities(look.get("customEntities", {})))
    anchors = dict(pose_anchors(scene))
    slots: dict[str, list] = {}
    for node, _components, transform in visit(scene):
        for name, slot, base_transform in slot_records(node, transform):
            slots.setdefault(name, []).append((slot, base_transform, anchors[id(node)]))

    # Resolve the authored mounts once. Every preview state re-runs the tank
    # scene and each mounted part's own ActionComponent groups, so a legendary
    # skin's propeller/antenna/particles follow the same state as an attachment.
    plan, shared, shared_partial = [], [], False
    for name, spec in entities.items():
        if spec.get("hangarOnly"):
            continue
        item = spec.get("item")
        if not isinstance(item, str):
            raise ValueError(f"Unsupported attachment declaration at slot {name}")
        targets = resolve_slot_candidates(slots, name)
        if not targets:
            shared.append({"slot": name, "item": item, "skipped": "no matching mount slot"})
            continue
        if item == "set_empty_dummy":
            shared.append({"slot": name, "item": item})
            continue
        if item not in parts:
            shared.append({"slot": name, "item": item, "skipped": "unregistered customization item"})
            continue
        path = root / (declared_path(parts[item]["Path"]) + ".dvpl")
        companion = path.with_name(path.name.replace(".sc2.dvpl", ".scg.dvpl"))
        if not path.is_file():
            shared.append({"slot": name, "item": item, "skipped": "missing scene"})
            shared_partial = True
            continue
        plan.append({"slot": name, "item": item, "path": path, "companion": companion.is_file(),
                     "targets": targets, "scene": scene_at(path)})

    states = preview_states(scene, *(entry["scene"] for entry in plan))
    variants = states or (None,)
    glb = Glb(share_payloads=True)
    textures = {path: TexStore(path.parent, 0) for path in {model, *(entry['path'] for entry in plan)}}

    def build(state: str | None, installed_seed: set[str] | None = None):
        first_animation = len(glb.animations)
        attachment_roots: list[int] = []
        required_textures: list[str] = []
        attachments = list(shared)
        partial = shared_partial
        installed: set[str] = set()
        extras: dict = {}
        state_error = None
        used_animations: set[str] = set()
        known_events = {""}.union(*PREVIEW_EVENTS.values())

        def evaluate(scene_obj, state_name):
            """Replay one state's action groups on one scene (tank body or a part)."""
            actions, pending = attachment_actions(scene_obj, report_unsupported=True)
            events = preview_events(state_name, actions) if state_name is not None else ()
            fallback = unmapped_action_targets(actions)
            extra = bool(pending.intersection(("", *events)) or pending.difference(known_events) or fallback)
            starts, motion_starts = None, None
            hide_times, loop_times, switch_timelines = [], [], {}
            if state_name is not None:
                starts, action_partial = apply_attachment_preview(
                    scene_obj, actions, events, motion_starts=(motion_starts := {}),
                    root_hide_times=hide_times, particle_loop_times=loop_times,
                    switch_timelines=switch_timelines)
                extra |= action_partial
                for node, components, _ in visit(scene_obj):
                    timeline = switch_timelines.get(id(components.get("StateSwitcherComponent")))
                    if timeline and any(index < 0 for _, index in timeline):
                        extra |= any("ParticleEffectComponent" in child for _, child, _ in visit(node))
                # Events outside PREVIEW_EVENTS (OnStartCustomEffects, LoopEvent,
                # ...) have no state mapping. Keep the previous always-on result
                # and flag the state instead of silently dropping the effect.
                for target in fallback:
                    motion_starts.pop(target, None)
                    if target in starts:
                        starts[target] = 0.0
            return starts, motion_starts, hide_times, loop_times, switch_timelines, extra

        def collect_effects(source, source_scene, transform=None, anchor=None, *, track_pose=False,
                            effect_starts=None, model_stats=None):
            nonlocal partial
            model_stats = model_stats or {}
            joints = {record["sourceEntity"]: record["joints"]
                      for record in model_stats.get("attachmentSkins", ())}
            meshes, stripes = [], []
            particles, sprites, diagnostics = export_attachment_particles(
                source_scene, source, glb, root, initial_transform=transform, track_pose=track_pose,
                effect_starts=effect_starts, joint_nodes=joints, mesh_entries=meshes,
                branch_nodes=model_stats.get("attachmentParticleBranches"), stripe_entries=stripes)
            by_anchor = {}
            for key, entries in (("ambientParticles", particles), ("ambientSprites", sprites),
                                 ("ambientMeshParticles", meshes), ("attachmentStripes", stripes)):
                for entry in entries:
                    name = entry.pop("poseAnchor", anchor)
                    by_anchor.setdefault(name, {}).setdefault(key, []).append(entry)
            for name, effects in by_anchor.items():
                node = glb.node("Native cosmetic effects")
                glb.nodes[node]["extras"] = {**effects, "wotb": {"poseAnchor": name}}
                attachment_roots.append(node)
            partial |= any(count for key, count in diagnostics.items() if not key.startswith("rendered"))
            return diagnostics

        def add_motion(source, stats, motion_starts):
            nonlocal partial
            records = []
            for record in stats.get("attachmentSkins", ()):
                schedule = (motion_starts.get(record["sourceEntity"])
                            if motion_starts is not None else None)
                if schedule == []:
                    # A state that never starts this motion keeps the authored
                    # rest pose; the clip is only needed in states that play it.
                    continue
                records.append({**record, "schedule": schedule})
            before = len(glb.animations)
            try:
                motion = add_attachment_animation(glb, source,
                                                  {**stats, "attachmentSkins": records})
            except (KeyError, ValueError, OSError) as error:
                stats["animationError"] = str(error)
                motion = None
            # The runtime matches `wotbAttachmentMotion` by clip name. The body
            # and a mounted part can reference DVAFs with the same file stem.
            for index in range(before, len(glb.animations)):
                old = glb.animations[index]["name"]
                name, suffix = old, 2
                while name in used_animations:
                    name = f"{old}-{suffix}"
                    suffix += 1
                if name != old:
                    glb.animations[index]["name"] = name
                    if motion and old in motion.get("wotbAttachmentMotion", {}):
                        motion["wotbAttachmentMotion"][name] = motion["wotbAttachmentMotion"].pop(old)
                used_animations.add(name)
            partial |= bool(stats.get("animationError") or stats.get("attachment_animation_unbound"))
            if motion:
                if "wotbAttachmentMotion" in motion:
                    extras.setdefault("wotbAttachmentMotion", {}).update(motion["wotbAttachmentMotion"])
                if "wotbAttachmentDuration" in motion:
                    extras["wotbAttachmentDuration"] = max(
                        extras.get("wotbAttachmentDuration", 0.0), motion["wotbAttachmentDuration"])

        # Mounted part scenes first: their exported items feed the material
        # preset state script below, exactly like the single-state export did.
        for entry in plan:
            part_scene = deepcopy(entry["scene"])
            starts, motion_starts, hide_times, loop_times, switch_timelines, part_partial = evaluate(part_scene, state)
            partial |= part_partial or bool(loop_times)
            exported = 0
            for slot, base_transform, anchor in entry["targets"]:
                first_part_root = len(attachment_roots)
                slot_trs = slot["transform"]
                transform = compose_static(base_transform, {"tc.localTranslation": slot_trs["position"],
                                                            "tc.localRotation": slot_trs["quaternion"],
                                                            "tc.localScale": slot_trs["scale"]})
                roots, stats = [], {"meshes": 0, "tex_fail": []}
                if entry["companion"]:
                    roots, stats, _ = export_visual(
                        entry["path"], glb, textures[entry["path"]], "semantic",
                        entry["path"].name, scene=part_scene, authored_pose=True,
                        initial_transform=transform, image_format="png", require_lod_component=False,
                        texture_motion=True, attachment_skin=True, skip_missing_base=True,
                        attachment_switches=switch_timelines)
                partial |= bool(stats.get("unresolved_attachment_switch")
                                or (switch_timelines and not entry["companion"]))
                effects = collect_effects(entry["path"], part_scene, transform, anchor,
                                          effect_starts=starts, model_stats=stats)
                if not roots and not any(count for key, count in effects.items() if key.startswith("rendered")):
                    continue
                add_motion(entry["path"], stats, motion_starts)
                if anchor is not None:
                    for index in roots:
                        glb.nodes[index].setdefault("extras", {}).setdefault("wotb", {})["poseAnchor"] = anchor
                attachment_roots.extend(roots)
                if hide_times:
                    group = glb.node(entry["item"], children=attachment_roots[first_part_root:])
                    glb.nodes[group]["extras"] = {"wotbAttachmentVisibility": [[0, True], [min(hide_times), False]]}
                    attachment_roots[first_part_root:] = [group]
                installed.add(entry["item"])
                exported += 1
                # Part scenes follow the attachment contract: a material whose
                # albedo is absent ships no batch, and only then are its
                # missing slots tolerated as diagnostics instead of failing
                # the whole preset.
                if not stats.get("skipped_missing_base"):
                    required_textures.extend(stats.get("required_tex_fail", []))
                attachments.append({"slot": entry["slot"], "item": entry["item"],
                                    "source": entry["path"].relative_to(root).as_posix(),
                                    "transform": slot_trs, "anchor": anchor, "meshes": stats["meshes"],
                                    "textureDiagnostics": stats["tex_fail"], "particleDiagnostics": effects,
                                    **({"animationError": stats["animationError"]}
                                       if "animationError" in stats else {})})
            if not exported:
                attachments.append({"slot": entry["slot"], "item": entry["item"],
                                    "source": entry["path"].relative_to(root).as_posix(),
                                    "skipped": "no drawable geometry or supported particle layers"})

        if installed_seed is not None:
            # Keep the material-preset branch identical across state variants;
            # installation is a property of the build, not of one preview state.
            installed = set(installed_seed)
        variant_scene = deepcopy(scene)
        material_states = {}
        try:
            material_states = scenario_states(variant_scene, preset, installed)
        except ValueError as exc:
            # The static body/attachments are still valid; record the unsupported
            # state script instead of withholding the whole preset.
            state_error = str(exc)
        starts, motion_starts, hide_times, loop_times, switch_timelines, main_partial = evaluate(
            variant_scene, state)
        partial |= main_partial
        first_body_node = len(glb.nodes)
        roots, stats, _ = export_visual(model, glb, textures[model], "semantic",
                                        model.name.removesuffix(".sc2.dvpl"), scene=variant_scene,
                                        preset=preset, authored_pose=True, image_format="png",
                                        texture_motion=True, attachment_skin=True,
                                        attachment_switches=switch_timelines)
        partial |= bool(stats.get("unresolved_attachment_switch"))
        if not roots:
            raise ValueError(f"No drawable geometry in {model.name}")
        required_textures.extend(stats.get("required_tex_fail", []))
        if required_textures:
            raise ValueError(f"Incomplete material textures for {model.name} preset {preset}: "
                             + ", ".join(sorted(set(required_textures))))
        if states:
            for node in glb.nodes[first_body_node:]:
                name = node.get("name", "")
                if re.fullmatch(r"(?:turret_\d+|gun_\d+(?:_mask)?)", name):
                    node.setdefault("extras", {}).setdefault("wotb", {})["poseAnchor"] = name
        add_motion(model, stats, motion_starts)
        stats["particles"] = collect_effects(model, variant_scene, track_pose=True,
                                             effect_starts=starts, model_stats=stats)
        if hide_times:
            extras["wotbAttachmentHideAt"] = min(hide_times)
        if loop_times:
            extras["wotbAttachmentParticleLoop"] = loop_times[0]
        standalone = glb.node("DAVA Z-up to glTF Y-up", children=roots + attachment_roots)
        glb.nodes[standalone]["rotation"] = [-2 ** -0.5, 0, 0, 2 ** -0.5]
        scene_extras = dict(extras)
        if partial:
            scene_extras["wotbCosmeticsPartial"] = True
        exported_scene = (glb.preview_scene([standalone], scene_extras, first_animation) if states
                          else {"nodes": [standalone], **({"extras": scene_extras} if scene_extras else {})})
        return exported_scene, {"preset": preset, "states": material_states, "stateError": state_error,
                         "attachments": attachments, "body": stats, "model": "model.glb",
                         "pose": "authored", "partial": partial}, installed

    preview = {}
    scenes = []
    metas = []
    installed_seed: set[str] | None = None
    for state in variants:
        exported_scene, meta, installed = build(state, installed_seed)
        if installed_seed is None:
            installed_seed = installed
        metas.append(meta)
        if states:
            preview[state] = {"scene": len(scenes), "partial": meta["partial"]}
        scenes.append(exported_scene)
    (out / "model.glb").write_bytes(glb.finish([], "wotb camouflage inspection", preview_scenes=scenes))
    result = {**metas[0], "partial": any(meta["partial"] for meta in metas)}
    if preview:
        result["previewStates"] = preview
    return stable_source_entities(result)


def save_texture(store: TexStore, reference: str, path: Path) -> dict:
    array, format_name, source = store.load(reference)
    if array is None:
        raise ValueError(f"Cannot decode {reference}: {format_name}")
    Image.fromarray(array).save(path)
    return {"file": path.name, "reference": reference, "decoder": format_name,
            "source": source, "size": [array.shape[1], array.shape[0]]}


def pvr3_mask_channel(pixel_format: int) -> str | None:
    """DAVA PVR3 camouflage-mask layout -> decoded RGBA channel.

    ``0x80000006C`` decodes as RGB with the mask replicated in R=G=B (alpha is
    opaque); ``0x800000061`` decodes as alpha-only (RGB is white and the mask
    lives in A). Reading R for an alpha-only texture yields a constant 255
    mask, which paints wheels/tracks and covers the whole tank. Unknown
    layouts return None so callers fail closed instead of guessing a channel.
    """
    if pixel_format == 0x80000006C:
        return "R"
    if pixel_format == 0x800000061:
        return "A"
    return None


def export_projection(root: Path, out: Path, model: Path, scene: dict, look: dict) -> dict:
    tiles, vehicle = TexStore(root / TILES, 0), TexStore(model.parent, 0)
    patterns = []
    for index, (field, ref) in enumerate(tile_refs(look)):
        record = save_texture(tiles, ref, out / f"pattern-{index:02d}-{field[-1]}.png")
        patterns.append({"field": list(field), **record})
    if not patterns:
        raise ValueError("No projection textures declared")
    materials = MaterialLib(scene)
    masks = {}
    base_colors = {}
    for mid in materials.by_id:
        material = materials.resolve(mid)
        channels = material.get("textures", {})
        for slot in ("decalmask", "maskMap"):
            if ref := channels.get(slot):
                if (slot, ref) not in masks:
                    filename = out / f"mask-{len(masks):02d}-{slot}.png"
                    saved = save_texture(vehicle, ref, filename)
                    channel = "R" if slot == "maskMap" else "A"
                    if saved["decoder"] == "PVR3" and slot == "decalmask":
                        reference = vehicle.resolve(ref)
                        pvr = decode_dvpl(Path(str(reference) + ".dx11.pvr.dvpl").read_bytes())
                        pixel_format = struct.unpack_from("<Q", pvr, 8)[0]
                        channel = pvr3_mask_channel(pixel_format)
                        if channel is None:
                            raise ValueError(
                                f"Unknown PVR3 camouflage-mask layout 0x{pixel_format:x} for {ref}")
                    masks[slot, ref] = {"slot": slot, "pngChannel": channel, **saved}
                names = masks[slot, ref].setdefault("materials", [])
                if material["materialName"] not in names:
                    names.append(material["materialName"])
                base_slot = "baseColorMap" if slot == "maskMap" else "albedo"
                base = channels.get(base_slot)
                if base and base not in base_colors:
                    filename = out / f"base-{len(base_colors):02d}-{base_slot}.png"
                    base_colors[base] = {"slot": base_slot, **save_texture(vehicle, base, filename)}
    if not masks:
        raise ValueError(f"No camouflage mask declaration in {model.name}")
    return {"patterns": patterns, "masks": list(masks.values()),
            "baseColors": list(base_colors.values())}


def sample(root: Path, out: Path, key: str, tank_id: str, tank: dict, catalog: dict,
           row: ET.Element, look: dict, locales: dict) -> dict:
    nation, stem = tank["nation"], tank["stem"]
    identity = f"{nation}:{stem}"
    roster = ET.fromstring(decoded(root, f"XML/item_defs/vehicles/{nation}/list.xml")).find(stem)
    if roster is None or not eligible(row, identity, roster):
        raise ValueError(f"{key} is ineligible for {identity}")
    appearance = appearance_for(look, nation, stem)
    params = decoded(root, f"3d/Tanks/Parameters/{nation}/{stem}.yaml").decode()
    path = re.search(r'^\s*blitzModelPath:\s*"([^"]+)"\s*$', params, re.MULTILINE)
    if path is None:
        raise ValueError(f"No explicit model path for {identity}")
    model = root / ("3d/" + path[1] + ".dvpl")
    scene = scene_at(model)
    directory = out / key
    directory.mkdir()
    names = {"camouflage": row.findtext("userString"),
             "vehicle": appearance.get("userString"),
             "shortVehicle": appearance.get("shortUserString")}
    item = {"key": key, "tankId": int(tank_id), "vehicle": identity,
            "id": int(row.findtext("id")), "group": row.findtext("group"),
            "kind": row.findtext("kind").split(), "localizationKeys": names,
            "names": {lang: {k: table.get(v) for k, v in names.items() if v}
                      for lang, table in locales.items()},
            "filter": xml_fields(row.find("vehicleFilter")), "resolvedAppearance": appearance,
            "sourceModel": model.relative_to(root).as_posix()}
    if icon := appearance.get("iconBig"):
        source = str(PurePosixPath(declared_path(icon)).with_suffix("")) + "@2x.packed.webp"
        raw = decoded(root, source)
        if raw[:4] != b"RIFF" or raw[8:12] != b"WEBP":
            raise ValueError(f"Invalid packed cover: {source}")
        (directory / "client-cover.webp").write_bytes(raw)
        item["cover"] = "client-cover.webp"
    if "preset" in appearance:
        item["preview"] = export_preset(root, directory, model, scene, appearance, catalog["parts"])
    else:
        item["projection"] = export_projection(root, directory, model, scene, appearance)
        vehicle_xml = f"XML/item_defs/vehicles/{nation}/{stem}.xml"
        vehicle_data = ET.fromstring(decoded(root, vehicle_xml))
        item["projection"]["sourceVehicleXml"] = vehicle_xml + ".dvpl"
        item["projection"]["vehicleTiling"] = [
            {"owner": node.tag, "values": [float(value) for value in node.findtext("camouflage/tiling").split()]}
            for node in vehicle_data.iter() if node.findtext("camouflage/tiling") is not None
        ]
    write_json(directory / "sample.json", item)
    return item


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--game-data", type=Path, default=default_game_data(),
                        help="Exact client Data root, including the intended patch if applicable")
    parser.add_argument("--bridge", type=Path, default=Path("data/tank_id_bridge.json"))
    parser.add_argument("--out", type=Path, required=True, help="New output directory")
    parser.add_argument("--localizations", type=Path, action="append", default=[],
                        help="Same-client localization cache directory, first fallback wins")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--sample", nargs=2, metavar=("KEY", "TANK_ID"), action="append", default=[])
    selection.add_argument("--all", action="store_true", help="Export all registered camouflage assets")
    selection.add_argument("--runtime-from", type=Path, metavar="FULL_EXPORT",
                           help="Export viewer assets from a verified full export")
    selection.add_argument("--refresh-from", type=Path, metavar="VIEWER_PACK",
                           help="Refresh camouflage and attachment picker indexes using an existing asset pack")
    parser.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 1),
                        help="Parallel static model workers with --all")
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    if args.out.exists():
        parser.error(f"Output already exists: {args.out}")
    if args.sample and len({key for key, _ in args.sample}) != len(args.sample):
        parser.error("Use each camouflage key once per output directory")
    if args.runtime_from:
        from export_tank_camouflage_media import export_runtime

        args.out.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=f".{args.out.name}-", dir=args.out.parent) as temporary:
            staging = Path(temporary) / "output"
            staging.mkdir()
            counts = export_runtime(args.runtime_from, staging)
            staging.rename(args.out)
        print(json.dumps(counts, ensure_ascii=False), flush=True)
        return
    if args.refresh_from:
        from export_tank_camouflage_media import refresh_picker_catalogs

        args.out.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=f".{args.out.name}-", dir=args.out.parent) as temporary:
            staging = Path(temporary) / "output"
            staging.mkdir()
            counts = refresh_picker_catalogs(args.game_data, args.refresh_from, staging, args.localizations)
            staging.rename(args.out)
        print(json.dumps(counts, ensure_ascii=False), flush=True)
        return
    catalog, rows, looks = load_catalog(args.game_data)
    bridge = json.loads(args.bridge.read_text(encoding="utf-8"))
    locales = appearance_locales(args.game_data, args.localizations) if args.sample or args.all else {}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f".{args.out.name}-", dir=args.out.parent) as temporary:
        staging = Path(temporary) / "output"
        staging.mkdir()
        write_json(staging / "catalog.json", catalog)
        if args.all:
            from export_tank_camouflage_pack import export_all

            counts = export_all(args.game_data, staging, catalog, rows, looks, bridge, locales, args.jobs)
            staging.rename(args.out)
            print(json.dumps(counts, ensure_ascii=False), flush=True)
            return
        index = []
        for key, tank_id in args.sample:
            item = sample(args.game_data, staging, key, tank_id, bridge[tank_id],
                          catalog, rows[key], looks[key], locales)
            index.append({"key": key, "id": item["id"], "tankId": item["tankId"],
                          "manifest": f"{key}/sample.json"})
        write_json(staging / "index.json", {"gameVersion": catalog["gameVersion"], "samples": index})
        staging.rename(args.out)


if __name__ == "__main__":
    main()
