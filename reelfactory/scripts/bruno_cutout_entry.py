"""Bruno Bhai "ki Entry" test scene on CPU, from the 5 cutout layers (assets/bruno_layers). No GPU, no network.

    python scripts/bruno_cutout_entry.py OUT.mp4 [--seconds 6]

0.0-1.4 s  close-up on the DASHX bat, camera tilts up to the sunglasses (head turns to camera)
1.4-2.4 s  pull back to the full shot, small nod
2.6-4.2 s  bat up to the shoulder, ball goes up and is caught
4.2-6.0 s  slow push-in, head tilt (swag), hold
Bruno never moves across the street (the layers only allow small moves), so the inpaint smear behind him stays hidden;
the background is also blurred a little (depth of field).
Output: 1080x1920, 30 fps, H.264, silent (bruno_edit.py adds captions/sound and loudnorm).
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
LAYERS = ROOT / "assets" / "bruno_layers"
W, H, FPS = 1080, 1920, 30


def ease(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def seg(t: float, a: float, b: float) -> float:
    return ease((t - a) / (b - a))


def load():
    meta = json.loads((LAYERS / "layers.json").read_text(encoding="utf-8"))
    im = {k: Image.open(LAYERS / f"{k}.png").convert("RGBA") for k in meta["stack_order"]}
    bg = im["background"].filter(ImageFilter.GaussianBlur(9))
    return meta, im, bg


def rotate_about(layer: Image.Image, deg: float, pivot) -> Image.Image:
    return layer.rotate(deg, resample=Image.BICUBIC, center=tuple(pivot)) if abs(deg) > 0.01 else layer


def lerp(a, b, x):
    return a + (b - a) * x


def camera(t: float, cw: int, ch: int):
    """(zoom, centre x, centre y): close on the DASHX bat, tilt up to the sunglasses, pull back, then slow push-in."""
    shots = [(0.0, 2.4, 300, 1350), (1.4, 2.4, 590, 780), (2.4, 1.0, cw / 2, ch * 0.55), (6.0, 1.10, cw / 2, ch * 0.5)]
    for (t0, z0, x0, y0), (t1, z1, x1, y1) in zip(shots, shots[1:]):
        if t <= t1:
            k = seg(t, t0, t1)
            return lerp(z0, z1, k), lerp(x0, x1, k), lerp(y0, y1, k)
    return shots[-1][1:]


def frame(t: float, meta, im, bg) -> Image.Image:
    cw, ch = meta["canvas"]
    L = meta["layers"]
    breathe = 1 + 0.008 * math.sin(t * 2 * math.pi / 1.8)
    # head: turns to camera while the camera tilts up, nods on the reveal, swag tilt at the end
    head = 4 * (1 - seg(t, 0.8, 1.6)) - 4 * math.sin(math.pi * seg(t, 2.0, 2.6)) - 5 * seg(t, 4.2, 4.8)
    head += 1.2 * math.sin(t * 2 * math.pi / 1.3) * seg(t, 4.8, 5.4)
    # bat: up to the shoulder and settle
    bat = 24 * seg(t, 2.6, 3.1) - 6 * seg(t, 3.1, 3.5)
    # ball: toss up and catch
    up, spin = 0.0, 0.0
    if 3.0 <= t <= 4.2:
        p = (t - 3.0) / 1.2
        up, spin = 4 * p * (1 - p) * 420, (t - 3.0) * 540

    body = Image.new("RGBA", (cw, ch))
    body.alpha_composite(im["body"])
    body.alpha_composite(rotate_about(im["head"], head, L["head"]["pivot"]))
    body.alpha_composite(rotate_about(im["bat_arm"], bat, L["bat_arm"]["pivot"]))
    body.alpha_composite(rotate_about(im["ball"], spin, L["ball"]["center"]), (0, int(-up)))
    bw, bh = int(cw * breathe), int(ch * breathe)
    body = body.resize((bw, bh), Image.BICUBIC).crop(((bw - cw) // 2, bh - ch, (bw - cw) // 2 + cw, bh))

    canvas = bg.copy()
    canvas.alpha_composite(body)
    # camera crop, 9:16, kept inside the canvas
    zoom, cx, cy = camera(t, cw, ch)
    vh = min(cw * 16 / 9, ch) / zoom
    vw = vh * 9 / 16
    x0 = min(max(cx - vw / 2, 0), cw - vw)
    y0 = min(max(cy - vh / 2, 0), ch - vh)
    return canvas.crop((round(x0), round(y0), round(x0 + vw), round(y0 + vh))).resize((W, H), Image.LANCZOS).convert("RGB")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--seconds", type=float, default=6.0)
    a = ap.parse_args(argv)
    meta, im, bg = load()
    n = int(a.seconds * FPS)
    ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
                           "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
                           "-movflags", "+faststart", a.out], stdin=subprocess.PIPE)
    for i in range(n):
        ff.stdin.write(frame(i / FPS, meta, im, bg).tobytes())
    ff.stdin.close()
    return ff.wait()


if __name__ == "__main__":
    sys.exit(main())
