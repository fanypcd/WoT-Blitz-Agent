"""Keep the emission deadline independent of the maximum particle lifetime."""
import unittest

from test_attachment_particle_rate import EffectStart, export, wind_layer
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

    def test_only_a_restart_clears_the_previous_window(self):
        wind = dict(wind_layer()["forces"][-1], turbulenceLine=0., forceWindBias=1.)
        layer = {"number": 3., "life": 2., "endTime": .5, "forces": [wind]}
        for clear in (False, True):
            for count in (1, 2, 5):
                rows, stats = export(layer, duration=1., start=EffectStart(.25, count == 1, count),
                                     clear=clear, relaxed=False)
                self.assertEqual(stats, {"rendered": len(rows)})
                self.assertTrue(all(row["spawnWindow"] == [0., .5] for row in rows))
                if clear and count > 1:
                    self.assertEqual([(r["offset"], r["duration"], r["repeatCount"]) for r in rows],
                                     [(.25, 1., count - 1), (.25 + count - 1, 2.5, 1)])
                else:
                    self.assertEqual(sum(row["repeatCount"] for row in rows), count)
                    self.assertTrue(all(row["duration"] >= 2.5 for row in rows))
            rows, stats = export(layer, duration=1., start=EffectStart(.25, False), clear=clear, relaxed=False)
            if clear:
                self.assertEqual((rows, stats), ([], {"unsupported": 1}))
            else:
                self.assertEqual(stats, {"rendered": 3})
                self.assertEqual([r["offset"] for r in rows], [.25, 1.25, 2.25])
                for row in rows:
                    self.assertEqual(row["spawnWindow"], [0., .5])
                    self.assertEqual(row["duration"], 3.)
                    self.assertNotIn("repeatCount", row)

    def test_pause_in_emission_is_independent_of_previous_particles(self):
        wind = dict(wind_layer()["forces"][-1], turbulenceLine=0., forceWindBias=1.)
        layer = {"number": 3., "life": 2., "endTime": .5, "forces": [wind]}
        args = dict(start=EffectStart(0., False), duration=1., clear=False, relaxed=False)
        paused, _ = export(layer, **args)
        full, _ = export({**layer, "endTime": 1.}, **args)
        self.assertNotEqual(paused, full)
        births = sorted(r["offset"] + cycle * r["duration"] + (i + 1) / r["count"]
                        for r in paused for cycle in range(2)
                        for i in range(int((r["spawnWindow"][1] - r["spawnWindow"][0]) * r["count"])))
        self.assertEqual(births, [i + 1 / 3 for i in range(6)])
        for change in ({"life": 90.}, {"life": .1}, {"number": 1.}, {"numberVariation": 1.}):
            self.assertEqual(export({**layer, **change}, **args), ([], {"unsupported": 1}))
            legacy = export({**layer, **change}, **{**args, "relaxed": True})
            self.assertEqual(legacy[1].get("approximate_wind_window"), 1)
        self.assertEqual(export(layer, prewarm=.1, **args), ([], {"unsupported": 1}))

    def test_delayed_retained_window_keeps_local_offsets_and_partial_periods(self):
        wind = dict(wind_layer()["forces"][-1], turbulenceLine=0., forceWindBias=1.)
        args = dict(start=EffectStart(.25, False), duration=1., clear=False, relaxed=False)
        layer = {"number": 4., "life": 1.5, "startTime": .125, "endTime": .5, "forces": [wind]}
        rows, stats = export(layer, **args)
        self.assertEqual(stats, {"rendered": 2})
        self.assertEqual([r["offset"] for r in rows], [.25, 1.25])
        for row in rows:
            self.assertEqual((row["duration"], row["spawnWindow"]), (2., [.125, .5]))
            self.assertTrue(row["clearOnRestart"])

    def test_unrepresentable_clearing_wind_preserves_diagnostic(self):
        wind = dict(wind_layer()["forces"][-1], turbulenceLine=0., forceWindBias=1.)
        for changes, warmup in [({}, .1), ({"life": .1}, 0.)]:
            layer = {"number": 10., "life": 2., "endTime": .5, "forces": [wind], **changes}
            args = dict(duration=1., start=EffectStart(0., False, 2), prewarm=warmup)
            self.assertEqual(export(layer, relaxed=False, **args), ([], {"unsupported": 1}))
            self.assertEqual(export(layer, **args)[1]["approximate_wind_window"], 1)

    def test_do_not_retime_other_birth_windows(self):
        legacy = {"birthWindow": [0., .5], "repeatCount": 1, "life": 1., "lifeVariation": .25,
                  "offset": 0., "duration": .5}
        self.assertEqual(_finite_spawn_windows(legacy), [legacy])


if __name__ == "__main__":
    unittest.main()
