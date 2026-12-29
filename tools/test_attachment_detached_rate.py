"""One detached loop owns the source clock and an absolute pose for each group tick."""
from pathlib import Path
import math
import unittest
from unittest.mock import patch

import numpy as np

from export_tank_glb import Glb
from export_attachment_particles import EffectStart, export_attachment_particles
from test_attachment_socket_world_forces import moving


def direction(first=1., mode=0, spread=0.):
    return [2, [[mode, first, 0.], [1, -1., 1.1]], [[1, 0., 0.]], [[1, 0., 0.]], spread, 0., 1.]


def emit(changes=None, *, emitter=None, effect=None, instance=None, gravity=None, pose=moving,
         start=EffectStart(.5, True, 1), collect=True, scheduled=True, count=1, branch=False):
    force = {"forceIsActive": True, "forceType": "grav", "dragForceLine": [9., 0., 0.], "isGlobal": False,
             "dragForceInfinityRange": True, "worldAlign": True, "dragForceTimingType": "ovr_layer",
             "startTime": 0., "endTime": 15., "killParticles": False, **(gravity or {})}
    layer = {"layerType": "particles", "isSingle": False, "isLooped": True, "isLong": True,
             "spritePath": "sprite", "spriteSampler": 0x201155, "activeLODS": [True] * 4,
             "inheritChangesScale": False, "inheritChangesRotation": False, "inheritPosition": False,
             "particleOrientation": 0, "blending": 3, "life": .15, "lifeVariation": .35,
             "velocity": .7, "velocityVariation": 1.8, "number": 55., "numberVariation": 100.,
             "alphaOverLife": [2, [[0, .9, 0.], [1, .5, .5], [1, 0., 1.]]],
             "colorOverLife": [2, *([[[1, 1., 0.]]] * 4)],
             "velocityOverLife": [2, [[1, 6., 0.], [1, .6, 1.]]], "size3d": [.03, .03, 0.],
             "sizeOverLife3ds": [2, [[1, 1., 0.]], [[2, 0., 0., 0., 3.], [1, 1., 1.]], [[1, 0., 0.]]],
             "scaleVelocityBase": 1., "scaleVelocityFactor": 0., "startTime": 0., "loopEndTime": 1000.,
             "endTime": .11999999731779099, "deltaTime": .6000000238418579, "forces": [force], **(changes or {})}
    emitter = {"type": 0, "shortEffect": False, "emissionRange": 35., "emissionVector": direction(),
               "shockwaveMode": 0, "layers": [layer] * count, **(emitter or {})}
    source = {"emitter.position": [1., 0., 0.], "emitter.scale": [1., 1., 1.], **(instance or {})}
    component = {"comp.typename": "ParticleEffectComponent", "pe.effectDuration": 3., "pe.repeatsCount": 1,
                 "pe.clearOnRestart": False, "pe.stopWhenEmpty": False, "pe.inheritScale": False,
                 "pe.startFromTime": 0., "pe.emitters": [source], **(effect or {})}
    owner = {"name": "test", "components": {"0": component}}
    socket = {"name": "mount", "#hierarchy": [owner]}
    binding = {"comp.typename": "SkeletonJointBindingComponent", "map": {"0": {"entityUid": "mount"}}}
    parent = {"name": "root", "components": {"0": binding}, "#hierarchy": [socket]}
    motions = {id(parent): [{"at": 0., "repeats": -1}]} if scheduled else {}
    frames = [[0., 0., .6171875, .6171875, 0., 0., 1., 1.]]
    glb = Glb()
    rows = []
    with (patch("export_attachment_particles._emitter", return_value=emitter),
          patch("export_attachment_particles._atlas", return_value=(b"pixels", frames)),
          patch("export_attachment_particles.particle_socket_poses", return_value={id(owner): pose})):
        regular, sprites, stats = export_attachment_particles(
            {"#hierarchy": [parent]}, Path("effect.sc2.dvpl"), glb, Path("."),
            effect_starts={id(owner): start}, motion_starts=motions,
            branch_nodes={0: 0} if branch else None,
            detached_rate_entries=rows if collect else None, allow_legacy_approximation=True)
    assert not regular and not sprites
    return rows, stats, glb


