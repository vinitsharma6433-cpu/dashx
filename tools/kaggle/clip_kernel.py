"""Runs INSIDE a private Kaggle GPU notebook: one image-to-video test clip with LTX-Video. Writes clip.mp4 and clip.json.
Pushed by tools/kaggle_clip.py. No secret is ever sent here. Without a reference.png next to it, it draws a placeholder image."""
import json
import os
import subprocess
import sys
import time

subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-U", "diffusers", "transformers", "accelerate", "sentencepiece", "imageio", "imageio-ffmpeg"], check=True)

import torch  # noqa: E402
from diffusers import LTXImageToVideoPipeline  # noqa: E402
from diffusers.utils import export_to_video, load_image  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402

MODEL = "Lightricks/LTX-Video"
WIDTH, HEIGHT = 480, 832          # portrait, both divisible by 32
FRAMES, FPS, STEPS = 73, 24, 30   # about 3 seconds
PROMPT = "A cartoon boy in a narrow Indian lane swings a cricket bat, the tennis ball flies up, gentle camera push in, bright daylight."
NEGATIVE = "worst quality, blurry, jittery, distorted, text, watermark"


def placeholder() -> Image.Image:
    im = Image.new("RGB", (WIDTH, HEIGHT), (135, 196, 235))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 600, WIDTH, HEIGHT], fill=(150, 120, 90))                 # lane
    d.rectangle([0, 180, 110, 600], fill=(200, 110, 80))                      # walls
    d.rectangle([370, 140, WIDTH, 600], fill=(225, 180, 110))
    d.ellipse([200, 300, 290, 390], fill=(214, 160, 120))                     # head
    d.rectangle([205, 390, 285, 540], fill=(40, 90, 200))                     # shirt
    d.rectangle([210, 540, 235, 660], fill=(40, 40, 60))
    d.rectangle([255, 540, 280, 660], fill=(40, 40, 60))
    d.line([280, 430, 390, 360], fill=(170, 120, 60), width=22)               # bat
    d.ellipse([385, 250, 425, 290], fill=(220, 40, 40))                       # ball
    return im


t0 = time.time()
ref = "reference.png"
image = load_image(ref).resize((WIDTH, HEIGHT)) if os.path.exists(ref) else placeholder()
if not torch.cuda.is_available():
    sys.exit("no GPU in this Kaggle session (check phone verification and the weekly GPU quota)")
pipe = LTXImageToVideoPipeline.from_pretrained(MODEL, torch_dtype=torch.bfloat16)
pipe.enable_model_cpu_offload()
pipe.vae.enable_tiling()
frames = pipe(image=image, prompt=PROMPT, negative_prompt=NEGATIVE, width=WIDTH, height=HEIGHT, num_frames=FRAMES,
              num_inference_steps=STEPS, generator=torch.Generator("cpu").manual_seed(7)).frames[0]
export_to_video(frames, "clip.mp4", fps=FPS)
info = {"model": MODEL, "gpu": torch.cuda.get_device_name(0), "width": WIDTH, "height": HEIGHT, "frames": FRAMES, "fps": FPS,
        "steps": STEPS, "seconds_total": round(time.time() - t0), "placeholder": not os.path.exists(ref)}
with open("clip.json", "w", encoding="utf-8") as f:
    json.dump(info, f, indent=1)
print(info)
