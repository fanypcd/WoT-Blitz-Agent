#!/usr/bin/env python3
"""Export replay gun recoil and shot particles from installed Blitz resources."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

import yaml

TOOLS_DIR = Path(__file__).resolve().parent
for _p in (TOOLS_DIR, TOOLS_DIR / "wotbtools"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from export_map_glb import GlbBuilder, component_by_type, iter_entities_recursive, load_payload, read_sc2, world_transform
from dlc_packs import client_path
from export_map_ambient_sprites import (
    IDENTITY_QUAT, _atlas, _battle_one_shot_layer, _emitter, _is_identity_quat,
    _is_unit_scale, _quat_mul, _rotate_offset, _soft_depth_slope, _curve, decode_bytes,
)
from export_tank_glb import default_game_data, read_tank_table, resolve_tank
from extract_vehicles import Components, DefResolver, last_child


ROOT = Path(__file__).resolve().parent.parent


def read_yaml(path):
    return yaml.safe_load(load_payload(path).decode('utf-8').replace('\r', ''))


def recoil_rows(parameters: dict) -> dict:
    rows = {}
    for model, recoil in (parameters.get('gunRecoil') or {}).items():
        if not isinstance(model, str) or re.fullmatch(r'gun_\d+', model) is None or not isinstance(recoil, dict):
            raise ValueError(f'invalid gunRecoil declaration: {model!r}')
        enabled = recoil.get('enabled')
        if enabled is False:
            continue
        if enabled is not True:
            raise ValueError(f'invalid gunRecoil enabled flag: {model}')
        values = [recoil.get(key) for key in ('distance', 'durationBackward', 'durationForward')]
        if (not all(type(value) in (int, float) and math.isfinite(value) for value in values)
                or values[0] < 0 or min(values[1:]) <= 0):
            raise ValueError(f'invalid gunRecoil dimensions: {model}: {values}')
        rows[model] = values
    return rows


def declared_effects(vehicle, components):
    by_gun = {}
    turrets = last_child(vehicle, 'turrets0')
    for turret in () if turrets is None else turrets:
        turret_id = components.local_id('turrets', turret.tag)
        resolver = DefResolver(turret, components.shared_def('turrets', turret.tag))
        guns = resolver.elem('guns')
        for gun in () if guns is None else guns:
            gun_id = components.local_id('guns', gun.tag)
            if turret_id is not None and gun_id is not None:
                tag = DefResolver(gun, components.shared_def('guns', gun.tag)).text('effects')
                by_gun.setdefault(f'{turret_id}:{gun_id}', set()).add(tag.strip() if tag else None)
    return by_gun


def muzzle_rows(scene):
    """The native HP_gunFire_%c%c lookup uses the transformed RenderObject AABB center."""
    rows = {}
    duplicates = set()
    for _, entity in iter_entities_recursive(scene):
        if not (match := re.fullmatch(r'HP_gunFire_(\d\d)', entity.get('name', ''))):
            continue
        model = f'gun_{match[1]}'
        if model in rows:
            duplicates.add(model)
        render = component_by_type(entity, 'RenderComponent') or {}
        batches = render.get('rc.renderObj', {}).get('ro.batches', {})
        boxes = [batch.get('rb.aabbox') for batch in batches.values()]
        if not boxes or any(not box or any(len(box.get(key, ())) != 3 for key in ('min', 'max')) for box in boxes):
            continue
        minimum = [min(box['min'][axis] for box in boxes) for axis in range(3)]
        maximum = [max(box['max'][axis] for box in boxes) for axis in range(3)]
        if not all(math.isfinite(lo) and math.isfinite(hi) and lo <= hi for lo, hi in zip(minimum, maximum)):
            continue
        transform = world_transform(entity)
        center = [(lo + hi) * .5 * scale for lo, hi, scale in zip(minimum, maximum, transform['scale'])]
        posed = _rotate_offset(center, transform['rotation'])
        rows[model] = [a + b for a, b in zip(posed, transform['translation'])]
    return {model: point for model, point in rows.items() if model not in duplicates}


def export_shot_scene(game_data, source, path):
    scene = read_sc2(load_payload(path))
    glb = GlbBuilder()
    sprites, atlases, omitted = [], {}, []
    emitters = {}
    for node in scene.get('#dataNodes', ()):
        if node.get('##name') == 'ParticleEmitterNode' and (raw := decode_bytes(node.get('#id'))):
            emitters[int.from_bytes(raw, 'little')] = node
    for _, entity in iter_entities_recursive(scene):
        effect = component_by_type(entity, 'ParticleEffectComponent')
        if not effect:
            continue
        transform = world_transform(entity)
        if (effect.get('pe.startFromTime') != 0 or not _is_unit_scale(transform['scale'])
                or component_by_type(entity, 'ActionComponent')):
            omitted.append(f"component:{entity['name']}")
            continue
        duration = effect['pe.effectDuration']
        rotation = transform['rotation']
        lod = component_by_type(entity, 'LodComponent') or {}
        distances = [(lod.get('lc.loddist') or {}).get(f'distance{i}') for i in range(4)]
        for instance in effect.get('pe.emitters', ()):
            emitter = _emitter(emitters, instance)
            if (not emitter or instance.get('emitter.rotation') != IDENTITY_QUAT
                    or not _is_unit_scale(instance.get('emitter.scale'))):
                omitted.append(f"emitter:{entity['name']}")
                continue
            local = _rotate_offset(instance['emitter.position'], rotation)
            position = [a + b for a, b in zip(transform['translation'], local)]
            for index, layer in enumerate(emitter.get('layers', ())):
                description = f"{emitter.get('name', entity['name'])}[{index}]/{layer.get('layerName', layer.get('layerType'))}"
                # The replay samples DAVA's high-performance timing setting
                # (short-effect delta multiplier = 1), independent of display FPS.
                timed_emitter = {**emitter, 'shortEffect': False}
                authored_force = None
                forces = layer.get('simplifiedForces')
                if isinstance(forces, list) and len(forces) == 1:
                    force = forces[0]
                    power = force.get('force')
                    over_life = _curve(force.get('forceOverLife')) if 'forceOverLife' in force else None
                    if (isinstance(power, list) and len(power) == 3
                            and all(type(value) in (int, float) and math.isfinite(value) for value in power)
                            and type(force.get('worldAlign')) is bool
                            and ('forceOverLife' not in force or (over_life and len(over_life) <= 8))):
                        authored_force = dict(axes=[[[0, value]] for value in power], world=force['worldAlign'])
                        if over_life:
                            authored_force['overLife'] = over_life
                        layer = {**layer, 'simplifiedForces': []}
                sprite, particles = _battle_one_shot_layer(layer, timed_emitter, duration,
                                                          simulate_single=True, replenish_single=True)
                reference = layer.get('spritePath')
                if not particles or not sprite or not isinstance(reference, str):
                    omitted.append(description)
                    continue
                try:
                    soft = _soft_depth_slope(layer)
                    if reference not in atlases:
                        image, frames = _atlas(game_data, reference)
                        atlases[reference] = glb.add_texture(reference, image, 'image/png'), frames
                except (OSError, ValueError, UnicodeError) as error:
                    omitted.append(f'{description}: {error}')
                    continue
                texture, frames = atlases[reference]
                basis = _quat_mul(rotation, sprite.pop('emissionBasis', IDENTITY_QUAT))
                animated = sprite.get('frameFPS') or sprite.get('randomFrameOnStart')
                row = dict(sprite, particles=True, position=position, texture=texture,
                           frames=frames if animated else frames[:1], duration=duration, offset=0.)
                if authored_force:
                    row['simpleForce'] = authored_force
                if type(layer.get('enableFog')) is bool:
                    row['mapFog'] = layer['enableFog']
                if not _is_identity_quat(basis):
                    row['basis'] = basis
                if soft is not None:
                    row['softDepthSlope'] = soft
                if None not in distances and distances == sorted(distances):
                    row['lod'] = {'distances': distances, 'active': layer['activeLODS']}
                sprites.append(row)
    end = max((row['birthWindow'][1] + row['life'] + row['lifeVariation'] for row in sprites), default=0)
    extras = {'source': source, 'ambientParticles': sprites, 'gunEffectEnd': round(end, 8),
              'gunEffectComplete': not omitted}
    return glb.finish('wotb-agent replay gun effects', extras), len(sprites), omitted


def export(game_data, tanks_pb, out):
    archive = read_yaml(client_path(game_data, 'XML/gun_effects.yaml.dvpl'))['keyedArchive']
    out.mkdir(parents=True, exist_ok=True)
    effects, scenes, issues = {}, {}, {}
    for key, item in sorted(archive.items()):
        properties = item['keyedArchive']
        references = {}
        for field in ('effect', 'customDefaultEffect'):
            source = properties.get(field, {}).get('string')
            if not isinstance(source, str) or not source.startswith('~res:/') or not source.endswith('.sc2'):
                continue
            rel = source.removeprefix('~res:/')
            if rel not in scenes:
                path = client_path(game_data, f'{rel}.dvpl')
                if not path.is_file():
                    scenes[rel] = None
                    issues[rel] = {'layers': 0, 'omitted': ['missing SC2']}
                    continue
                payload, layers, omitted = export_shot_scene(game_data, rel, path)
                asset = f'{Path(rel).stem}-{hashlib.sha256(rel.encode()).hexdigest()[:12]}.glb'
                if layers:
                    (out / asset).write_bytes(payload)
                scenes[rel] = asset if layers else None
                issues[rel] = {'layers': layers, 'omitted': omitted}
            if scenes[rel]:
                references[field] = scenes[rel]
        if references:
            # Keep customDefaultEffect as authored metadata. Its vehicle/appearance selector is separate.
            effects[key] = references

    vehicles, missing = {}, Counter()
    component_cache = {}
    for tank, info in sorted(read_tank_table(tanks_pb).items()):
        nation, stem = info['nation'], info['stem']
        params = client_path(game_data, f'3d/Tanks/Parameters/{nation}/{stem}.yaml.dvpl')
        try:
            recoil = recoil_rows(read_yaml(params)) if params.is_file() else {}
        except (ValueError, yaml.YAMLError) as error:
            recoil = {}
            missing[f'parameters {tank}: {error}'] += 1
        guns = {}
        xml = client_path(game_data, f'XML/item_defs/vehicles/{nation}/{stem}.xml.dvpl')
        if xml.is_file():
            if nation not in component_cache:
                component_cache[nation] = Components(xml.parent / 'components')
            for gun, tags in declared_effects(ET.fromstring(load_payload(xml)), component_cache[nation]).items():
                if len(tags) == 1 and (tag := next(iter(tags))) in effects and 'effect' in effects[tag]:
                    guns[gun] = tag
                else:
                    missing[f'gun effects: {sorted(map(str, tags))}'] += 1
        else:
            missing['vehicle XML unavailable'] += 1
        try:
            model = resolve_tank(game_data, nation, stem)['model_sc2']
            muzzles = muzzle_rows(read_sc2(load_payload(model))) if model.is_file() else {}
        except (OSError, ValueError) as error:
            muzzles = {}
            missing[f'model {tank}: {error}'] += 1
        if recoil or guns or muzzles:
            vehicles[str(tank)] = dict(recoil=recoil, guns=guns, muzzles=muzzles)
    manifest = dict(schema=1, vehicles=vehicles, effects=effects)
    (out / 'index.json').write_text(json.dumps(manifest, separators=(',', ':')) + '\n', encoding='utf-8')
    return {'vehicles': len(vehicles), 'recoilVehicles': sum(bool(row['recoil']) for row in vehicles.values()),
            'recoilModels': sum(len(row['recoil']) for row in vehicles.values()),
            'muzzleVehicles': sum(bool(row['muzzles']) for row in vehicles.values()),
            'muzzleModels': sum(len(row['muzzles']) for row in vehicles.values()),
            'gunSlots': sum(len(row['guns']) for row in vehicles.values()),
            'gunVehicles': sum(bool(row['guns']) for row in vehicles.values()),
            'effects': issues, 'unresolved': dict(missing)}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--game-data', type=Path)
    parser.add_argument('--tanks-pb', type=Path, default=ROOT / 'data/tanks.pb')
    parser.add_argument('--out', type=Path, default=ROOT / 'data/replay_gun_effects')
    parser.add_argument('--audit', type=Path)
    args = parser.parse_args()
    result = export(args.game_data or default_game_data(), args.tanks_pb, args.out)
    report = json.dumps(result, indent=2, ensure_ascii=False) + '\n'
    if args.audit:
        args.audit.write_text(report, encoding='utf-8')
    print(report)
