"""场景常驻粒子导出器的单位缩放判据。

场景变换带 float32 舍入（Normandy `fire_tank1` 为 `0.99999994`）；导出器曾按精确
`[1,1,1]` 比较而整只实体 fail-closed，漏掉两层粒子。这里锁定「近单位按单位处理、
真正非单位仍拒绝」的契约。
"""
import pathlib
import sys
from unittest.mock import patch

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "wotbtools"))

from export_map_ambient_sprites import (  # noqa: E402
    UNIT_SCALE_EPSILON,
    _is_unit_scale,
    _battle_one_shot_layer,
    _particle_sprite,
    export_scene_ambient_sprites,
)


def test_unit_scale_accepts_exact_and_float32_roundoff():
    assert _is_unit_scale([1.0, 1.0, 1.0])
    assert _is_unit_scale([0.99999994, 0.99999994, 1.0])
    assert _is_unit_scale([1.0 + UNIT_SCALE_EPSILON / 2, 1.0 - UNIT_SCALE_EPSILON / 2, 1.0])


def test_unit_scale_rejects_real_scaling_and_malformed_values():
    assert not _is_unit_scale([1.0, 1.0, 1.0 + 2 * UNIT_SCALE_EPSILON])
    assert not _is_unit_scale([0.5, 1.0, 1.0])
    assert not _is_unit_scale([1.0, 1.0])
    assert not _is_unit_scale([1.0, 1.0, float("nan")])


def test_particle_without_size_curve_exports_curve_shape():
    """`sizeOverLife` must stay a key list even when the source has no curve.

    The attachment exporter clears `sizeOverLife3ds` for the billboard shader;
    emitting the bare `[0, 1]` pair made the runtime validator reject every
    rate layer (no particles for TeslaGun/Flametharpoon).
    """
    layer = {
        "layerType": "particles", "isSingle": False,
        "activeLODS": [True, True, True, True],
        "size3d": [1.0, 1.0, 1.0], "life": 1.0, "number": 1,
        "startTime": 0.0, "endTime": 1.0,
        "particleOrientation": 1, "blending": 1, "frameOverLifeEnabled": False,
        "angle3d": [0.0, 0.0, 0.0], "spin3d": [0.0, 0.0, 0.0],
        "forces": [], "inheritPosition": False,
    }
    emitter = {"type": 0, "shortEffect": False, "shockwaveMode": 0, "generateOnSurface": False}
    entry = _particle_sprite(layer, emitter)
    assert entry is not None
    assert entry["sizeOverLife"] == [[0.0, 1.0]]
    assert entry["alphaOverLife"] == [[0.0, 1.0]]


def test_scene_start_fixed_and_rate_layers_inherit_nearest_variant():
    from export_map_ambient_sprites import SCENE_ADDED, PARTICLE_START, IDENTITY_QUAT

    instance = {"emitter.rotation": IDENTITY_QUAT, "emitter.scale": [1, 1, 1], "emitter.position": [0, 0, 0]}
    action = {"start": {"act.event": SCENE_ADDED, "act.type": PARTICLE_START, "act.entityName": "*** Self ***",
                        "act.delay": 0, "act.delayVariation": 0, "act.stopAfterNRepeats": -1,
                        "act.stopWhenEmpty": False}}
    emitter = {"layers": [{"spritePath": "fixed", "activeLODS": [True] * 4, "softParticles": True},
                          {"spritePath": "rate", "activeLODS": [True] * 4,
                           "softParticles": True, "depthDifferenceSlope": 4},
                          {"spritePath": "invalid", "activeLODS": [True] * 4,
                           "softParticles": True, "depthDifferenceSlope": 0}]}
    effect = {"pe.effectDuration": 2, "pe.repeatsCount": 0xFFFFFFFF, "pe.startFromTime": 0,
              "pe.emitters": [instance]}
    lod = {"lc.loddist": {f"distance{i}": i for i in range(4)}}

    def enabled(label=None):
        return {"variant": label, "ActionComponent": action, "ParticleEffectComponent": effect,
                "LodComponent": lod}

    entities = [
        ("#hierarchy[0]", {"variant": "A"}),
        ("#hierarchy[0].#hierarchy[0]", enabled()),
        ("#hierarchy[0].#hierarchy[1]", enabled("B")),
        ("#hierarchy[1]", enabled()),
    ]
    from types import SimpleNamespace
    glb = SimpleNamespace(add_texture=lambda *_: 1)
    transform = {"translation": [0, 0, 0], "rotation": IDENTITY_QUAT, "scale": [1, 1, 1]}
    with patch("export_map_ambient_sprites._emitter", return_value=emitter), \
         patch("export_map_ambient_sprites._atlas", return_value=(b"image", [[0, 0, 1, 1]])), \
         patch("export_map_ambient_sprites._fixed_sprite",
               side_effect=lambda layer, _, *, allow_soft: {"fps": 0}
               if allow_soft and layer["spritePath"] == "fixed" else None), \
         patch("export_map_ambient_sprites._particle_sprite", return_value={}):
        entries = export_scene_ambient_sprites(None, {}, entities, dict.get, lambda _: transform, glb,
                                               variant_label=lambda entity: entity.get("variant"))
    assert [(row.get("mdVariant"), row.get("particles", False)) for row in entries] == [
        ("A", False), ("A", True), ("B", False), ("B", True), (None, False), (None, True),
    ]
    assert [row["softDepthSlope"] for row in entries] == [2.0, 4.0] * 3


