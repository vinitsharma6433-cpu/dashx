"""Bruno queue step (scripts/bruno_queue.py): the switch is OFF by default and the checks block weak or failed reels."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import bruno_queue as bq  # noqa: E402

EP = {"title": "Bruno Bhai ka Pehla Chhakka 😎🏏 | Part 2 | Gully Cricket", "captions": [["Bruno Bhai ready!", "DASHX swag on!"], ["Ball gayi", "Part 3 kal"]],
      "description": ["Bruno Bhai ka pehla chhakka!", "Ball gayi agli gali."]}
OK = {"qc_pass": True, "episode_status": "ok"}


class QueueStep(unittest.TestCase):
    def test_good_reel_is_eligible_and_part_numbers_are_allowed(self):
        self.assertEqual(bq.check(2, OK, EP, {"posts": []}), [])

    def test_failed_qc_weak_grade_and_duplicates_are_blocked(self):
        self.assertIn("QC did not pass", bq.check(2, {**OK, "qc_pass": False}, EP, {"posts": []}))
        self.assertTrue(any("weak" in r for r in bq.check(2, {**OK, "episode_status": "weak"}, EP, {"posts": []})))
        q = {"posts": [{"media": "https://x/social/bruno-bhai-part-2.mp4"}]}
        self.assertIn("already in the queue", bq.check(2, OK, EP, q))

    def test_price_words_are_blocked(self):
        bad = {**EP, "description": ["Sirf 99 rupaye ki best ball", "x"]}
        self.assertTrue(any(r.startswith("word rule") for r in bq.check(2, OK, bad, {"posts": []})))

    def test_entry_has_the_poster_shape(self):
        e = bq.entry_for(2, EP, "2026-12-10T17:30:00+05:30")
        self.assertEqual(list(e), ["title", "yt_title", "media", "when", "networks", "caption", "captions", "comments", "status"])
        self.assertTrue(e["media"].endswith("/social/bruno-bhai-part-2.mp4"))
        self.assertEqual(e["status"], "scheduled")


if __name__ == "__main__":
    unittest.main()
