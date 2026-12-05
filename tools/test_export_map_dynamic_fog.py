"""Client dynamic fog property track contract."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from export_map_dynamic_fog import decode_dynamic_fog, load_dynamic_fog


AUTHORED_FOG = """
fogStart:
  - {delay: 0, value: -400}
  - {delay: 90, value: -400}
  - {delay: 30, value: -250}
fogEnd:
  - {delay: 0, value: 700}
  - {delay: 120, value: 250}
"""


class DynamicFogTest(unittest.TestCase):
    def test_uses_cumulative_delay_for_each_property(self):
        self.assertEqual(decode_dynamic_fog(AUTHORED_FOG), {
            "countdownStart": 420,
            "fogStart": [[0, -400], [90, -400], [120, -250]],
            "fogEnd": [[0, 700], [120, 250]],
        })

    def test_uses_the_client_resource_path(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "dynamic_fog.yaml").write_text(AUTHORED_FOG, encoding="utf-8")
            self.assertIsNone(load_dynamic_fog(root))
            (root / "blitz").mkdir()
            (root / "blitz" / "dynamic_fog.yaml").write_text(AUTHORED_FOG, encoding="utf-8")
            self.assertEqual(load_dynamic_fog(root), decode_dynamic_fog(AUTHORED_FOG))

    def test_rejects_ambiguous_or_invalid_tracks(self):
        for invalid in (
            AUTHORED_FOG.replace("delay: 0", "delay: 1"),
            AUTHORED_FOG.replace("delay: 30", "delay: 0"),
            AUTHORED_FOG.replace("delay: 30", "delay: true"),
            AUTHORED_FOG.replace("value: 250", "value: .inf"),
            AUTHORED_FOG.replace("fogEnd", "unsupported"),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                decode_dynamic_fog(invalid)


if __name__ == "__main__":
    unittest.main()