def test_scene_start_action_resolves_a_named_child_effect():
    from export_map_ambient_sprites import SCENE_ADDED, PARTICLE_START, _scene_start_starts

    child = {"name": "bonfire", "id": 7}
    action = {"act.event": SCENE_ADDED, "act.type": PARTICLE_START, "act.entityName": "bonfire",
              "act.delay": 1.5, "act.delayVariation": 0, "act.stopAfterNRepeats": -1,
              "act.stopWhenEmpty": False, "act.stateActivated": -1, "act.switchIndex": -1}
    parent = {"name": "prop", "ActionComponent": {"start": action}}
    entities = [("#hierarchy[0]", parent), ("#hierarchy[0].#hierarchy[0]", child)]
    with patch("attachment_preview_actions._resolve_targets", return_value=[child]):
        starts = _scene_start_starts(entities, dict.get)
    assert starts == {id(child): (1.5, action)}

    with patch("attachment_preview_actions._resolve_targets", return_value=[child, {}]):
        assert _scene_start_starts(entities, dict.get) == {}
    duplicate = {**parent, "ActionComponent": {"a": action, "b": action}}
    with patch("attachment_preview_actions._resolve_targets", return_value=[child]):
        assert _scene_start_starts([("#hierarchy[0]", duplicate), entities[1]], dict.get) == {}


def test_uniform_entity_scale_keeps_particle_effects():
    from export_map_ambient_sprites import SCENE_ADDED, PARTICLE_START, IDENTITY_QUAT, export_scene_ambient_sprites

    action = {"act.event": SCENE_ADDED, "act.type": PARTICLE_START, "act.entityName": "*** Self ***",
              "act.delay": 0, "act.delayVariation": 0, "act.stopAfterNRepeats": -1,
              "act.stopWhenEmpty": False, "act.stateActivated": -1, "act.switchIndex": -1}
    effect = {"pe.effectDuration": 10, "pe.repeatsCount": 0xFFFFFFFF, "pe.startFromTime": 0,
              "pe.clearOnRestart": True,
              "pe.emitters": [{"emitter.rotation": IDENTITY_QUAT, "emitter.scale": [1, 1, 1],
                               "emitter.position": [0, 0, 0]}]}
    entity = {"ActionComponent": {"start": action}, "ParticleEffectComponent": effect,
              "LodComponent": {"lc.loddist": {f"distance{i}": i + 1 for i in range(4)}}}
    entities = [("#hierarchy[0]", entity)]
    emitter = {"type": 0, "shortEffect": False, "shockwaveMode": 0, "generateOnSurface": False,
               "layers": [{"spritePath": "~res:/fx", "activeLODS": [True] * 4}]}
    glb = type("Glb", (), {"add_texture": lambda *_: 1})()

    def export(scale):
        transform = {"translation": [0, 0, 0], "rotation": IDENTITY_QUAT, "scale": scale}
        with patch("export_map_ambient_sprites._emitter", return_value=emitter), \
             patch("export_map_ambient_sprites._atlas", return_value=(b"image", [[0, 0, 1, 1]])), \
             patch("export_map_ambient_sprites._fixed_sprite", return_value={"fps": 0}):
            return export_scene_ambient_sprites(None, {}, entities, dict.get, lambda _: transform, glb,
                                                variant_label=lambda _: None)

    assert len(export([0.44755101203918457] * 3)) == 1
    assert export([0.4, 0.5, 0.6]) == []


