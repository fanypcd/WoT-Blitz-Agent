"""Contract checks for stationary timed mesh emitters."""
import unittest

import numpy as np

from export_tank_glb import Glb  # Initializes the SC2 reader path for standalone CI.
from attachment_particle_timeline import single_sprite_motion, timed_mesh_entries
from export_attachment_particles import _native_mesh_sampler, _particle_segments


class MeshTimelineTests(unittest.TestCase):
    def test_sampler_preserves_independent_wrap_minification_and_magnification(self):
        glb = Glb()
        for sampler, s, t, minimum, maximum in ((0x201150, 10497, 10497, 9729, 9729),
                                               (0x201154, 10497, 33071, 9729, 9729),
                                               (0x201015, 33071, 33071, 9728, 9728),
                                               (0x20115a, 33648, 33648, 9729, 9729),
                                               (0x201540, 10497, 10497, 9985, 9729),
                                               (0x201900, 10497, 10497, 9986, 9729)):
            texture = glb.image(("test", sampler), b"fixture", "image/png")
            _native_mesh_sampler(glb, texture, sampler)
            self.assertEqual(glb.samplers[glb.textures[texture]["sampler"]],
                             dict(wrapS=s, wrapT=t, magFilter=maximum, minFilter=minimum))
        for sampler in (None, 0x201153, 0x2011d0, 0x201d50, 0x301150):
            with self.assertRaises(ValueError):
                _native_mesh_sampler(glb, texture, sampler)

    def entry(self, emitter=None, **changes):
        base = dict(particleOrientation=8, cullMode=2, blending=3, inheritPosition=True,
                    inheritChangesRotation=True, startTime=0., endTime=1., life=2., isSingle=True)
        return timed_mesh_entries({**base, **changes}, emitter or {"type": 0}, np.eye(4), np.zeros(3),
                                  1., 100000., 0., _particle_segments)

    def test_long_lives_and_random_replacement_keep_compact_authored_curves(self):
        ramp = [[1, 0., 0.], [1, 1., 1.]]
        changes = dict(life=10000., lifeVariation=50., isLooped=True, deltaTime=2., loopEndTime=50000.,
                       cullMode=1, blending=2, angle3d=[90., 0., 0.], sizeVariation3d=[.5, .5, 1.],
                       spinOverLife3ds=[2, ramp, ramp, ramp], colorOverLife=[2, ramp, ramp, ramp, ramp],
                       enableUvScroll=True, uvScrollSpeed=[1., 0.], uvScrollSpeedVariation=[1., 2.],
                       enableNoise=True, noiseScale=2., noiseScaleOverLife=[2, ramp])
        entry, = self.entry(**changes)
        self.assertEqual(self.entry(**changes), [entry])
        self.assertTrue(entry["backSide"])
        self.assertEqual(entry["blend"], "rgb-add")
        motion = entry["motion"]
        self.assertEqual(motion["schema"], 2)
        self.assertEqual(motion["loop"], {"gap": 2., "finish": 50000.})
        self.assertNotIn("keys", motion)
        self.assertEqual(motion["angle"]["base"][0], np.pi / 2)
        self.assertEqual(motion["size"]["spread"], [.5, .5, 1.])
        self.assertEqual(motion["spin"]["curves"][0], motion["color"][0])
        self.assertEqual(motion["noise"]["curves"][0], entry["alphaSegments"])
        self.assertEqual(motion["uvScrollSpeed"]["spread"], [1., 2.])

    def test_rate_ticks_exclude_exact_start_and_include_exact_end(self):
        def ticks(start, end):
            rows = self.entry(isSingle=False, startTime=start, endTime=end, number=60.)
            return [row["motion"]["birthTick"] for row in rows or ()]
        self.assertEqual(ticks(2.05, 2.1), [124, 125, 126])
        self.assertEqual(ticks(2., 2.05), [121, 122, 123])
        self.assertEqual(ticks(2., np.nextafter(2.05, 0.).item()), [121, 122])
        self.assertEqual(ticks(np.nextafter(2.05, 0.).item(), 2.05), [123])
        self.assertEqual(ticks(2.05, np.nextafter(2.05, 3.).item()), [])

    def test_point_and_rect_finite_rate_births_are_distinct_and_bounded(self):
        rows = self.entry({"type": 1, "size": [2., 3., 4.]}, isSingle=False, number=3.)
        self.assertEqual([r["motion"]["birthTick"] for r in rows], [20, 40, 60])
        self.assertEqual(len({r["motion"]["seed"] for r in rows}), 3)
        self.assertEqual(rows[1]["motion"]["box"], [2., 0., 0., 0., 3., 0., 0., 0., 4.])
        self.assertIsNone(self.entry(isSingle=False, number=65.))
        self.assertIsNone(self.entry(isSingle=False, number=1., isLooped=True))
        self.assertIsNone(self.entry({"type": 1, "size": [1., 1., 1.], "emissionVector": [1., 0., 0.]}))

    def test_malformed_unsupported_or_unbounded_layers_remain_diagnostics(self):
        for change in (dict(isLooped=True, deltaVariation=.1), dict(deltaTime=-1., isLooped=True, loopEndTime=3.),
                       dict(enableVertexAnimation=True), dict(enableNoise=True, noiseScaleOverLife=[2, []]),
                       dict(lifeVariation=-1.), dict(life=0.), dict(life=float("nan")), dict(size3d=[1., 1.]),
                       dict(velocity=1.), dict(velocityVariation=1.), dict(size3d=[2, [], [], []]),
                       dict(endTime=.001), dict(isLooped=True, life=.01, loopEndTime=100000.),
                       dict(colorOverLife=[2, [], [], [], []]), dict(inheritPosition=False),
                       dict(blending=8), dict(cullMode=3), dict(particleOrientation=4)):
            with self.subTest(change=change):
                self.assertIsNone(self.entry(**change))

