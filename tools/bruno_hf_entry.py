"""Bruno Bhai "ki Entry" AI test clip on Hugging Face ZeroGPU (free), called from GitHub Actions.

    python tools/bruno_hf_entry.py OUT_DIR

Sends the reference picture (reelfactory/assets/bruno_bhai_ref.png) to the public ZeroGPU Space of Wan 2.2 image-to-video
(the same Space tools/hf_clip.py used successfully on 29 Oct 2026) and saves OUT_DIR/ai.mp4 + OUT_DIR/ai.json.
HF_TOKEN env is optional: with it the GPU time counts on the owner's free quota (bigger than anonymous).
Tries 6 s first, then shorter if the Space refuses or the quota is too small.
"""
import json
import os
import shutil
import sys
import time
import traceback

from gradio_client import Client, handle_file

SPACE = "zerogpu-aoti/wan2-2-fp8da-aoti-faster"     # Wan 2.2 14B I2V (Apache-2.0 weights) + Lightning LoRA
REF = os.path.join(os.path.dirname(__file__), "..", "reelfactory", "assets", "bruno_bhai_ref.png")
PROMPT = ("The cool brown street dog in a white suit, black DASHX cap and dark aviator sunglasses stands in the narrow Indian gully lane. "
          "He slowly lifts the cricket bat onto his shoulder, tosses the yellow tennis ball up and catches it, then gives a confident "
          "small nod to the camera. Slow camera push in, warm evening light, realistic, smooth natural motion, same face and clothes.")
NEGATIVE = ("blurry, distorted face, extra legs, extra paws, melting, morphing, text changes, watermark, subtitles, static image, "
            "low quality, jpeg artifacts, crowd, walking backwards")
TRIES = [6.0, 5.0, 3.5]


def client():
    tok = os.environ.get("HF_TOKEN") or None
    if not tok:
        return Client(SPACE)
    try:
        return Client(SPACE, token=tok)
    except TypeError:
        return Client(SPACE, hf_token=tok)


def main(out: str) -> int:
    os.makedirs(out, exist_ok=True)
    info = {"space": SPACE, "prompt": PROMPT, "token_used": bool(os.environ.get("HF_TOKEN")), "tries": []}
    c = client()
    for secs in TRIES:
        t0 = time.time()
        try:
            res = c.predict(input_image=handle_file(os.path.abspath(REF)), prompt=PROMPT, negative_prompt=NEGATIVE,
                            duration_seconds=secs, steps=6, seed=7, randomize_seed=False, api_name="/generate_video")
            vid = res[0]["video"] if isinstance(res[0], dict) else res[0]
            shutil.copy(vid, os.path.join(out, "ai.mp4"))
            info["tries"].append({"seconds": secs, "ok": True, "wall_s": round(time.time() - t0)})
            info["ok"] = True
            break
        except Exception as e:
            traceback.print_exc()
            info["tries"].append({"seconds": secs, "ok": False, "wall_s": round(time.time() - t0), "error": str(e)[-300:]})
    else:
        info["ok"] = False
    with open(os.path.join(out, "ai.json"), "w", encoding="utf-8") as f:
        json.dump(info, f, indent=1)
    print(json.dumps(info, indent=1))
    return 0 if info["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