def test_external_one_shot_effect_uses_the_parent_delay():
    from export_map_ambient_sprites import SCENE_ADDED, PARTICLE_START, IDENTITY_QUAT, export_scene_ambient_sprites

    action = {"act.event": SCENE_ADDED, "act.type": PARTICLE_START, "act.entityName": "leaf",
              "act.delay": 1.5, "act.delayVariation": 0, "act.stopAfterNRepeats": -1,
              "act.stopWhenEmpty": False, "act.stateActivated": -1, "act.switchIndex": -1}
    effect = {"pe.effectDuration": 10, "pe.repeatsCount": 1, "pe.startFromTime": 0,
              "pe.clearOnRestart": True,
              "pe.emitters": [{"emitter.rotation": IDENTITY_QUAT, "emitter.scale": [1, 1, 1],
                               "emitter.position": [0, 0, 0]}]}
    child = {"name": "leaf", "ParticleEffectComponent": effect,
             "LodComponent": {"lc.loddist": {f"distance{i}": i + 1 for i in range(4)}}}
    parent = {"name": "tree", "ActionComponent": {"start": action}}
    entity_pairs = [("#hierarchy[0]", parent), ("#hierarchy[0].#hierarchy[0]", child)]
    emitter = {"type": 0, "shortEffect": False, "shockwaveMode": 0, "generateOnSurface": False,
               "layers": [{"layerType": "particles", "isSingle": False, "activeLODS": [True] * 4,
                           "size3d": [1, 1, 1], "life": 1., "number": 4., "startTime": 0.,
                           "endTime": 10., "particleOrientation": 1, "blending": 1,
                           "inheritPosition": False, "forces": [], "spritePath": "~res:/fx"}]}
    glb = type("Glb", (), {"add_texture": lambda *_: 1})()
    transform = {"translation": [0, 0, 0], "rotation": IDENTITY_QUAT, "scale": [1, 1, 1]}
    with patch("attachment_preview_actions._resolve_targets", return_value=[child]), \
         patch("export_map_ambient_sprites._emitter", return_value=emitter), \
         patch("export_map_ambient_sprites._atlas", return_value=(b"image", [[0, 0, 1, 1]])), \
         patch("export_map_ambient_sprites._particle_sprite", return_value={}):
        entries = export_scene_ambient_sprites(None, {}, entity_pairs, dict.get, lambda _: transform,
                                               glb, variant_label=lambda _: None)
    assert len(entries) == 1
    assert entries[0]["offset"] == 1.5 and entries[0]["mapSingleCycle"] is True


def test_battle_start_requires_unambiguous_control_in_first_epoch():
    from export_map_ambient_sprites import _first_battle_particle_start

    start = {"act.event": 2, "act.type": 1, "act.userEventId": "onBattleStart",
             "act.stateActivated": -1}
    restart = {**start, "act.userEventId": "onBattleRestart"}
    stop = {**start, "act.type": 4, "act.userEventId": "stop_motion"}
    restart_stop = {**restart, "act.type": 4}
    assert _first_battle_particle_start([start, restart], set(), "smoke") is start
    assert _first_battle_particle_start([start, restart_stop], set(), "smoke") is start
    assert _first_battle_particle_start([restart], set(), "smoke") is None
    assert _first_battle_particle_start([start, stop], set(), "smoke") is None
    assert _first_battle_particle_start([start], {"smoke"}, "smoke") is None
    assert _first_battle_particle_start([{**start, "act.stateActivated": 1}], set(), "smoke") is None


def test_fixed_sprite_keeps_linear_alpha_color_keys_and_rotates_spawn_offset():
    from math import sqrt
    from export_map_ambient_sprites import _linear_sprite_curves, _rotate_offset

    line = {"alphaOverLife": [2, [[1, 1, 0], [1, 0.5, 1]]],
            "colorOverLife": [2, [[1, 1, 0], [1, 0, 1]],
                              [[1, 0.8, 0.5]], [[1, 0.2, 0.5]], [[1, 0, 0]]]}
    assert _linear_sprite_curves(line) == {
        "alpha": [[0, 1], [1, 0.5]], "color": [1, 1, 1], "nativeLife": True,
        "colorRamp": [[0, 1, 0.8, 0.2], [0.5, 0.5, 0.8, 0.2], [1, 0, 0.8, 0.2]],
    }
    line["alphaOverLife"] = [2, [[2, 1, 0, 0, 0]]]
    assert _linear_sprite_curves(line) is None
    assert _rotate_offset([2, 0, 3], [0, 0, sqrt(0.5), sqrt(0.5)]) == [0, 2, 3]


def test_one_shot_rate_preserves_birth_window_and_long_billboard_axes():
    from export_map_ambient_sprites import _battle_one_shot_layer

    layer = {"layerType": "particles", "isSingle": False, "activeLODS": [True] * 4,
             "size3d": [1, 1, 1], "life": 1, "number": 30, "startTime": 0.25, "endTime": 0.75,
             "particleOrientation": 1, "blending": 1, "forces": [], "inheritPosition": False,
             "isLong": True, "scaleVelocityBase": 1, "scaleVelocityFactor": 0.4}
    emitter = {"type": 0, "shortEffect": False, "shockwaveMode": 0, "generateOnSurface": False}
    entry, rate = _battle_one_shot_layer(layer, emitter, 1.0)
    assert rate and entry["mapSingleCycle"] is True
    assert entry["birthWindow"] == [0.25, 0.75]
    assert entry["stretchVelocity"] == [1, 0.4]
    assert "repeatCount" not in entry
    assert _battle_one_shot_layer({**layer, "isLooped": True}, emitter, 1.0) == (None, False)


