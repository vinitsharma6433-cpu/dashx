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
        "captions": [["Bruno Bhai ready!", "DASHX bat haath mein"], ["Ek dum chhakka!", "Ball chhat ke paar"], ["Ball wapas aa gayi!", "Bruno Bhai ne pakdi"]],
        "voice_lines": ["अबे, देख तगड़ा छक्का!"],
        "video_prompts": [be.REF_START + " of Bruno Bhai, he lifts the bat.", be.REF_START + " of Bruno Bhai, slow motion swing.", be.REF_START + " of Bruno Bhai, ball lands near black paws."],
        "description": ["Bruno Bhai ka pehla chhakka!", "Ball gayi aur wapas bhi aayi."]}
GRADE_OK = {"hook": 8, "clear": 8, "funny": 7, "ending": 8, "kid_safe": True, "issue": ""}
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
        r = be.write_one(self.B, self.EP2, ask)
        self.assertEqual(r["status"], "ok")
        self.assertEqual(len(ask.calls), 2)
        self.assertEqual(r["episode"]["title"], "Bruno Bhai ka Pehla Chhakka 😎🏏 | Gully Cricket")
        self.assertTrue(r["episode"]["link"].startswith("https://"))

    def test_weak_grade_gets_exactly_one_rewrite(self):
        ask = fake_ask([GOOD, GRADE_LOW, GOOD, GRADE_LOW])
        r = be.write_one(self.B, self.EP2, ask)
        self.assertEqual(r["status"], "weak")
        self.assertEqual(len(r["tries"]), 2)
        self.assertIn("joke is flat", ask.calls[2][1]["content"])                         # the editor's note goes into the rewrite

    def test_series_rules_are_checked_without_a_model(self):
        self.assertEqual(be.problems(GOOD), [])
        bad = json.loads(json.dumps(GOOD))
        bad["captions"][0][0] = "Sheru aa gaya"
        self.assertTrue(any("banned" in p for p in be.problems(bad)))
        bad = json.loads(json.dumps(GOOD))
        bad["captions"] = [["Bruno ready", "bat ready"]] * 3
        self.assertTrue(any("DASHX" in p for p in be.problems(bad)))
        bad = dict(GOOD, video_prompts=["A dog plays cricket."] * 3)
        self.assertTrue(any("reference image" in p for p in be.problems(bad)))

    def test_an_ending_that_waits_for_another_video_is_rejected(self):
        for line in ("Part 3 kal", "Season 2 jald", "Baaki kal dekho", "To be continued", "Agli video mein"):
            bad = dict(GOOD, captions=GOOD["captions"][:2] + [["Aakhri ball...", line]])
            self.assertTrue(any("not complete" in p for p in be.problems(bad)), line)
        for key, value in (("voice_lines", ["अगले भाग में देखो!"]), ("description", ["Bruno ka chhakka!", "Part 2 jaldi."])):
            self.assertTrue(any("not complete" in p for p in be.problems(dict(GOOD, **{key: value}))), key)

    def test_an_unfinished_story_fails_the_grade(self):
        low = dict(GRADE_OK, ending=4, issue="story stops in the middle")
        r = be.write_one(self.B, self.EP2, fake_ask([GOOD, low, GOOD, low]))
        self.assertEqual(r["status"], "weak")

    def test_every_title_is_one_story_without_a_part_number(self):
        for ep in self.B["episodes"]:
            self.assertNotRegex(be.title_for(self.B, ep), be.NOT_FINISHED)
        msg = be.prompt(self.B, self.EP2)
        self.assertIn("one whole story", msg[0]["content"])
        self.assertNotIn("kal'", msg[0]["content"] + msg[1]["content"])

    def test_unavailable_model_is_recorded_not_invented(self):
        r = be.write_one(self.B, self.EP2, fake_ask([(403, "blocked"), (503, "busy")]))
        self.assertEqual(r["status"], "weak")
        self.assertEqual([t["http"] for t in r["tries"]], [403, 503])
        self.assertEqual(r["episode"], {})

    def test_main_writes_only_episode_files(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(be, "OUT", Path(d)):
            be.main([2], ask=fake_ask([GOOD, GRADE_OK]))
            self.assertEqual(sorted(p.name for p in Path(d).iterdir()), ["part_2.json", "part_2.md"])
            self.assertIn("Bruno Bhai ka Pehla Chhakka", (Path(d) / "part_2.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
