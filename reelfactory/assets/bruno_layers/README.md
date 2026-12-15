# Bruno Bhai animation layers

Cut from `assets/bruno_bhai_ref.png` by `scripts/bruno_layers.py` (one-time tool; not used by any workflow yet).
All five PNGs are RGBA, 1116x2000 (same canvas as the reference). Stack them at x=0, y=0 in this order:

| # | File | What | Move it around |
|---|------|------|----------------|
| 1 | background.png | the gully, Bruno painted out | pan/zoom for parallax |
| 2 | body.png | suit, chain, right paw, neck | small breathing scale |
| 3 | head.png | ears, cap, sunglasses, snout, neck | rotate/bob around (580, 940) |
| 4 | bat_arm.png | DASHX bat + left paw on the handle | rotate around (230, 1200) |
| 5 | ball.png | DASHX tennis ball, whole | free (throw, bounce, fly) |

`layers.json` has the same data for code. `preview.png` = original next to the stacked layers.
`test_poses.jpg` = original, stacked, and two moved poses.

Known limits (checked by eye on test_poses.jpg):
- background.png is smeary where Bruno stood (OpenCV inpaint). It is hidden while Bruno stands in place; with big
  parallax or a zoom it shows as a blur halo. Fix: one AI "generative fill" of that area, or a new clean street plate.
- body.png: when the ball leaves the right paw, the paw shows a smear where the ball was. The sleeve behind the left
  paw is also guessed (blurry), visible only on big bat swings.
- ball.png: the part hidden under the claws is filled with plain ball yellow.
- Stacked, the ball now sits in front of the claws (in the reference two claws are over it).
- Only small moves look natural (head about +-6 deg, bat about 0-30 deg away from the face). Real body motion
  (running, diving, a full swing) needs new pose images, not these layers.

Re-make: `pip install "rembg[cpu]" opencv-python-headless pillow numpy`, then `python scripts/bruno_layers.py`
(downloads the BiRefNet model, about 1 GB, on first run; CPU is fine, about 1 minute).
