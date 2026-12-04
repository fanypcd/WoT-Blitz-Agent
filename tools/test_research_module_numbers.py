import unittest
import xml.etree.ElementTree as ET
import struct
import tempfile
import zlib
from pathlib import Path

from export_research_loadout import export_module_kind
from extract_vehicles import Extractor


class ModuleNumbersTest(unittest.TestCase):
    def test_collector_tag_survives_a_later_zero_price(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            vehicles = root / "XML/item_defs/vehicles/usa"
            vehicles.mkdir(parents=True)
            for name, data in (("list", b"<root><Demo><id>1</id><level>8</level><price>7500<gold/></price>"
                                  b"<price>0</price><tags>mediumTank collectible</tags></Demo></root>"),
                               ("Demo", b"<root><hull><weight>100</weight></hull></root>")):
                footer = struct.pack("<IIII4s", len(data), len(data), zlib.crc32(data), 0, b"DVPL")
                (vehicles / (name + ".xml.dvpl")).write_bytes(data + footer)
            tank = Extractor(root).extract_tank("usa", "Demo")
            self.assertTrue(tank["is_collector"])
            self.assertFalse(tank["is_premium"])

    def test_last_inline_occurrence_matches_the_vehicle_resolver(self):
        root = ET.fromstring("<v><engines><Engine><power>450</power><power>0</power></Engine></engines></v>")
        rows = export_module_kind(root, "engines", None, {}, {}, "usa",
                                  ids_map={"Engine": 1}, shared_map={})
        self.assertEqual(rows[0]["stats"]["power"], 0.0)

    def test_inline_zero_missing_and_shared_values_in_exported_module(self):
        root = ET.fromstring("<vehicle><engines><Engine><power>0</power></Engine></engines></vehicle>")
        shared = ET.fromstring("<Engine><power>450</power><weight>300</weight></Engine>")
        rows = export_module_kind(root, "engines", None, {}, {}, "germany",
                                  ids_map={"Engine": 7}, shared_map={"Engine": shared})
        self.assertEqual(rows[0]["stats"]["power"], 0.0)
        self.assertEqual(rows[0]["stats"]["weight"], 300.0)
        self.assertIsNone(rows[0]["stats"]["fireStartingChance"])

    def test_fixed_turret_keeps_zero_weight_without_shared_definition(self):
        root = ET.fromstring("<vehicle><turrets0><StuGIII_0><weight>0</weight></StuGIII_0></turrets0></vehicle>")
        rows = export_module_kind(root, "turrets", None, {}, {}, "germany",
                                  ids_map={"StuGIII_0": 1}, shared_map={})
        self.assertEqual(rows[0]["stats"]["weight"], 0.0)


if __name__ == "__main__":
    unittest.main()