def test_one_shot_stretched_rate_preserves_two_planes_native_fresnel_and_constant_alpha():
    from export_map_ambient_sprites import _battle_one_shot_layer

    emitter = {"type": 0, "shortEffect": False, "shockwaveMode": 0, "generateOnSurface": False}
    layer = {"layerType": "particles", "isSingle": False, "activeLODS": [True] * 4,
             "size3d": [3, 6, 1], "life": .15, "number": 35, "startTime": 0, "endTime": .1,
             "particleOrientation": 6, "blending": 3, "forces": [], "inheritPosition": True,
             "alphaOverLife": .45, "colorOverLife": 0xFFFFFF7F, "useFresToAlpha": True,
             "fresToAlphaBias": 0., "fresToAlphaPower": 1., "isLong": True,
             "scaleVelocityBase": 1., "scaleVelocityFactor": 2., "pivotPoint3d": [0, -1, 0]}
    for alpha in (.45, 0.):
        row, rate = _battle_one_shot_layer({**layer, "alphaOverLife": alpha}, emitter, 1.)
        assert rate
        assert row["orientation"] == 6
        assert row["fresnel"] == [0., 1.]
        assert row["stretchVelocity"] == [1., 2.]
        assert row["pivot"] == [0, -1]
        assert row["alphaOverLife"] == [[0., alpha]] and row["alpha"] == 1.


def test_long_layer_without_orientation_bits_still_exports_one_stretched_quad():
    """DAVA isLong replaces the facing basis with velocity × camera.

    Oth50_STT authors `particleOrientation: 0` on its long muzzle flash/glow
    layers; zero facing bits must not turn the quad off when the stretch path
    supplies its own basis.
    """
    layer = {"layerType": "particles", "isSingle": True, "activeLODS": [True] * 4,
             "size3d": [.6, .9, 0], "life": .13, "number": 1, "startTime": 0, "endTime": .1,
             "particleOrientation": 0, "blending": 8, "forces": [], "inheritPosition": False,
             "isLong": True, "scaleVelocityBase": 1, "scaleVelocityFactor": 0,
             "velocity": 1e-4}
    emitter = {"type": 0, "shortEffect": False, "shockwaveMode": 0, "generateOnSurface": False}
    entry, rate = _battle_one_shot_layer(layer, emitter, 1., simulate_single=True)
    assert rate and entry["stretchVelocity"] == [1, 0]
    assert "orientation" not in entry


def test_drag_survives_an_adjacent_wind_force_in_a_stretched_rate_layer():
    """A supported drag entry must not be dropped because a wind force shares the layer."""
    drag = {"forceType": "drag", "forceIsActive": True, "worldAlign": True, "isGlobal": False,
            "dragForceInfinityRange": True, "killParticles": False,
            "dragForceLine": [1, 1, 1], "forceDirection": [0, 0, 1],
            "startTime": 0, "endTime": 15}
    wind = {"forceType": "wind", "forceIsActive": True, "worldAlign": True, "isGlobal": False,
            "dragForceInfinityRange": True, "killParticles": False,
            "dragForceLine": [0, 0, 0], "forceDirection": [0, 1, 0],
            "forceWindFreq": 0, "forceWindBias": 1, "turbulenceLine": 1,
            "startTime": 0, "endTime": 15}
    layer = {"layerType": "particles", "isSingle": False, "activeLODS": [True] * 4,
             "size3d": [.18, .09, 1], "life": .08, "lifeVariation": .05, "number": 200,
             "startTime": 0, "endTime": .1, "particleOrientation": 0, "blending": 3,
             "inheritPosition": False, "isLong": True, "scaleVelocityBase": 1,
             "scaleVelocityFactor": 0, "forces": [drag, wind]}
    emitter = {"type": 0, "shortEffect": False, "shockwaveMode": 0, "generateOnSurface": False}
    entry, rate = _battle_one_shot_layer(layer, emitter, 1.)
    assert rate and entry["stretchVelocity"] == [1, 0]
    assert entry["constantForces"] == [{"mode": 1, "power": [1, 1, 1], "window": [0, 15]}]
    assert entry["frequencyWinds"] == [{
        "window": [0, 15], "direction": [0, 1, 0], "power": 0, "frequency": 0, "bias": 1,
        "turbulence": 1, "turbulenceFrequency": 0, "backward": 0, "velocityTurbulence": False,
    }]
    unsupported_drag = {**layer, "forces": [{**drag, "killParticles": True}, wind]}
    partial, partial_rate = _battle_one_shot_layer(unsupported_drag, emitter, 1.)
    assert partial_rate and partial["frequencyWinds"] == entry["frequencyWinds"]
    assert "constantForces" not in partial


