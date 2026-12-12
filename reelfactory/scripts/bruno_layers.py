"""Cut the Bruno Bhai reference image into animation layers (one-time tool, not part of the daily pipeline).

    python scripts/bruno_layers.py            # needs: pip install "rembg[cpu]" opencv-python-headless pillow numpy

Reads  assets/bruno_bhai_ref.png (1116x2000).
Writes assets/bruno_layers/: background.png, body.png, head.png, bat_arm.png, ball.png (all RGBA, same canvas size,
stack them in that order at x=0,y=0), preview.png (layers stacked again, next to the original), test_poses.jpg (two moved poses) and layers.json.

How: BiRefNet (rembg "birefnet-general", CPU) separates Bruno from the street. The parts (head, bat + paw, ball) are
hand-drawn polygons/circles in this file, measured on the 1116x2000 reference. Holes that a moved part leaves behind
(the street behind Bruno, the suit behind the paw and the ball) are filled with OpenCV inpainting: fine for small moves,
smeary up close.
"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
REF = ROOT / "assets" / "bruno_bhai_ref.png"
OUT = ROOT / "assets" / "bruno_layers"

# Part shapes in reference-image pixels (x, y). Checked by eye on a grid overlay of the reference.
HEAD = [(350, 430), (810, 430), (810, 960), (450, 960), (440, 800), (360, 700)]   # ears, cap, glasses, snout, neck
HEAD_PIVOT = (580, 940)        # bottom of the neck: rotate/bob the head around this point
BAT_ARM = [(395, 675), (500, 725), (500, 830), (362, 1110), (300, 1290), (250, 1310), (185, 1405),
           (120, 1390), (160, 1250), (160, 1150), (200, 1110), (222, 1085)]          # bat + left paw (viewer's left)
BAT_PIVOT = (230, 1200)        # the paw on the handle: swing the bat around this point
SLEEVE = [(215, 1150), (330, 1120), (320, 1420), (170, 1420)]  # suit sleeve behind the left paw: the only part of the bat hole the body fills
BALL_C, BALL_R = (848, 1798), 56   # the DASHX ball in the right paw
NECK_OVERLAP = 60              # the body keeps the neck this many px above the head cut, so a bobbing head shows no gap


def poly_mask(size, pts) -> np.ndarray:
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).polygon(pts, fill=255)
    return np.array(m)


def rgba(rgb: np.ndarray, alpha: np.ndarray) -> Image.Image:
    a = alpha.astype(np.uint8)
    rgb = np.where(a[..., None] > 0, rgb, 0).astype(np.uint8)   # no hidden colour under clear pixels: much smaller PNGs
    return Image.fromarray(np.dstack([rgb, a]), "RGBA")


def inpaint(rgb: np.ndarray, hole: np.ndarray, radius: int) -> np.ndarray:
    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    return cv2.cvtColor(cv2.inpaint(bgr, (hole > 0).astype(np.uint8) * 255, radius, cv2.INPAINT_TELEA), cv2.COLOR_BGR2RGB)


def main() -> None:
    from rembg import new_session, remove

    im = Image.open(REF).convert("RGB")
    size = im.size
    rgb = np.array(im)
    alpha = np.array(remove(im, session=new_session("birefnet-general"), only_mask=True)).astype(np.float32)

    head_poly = poly_mask(size, HEAD)
    bat_poly = poly_mask(size, BAT_ARM)
    yy, xx = np.mgrid[0:size[1], 0:size[0]]
    ball_disc = ((xx - BALL_C[0]) ** 2 + (yy - BALL_C[1]) ** 2 <= BALL_R ** 2)
    # the ball's yellow only (the claws over it stay on the body)
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    yellow = (hsv[..., 0] >= 25) & (hsv[..., 0] <= 55) & (hsv[..., 1] >= 60) & (hsv[..., 2] >= 60)
    ball_m = ball_disc & yellow
    ball_m = cv2.morphologyEx(ball_m.astype(np.uint8), cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8)) > 0

    bat_a = alpha * (bat_poly > 0)
    head_a = alpha * ((head_poly > 0) & (bat_poly == 0))
    # the ball layer is a whole ball: the claws over it are painted over with ball colour
    # outline = a circle: as tall as the biggest yellow blob, touching its right edge (the claws hide the left side)
    n, lab, stats, _ = cv2.connectedComponentsWithStats(ball_m.astype(np.uint8))
    ball_m = lab == (1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA])))
    ys, xs = np.nonzero(ball_m)
    r = (ys.max() - ys.min()) / 2
    centre = (int(round(xs.max() - r)), int(round((ys.max() + ys.min()) / 2)))
    hull = np.zeros(alpha.shape, np.uint8)
    cv2.circle(hull, centre, int(round(r)), 255, -1, cv2.LINE_AA)
    ball_a = cv2.GaussianBlur(hull, (3, 3), 0).astype(np.float32)
    # hidden left part of the ball (under the claws): plain ball yellow, then a soft seam
    ball_rgb = rgb.copy()
    miss = (hull > 0) & ~ball_m
    ball_rgb[miss] = np.median(rgb[ball_m], axis=0).astype(np.uint8)
    soft = cv2.GaussianBlur(ball_rgb, (9, 9), 0)
    seam = cv2.dilate(miss.astype(np.uint8), np.ones((7, 7), np.uint8)) > 0
    ball_rgb[seam] = soft[seam]

    # body: Bruno minus bat+paw and ball, minus the head above the overlap line
    head_top_cut = (head_poly > 0) & (yy < HEAD_PIVOT[1] - NECK_OVERLAP)
    body_keep = (bat_poly == 0) & ~ball_m & ~head_top_cut
    body_a = alpha * body_keep
    # holes to fill on the body: the sleeve behind the paw, and the paw/suit behind the ball (the bat over the street stays clear)
    fill = (((bat_poly > 0) & (poly_mask(size, SLEEVE) > 0)) | ball_disc) & (alpha > 128)
    fill = cv2.dilate(fill.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    src = rgb.copy()
    ball_hole = cv2.dilate(ball_disc.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0   # the whole ball, so no yellow leaks in
    body_rgb = inpaint(src, ((fill & (bat_poly > 0)) | ball_hole).astype(np.uint8), 7)
    body_a = np.maximum(body_a, fill * (alpha > 128) * 255.0)

    # background: the street with Bruno painted out
    bg_hole = cv2.dilate((alpha > 20).astype(np.uint8), np.ones((25, 25), np.uint8))
    bg_rgb = inpaint(rgb, bg_hole, 25)

    OUT.mkdir(parents=True, exist_ok=True)
    layers = [("background", bg_rgb, np.full(alpha.shape, 255.0)), ("body", body_rgb, body_a),
              ("head", rgb, head_a), ("bat_arm", rgb, bat_a), ("ball", ball_rgb, ball_a)]
    stack = Image.new("RGBA", size, (0, 0, 0, 255))
    for name, px, a in layers:
        layer = rgba(px, np.clip(a, 0, 255))
        layer.save(OUT / f"{name}.png", optimize=True)
        stack = Image.alpha_composite(stack, layer)

    diff = np.abs(np.array(stack.convert("RGB")).astype(int) - rgb.astype(int)).mean()
    w, h = size
    prev = Image.new("RGB", (w * 2 + 20, h), (255, 255, 255))
    prev.paste(im, (0, 0))
    prev.paste(stack.convert("RGB"), (w + 20, 0))
    prev.resize((prev.width // 2, h // 2)).save(OUT / "preview.png", optimize=True)

    manifest = {
        "source": "assets/bruno_bhai_ref.png", "canvas": list(size), "made_by": "scripts/bruno_layers.py (rembg birefnet-general + OpenCV inpaint)",
        "stack_order": [n for n, _, _ in layers],
        "layers": {
            "background": {"what": "street, Bruno painted out", "note": "smeary where Bruno stood; keep moves small or blur/zoom it"},
            "body": {"what": "suit, chain, right paw, neck", "note": "inpainted where the paw/bat and ball were"},
            "head": {"what": "ears, cap, sunglasses, snout, neck", "pivot": list(HEAD_PIVOT)},
            "bat_arm": {"what": "DASHX bat + left paw on the handle", "pivot": list(BAT_PIVOT)},
            "ball": {"what": "DASHX tennis ball, whole (claws over it painted out)", "center": list(centre), "radius": int(round(r))},
        },
        "recomposite_mean_abs_diff": round(float(diff), 2),
    }
    (OUT / "layers.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(json.dumps(manifest, indent=1))
    test_poses(im, manifest)


def test_poses(orig: Image.Image, m: dict) -> None:
    """test_poses.jpg: original | layers stacked | two moved poses (head tilt, bat swing, ball thrown, background parallax)."""
    ly = {n: Image.open(OUT / f"{n}.png").convert("RGBA") for n in m["stack_order"]}
    w, h = orig.size

    def pose(head_deg, head_dy, bat_deg, ball_dx, ball_dy, bg_dx, zoom):
        bg = ly["background"].resize((int(w * zoom), int(h * zoom)))
        c = Image.new("RGBA", (w, h))
        c.paste(bg, (int(-(bg.width - w) / 2 + bg_dx), int(-(bg.height - h) / 2)))
        c = Image.alpha_composite(c, ly["body"])
        c = Image.alpha_composite(c, ly["head"].rotate(head_deg, center=tuple(m["layers"]["head"]["pivot"]),
                                                       resample=Image.BICUBIC, translate=(0, head_dy)))
        c = Image.alpha_composite(c, ly["bat_arm"].rotate(bat_deg, center=tuple(m["layers"]["bat_arm"]["pivot"]), resample=Image.BICUBIC))
        c = Image.alpha_composite(c, ly["ball"].rotate(0, translate=(ball_dx, ball_dy)))
        return c.convert("RGB")

    shots = [("original", orig), ("layers stacked", pose(0, 0, 0, 0, 0, 0, 1.0)),
             ("test pose A", pose(-6, -6, 14, -20, -450, -40, 1.08)), ("test pose B", pose(5, 4, 28, -60, -950, 40, 1.08))]
    out = Image.new("RGB", (w * 4 + 60, h + 90), (255, 255, 255))
    d = ImageDraw.Draw(out)
    for i, (label, img) in enumerate(shots):
        out.paste(img, (i * (w + 20), 90))
        d.text((i * (w + 20) + 20, 20), label, fill=(0, 0, 0), font_size=60)
    out.resize((out.width // 4, out.height // 4)).save(OUT / "test_poses.jpg", quality=85)


if __name__ == "__main__":
    main()
