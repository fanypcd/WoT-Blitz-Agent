"""A held terminal key has no outgoing interpolation interval."""
import unittest

import export_tank_attachments  # Initialize the exporter tool paths.
from export_attachment_particles import _sprite_size_curve


class SpriteSizesTest(unittest.TestCase):
    def test_fixed_xy_and_zero_z(self):
        self.assertEqual(_sprite_size_curve([3., 2., 0.]), [[[0., 3., 0., 0.]], [[0., 2., 0., 0.]]])
        for raw in ([1, 2], [-1, 1, 0], [1, float("inf"), 0], [True, 0, 0]):
            self.assertIsNone(_sprite_size_curve(raw))

    def test_allow_only_terminal_step(self):
        first = [[2, 1., 0., -.08, -18.], [0, 0., 1.]]
        second = [[1, 1., 0.]]
        self.assertEqual(_sprite_size_curve([2, first, second, second]),
                         [[[0., 1., -.08, -18.], [1., 0., 0., 0.]], [[0., 1., 0., 0.]]])
        self.assertIsNone(_sprite_size_curve([2, [[0, 1., 0.], [1, 0., 1.]], second, second]))
        self.assertIsNone(_sprite_size_curve([2, [[1, 1., 0.], [4, 0., 1., 0., 0.]], second, second]))


if __name__ == "__main__":
    unittest.main()
