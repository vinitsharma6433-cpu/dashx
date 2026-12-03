"""Bruno Bhai editor (scripts/bruno_edit.py): QC checks on synthetic videos made with ffmpeg. Nothing leaves the temp folder."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import bruno_edit as be  # noqa: E402

HAVE_FF = bool(shutil.which(be.tool("ffmpeg")) or os.path.exists(be.tool("ffmpeg")))


def make(path, vsrc, w, h, secs, audio=True, pad=None):
    vf = f"pad={pad[0]}:{pad[1]}:(ow-iw)/2:(oh-ih)/2:black" if pad else "null"
    cmd = [be.tool("ffmpeg"), "-v", "error", "-y", "-f", "lavfi", "-i", f"{vsrc}=s={w}x{h}:d={secs}:r=24"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=330:d={secs}"]
    cmd += ["-vf", vf, "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast", "-shortest", str(path)]
    subprocess.run(cmd, check=True)
    return path


@unittest.skipUnless(HAVE_FF, "ffmpeg not found")
class Edit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = Path(cls.tmp.name)
        cls.land = make(d / "land.mp4", "testsrc2", 1280, 600, 6, pad=(1280, 720))      # landscape with black bars
        cls.port = make(d / "port.mp4", "testsrc2", 720, 1280, 6)
        cls.mute = make(d / "mute.mp4", "testsrc2", 720, 1280, 6, audio=False)
        cls.out = d / "reel.mp4"
        cls.report = be.build(cls.out, [cls.land, cls.port, cls.mute],
                              ["Gali mein entry!|Bruno Bhai aa gaye", "Ek dum chhakka!|DASHX ball chhat ke paar", "Ball Aunty ke paas...|Part 2 kal"], seconds=5.5)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_recipe_output_passes_every_check(self):
        self.assertTrue(self.report["pass"], self.report["checks"])
        self.assertEqual(be.probe(self.out)["w"], 1080)
        self.assertTrue(self.out.with_suffix(".qc.json").exists())

    def test_landscape_bars_are_cropped_away(self):
        self.assertEqual(be.detect_crop(self.land)[1], 600)                              # the bars are seen ...
        self.assertEqual(self.report["frames_with_bars"], 0)                             # ... and gone in the reel

    def test_a_letterboxed_reel_fails_the_bar_check(self):
        d = Path(self.tmp.name)
        bad = make(d / "bars.mp4", "testsrc2", 1080, 1600, 16, pad=(1080, 1920))
        r = be.qc(bad)
        self.assertFalse(r["checks"]["no_black_bars"])
        self.assertFalse(r["pass"])

    def test_a_silent_reel_fails_the_audio_check(self):
        d = Path(self.tmp.name)
        r = be.qc(make(d / "silent.mp4", "testsrc2", 1080, 1920, 16, audio=False))
        self.assertFalse(r["checks"]["audio_present"])

    def test_captions_sit_in_the_lower_third_and_inside_the_frame(self):
        for b in self.report["captions"]:
            self.assertGreaterEqual(b["y"], 1400)
            self.assertLessEqual(b["bottom"], 1640)
            self.assertLessEqual(b["w"], be.MAX_TEXT_W)
        self.assertTrue(self.report["checks"]["captions_inside_frame"])
        self.assertFalse(be.qc(self.out, [{"x": -20, "w": 1100, "bottom": 1600}])["checks"]["captions_inside_frame"])

    def test_loudness_is_normalised(self):
        self.assertTrue(self.report["checks"]["loudness_-14_LUFS"], (self.report["lufs"], self.report["true_peak_db"]))


try:
    import PIL  # noqa: F401
    HAVE_PIL = True
except Exception:
    HAVE_PIL = False


class Fit(unittest.TestCase):
    @unittest.skipUnless(HAVE_PIL, "Pillow not installed: widths are only estimated")
    def test_a_long_caption_shrinks_to_90_percent(self):
        size, width = be.fit_size("DASHX ball chhat ke paar aur gali ke bahar tak")
        self.assertLess(size, be.START_SIZE)
        self.assertLessEqual(width, be.MAX_TEXT_W)
        self.assertEqual(be.fit_size("Part 2 kal")[0], be.START_SIZE)

    def test_a_caption_that_cannot_fit_is_reported_not_hidden(self):
        size, width = be.fit_size("x" * 200)
        self.assertEqual(size, be.MIN_SIZE)
        self.assertGreater(width, be.MAX_TEXT_W)                                       # build() then fails captions_inside_frame


if __name__ == "__main__":
    unittest.main()
