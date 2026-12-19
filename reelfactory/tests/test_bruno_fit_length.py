"""bruno_dry_run.fit_length: a short reel reaches 15 s without showing the CPU shot twice (16 Dec 2026 run did). Needs ffmpeg."""
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
for m in ("numpy", "soundfile"):
    sys.modules.setdefault(m, types.ModuleType(m))
import bruno_dry_run as dr  # noqa: E402
import bruno_edit as be  # noqa: E402


def clip(path: Path, seconds: float):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc=s=480x832:d={seconds}:r=16", "-pix_fmt", "yuv420p", str(path)], check=True)


@unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg not installed")
class FitLength(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp())
        clip(self.d / "shot1.mp4", 5.06)
        clip(self.d / "shot2.mp4", 3.5)
        clip(self.d / "cutout.mp4", 6.0)          # stands in for the CPU shot (already made: no render)

    def tearDown(self):
        shutil.rmtree(self.d)

    def length(self, shots):
        return sum(min(6.0, be.probe(s)["dur"]) for s in shots)

    def test_cpu_shot_already_used_is_not_repeated(self):
        shots = [self.d / "shot1.mp4", self.d / "shot2.mp4", self.d / "cutout.mp4"]
        out, caps = dr.fit_length(shots, ["a|b", "c|d", "e|Part 3 kal"], self.d, be)
        self.assertEqual(sum(1 for s in out if s.name == "cutout.mp4"), 1)
        self.assertGreaterEqual(self.length(out), be.MIN_S)
        self.assertEqual(caps[-1], "e|Part 3 kal")

    def test_extra_caption_keeps_the_ending(self):
        shots = [self.d / "shot1.mp4", self.d / "shot2.mp4", self.d / "cutout.mp4"]
        out, caps = dr.fit_length(shots, ["a|b", "c|d", "e|f", "g|Part 3 kal"], self.d, be)
        self.assertEqual(len(caps), len(out))
        self.assertEqual(caps[-1], "g|Part 3 kal")

    def test_long_enough_reel_is_left_alone(self):
        for i in (1, 2, 3):
            clip(self.d / f"full{i}.mp4", 5.06)
        shots = [self.d / f"full{i}.mp4" for i in (1, 2, 3)]
        out, caps = dr.fit_length(shots, ["a|b", "c|d", "e|Part 3 kal"], self.d, be)
        self.assertEqual(out, shots)


if __name__ == "__main__":
    unittest.main()