def test_wind_survives_an_unsupported_curved_drag():
    """A curved drag has no runtime payload; keep the authored wind instead of rejecting."""
    drag = {"forceType": "drag", "forceIsActive": True, "worldAlign": True, "isGlobal": False,
            "dragForceInfinityRange": True, "killParticles": False,
            "dragForceTimingType": "ovr_prt",
            "dragForceLine": [2, [[1, .5, 0.], [1, 1., 1.]], [[1, .5, 0.], [1, 1., 1.]],
                              [[1, 0., 0.], [1, 0., 1.]]],
            "startTime": 0, "endTime": 15}
    wind = {"forceType": "wind", "forceIsActive": True, "worldAlign": True, "isGlobal": False,
            "dragForceInfinityRange": True, "killParticles": False,
            "dragForceLine": [1, 0, 0], "forceDirection": [0, 1, 0],
            "forceWindFreq": 2, "forceWindBias": 1, "turbulenceLine": 0,
            "startTime": 0, "endTime": 15}
    layer = {"layerType": "particles", "isSingle": False, "activeLODS": [True] * 4,
             "size3d": [.09, .09, 1], "life": .5, "number": 3, "startTime": 0, "endTime": 3.5,
             "particleOrientation": 1, "blending": 3, "inheritPosition": False,
             "forces": [drag, wind]}
    emitter = {"type": 1, "shortEffect": False, "shockwaveMode": 0, "generateOnSurface": False,
               "emissionVector": [0, 0, 1], "size": [0, 0, 0]}
    sprite, rate = _battle_one_shot_layer(layer, emitter, 3.5)
    assert rate and sprite["frequencyWinds"][0]["power"] == 1
    assert "simpleForce" not in sprite and "constantForces" not in sprite


def test_one_shot_point_particle_uses_its_separate_velocity_and_a_single_birth():
    from export_map_ambient_sprites import _battle_one_shot_layer

    layer = {"layerType": "particles", "isSingle": True, "activeLODS": [True] * 4, "forces": [],
             "size3d": [1, 1, 1], "life": .3, "number": 100, "startTime": 0, "endTime": .1,
             "particleOrientation": 1, "blending": 1, "inheritPosition": False, "velocity": 2}
    emitter = {"type": 0, "shortEffect": False, "shockwaveMode": 0, "generateOnSurface": False,
               "emissionVector": [0, "destroyDirection"], "emissionVelocityVector": [3, 4, 0]}
    sprite, rate = _battle_one_shot_layer(layer, emitter, 1., simulate_single=True)
    assert rate and sprite["singleParticle"] is True
    assert sprite["speed"] == 10 and sprite["birthWindow"] == [0, .1]
    assert _battle_one_shot_layer(layer, {**emitter, "type": 1}, 1., simulate_single=True) == (None, False)
    # A one-shot single particle may outlive its emission window; the client
    # stops births but keeps the live particle until its authored life ends.
    short_lived, short_rate = _battle_one_shot_layer(
        {**layer, "life": .05}, emitter, 1., simulate_single=True, replenish_single=True)
    assert short_rate and short_lived["singleParticle"] is True
    assert short_lived["singleReplenish"] is True and short_lived["life"] == .05


def test_scene_rate_loop_exports_the_original_local_restart_ranges():
    from export_map_ambient_sprites import _scene_loop_layer

    layer = {"layerType": "particles", "isSingle": False, "activeLODS": [True] * 4,
             "size3d": [1, 1, 1], "life": 1, "number": 2, "startTime": .1, "endTime": 1,
             "particleOrientation": 1, "blending": 1, "forces": [], "inheritPosition": False,
             "isLooped": True, "loopEndTime": 5., "deltaTime": .5, "deltaVariation": .25, "loopVariation": .4}
    emitter = {"type": 0, "shortEffect": False, "shockwaveMode": 0, "generateOnSurface": False}
    entry = _scene_loop_layer(layer, emitter, 5.)
    assert "mapSingleCycle" not in entry
    assert entry["birthWindow"] == [.1, 1]
    assert entry["layerLoop"] == {"finish": 5., "gap": .5, "gapVariation": .25, "activeVariation": .4}
    from export_map_ambient_sprites import _rate_loop
    assert _scene_loop_layer({**layer, "loopEndTime": 6.}, emitter, 5.) is None
    clipped = _rate_loop({**layer, "loopEndTime": 6.}, 5., clear_on_restart=True)
    assert clipped == {**entry["layerLoop"], "finish": 5.}
    assert _rate_loop({**layer, "endTime": 7.}, 5., clear_on_restart=True) is None
    assert _rate_loop(layer, 10000., clear_on_restart=True) is None
    assert _scene_loop_layer({**layer, "deltaVariation": -.25}, emitter, 5.) is None
    assert _scene_loop_layer({**layer, "isSingle": True}, emitter, 5.) is None


