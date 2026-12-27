"""Angle variation is sampled twice for a jittered billboard."""

import math
import unittest

from test_attachment_particle_rate import export, wind_layer
from export_attachment_particles import _rate_sprite_layer


def variation(z=0., amplitude=35.):
    return [2, [[1, 0., 0.]], [[1, 0., 0.]], [[1, z, 0.]], 0., 0., amplitude]


class RotationVariationTest(unittest.TestCase):
    def test_retains_the_base_and_random_amplitude_separately(self):
        for z in (0., -12.):
            value = variation(z)
            rows, stats = export({"number": 10., "endTime": .4, "angleVariation3d": value,
                                  "pivotPoint3d": [0., -.5, 0.]}, relaxed=False)
            self.assertEqual(stats, {"rendered": 1})
            row, = rows
            self.assertEqual(row["rotationVariation"], math.radians(z))
            self.assertEqual(row["rotationVariationJitter"], math.radians(35.))
            self.assertEqual(row["pivot"], [0., -.5])
            self.assertEqual(value, variation(z))

    def test_legacy_vectors_and_non_opted_in_map_callers(self):
        rows, _ = export({"number": 10., "angleVariation3d": [0., 0., 24.]})
        self.assertEqual(rows[0]["rotationVariation"], math.radians(24.))
        self.assertNotIn("rotationVariationJitter", rows[0])
        rate = _rate_sprite_layer({"layerType": "particles", "particleOrientation": 1,
                                   "angleVariation3d": variation()})
        self.assertEqual(rate["angleVariation3d"], variation())
        self.assertNotIn("_rotationVariationJitter", rate)

    def test_unsupported_axes_and_force_combinations_remain_visible(self):
        zero = [[1, 0., 0.]]
        bad = [variation()[:-1], variation(amplitude=-1.), variation(amplitude=math.nan),
               variation(amplitude=True), variation(math.inf), variation(amplitude=1e100),
               [*variation()[:4], 0., 3., 35.], [2, zero, zero, [[True, 0., 0.]], 0., 0., 35.],
               [2, [[1, 2., 0.]], zero, zero, 0., 0., 35.],
               [2, zero, zero, [[1, 0., 0.], [1, 10., 1.]], 0., 0., 35.],
               [2, zero, zero, [[0, 0., 0.]], 0., 0., 35.]]
        changes = [{"angleVariation3d": value} for value in bad]
        wind = wind_layer()["forces"][-1]
        drag = {**wind, "forceType": "drag", "dragForceLine": [.1, .1, .1], "turbulenceLine": 0.}
        changes += [{"forces": [drag, wind]}, {"isLong": True},
                    {"particleOrientation": 2}, {"applyGlobalForces": True}, {"enableNoise": True}]
        for change in changes:
            with self.subTest(change=change):
                rows, stats = export({"number": 10., "angleVariation3d": variation(), **change})
                self.assertEqual(rows, [])
                self.assertEqual(stats, {"unsupported": 1})


if __name__ == "__main__":
    unittest.main()
