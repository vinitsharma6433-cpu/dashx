"""Bruno Bhai series bible (reelfactory/series/bruno_bhai.json)."""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
B = json.loads((ROOT / "series" / "bruno_bhai.json").read_text(encoding="utf-8"))


class Bible(unittest.TestCase):
    def test_season_one_has_ten_numbered_episodes(self):
        self.assertEqual([e["n"] for e in B["episodes"]], list(range(1, 11)))
        self.assertEqual(B["season_title"], "Bruno Bhai ki Gali")

    def test_reference_image_and_font_exist(self):
        self.assertTrue((ROOT.parent / B["reference_image"]).exists())
        self.assertTrue((ROOT / "fonts" / "poppins" / "Poppins-Bold.ttf").exists())
        self.assertIn("SIL OPEN FONT LICENSE", (ROOT / "fonts" / "poppins" / "OFL.txt").read_text(encoding="utf-8"))

    def test_series_rules_are_written_down(self):
        rules = " ".join(B["rules"]).lower()
        for word in ("sheru", "cricketer", "religion", "kid-safe", "captions"):
            self.assertIn(word, rules)
        self.assertNotIn("sheru", json.dumps(B["episodes"]).lower())

    def test_one_story_one_short(self):
        plan = json.dumps([B["formula"], B["title_format"], B["episodes"]]).lower()
        for word in ("cliffhanger", "part", "season", "jald"):
            self.assertNotIn(word, plan)
        self.assertIn("one story, one short", " ".join(B["rules"]).lower())

    def test_tiger_bhai_stays_off_screen_without_a_reference(self):
        tiger = next(c for c in B["cast"] if c["name"] == "Tiger Bhai")
        self.assertIsNone(tiger["reference_image"])
        self.assertIn("off-screen", tiger["no_reference_rule"])


if __name__ == "__main__":
    unittest.main()