class DetachedRateTest(unittest.TestCase):
    def test_group_poses_and_curves_are_not_folded_into_the_first_window(self):
        rows, stats, glb = emit()
        self.assertEqual(stats, {"requires_detached_burst_inputs": 1})
        row, = rows
        self.assertEqual((row["birthWindow"], row["repeatCount"], row["duration"]), ([0., 3.], 1, 3.5))
        self.assertEqual(row["constantForces"], [{"mode": 2, "power": [9., 0., 0.], "window": [0., 3.5]}])
        self.assertEqual((row["speed"], row["speedVariation"], row["range"]), (.7, 1.8, math.radians(17.5)))
        self.assertEqual(row["stretchVelocity"], [1., 0.])
        self.assertEqual(row["sizeYSegments"]["keys"][0], [0., 0., 0., 3.])
        self.assertEqual(row["alphaSegments"]["hold"], [1, 0, 0])
        self.assertEqual(row["position"], [0., 0., 0.])
        self.assertFalse(row.keys() & {"mapSingleCycle", "layerLoop", "basis", "emissionBasis", "socketStepPoses"})
        self.assertEqual(glb.samplers[glb.textures[row["texture"]]["sampler"]],
                         {"wrapS": 33071, "wrapT": 33071, "magFilter": 9729, "minFilter": 9729})
        plan = row["detachedBurst"]
        self.assertEqual(plan["variation"], [0., 0., 1.])
        self.assertEqual(plan["direction"][0]["hold"], [1, 0])
        self.assertEqual((plan["schema"], plan["finish"], len(plan["poses"])), (1, 3., 180))
        for tick, pose in enumerate(plan["poses"], 1):
            at = .5 + tick / 60
            self.assertTrue(np.allclose(pose[:3], [at + math.cos(at), math.sin(at), 0.]))
            self.assertAlmostEqual(math.hypot(*pose[3:]), 1.)
            self.assertAlmostEqual(2 * pose[5] * pose[6], math.sin(at))

    def test_rotated_emitter_and_linear_direction_keep_raw_speed(self):
        vector = direction(-2., 1, .2)
        row, = emit(emitter={"emissionVector": vector},
                    instance={"emitter.rotation": [0., 0., 1., 0.]})[0]
        plan = row["detachedBurst"]
        self.assertEqual(row["speed"], .7)
        self.assertEqual(plan["direction"][0]["keys"][0], [0., -2., 1 / 1.1, 1 / 1.1])
        at = .5 + 1 / 60
        self.assertTrue(np.allclose(plan["poses"][0][:3], [at - math.cos(at), -math.sin(at), 0.]))
        self.assertAlmostEqual(2 * plan["poses"][0][5] * plan["poses"][0][6], -math.sin(at))

    def test_bad_sources_cannot_become_exact_or_unmapped_legacy_draws(self):
        external = [0, "host", [2, [[1, 1., 0.]]], 1.]
        cases = [{"changes": {k: v}} for k, v in (
            ("startTime", .01), ("loopEndTime", 2.9), ("deltaVariation", 1.), ("loopVariation", .1),
            ("inheritPosition", True), ("isLong", False), ("number", 0), ("number", 55.5),
            ("numberVariation", 186.), ("life", 3.), ("spin3d", [0., 0., 1.]),
            ("angleVariation3d", [1., 0., 0.]), ("pivotPoint3d", [0., 1., 0.]), ("colorRandom", 0),
            ("alphaOverLife", external), ("velocityOverLife", external), ("sizeOverLife3ds", external),
            ("velocityVariation", -1.), ("scaleVelocityBase", 0.), ("blending", 1), ("enableFog", True),
            ("softParticles", True), ("enableMask", True), ("spriteSampler", 0x201150))]
        cases.extend({"emitter": {k: v}} for k, v in (
            ("emissionVector", direction(mode=1)), ("emissionVector", direction(spread=1.)),
            ("emissionVector", direction(mode=2)), ("emissionVector", external), ("emissionRange", external),
            ("colorOverLife", 0), ("shockwaveMode", 1)))
        cases.extend({"effect": {k: v}} for k, v in (
            ("pe.effectDuration", 3.001), ("pe.effectDuration", 11.), ("pe.startFromTime", .5),
            ("pe.clearOnRestart", True), ("pe.repeatsCount", 2), ("pe.inheritScale", True)))
        cases.extend({"gravity": {k: v}} for k, v in (
            ("worldAlign", False), ("dragForceLine", [-9., 0., 0.]), ("forceType", "drag"),
            ("dragForceTimingType", "ovr_prt"), ("forcePowerLine", [2]), ("killParticles", True)))
        cases.extend([{"instance": {"emitter.rotation": [0., 0., 2., 0.]}},
                      {"instance": {"emitter.scale": [1., 2., 1.]}}, {"pose": None},
                      {"pose": lambda _: np.diag([1., 1., -1., 1.])}, {"pose": lambda _: np.diag([1., 1., 2., 1.])},
                      {"collect": False}, {"scheduled": False}, {"branch": True}, {"start": EffectStart(0., False, 1)}])
        for case in cases:
            with self.subTest(case=case):
                rows, stats, _ = emit(**case)
                self.assertFalse(rows)
                self.assertTrue(stats.get("unsupported"))

    def test_compact_size_keys_match_the_viewer_without_clipping_signed_tangents(self):
        for axis, field in enumerate(("sizeXSegments", "sizeYSegments"), 1):
            for value in (-1., 0., 1., 1e6, 1e6 + 1.):
                for index in (0, 1):
                    with self.subTest(axis=axis, value=value, index=index):
                        size = [2, [[1, 1., 0.], [1, 1., 1.]], [[1, 1., 0.], [1, 1., 1.]], [[1, 0., 0.]]]
                        size[axis][index][1] = value
                        rows, stats, _ = emit({"sizeOverLife3ds": size})
                        if 0 <= value <= 1e6:
                            self.assertEqual(stats, {"requires_detached_burst_inputs": 1})
                            self.assertEqual(len(rows), 1)
                        else:
                            self.assertEqual(rows, [])
                            self.assertEqual(stats, {"unsupported": 1})
            size = [2, [[1, 1., 0.]], [[1, 1., 0.]], [[1, 0., 0.]]]
            size[axis] = [[2, 0., 0., -1., -2.], [1, 1., 1.]]
            rows, stats, _ = emit({"sizeOverLife3ds": size})
            self.assertEqual(stats, {"requires_detached_burst_inputs": 1})
            self.assertEqual(rows[0][field]["keys"][0][-2:], [-1., -2.])

    def test_each_accepted_slot_is_counted_and_the_envelope_is_bounded(self):
        rows, stats, _ = emit(count=17)
        self.assertEqual(len(rows), 16)
        self.assertEqual(stats, {"requires_detached_burst_inputs": 16, "unsupported_detached_burst_budget": 1})

    def test_envelope_is_local_to_the_triggered_state_and_marks_it_partial(self):
        from export_tank_attachments import export_attachment_part

        row, = emit()[0]
        selected = iter([False, False, True])

        def render(*args, detached_rate_entries, **kwargs):
            if not next(selected):
                return [], [], {}
            detached_rate_entries.append(row)
            return [], [], {"requires_detached_burst_inputs": 1}

        scene = {"#hierarchy": [], "#sceneComponents": {"count": 0}}
        with (patch("export_tank_attachments.scene_at", return_value=scene),
              patch("export_tank_attachments.preview_states", return_value=["garage", "battle", "damaged"]),
              patch("export_tank_attachments.export_attachment_particles", side_effect=render),
              patch.object(Glb, "finish", return_value=b"model") as finish,
              patch.object(Path, "write_bytes")):
            asset = export_attachment_part(Path("."), Path("."), "~res:/3d/Tanks/Customization/test.sc2")
        scenes = finish.call_args.kwargs["preview_scenes"]
        self.assertEqual([s["extras"].get("wotbDetachedRates") for s in scenes],
                         [None, None, {"schema": 1, "layers": [row]}])
        self.assertEqual(asset["states"]["damaged"], {"scene": 2, "partial": True})
        self.assertNotIn("ambientParticles", scenes[2]["extras"])
        self.assertFalse(asset["states"]["garage"]["partial"] or asset["states"]["battle"]["partial"])


if __name__ == "__main__":
    unittest.main()
