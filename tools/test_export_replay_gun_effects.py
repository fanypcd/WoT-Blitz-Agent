"""Recoil author fields and the native HP_gunFire coordinate contract."""
import math
import unittest

from export_replay_gun_effects import muzzle_rows, recoil_rows


class ReplayGunEffectsTests(unittest.TestCase):
    def test_recoil_durations_keep_their_direction_and_zero_distance_is_valid(self):
        source = dict(enabled=True, distance=0.336568, durationBackward=.1, durationForward=.8)
        rows = recoil_rows({'gunRecoil': {
            'gun_01': source, 'gun_02': {**source, 'enabled': False},
            'gun_03': {**source, 'distance': 0},
        }})
        self.assertEqual(rows, {'gun_01': [.336568, .1, .8], 'gun_03': [0, .1, .8]})
        with self.assertRaises(ValueError):
            recoil_rows({'gunRecoil': {'gun_01': {**source, 'durationForward': 0}}})

    def test_hardpoint_is_the_transformed_aabb_center_of_named_marker(self):
        marker = {'name': 'HP_gunFire_01', 'components': {
            '0': {'comp.typename': 'RenderComponent', 'rc.renderObj': {'ro.batches': {
                '0': {'rb.aabbox': {'min': [0, 4, 0], 'max': [2, 8, 2]}},
                '1': {'rb.aabbox': {'min': [-2, 5, 2], 'max': [3, 6, 4]}},
            }}},
            '1': {'comp.typename': 'TransformComponent', 'tc.worldTranslation': [1, 2, 3],
                  'tc.worldRotation': [0, 0, math.sqrt(.5), math.sqrt(.5)]},
        }}
        rows = muzzle_rows({'#hierarchy': [marker, {**marker, 'name': 'HP_fire_02'}]})
        self.assertEqual(list(rows), ['gun_01'])
        for actual, expected in zip(rows['gun_01'], [-5, 2.5, 5]):
            self.assertAlmostEqual(actual, expected)
        self.assertEqual(muzzle_rows({'#hierarchy': [marker, marker]}), {})


if __name__ == '__main__':
    unittest.main()
