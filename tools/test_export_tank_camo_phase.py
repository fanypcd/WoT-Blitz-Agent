from pathlib import Path
from unittest import TestCase, main
from unittest.mock import patch

from export_tank_camo_phase import phase_for_sources


class PhaseInputTests(TestCase):
    sources = (Path("primary"), Path("fallback-a"), Path("fallback-b"))
    candidate = Path("candidate")
    mismatch = {"tank_id": 17, "stem": "tank", "status": "mismatch"}
    verified = {"tank_id": 17, "stem": "tank", "status": "ok",
                "rows": {"hull": [0.0, 1.0, 0.0, 0.0]}}

    def run_selection(self, results):
        with patch("export_tank_camo_phase.phase_for_tank", side_effect=results) as export:
            result = phase_for_sources(self.sources, 17, "uk", "tank", self.candidate)
        return result, [call.args[0] for call in export.call_args_list]

    def test_primary_match_does_not_use_fallbacks(self):
        result, tried = self.run_selection([self.verified])
        self.assertEqual(result, self.verified)
        self.assertEqual(tried, list(self.sources[:1]))

    def test_verified_fallback_fills_phase(self):
        result, tried = self.run_selection([self.mismatch, self.mismatch, self.verified])
        self.assertEqual(result, {**self.verified, "fallbackSource": 2})
        self.assertEqual(tried, list(self.sources))

    def test_agreeing_fallbacks_keep_the_first_provenance(self):
        result, tried = self.run_selection([self.mismatch, self.verified, self.verified])
        self.assertEqual(result, {**self.verified, "fallbackSource": 1})
        self.assertEqual(tried, list(self.sources))

    def test_disagreeing_matching_fallbacks_are_withheld(self):
        other = {**self.verified, "rows": {"hull": [1.0, 0.0, 0.0, 0.0]}}
        result, tried = self.run_selection([self.mismatch, self.verified, other])
        self.assertEqual(result["status"], "ambiguous_phase")
        self.assertNotIn("rows", result)
        self.assertEqual(tried, list(self.sources))

    def test_no_byte_match_is_withheld(self):
        result, tried = self.run_selection([self.mismatch] * len(self.sources))
        self.assertEqual(result, self.mismatch)
        self.assertEqual(tried, list(self.sources))


if __name__ == "__main__":
    main()