def test_fragment_and_direct_starts_preserve_native_clear_then_restart_order():
    from export_map_ambient_sprites import _append_scheduled, _battle_burst_starts

    def start(event, target, delay, name=""):
        return {"act.type": 1, "act.event": event, "act.userEventId": name,
                "act.entityName": target, "act.delay": delay, "act.delayVariation": 0,
                "act.stopAfterNRepeats": 1, "act.stopWhenEmpty": False, "act.stateActivated": -1}

    burst = {"name": "burst", "actions": {"start": start(2, "*** Self ***", 12.25, "onBattleStart")}}
    aircraft = {"name": "aircraft", "#hierarchy": [burst],
                "actions": {"finish": start(3, "burst", 0)}}
    def component(entity, name):
        return entity.get("actions") if name == "ActionComponent" else None

    entities = [("aircraft", aircraft), ("burst", burst)]
    starts = _battle_burst_starts(entities, component, {"aircraft": 12.125})
    assert starts == {id(burst): [12.125, 12.25]}
    output = []
    _append_scheduled(output, {"startEvent": "battleStart"}, starts[id(burst)])
    assert output == [
        {"startEvent": "battleStart", "offset": 12.125, "stopAt": 12.25},
        {"startEvent": "battleStart", "offset": 12.25},
    ]
    assert _battle_burst_starts(entities, component, {}) == {}
    burst["actions"]["unknown"] = start(2, "*** Self ***", 0, "engine-script")
    assert _battle_burst_starts(entities, component, {"aircraft": 12.125}) == {}


def test_battle_spark_preserves_frequency_wind_and_native_color_precedence():
    force = {
        "forceType": "wind", "forceIsActive": True, "worldAlign": True,
        "isGlobal": False, "dragForceInfinityRange": True, "killParticles": False,
        "dragForceLine": [15, 0, 0], "forceDirection": [0, 0, .2],
        "forceWindFreq": 5, "forceWindBias": 1,
        "turbulenceLine": 0, "startTime": 0, "endTime": 15,
    }
    layer = {
        "layerType": "particles", "isSingle": False, "activeLODS": [True] * 4,
        "size3d": [1, 1, 1], "life": .2, "lifeVariation": .2,
        "number": 2000, "startTime": 0, "endTime": .1,
        "particleOrientation": 1, "blending": 3, "inheritPosition": False,
        "isLong": True, "scaleVelocityBase": 1, "scaleVelocityFactor": .1,
        "colorRandom": [2, [[1, 1, 0]], [[1, 0, 0], [1, 1, 1]], [[1, 0, 0]], [[1, .2, 0]]],
        "alphaOverLife": [2, [[1, .4, 0], [1, 0, 1]]],
        "forces": [force],
    }
    emitter = {"type": 0, "shortEffect": False, "shockwaveMode": 0, "generateOnSurface": False}
    sprite, burst = _battle_one_shot_layer(layer, emitter, 1)
    assert burst
    assert sprite["frequencyWinds"] == [{
        "direction": [0, 0, .2], "window": [0, 15], "power": 15, "frequency": 5, "bias": 1,
    }]
    assert sprite["stretchVelocity"] == [1, .1]
    assert sprite["birthTint"][1] == [[0, 0], [1, 1]]
    assert sprite["birthTint"][3] == [[0, 1]]
    with_life_color, _ = _battle_one_shot_layer({**layer, "colorOverLife": 0xFFFFFFFF}, emitter, 1)
    assert "birthTint" not in with_life_color
    turbulent = {**layer, "forces": [{**force, "turbulenceLine": 1,
                                      "windTurbulenceFrequency": .6,
                                      "backwardTurbulenceProbability": 25,
                                      "isVelocityTurbulence": True}]}
    sprite_t, rate_t = _battle_one_shot_layer(turbulent, emitter, 1)
    assert rate_t and sprite_t["frequencyWinds"] == [{
        "direction": [0, 0, .2], "window": [0, 15], "power": 15, "frequency": 5, "bias": 1,
        "turbulence": 1, "turbulenceFrequency": .6, "backward": 25, "velocityTurbulence": True,
    }]

def test_finite_nested_parent_keeps_source_forces_and_inheritance():
    from export_map_nested_particles import nested_rate_layers

    common = {
        "layerType": "particles", "isSingle": False, "activeLODS": [True] * 4, "number": 120,
        "life": .5, "endTime": .12, "startTime": 0., "size3d": [0, 0, 1],
        "inheritPosition": False, "particleOrientation": 1, "blending": 1,
    }
    child = {**common, "number": 15, "inheritPosition": True, "spritePath": "flare"}
    inner = {"type": 0, "shortEffect": False, "shockwaveMode": 0,
             "generateOnSurface": False, "emissionVector": [0, 0, 1], "layers": [child]}
    parent = {**common, "layerType": "superEmitter", "innerEmitter": inner,
              "simplifiedForces": [{"force": [0, 0, .1], "worldAlign": False,
                                    "forceOverLife": [2, [[1, 1, 0], [1, .4, 1]]]}]}
    emitter = {"type": 0, "shortEffect": False, "shockwaveMode": 0, "generateOnSurface": False, "emissionVector": [0, 0, 1]}
    [(source_child, sprite)] = list(nested_rate_layers(parent, emitter, 5))
    assert source_child is child
    graph = sprite["nestedSource"]
    assert graph["inheritPosition"] is True
    assert graph["source"]["birthWindow"] == [0., .12]
    assert graph["source"]["simple"] == {"vector": [0, 0, .1], "curve": [[0, 1], [1, .4]], "world": False}
    assert not list(nested_rate_layers({**parent, "isLooped": True}, emitter, 5))
    assert not list(nested_rate_layers({**parent, "lifeVariation": 1.0}, emitter, 5))


