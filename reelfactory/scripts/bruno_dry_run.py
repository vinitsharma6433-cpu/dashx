"""Bruno Bhai episode DRY RUN: episode script -> AI clips (HF ZeroGPU) -> Hindi voice -> edit -> QC. Never queues, never posts.

    python scripts/bruno_dry_run.py 2            # run from reelfactory/, needs GROQ_API_KEY and/or GEMINI_API_KEY; HF_TOKEN optional

1. scripts/bruno_episode.py writes series/episodes/part_N.json (captions, voice lines, 3 video prompts).
2. Each video prompt goes to the Wan 2.2 ZeroGPU Space with the reference picture (tools/bruno_hf_entry.make_clip).
   A shot that fails (quota, Space down) uses the CPU cutout scene instead (scripts/bruno_cutout_entry.py).
3. Voice: the 1-2 Hindi voice lines with Kokoro (offline, models/ must hold kokoro-v1.0.onnx + voices-v1.0.bin), a bark first.
4. scripts/bruno_edit.py: 9:16, captions, loudnorm, QC.
Output in dry_run/part_N/: reel.mp4, reel.qc.json, report.json, report.md. poster/queue.json is never opened.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT.parent / "tools"))
RATE = 24000
BRUNO_VOICE = {"voice": "hm_omega", "speed": 0.95, "pitch": -1.5, "gain_db": 0}   # narrator voice, a bit deeper and slower: swag
LINE_AT = [0.6, 10.4]                                                            # seconds: line 1 in shot 1, line 2 in shot 3


def episode(n: int) -> dict:
    subprocess.run([sys.executable, str(ROOT / "scripts" / "bruno_episode.py"), str(n)], check=True, cwd=ROOT)
    return json.loads((ROOT / "series" / "episodes" / f"part_{n}.json").read_text(encoding="utf-8"))


def safe_prompt(p: str) -> str:
    """Video models read "Tiger Bhai" as a real tiger (6 Dec test). He is a black street dog with no reference picture: only paws."""
    p = re.sub(r"Tiger Bhai('s)?", lambda m: "a black street dog" + (m.group(1) or ""), p, flags=re.I)
    return p.rstrip(" .") + ". Only dogs, no tiger, no cat. Bruno keeps the exact same look as in the reference picture."


def clips(prompts: list[str], out: Path) -> tuple[list[Path], list[dict]]:
    import bruno_hf_entry as hf  # noqa: PLC0415
    cutout = out / "cutout.mp4"
    got, log = [], []
    try:
        c = hf.client()
    except Exception as e:            # Space down: every shot falls back
        c, log = None, [{"client": f"failed: {str(e)[-200:]}"}]
    for i, p in enumerate(prompts):
        dest = out / f"shot{i + 1}.mp4"
        r = hf.make_clip(c, safe_prompt(p), str(dest), seed=7 + i) if c else {"ok": False, "tries": []}
        if not r["ok"]:
            if not cutout.exists():
                subprocess.run([sys.executable, str(ROOT / "scripts" / "bruno_cutout_entry.py"), str(cutout)], check=True)
            dest = cutout
        got.append(dest)
        log.append({"shot": i + 1, "source": "ai" if r["ok"] else "cpu-cutout", **r})
    return got, log


def voice(lines: list[str], out: Path, total: float) -> Path:
    import voice_lib  # noqa: PLC0415
    from kokoro_onnx import Kokoro  # noqa: PLC0415
    k = Kokoro(str(ROOT / "models" / "kokoro-v1.0.onnx"), str(ROOT / "models" / "voices-v1.0.bin"))
    track = np.zeros(int(total * RATE), dtype=np.float32)
    bark, sr = sf.read(str(ROOT / "assets" / "sfx" / "bark.wav"), dtype="float32")
    if bark.ndim > 1:
        bark = bark.mean(axis=1)
    if sr != RATE:                                   # simple resample to the voice rate
        bark = np.interp(np.arange(int(len(bark) * RATE / sr)) * sr / RATE, np.arange(len(bark)), bark).astype(np.float32)
    m = min(len(bark), len(track))
    track[:m] += bark[:m] * 0.7
    pos = 0
    for i, text in enumerate(lines[:2]):
        x = voice_lib.say(k, text, BRUNO_VOICE)
        start = max(int(LINE_AT[i] * RATE), pos)
        end = min(start + len(x), len(track))
        track[start:end] += x[: end - start]
        pos = end + int(0.4 * RATE)
    path = out / "voice.wav"
    sf.write(str(path), np.clip(track, -0.98, 0.98), RATE)
    return path


def slow(src: Path, factor: float) -> Path:
    """The same clip played `factor` times slower (AI clips have no sound)."""
    dst = src.with_name(src.stem + "_slow.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-filter:v", f"setpts={factor:.3f}*PTS", "-an",
                    "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", str(dst)], check=True)
    return dst


def fit_length(shots: list[Path], caps: list[str], out: Path, bruno_edit) -> tuple[list[Path], list[str]]:
    """Make the reel 15 s or more without showing the same shot twice (16 Dec run: the CPU shot came twice).
    1. 4 captions and the CPU shot is not used yet: it closes the reel. Too many captions otherwise: keep the last (the ending).
    2. Still short (quota cut a clip): play the AI clips up to 1.4x slower.
    3. Still short and the CPU shot is not used yet: it closes the reel with its own end card."""
    cut = out / "cutout.mp4"

    def make_cut():
        if not cut.exists():
            subprocess.run([sys.executable, str(ROOT / "scripts" / "bruno_cutout_entry.py"), str(cut)], check=True)
        return cut

    shots, caps = list(shots), list(caps)
    if len(caps) > len(shots) and cut not in shots:
        shots.append(make_cut())
    if len(caps) > len(shots):
        caps = caps[: len(shots) - 1] + [caps[-1]]
    dur = lambda: sum(min(6.0, bruno_edit.probe(x)["dur"]) for x in shots)   # noqa: E731
    need = bruno_edit.MIN_S + 0.1
    if dur() < need:
        ai = [x for x in shots if x != cut]
        ai_len = sum(bruno_edit.probe(x)["dur"] for x in ai)
        factor = min(1.4, 1 + (need - dur()) / ai_len) if ai_len else 1
        if factor > 1.01:
            shots = [slow(x, factor) if x != cut else x for x in shots]
    if dur() < need and cut not in shots:
        caps.append("Bruno Bhai x DASHX|" + caps[-1].split("|")[-1])
        shots.append(make_cut())
    return shots, caps


def main(n: int) -> int:
    import bruno_edit  # noqa: PLC0415
    out = ROOT / "dry_run" / f"part_{n}"
    out.mkdir(parents=True, exist_ok=True)
    rec = episode(n)
    e = rec.get("episode") or {}
    report = {"part": n, "episode_status": rec.get("status"), "title": e.get("title"), "grade": e.get("grade"), "queued": False}
    if not e.get("video_prompts"):
        report["error"] = "episode script not written"
        (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=1))
        return 1
    shots, report["shots"] = clips(e["video_prompts"], out)
    caps = ["|".join(c) for c in e["captions"]]
    shots, caps = fit_length(shots, caps, out, bruno_edit)
    total = sum(min(6.0, bruno_edit.probe(s)["dur"]) for s in shots)
    report["voice"] = str(voice(e.get("voice_lines", []), out, total).name)
    qc = bruno_edit.build(out / "reel.mp4", shots, caps, 6.0, out / "voice.wav")
    report["qc_pass"], report["qc"] = qc["pass"], qc["checks"]
    report["duration"] = qc["duration"]
    (out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    md = [f"# Dry run: {e.get('title')}", f"QC: {'PASS' if qc['pass'] else 'FAIL'} {qc['checks']}", f"Duration: {qc['duration']} s",
          f"Episode status: {rec.get('status')} | grade: {json.dumps(e.get('grade'), ensure_ascii=False)}", "",
          "Shots: " + ", ".join(f"{s['shot']}={s['source']}" for s in report["shots"] if "shot" in s), "",
          "Captions:", *[f"- {c}" for c in caps], "", "Voice:", *[f"- {v}" for v in e.get("voice_lines", [])], "",
          "Queue: see queue_entry.json (scripts/bruno_queue.py)."]
    (out / "report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 2))
