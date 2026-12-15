"""Bruno Bhai episode writer (scripts/bruno_episode.py). The model is mocked: no network, no key, nothing is posted or queued."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import bruno_episode as be  # noqa: E402

GOOD = {"logline": "Bruno hits his first six.", "beats": ["stance", "six", "ball lands"],
        "captions": [["Bruno Bhai ready!", "DASHX bat haath mein"], ["Ek dum chhakka!", "Ball chhat ke paar"], ["Kaale paws ke paas...", "Part 3 kal"]],
        "voice_lines": ["अबे, देख तगड़ा छक्का!"],
        "video_prompts": [be.REF_START + " of Bruno Bhai, he lifts the bat.", be.REF_START + " of Bruno Bhai, slow motion swing.", be.REF_START + " of Bruno Bhai, ball lands near black paws."],
        "description": ["Bruno Bhai ka pehla chhakka!", "Ball gayi Tiger Bhai ki gali mein."]}
GRADE_OK = {"hook": 8, "clear": 8, "funny": 7, "cliffhanger": 8, "voice": 8, "kid_safe": True, "issue": ""}
GRADE_LOW = dict(GRADE_OK, funny=4, issue="joke is flat")


def fake_ask(replies):
    it = iter(replies)
    calls = []

    def ask(messages, temperature=0.9, max_tokens=4000):
        calls.append(messages)
        r = next(it)
        return (200, json.dumps(r, ensure_ascii=False)) if isinstance(r, dict) else r
    ask.calls = calls
    return ask


class Writer(unittest.TestCase):
    B = be.bible()
    EP2 = next(e for e in B["episodes"] if e["n"] == 2)

    def test_good_episode_is_accepted_without_a_rewrite(self):
        ask = fake_ask([GOOD, GRADE_OK])
        r = be.write_one(self.B, self.EP2, None, ask)
        self.assertEqual(r["status"], "ok")
        self.assertEqual(len(ask.calls), 2)
        self.assertEqual(r["episode"]["title"], "Bruno Bhai ka Pehla Chhakka 😎🏏 | Part 2 | Gully Cricket")
        self.assertTrue(r["episode"]["link"].startswith("https://"))

    def test_weak_grade_gets_at_most_two_rewrites(self):
        ask = fake_ask([GOOD, GRADE_LOW, GOOD, GRADE_LOW, GOOD, GRADE_LOW])
        r = be.write_one(self.B, self.EP2, None, ask)
        self.assertEqual(r["status"], "weak")
        self.assertEqual(len(r["tries"]), be.MAX_TRIES)
        self.assertIn("joke is flat", ask.calls[2][1]["content"])                         # the editor's note goes into the rewrite

    def test_the_best_draft_is_kept_not_the_last(self):
        better = dict(GRADE_LOW, funny=6, hook=9)
        worse = dict(GRADE_LOW, funny=3)
        good2 = dict(GOOD, logline="the better one")
        ask = fake_ask([GOOD, GRADE_LOW, good2, better, GOOD, worse])
        r = be.write_one(self.B, self.EP2, None, ask)
        self.assertEqual(r["episode"]["logline"], "the better one")

    def test_one_six_passes_when_the_average_is_seven(self):
        ask = fake_ask([GOOD, dict(GRADE_OK, hook=6, funny=7, clear=8, cliffhanger=7, voice=7)])
        self.assertEqual(be.write_one(self.B, self.EP2, None, ask)["status"], "ok")

    def test_odd_voice_line_fails_the_grade(self):
        ask = fake_ask([GOOD, dict(GRADE_OK, voice=4), GOOD, GRADE_OK])
        r = be.write_one(self.B, self.EP2, None, ask)
        self.assertEqual(r["status"], "ok")
        self.assertEqual(len(r["tries"]), 2)

    def test_a_shot_that_leaves_the_lane_is_rejected(self):
        bad = json.loads(json.dumps(GOOD))
        bad["video_prompts"][2] = be.REF_START + " of Bruno Bhai, cut to black paws in the next gully."
        self.assertTrue(any("same lane" in p for p in be.problems(bad, 2)))

    def test_series_rules_are_checked_without_a_model(self):
        self.assertEqual(be.problems(GOOD, 2), [])
        bad = json.loads(json.dumps(GOOD))
        bad["captions"][0][0] = "Sheru aa gaya"
        self.assertTrue(any("banned" in p for p in be.problems(bad, 2)))
        bad = json.loads(json.dumps(GOOD))
        bad["captions"] = [["Bruno ready", "bat ready"]] * 3
        probs = be.problems(bad, 2)
        self.assertTrue(any("DASHX" in p for p in probs) and any("Part 3 kal" in p for p in probs))
        bad = dict(GOOD, video_prompts=["A dog plays cricket."] * 3)
        self.assertTrue(any("reference image" in p for p in be.problems(bad, 2)))

    def test_the_finale_ends_with_season_2(self):
        ep10 = next(e for e in self.B["episodes"] if e["n"] == 10)
        self.assertEqual(be.ending_for(ep10), "Season 2 jald")
        fin = dict(GOOD, captions=GOOD["captions"][:2] + [["Aakhri ball...", "Season 2 jald"]])
        self.assertEqual(be.problems(fin, 10, "Season 2 jald"), [])

    def test_unavailable_model_is_recorded_not_invented(self):
        r = be.write_one(self.B, self.EP2, None, fake_ask([(403, "blocked"), (503, "busy"), (503, "busy")]))
        self.assertEqual(r["status"], "weak")
        self.assertEqual([t["http"] for t in r["tries"]], [403, 503, 503])
        self.assertEqual(r["episode"], {})

    def test_main_writes_only_episode_files(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(be, "OUT", Path(d)):
            be.main([2], ask=fake_ask([GOOD, GRADE_OK]))
            self.assertEqual(sorted(p.name for p in Path(d).iterdir()), ["part_2.json", "part_2.md"])
            self.assertIn("Part 2", (Path(d) / "part_2.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