class SpriteTimelineTests(unittest.TestCase):
    def test_single_birth_variation_uses_the_same_bounded_loop_as_meshes(self):
        layer = dict(name="test", inheritPosition=True, inheritChangesRotation=True, isSingle=True,
                     startTime=0., endTime=.1, life=.5, lifeVariation=.2, size3d=[1., 1., 1.],
                     isLooped=True, deltaTime=3., deltaVariation=1., loopEndTime=10000.)
        emitter = {"type": 0, "emissionVector": [0., 0., -1.]}
        def motion(**changes):
            return single_sprite_motion({**layer, **changes}, emitter, 2., 10000., _particle_segments)
        result = motion()
        self.assertEqual(result["loop"], {"gap": 3., "activeSpread": 0., "gapSpread": 1., "finish": 10000.})
        self.assertIsNone(motion(deltaTime=0., endTime=.01))
        self.assertIsNone(motion(life=6.))
        self.assertIsNone(motion(velocity=float("nan")))
        self.assertIsNone(motion(inheritChangesRotation=False))
        drag = {"forceType": "drag", "dragForceInfinityRange": True, "startTime": 0.,
                "endTime": 1., "dragForceLine": [2., 2., 2.]}
        self.assertIsNone(motion(forces=[drag]))
        self.assertIsNone(motion(isLooped=False, forces=[{**drag, "dragForceLine": [1., 2., 2.]}]))
        row = motion(isLooped=False, velocity=1., forces=[drag], angleVariation3d=[90., 0., 0.])
        self.assertEqual(row["drag"], [2.])
        self.assertEqual(row["speed"], 2.)
        self.assertEqual(row["angle"]["spread"][0], np.pi / 2)


class StationaryChildTests(unittest.TestCase):
    def test_inner_point_group_preserves_parent_size_at_the_first_child_update(self):
        from attachment_particle_bursts import stationary_burst
        ramp = [[1, 0., 0.], [1, 2., 1.]]
        lod = [True] * 4
        child = dict(layerType="particles", isSingle=False, inheritPosition=True, particleOrientation=1,
                     startTime=0., endTime=.1, life=.2, activeLODS=lod, number=60., size3d=[1., 2., 0.],
                     blending=3, spritePath="child", alphaOverLife=[2, [[0, 1., 0.], [1, 0., .5]]])
        inner = dict(type=0, shockwaveMode=0, layers=[child])
        parent = dict(inheritPosition=True, isSingle=True, startTime=1., endTime=1.1, life=.1, activeLODS=lod,
                      size3d=[1., 2., 0.], sizeOverLife3ds=[2, ramp, ramp, ramp], innerEmitter=inner)
        def rows(**changes):
            return stationary_burst({**parent, **changes}, {"type": 0}, 3., .25, np.eye(4), np.zeros(3), None,
                                    lambda _: (7, [[0., 0., 1., 1., 0., 0., 1., 1.]]))
        result, = rows()
        self.assertAlmostEqual(result["offset"], 1.25 + 1 / 60)
        later, = rows(startTime=2.05, endTime=2.1)
        self.assertEqual(later["offset"], .25 + 124 / 60)
        self.assertFalse(rows(startTime=2.05, endTime=2.051))
        self.assertTrue(result["parentBurst"]["sameTick"])
        self.assertEqual(result["alphaSegments"]["hold"], [1, 0])
        self.assertEqual(result["parentBurst"]["scale"][0]["keys"][0][1], 0.)
        self.assertFalse(rows(velocity=.1))
        self.assertFalse(rows(endTime=2.))
        self.assertFalse(rows(innerEmitter={**inner, "layers": [child, {**child, "enableFog": True}]}))


if __name__ == "__main__":
    unittest.main()