def test_simplified_force_over_life_maps_to_simple_force():
    from export_map_ambient_sprites import _battle_one_shot_layer

    layer = {
        "layerType": "particles", "isSingle": False, "activeLODS": [True] * 4,
        "size3d": [1, 1, 1], "life": 2., "number": 4., "startTime": 0., "endTime": 3.,
        "particleOrientation": 1, "blending": 1, "inheritPosition": False,
        "simplifiedForces": [{
            "force": [0, 0, -.8], "worldAlign": False,
            "forceOverLife": [2, [[1, 1., 0.], [1, .4, 1.]]],
        }],
    }
    emitter = {"type": 1, "shortEffect": False, "shockwaveMode": 0,
               "generateOnSurface": False, "emissionVector": [0, 0, 1], "size": [0, 0, 0]}
    sprite, rate = _battle_one_shot_layer(layer, emitter, 3.)
    assert rate
    assert sprite["simpleForce"] == {
        "axes": [[[0., 0.]], [[0., 0.]], [[0., -.8]]],
        "world": False, "overLife": [[0., 1.], [1., .4]],
    }


def test_gravity_over_life_curve_maps_to_downward_simple_force():
    from export_map_ambient_sprites import _battle_one_shot_layer

    gravity = {
        "forceIsActive": True, "forceType": "grav", "worldAlign": True,
        "dragForceInfinityRange": True, "isGlobal": False, "killParticles": False,
        "dragForceTimingType": "ovr_prt",
        "dragForceLine": [2, [[1, .2, 0.], [1, 1., 1.]], [[1, .5, 0.], [1, .5, 1.]],
                          [[1, .1, 0.], [1, .1, 1.]]],
        "startTime": 0, "endTime": 15,
    }
    layer = {
        "layerType": "particles", "isSingle": False, "activeLODS": [True] * 4,
        "size3d": [1, 1, 1], "life": 7., "number": 4., "startTime": 0., "endTime": 10.,
        "particleOrientation": 1, "blending": 1, "inheritPosition": False,
        "forces": [gravity],
    }
    emitter = {"type": 1, "shortEffect": False, "shockwaveMode": 0,
               "generateOnSurface": False, "emissionVector": [0, 0, 1], "size": [0, 0, 0]}
    sprite, rate = _battle_one_shot_layer(layer, emitter, 10.)
    assert rate
    # Gravity is down * value.x (ParticleForces.cpp ApplyGravity), never the
    # authored y/z direction; over-life maps to the scalar multiplier.
    assert sprite["simpleForce"] == {
        "axes": [[[0., 0.]], [[0., 0.]], [[0., -1.]]],
        "world": True, "overLife": [[0., .2], [1., 1.]],
    }


def test_gravity_layer_curve_maps_to_seconds_on_z_axis():
    from export_map_ambient_sprites import _battle_one_shot_layer

    gravity = {
        "forceIsActive": True, "forceType": "grav", "worldAlign": True,
        "dragForceInfinityRange": True, "isGlobal": False, "killParticles": False,
        "dragForceTimingType": "ovr_layer",
        "dragForceLine": [2, [[1, 5., 0.], [1, 20., 1.]], [[1, 0., 0.], [1, 0., 1.]],
                          [[1, 0., 0.], [1, 0., 1.]]],
        "startTime": 0, "endTime": 20,
    }
    layer = {
        "layerType": "particles", "isSingle": False, "activeLODS": [True] * 4,
        "size3d": [1, 1, 1], "life": 1., "number": 4., "startTime": 0., "endTime": 4.,
        "particleOrientation": 1, "blending": 1, "inheritPosition": False,
        "forces": [gravity],
    }
    emitter = {"type": 1, "shortEffect": False, "shockwaveMode": 0,
               "generateOnSurface": False, "emissionVector": [0, 0, 1], "size": [0, 0, 0]}
    sprite, rate = _battle_one_shot_layer(layer, emitter, 4.)
    assert rate
    # ovr_layer is normalized layer time; the runtime axis domain is seconds.
    assert sprite["simpleForce"]["axes"] == [
        [[0., 0.]], [[0., 0.]], [[0., -5.], [4., -20.]],
    ]


