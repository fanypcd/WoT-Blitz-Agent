"""Observed vehicle speed gates a separate attachment rate envelope."""

from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

from export_tank_glb import Glb
from export_attachment_particles import EffectStart, export_attachment_particles


def bound(base, name="vehicle_speed", end=.75):
    return [0, name, [2, [[1, 0., 0.], [1, 1., end]]], base]


def emit(changes=None, *, component=None, instance=None, start=EffectStart(0., False), motion=False, collect=True, layers=1):
    source = {"emitter.position": [0., 0., 0.], "emitter.scale": [1., 1., 1.], **(instance or {})}
    effect = {"comp.typename": "ParticleEffectComponent", "pe.effectDuration": 1000.,
              "pe.repeatsCount": 0xffffffff, "pe.startFromTime": 0., "pe.clearOnRestart": True,
              "pe.stopWhenEmpty": False, "pe.inheritScale": False, "pe.emitters": [source], **(component or {})}
    owner = {"name": "emitter", "components": {"0": effect}}
    parent = {"name": "root", "#hierarchy": [owner], "components": {}}
    if motion:
        parent["components"]["0"] = {"comp.typename": "MotionComponent"}
    layer = {
        "name": "glow", "activeLODS": [True, True, False, False], "spritePath": "sprite",
        "layerType": "particles", "isSingle": False, "isLooped": False, "isLong": False, "enableFog": False,
        "startTime": 0., "endTime": 7.25, "inheritPosition": True, "inheritChangesRotation": False,
        "inheritChangesScale": False, "particleOrientation": 1, "blending": 3, "size3d": [.25, .25, 1.],
        "life": .05, "lifeVariation": .15, "randomFrameOnStart": True,
        "number": bound([2, [[2, 0., 0., 3., 0.], [2, 11., 7.25, 0., 0.]]]),
        "numberVariation": bound(9.), "alphaOverLife": [2, [[0, .8, 0.], [1, 1., 1.]]], **(changes or {}),
    }
    emitter = {"type": 1, "size": [.2, .1, .6], "shockwaveMode": 0, "layers": [layer] * layers}
    frames = [[.5 * i, 0, .5, 1, 0, 0, 1, 1] for i in (0, 1)]
    speed = []
    with (patch("export_attachment_particles._emitter", return_value=emitter),
          patch("export_attachment_particles._atlas", return_value=(b"pixels", frames))):
        particles, sprites, stats = export_attachment_particles(
            {"#hierarchy": [parent]}, Path("effect.sc2.dvpl"), Glb(), Path("."),
            effect_starts={id(owner): start}, speed_rate_entries=speed if collect else None,
            allow_legacy_approximation=True)
    assert not particles and not sprites
    return speed, stats


class SpeedRateTest(unittest.TestCase):
    def test_isolated_rate_preserves_cubic_and_modifier(self):
        rows, stats = emit()
        self.assertEqual(stats, {"requires_vehicle_speed": 1})
        row, = rows
        self.assertEqual(row["speedModifier"], {"keys": [[0., 0., 4 / 3, 4 / 3], [.75, 1., 0., 0.]], "hold": [0, 0]})
        self.assertEqual(row["countSegments"]["keys"][0], [0., 0., 3., 0.])
        self.assertEqual(row["countVariationSegments"]["keys"], [[0., 9., 0., 0.]])
        self.assertEqual(row["alphaSegments"]["hold"], [1, 0])
        self.assertEqual(row["birthWindow"], [0., 7.25])
        self.assertTrue(row["clearOnRestart"])
        self.assertNotIn("repeatCount", row)
        self.assertEqual(row["duration"], 1000.)
        self.assertEqual(row["orientation"], 1)

    def test_second_layer_keeps_component_grid_and_orientation_mask(self):
        values = {"number": bound(11.5), "numberVariation": bound(11.4),
                  "startTime": 7.263, "endTime": 1000., "particleOrientation": 15}
        original = deepcopy(values)
        rows, stats = emit(values)
        self.assertEqual(stats, {"requires_vehicle_speed": 1})
        row, = rows
        self.assertEqual(row["birthWindow"], [7.263, 1000.])
        self.assertEqual(row["offset"], 0.)
        self.assertEqual(row["orientation"], 15)
        self.assertEqual(len(row["frames"]), 2)
        self.assertEqual(values, original)

    def test_speed_budget_rejects_the_whole_group_and_counts_every_layer(self):
        rows, stats = emit(layers=16)
        self.assertEqual((len(rows), stats), (16, {"requires_vehicle_speed": 16}))
        for count in (17, 23):
            self.assertEqual(emit(layers=count), ([], {"unsupported_speed_budget": count}))

    def test_only_states_with_exported_envelopes_advertise_speed(self):
        from export_tank_attachments import export_attachment_part

        row, = emit()[0]
        rows = iter([[], [row], []])

        def render(*args, speed_rate_entries, **kwargs):
            speed_rate_entries.extend(next(rows))
            return [], [], {"requires_vehicle_speed": 1} if speed_rate_entries else {}

        scene = {"#hierarchy": [], "#sceneComponents": {"count": 0}}
        with (patch("export_tank_attachments.scene_at", return_value=scene),
              patch("export_tank_attachments.preview_states", return_value=["garage", "battle", "destroyed"]),
              patch("export_tank_attachments.export_attachment_particles", side_effect=render),
              patch.object(Glb, "finish", return_value=b"model") as finish,
              patch.object(Path, "write_bytes")):
            asset = export_attachment_part(Path("."), Path("."), "~res:/3d/Tanks/Customization/test.sc2")
        self.assertEqual(asset["states"], {
            "garage": {"scene": 0, "partial": False},
            "battle": {"scene": 1, "partial": True, "speedPreview": True},
            "destroyed": {"scene": 2, "partial": False},
        })
        scenes = finish.call_args.kwargs["preview_scenes"]
        self.assertEqual([s["extras"].get("wotbSpeedRates") for s in scenes],
                         [None, {"schema": 1, "layers": [row]}, None])

    def test_bad_and_mismatched_modifiers_stay_unsupported(self):
        for change in (
                {"number": bound(1., name="other")}, {"numberVariation": bound(3., end=.5)},
                {"number": bound(1., end=0.)}, {"number": [0, "vehicle_speed", [], 1.]},
                {"number": bound(bound(1.))}, {"numberVariation": True}, {"number": bound(-.1)},
                {"number": bound(float("nan"))}, {"number": bound(60.)}, {"startTime": .1},
                {"particleOrientation": 16}, {"inheritChangesRotation": True}, {"enableFog": True},
                {"enableNoise": True}, {"velocity": 1.}, {"isLong": True}, {"endTime": 1001.}):
            with self.subTest(layer=change):
                self.assertEqual(emit(change), ([], {"unsupported": 1}))

    def test_unsupported_clock_or_owner_never_uses_a_static_substitute(self):
        for options in (
                {"collect": False}, {"start": EffectStart(0., True)}, {"start": EffectStart(.25, False)},
                {"start": EffectStart(0., False, 2)}, {"start": EffectStart(0., False, None, ((1., True),))},
                {"motion": True}, {"instance": {"emitter.rotation": [1., 0., 0., 0.]}},
                {"component": {"pe.clearOnRestart": False}}, {"component": {"pe.stopWhenEmpty": True}},
                {"component": {"pe.startFromTime": .1}}, {"component": {"pe.repeatsCount": 2}}):
            with self.subTest(options=options):
                self.assertEqual(emit(**options), ([], {"unsupported": 1}))


if __name__ == "__main__":
    unittest.main()
