"""Only a static, unscrolled path stripe can reuse the main UV for noise."""
import unittest

import export_tank_attachments  # Initialize SC2 tooling for standalone test execution.
from export_attachment_particles import _path_stripe, _unproven_noise_uv


class StaticNoiseTests(unittest.TestCase):
    def setUp(self):
        self.layer = dict(layerType="particlesStripe", name="tail", activeLODS=[True] * 4,
                          inheritPosition=False, particleOrientation=32, spritePath="base",
                          spriteSampler=0x201150, blending=3, life=1., startTime=0., endTime=.1,
                          stripeStartSize=.5, stripeLifetime=.25, stripeVertexSpawnStep=.1,
                          enableNoise=True, noisePath="grain", noiseScale=.15, noiseSampler=0x201150,
                          enableNoiseScroll=False, usePerspectiveMapping=False, enableFlow=False,
                          enableFlowAnimation=False, enableUvScale=False, enableUvScroll=False,
                          enableMask=False, enableFrameBlend=False, frameOverLifeEnabled=False)
        self.frames = {"base": [[0, 0, 1, 1, 0, 0, 1, 1]], "grain": [[0, 0, 1, 1, 0, 0, 1, 1]]}

    def bake(self, **change):
        return _path_stripe({**self.layer, **change}, {"type": 0},
                            {"inheritPosition": False, "activeLODS": [True] * 4}, 1.,
                            lambda path, sampler: (int(path == "grain"), self.frames[path]), None)

    def test_baked_paths_keep_their_material_and_emit_no_internal_markers(self):
        rows = [dict(self.bake(blending=b), parentPath=[[0., 0., 0.]]) for b in (1, 3)]
        self.assertEqual(_unproven_noise_uv(rows), 0)
        for row in rows:
            self.assertEqual(row["noise"], {"texture": 1, "strength": .15})
            self.assertFalse(any(k.startswith("_") for k in row))

    def test_unknown_channels_and_non_baked_rows_still_count(self):
        exact = dict(self.bake(), parentPath=[[0., 0., 0.]])
        flight = dict(self.bake(), flight={})
        changed_uv = dict(self.bake(enableUvScale=True), parentPath=[[0., 0., 0.]])
        del self.layer["enableNoiseScroll"]
        unknown = dict(self.bake(), parentPath=[[0., 0., 0.]])
        self.assertEqual(_unproven_noise_uv([exact, unknown, flight, changed_uv, {}]), 3)
        for row in (exact, unknown, flight, changed_uv):
            self.assertFalse(any(k.startswith("_") for k in row))

    def test_reject_unexpressed_fields_and_atlases(self):
        for change in ({"noiseScale": True}, {"noiseScale": float("inf")}, {"noiseScaleVariation": .1},
                       {"noiseScaleOverLife": .5}, {"noiseSampler": 0x201155}, {"spriteSampler": 0x201155},
                       {"enableNoiseScroll": True}, {"usePerspectiveMapping": True}, {"enableFlow": True}):
            self.assertIsNone(self.bake(**change), change)
        for key in self.frames:
            original = self.frames[key]
            for bad in ([[0, 0, .75, 1]], original * 2):
                self.frames[key] = bad
                self.assertIsNone(self.bake(), key)
            self.frames[key] = original


if __name__ == "__main__":
    unittest.main()
