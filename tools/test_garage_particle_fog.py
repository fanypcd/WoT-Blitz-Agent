"""Particle fog requests remain conditional on a verified garage host."""
from pathlib import Path
import tempfile
import unittest

from test_attachment_particle_rate import export
from export_attachment_particles import _mark_environment_fog
from export_tank_garage import garage_particle_fog


def profile(directory, **fields):
    component = {"comp.typename": "SceneRenderConfigComponent", "VERTEX_FOG": True,
                 "fogColor": [.25, .75, 1.1, 1.], "fogDensity": .002, **fields}
    scene = {"#sceneComponentSets": {"Default": [component]}}
    return garage_particle_fog(scene, directory)


class GarageParticleFogTest(unittest.TestCase):
    def test_static_distance_only_profiles_keep_the_raw_color_and_limit(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            self.assertEqual(profile(directory),
                             dict(mode="exponential", color=[.25, .75, 1.1], density=.002, limit=1.))
            self.assertEqual(profile(directory, FOG_LINEAR=True, fogStart=12., fogEnd=60., fogLimit=.7),
                             dict(mode="linear", color=[.25, .75, 1.1], start=12., end=60., limit=.7))
            self.assertEqual(profile(directory, VERTEX_FOG=False), dict(mode="off"))
            for invalid in ({"VERTEX_FOG": 1}, {"FOG_ATMOSPHERE": True}, {"FOG_HALFSPACE": True},
                            {"fogLimit": 1.1}, {"fogDensity": -1.}, {"fogDensity": True},
                            {"fogColor": [0., 1., float("nan"), 1.]}, {"FOG_LINEAR": True},
                            {"FOG_LINEAR": True, "fogStart": 5., "fogEnd": 5.}):
                self.assertIsNone(profile(directory, **invalid))
            (directory / "blitz").mkdir()
            (directory / "blitz/dynamic_fog.yaml.dvpl").write_bytes(b"")
            self.assertIsNone(profile(directory))

    def test_layer_request_is_preserved_only_for_a_boolean_flag(self):
        for value in (False, True):
            rows, stats = export({"enableFog": value})
            self.assertEqual(stats, {"rendered": 1})
            self.assertEqual(rows[0].get("environmentFog"), True if value else None)
        for kind in ("mesh", "sprite", "stripe", "rate"):
            rows = [{}, {}]
            _mark_environment_fog({"enableFog": True}, rows, {}, kind)
            self.assertEqual(rows, [{"environmentFog": True}] * 2)
            stats = {"unsupported_" + kind + "_fog": 0}
            _mark_environment_fog({"enableFog": "disabled"}, [{}], stats, kind)
            self.assertEqual(list(stats.values()), [1])


if __name__ == "__main__":
    unittest.main()
