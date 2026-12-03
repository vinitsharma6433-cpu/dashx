"""Runs INSIDE a private Kaggle GPU notebook: one image-to-video test clip with LTX-Video. Writes clip.mp4 and clip.json.
Pushed by tools/kaggle_clip.py, which sets REF_URL (the public reference picture of the same commit). No secret is ever sent here."""
import json
import os
import subprocess
import sys
import time

subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-U", "diffusers", "transformers", "accelerate", "sentencepiece", "imageio", "imageio-ffmpeg"], check=True)

os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")     # before torch is imported: less fragmentation

import torch  # noqa: E402
from diffusers import LTXImageToVideoPipeline  # noqa: E402
from diffusers.utils import export_to_video, load_image  # noqa: E402
from PIL import Image, ImageOps  # noqa: E402

MODEL = "Lightricks/LTX-Video-0.9.5"                      # licence: LTX Video 2B 0.9.5 Open RAIL-M (ltx-video-2b-v0.9.5.license.txt)
REVISION = "e58e28c39631af4d1468ee57a853764e11c1d37e"      # pinned: the licence checked is the one of exactly these files
REF_URL = ""                                              # filled in by tools/kaggle_clip.py
WIDTH, HEIGHT = 480, 832          # portrait, both divisible by 32
FRAMES, FPS, STEPS = 73, 24, 30   # about 3 seconds
PROMPT = ("A brown dog in a white suit, black cap and dark sunglasses stands in a narrow Indian market lane with a cricket bat on his shoulder. "
          "He slowly tilts his head and gently tosses the yellow tennis ball in his hand. Slow camera push in, warm evening light, realistic.")
NEGATIVE = "worst quality, blurry, jittery, distorted, text, watermark"


t0 = time.time()
image = ImageOps.fit(load_image(REF_URL).convert("RGB"), (WIDTH, HEIGHT), Image.LANCZOS)      # centre crop to portrait, no stretching
image.save("reference_used.png")
if not torch.cuda.is_available():
    sys.exit("no GPU in this Kaggle session (check phone verification and the weekly GPU quota)")
info = {"model": MODEL, "revision": REVISION, "gpu": torch.cuda.get_device_name(0), "width": WIDTH, "height": HEIGHT, "frames": FRAMES,
        "fps": FPS, "steps": STEPS, "reference": REF_URL, "ok": False}
try:
    pipe = LTXImageToVideoPipeline.from_pretrained(MODEL, revision=REVISION, torch_dtype=torch.bfloat16)
    # A T4 builds the whole attention matrix in one go (3.63 GiB at this size). Keeping a whole model on the GPU (model offload) left
    # only 3.45 GiB free, so the weights are moved layer by layer instead. Same maths, same settings, same picture; only slower.
    pipe.enable_sequential_cpu_offload()
    pipe.vae.enable_tiling()
    info["offload"] = "sequential"
    info["seconds_load"] = round(time.time() - t0)
    torch.cuda.reset_peak_memory_stats()
    t1 = time.time()
    frames = pipe(image=image, prompt=PROMPT, negative_prompt=NEGATIVE, width=WIDTH, height=HEIGHT, num_frames=FRAMES,
                  num_inference_steps=STEPS, decode_timestep=0.05, decode_noise_scale=0.025,
                  generator=torch.Generator("cuda").manual_seed(7)).frames[0]
    info["seconds_generate"] = round(time.time() - t1)
    export_to_video(frames, "clip.mp4", fps=FPS)
    info["ok"] = True
finally:                                                  # the numbers are wanted most when it fails (out of memory)
    info["peak_vram_gb_allocated"] = round(torch.cuda.max_memory_allocated() / 1024**3, 2)
    info["peak_vram_gb_reserved"] = round(torch.cuda.max_memory_reserved() / 1024**3, 2)
    info["gpu_vram_gb_total"] = round(torch.cuda.get_device_properties(0).total_memory / 1024**3, 2)
    info["seconds_total"] = round(time.time() - t0)
    with open("clip.json", "w", encoding="utf-8") as f:
        json.dump(info, f, indent=1)
    print(info)