def test_drag_is_not_folded_into_simple_force():
    from export_map_ambient_sprites import _battle_one_shot_layer

    drag = {
        "forceIsActive": True, "forceType": "drag", "worldAlign": True,
        "dragForceInfinityRange": True, "isGlobal": False, "killParticles": False,
        "dragForceTimingType": "ovr_prt",
        "dragForceLine": [2, [[1, .5, 0.], [1, 1., 1.]], [[1, .5, 0.], [1, 1., 1.]],
                          [[1, .1, 0.], [1, .2, 1.]]],
        "startTime": 0, "endTime": 15,
    }
    layer = {
        "layerType": "particles", "isSingle": False, "activeLODS": [True] * 4,
        "size3d": [1, 1, 1], "life": 1.5, "number": 4., "startTime": 0., "endTime": 3.,
        "particleOrientation": 1, "blending": 1, "inheritPosition": False,
        "forces": [drag],
    }
    emitter = {"type": 1, "shortEffect": False, "shockwaveMode": 0,
               "generateOnSurface": False, "emissionVector": [0, 0, 1], "size": [0, 0, 0]}
    sprite, rate = _battle_one_shot_layer(layer, emitter, 3.)
    assert rate
    # Drag is multiplicative velocity damping, not acceleration.
    assert "simpleForce" not in sprite and "constantForces" not in sprite


def test_steady_force_row_marks_the_effect_cycle():
    from export_map_ambient_sprites import _scene_rate_layer

    layer = {
        "layerType": "particles", "isSingle": False, "activeLODS": [True] * 4,
        "size3d": [1, 1, 1], "life": 1., "number": 4., "startTime": 0., "endTime": 10.,
        "particleOrientation": 1, "blending": 1, "inheritPosition": False,
        "simplifiedForces": [{"force": [0, 0, -1], "worldAlign": False}],
    }
    emitter = {"type": 1, "shortEffect": False, "shockwaveMode": 0,
               "generateOnSurface": False, "emissionVector": [0, 0, 1], "size": [0, 0, 0]}
    sprite, particles = _scene_rate_layer(layer, emitter, 10., looping=True)
    assert particles and sprite["simpleForce"] == {
        "axes": [[[0., 0.]], [[0., 0.]], [[0., -1.]]], "world": False,
    }
    assert sprite["forceCycle"] == 10.


def test_short_rate_window_carries_restart_and_uses_only_one_slot():
    from export_map_ambient_sprites import _rate_window
    layer = {"isLooped": False, "startTime": 0., "endTime": .1}
    entry = {"count": 15., "life": 10000., "lifeVariation": 0., "duration": 10000.}
    for change in ({"isLooped": True}, {"endTime": .01}, {"startTime": .2}, {"endTime": None}):
        _rate_window(entry, {**layer, **change}, None, False, clear=True)
        assert "spawnWindow" not in entry and "clearOnRestart" not in entry
    _rate_window(entry, layer, None, False, clear=True)
    assert entry["spawnWindow"] == [0., .1] and entry["clearOnRestart"] is True
    assert int(entry["count"] * .1) == 1


def test_long_sentinel_single_becomes_one_steady_particle():
    from export_map_ambient_sprites import _scene_rate_layer

    layer = {
        "layerType": "particles", "isSingle": True, "activeLODS": [True] * 4,
        "size3d": [1, 1, 1], "life": 950., "number": 1., "startTime": 0., "endTime": .1,
        "particleOrientation": 1, "blending": 1, "inheritPosition": False,
        "isLong": True, "scaleVelocityBase": 1, "scaleVelocityFactor": 0,
        "velocity": 2, "forces": [],
    }
    emitter = {"type": 0, "shortEffect": False, "shockwaveMode": 0,
               "generateOnSurface": False, "emissionVector": [0, 0, 1]}
    sprite, particles = _scene_rate_layer(layer, emitter, 10000., looping=False)
    assert particles and sprite["count"] == 1. / 30.
    assert "singleParticle" not in sprite and "mapSingleCycle" not in sprite
    assert sprite["stretchVelocity"] == [1, 0]


def test_number_rate_curve_collapses_to_its_average():
    from export_map_ambient_sprites import _number_average

    layer = {"number": [2, [[1, 1., 0.], [1, 4., 1.]],
                        ], "numberVariation": 0}
    assert _number_average(layer)["number"] == 2.5
    # A tangent-bearing key still interpolates linearly in the engine.
    tangent = {"number": [2, [[1, 1., 0.], [2, 4., 1., 0., 0.]]]}
    assert _number_average(tangent)["number"] == 2.5


if __name__ == "__main__":
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    for fn in fns:
        fn()
        print(f"PASS {fn.__name__}")
    print(f"{len(fns)} tests passed")
