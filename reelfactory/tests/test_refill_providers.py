"""Groq-first story writer with Gemini fallback (scripts/refill_bank.py). Every HTTP call is mocked: no network, no key."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import refill_bank as rb  # noqa: E402

OK = json.dumps({"choices": [{"message": {"content": "## Story | कहानी"}}]})


class Base(unittest.TestCase):
    def setUp(self):
        self.calls = []
        for name, val in (("GROQ", {"n": 0, "cap": 40, "idx": 0, "quota_hit": False}), ("FAIL5", {"streak": 0, "stopped": False}),
                          ("CALLS", {"n": 0, "cap": 12}),
                          ("STATE", {"models": ["gemini-x"], "idx": 0, "quota_hit": False, "last_raw": "", "net_retried": True, "native_tried": True})):
            p = mock.patch.object(rb, name, val)
            p.start()
            self.addCleanup(p.stop)
        for name, val in (("GROQ_KEY", "gsk_fake"), ("KEY", "gem_fake"), ("SLEEP", lambda s: None)):
            p = mock.patch.object(rb, name, val)
            p.start()
            self.addCleanup(p.stop)

    def answers(self, groq, gemini):
        """groq / gemini: lists of HTTP codes answered in turn."""
        g, m = iter(groq), iter(gemini)

        def fake(url, body, timeout, headers=None, provider="gemini"):
            (rb.GROQ if provider == "groq" else rb.CALLS)["n"] += 1
            code = next(g) if provider == "groq" else next(m)
            self.calls.append((provider, (body or {}).get("model"), code))
            if code == 429:
                (rb.GROQ if provider == "groq" else rb.STATE)["quota_hit"] = True
            return code, OK if code == 200 else "server says no"
        p = mock.patch.object(rb, "http", fake)
        p.start()
        self.addCleanup(p.stop)


class Providers(Base):
    def test_groq_writes_first_with_a_large_model(self):
        self.answers([200], [])
        self.assertEqual(rb.ask([{"role": "user", "content": "x"}])[0], 200)
        self.assertEqual(self.calls, [("groq", "openai/gpt-oss-120b", 200)])
        self.assertEqual(rb.STATE["provider"], "groq/openai/gpt-oss-120b")
        self.assertFalse(any("8b" in m.lower() for m in rb.GROQ_MODELS))

    def test_gemini_takes_over_when_groq_fails(self):
        self.answers([503], [200])
        self.assertEqual(rb.ask([{"role": "user", "content": "x"}])[0], 200)
        self.assertEqual([c[0] for c in self.calls], ["groq", "gemini"])
        self.assertEqual(rb.STATE["provider"], "gemini/gemini-x")

    def test_unknown_groq_model_moves_to_the_next_large_one(self):
        self.answers([404, 200], [])
        rb.ask([{"role": "user", "content": "x"}])
        self.assertEqual([c[1] for c in self.calls], ["openai/gpt-oss-120b", "llama-3.3-70b-versatile"])

    def test_two_all_provider_server_errors_in_a_row_stop_the_run(self):
        self.answers([503, 500, 200], [502, 503, 200])
        msg = [{"role": "user", "content": "x"}]
        self.assertEqual(rb.ask(msg)[0], 502)
        self.assertFalse(rb.FAIL5["stopped"])
        rb.ask(msg)
        self.assertTrue(rb.FAIL5["stopped"])
        self.assertEqual(rb.calls_left(), 0)
        self.assertEqual(rb.ask(msg)[0], -1)
        self.assertEqual(len(self.calls), 4)                        # nothing was called after the stop

    def test_a_success_in_between_resets_the_streak(self):
        self.answers([503, 200, 503], [503, 503])
        msg = [{"role": "user", "content": "x"}]
        rb.ask(msg); rb.ask(msg); rb.ask(msg)
        self.assertFalse(rb.FAIL5["stopped"])

    def test_groq_quota_answer_leaves_gemini_working(self):
        self.answers([429], [200, 200])
        msg = [{"role": "user", "content": "x"}]
        self.assertEqual(rb.ask(msg)[0], 200)
        self.assertEqual(rb.ask(msg)[0], 200)
        self.assertEqual([c[0] for c in self.calls], ["groq", "gemini", "gemini"])

    def test_without_a_groq_key_it_is_gemini_only_as_before(self):
        with mock.patch.object(rb, "GROQ_KEY", ""):
            self.answers([], [200])
            rb.ask([{"role": "user", "content": "x"}])
        self.assertEqual([c[0] for c in self.calls], ["gemini"])

    def test_only_a_groq_key_never_calls_gemini(self):
        with mock.patch.object(rb, "KEY", ""):
            self.answers([503], [])
            self.assertEqual(rb.ask([{"role": "user", "content": "x"}])[0], 503)
        self.assertEqual([c[0] for c in self.calls], ["groq"])

    def test_grading_keeps_calls_back_for_writing(self):
        rb.CALLS.update(n=0, cap=12)
        with mock.patch.object(rb, "GROQ_KEY", ""), mock.patch.object(rb, "grade_pending", lambda: ["A"] * 20),              mock.patch.object(rb, "bank_blocks", lambda: {"A": "x"}), mock.patch.object(rb, "save_usage", lambda: None),              mock.patch.object(rb, "judge", lambda b: (rb.CALLS.__setitem__("n", rb.CALLS["n"] + 1) or True, {"issue": ""})):
            rb.grade_step(persist=False, reserve=8)
            self.assertEqual(rb.calls_left(), 8)

    def test_groq_is_live_since_the_owner_said_yes_on_16_dec(self):
        self.assertTrue(rb.GROQ_LIVE)

    def test_with_the_switch_off_a_real_run_stays_gemini_only(self):
        a = mock.Mock(dry_run=False, max_calls=12)
        with mock.patch.object(rb, "GROQ_LIVE", False), mock.patch.object(rb, "load_usage", lambda: 0), mock.patch.object(rb, "usable_count", mock.Mock(side_effect=RuntimeError("stop here"))):
            with self.assertRaises(RuntimeError):
                rb.run(a)
        self.assertEqual(rb.GROQ_KEY, "")
        self.assertEqual(rb.groq_left(), 0)

    def test_per_provider_counters_are_saved_and_read_back(self):
        self.answers([200, 503], [200])
        msg = [{"role": "user", "content": "x"}]
        rb.ask(msg); rb.ask(msg)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(rb, "USAGE", Path(d) / "u.json"), mock.patch.object(rb, "GRADES", {}):
            rb.save_usage()
            j = json.loads((Path(d) / "u.json").read_text(encoding="utf-8"))
            self.assertEqual((j["calls"], j["providers"]["groq"]["calls"], j["providers"]["gemini"]["calls"]), (1, 2, 1))
            rb.GROQ["n"] = 0
            self.assertEqual(rb.load_usage(), 1)
            self.assertEqual(rb.GROQ["n"], 2)

    def test_groq_calls_send_a_user_agent(self):
        sent = {}

        def fake(url, body, timeout, headers=None, provider="gemini"):
            sent.update(headers or {})
            return 200, OK
        with mock.patch.object(rb, "http", fake):
            rb.ask([{"role": "user", "content": "x"}])
        self.assertTrue(sent.get("User-Agent", "").startswith("dashx-"))
        self.assertNotIn("Python", sent["User-Agent"])

    def test_the_groq_key_never_reaches_the_log(self):
        self.assertEqual(rb.scrub("bad key gsk_fake here"), "bad key <token> here")


if __name__ == "__main__":
    unittest.main()
