import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
os.environ["SITE"] = "https://s.test"
import seo_health as h


class T(unittest.TestCase):
    def test_discount(self):
        self.assertEqual(h.discount_pct('<s>Rs. 600</s><span class="off">62% off</span>'), 62)
        self.assertEqual(h.discount_pct("<p>no discount</p>"), 0)

    def test_orphans(self):
        locs = ["https://s.test/", "https://s.test/blog", "https://s.test/blog/a", "https://s.test/p/x", "https://s.test/p/lonely"]
        links = {
            "https://s.test/": ["/blog", "/p/x", "https://s.test/blog/a#top"],
            "https://s.test/blog": ["/blog/a", "/"],
            "https://s.test/blog/a": ["/blog/a", "/p/x?ref=1"],   # self link does not count
            "https://s.test/p/x": ["/"],
            "https://s.test/p/lonely": ["/p/lonely"],
        }
        self.assertEqual(h.find_orphans(locs, links), ["https://s.test/p/lonely"])

    def test_page_collects_links(self):
        p = h.Page(); p.feed('<title>t</title><a href="/blog/a">x</a><a name="n">y</a>')
        self.assertEqual(p.links, ["/blog/a"])

    def test_issue_body(self):
        h.ISSUE_FILE = os.path.join(os.environ.get("TMPDIR", "/tmp"), "issue-test.md")
        h.write_issue_body({"time": "t"}, [{"check": "sitemap", "detail": "HTTP 500"}], [{"check": "w", "detail": ""}])
        s = open(h.ISSUE_FILE).read()
        self.assertIn("**sitemap**: HTTP 500", s); self.assertIn("### WARN", s)


if __name__ == "__main__":
    unittest.main()


class WarmUp(unittest.TestCase):
    """The store sleeps on Render's free plan; cold starts broke three workflows."""

    def setUp(self):
        self.real_get, self.real_sleep = h.get, h.time.sleep
        self.slept = []
        h.time.sleep = lambda s: self.slept.append(s)

    def tearDown(self):
        h.get, h.time.sleep = self.real_get, self.real_sleep

    def test_polls_for_about_five_minutes(self):
        self.assertEqual(h.WAKE_TRIES * h.WAKE_SLEEP, 300)

    def test_gives_up_after_wake_tries(self):
        calls = []
        h.get = lambda url, timeout=None, tries=None: calls.append(url) or (502, {}, "")
        self.assertFalse(h.warm_up())
        self.assertEqual(len(calls), h.WAKE_TRIES)

    def test_a_store_that_wakes_late_still_counts_as_up(self):
        state = {"n": 0}

        def get(url, timeout=None, tries=None):
            state["n"] += 1
            return (200, {}, "") if state["n"] > 13 else (502, {}, "")

        h.get = get
        self.assertTrue(h.warm_up())          # would have failed with the old 12 tries
        self.assertEqual(state["n"], 14)

    def test_a_store_already_up_is_not_polled_twice(self):
        calls = []
        h.get = lambda url, timeout=None, tries=None: calls.append(url) or (200, {}, "")
        self.assertTrue(h.warm_up())
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.slept, [])
