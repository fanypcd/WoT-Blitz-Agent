"""Keep the emission deadline independent of the maximum particle lifetime."""
import unittest

from test_attachment_particle_rate import EffectStart, export
from export_attachment_particles import _finite_spawn_windows


class ParticleRateTailTest(unittest.TestCase):
    def test_single_key_and_equivalent_constant_survive_the_same_tail(self):
        for spread in (0., .25):
            durations = []
            for number in (60., [2, [[1, 60., 0.]]]):
                rows, stats = export({"number": number, "life": 1., "lifeVariation": spread},
                                     duration=.5, start=EffectStart(0., True, 1))
                self.assertEqual(stats, {"rendered": 1})
                row, = rows
                self.assertEqual(row.get("birthWindow", row.get("spawnWindow")), [0., .5])
                self.assertEqual((row["repeatCount"], row["offset"]), (1, 0.))
                durations.append(row["duration"])
            self.assertEqual(durations, [1.5 + spread] * 2)

    def test_short_curve_does_not_shorten_a_longer_effect_or_shift_start(self):
        rows, stats = export({"life": .5}, duration=3., start=EffectStart(2., True))
        row, = rows
        self.assertEqual(stats, {"rendered": 1})
        self.assertEqual((row["offset"], row["duration"], row["birthWindow"]), (2., 3., [0., .5]))

    def test_do_not_retime_other_birth_windows(self):
        legacy = {"birthWindow": [0., .5], "repeatCount": 1, "life": 1., "lifeVariation": .25,
                  "offset": 0., "duration": .5}
        self.assertEqual(_finite_spawn_windows(legacy), [legacy])


if __name__ == "__main__":
    unittest.main()
