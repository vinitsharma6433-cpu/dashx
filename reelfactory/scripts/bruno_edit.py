"""Bruno Bhai editor (the 2 Dec hand-tested recipe). Standard library + ffmpeg/ffprobe; Pillow only to measure caption width (optional).

    python scripts/bruno_edit.py OUT.mp4 --clip a.mp4 --clip b.mp4 --clip c.mp4 \\
        --caption "Gali mein entry!|Bruno Bhai aa gaye" --caption "..." --caption "..." [--seconds 6] [--voice voice.wav]

Per clip: landscape -> cropdetect (drops black bars) + 9:16 centre crop; portrait -> fill 9:16; trim; 1080x1920 30 fps; short fades.
Captions: Poppins Bold, lower third, line 1 white + line 2 yellow, black border 7, never wider than 90% of the frame (the font shrinks).
Audio: the clips' own sound (silence if a clip has none), optional voice on top; loudnorm I=-14 TP=-1.5.
QC (also as a library: qc()): 1080x1920, 15-22 s, no black bars, captions inside the frame, audio present. Nothing is posted or queued.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FONT = ROOT / "fonts" / "poppins" / "Poppins-Bold.ttf"
W, H, FPS = 1080, 1920, 30
MAX_TEXT_W = int(W * 0.90)
Y1, Y2 = 1410, 1515                  # line tops: lower third (about 1410-1615 on 1080x1920)
START_SIZE, MIN_SIZE, BORDER = 84, 40, 7
FADE = 0.15
MIN_S, MAX_S = 15.0, 22.0


def tool(name: str) -> str:
    return os.environ.get(name.upper()) or shutil.which(name) or name


def run(cmd: list, cwd=None) -> str:
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", cwd=cwd)
    if p.returncode != 0:
        raise RuntimeError(f"{Path(cmd[0]).name} failed: {(p.stderr or '')[-400:]}")
    return (p.stdout or "") + (p.stderr or "")


def probe(path) -> dict:
    j = json.loads(run([tool("ffprobe"), "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)]))
    v = next(s for s in j["streams"] if s["codec_type"] == "video")
    return {"w": int(v["width"]), "h": int(v["height"]), "dur": float(j["format"].get("duration", 0)),
            "audio": any(s["codec_type"] == "audio" for s in j["streams"])}


def crops(path, seconds: float | None = None) -> list[tuple[float, int, int, int, int]]:
    """cropdetect per frame: (time, w, h, x, y)."""
    cmd = [tool("ffmpeg"), "-hide_banner"] + (["-t", str(seconds)] if seconds else []) + ["-i", str(path), "-vf", "cropdetect=24:2:0", "-f", "null", "-"]
    return [(float(t), int(w), int(h), int(x), int(y)) for t, w, h, x, y in re.findall(r" t:(-?[\d.]+) .*?crop=(\d+):(\d+):(\d+):(\d+)", run(cmd))]


def detect_crop(path, seconds: float = 6) -> tuple[int, int, int, int] | None:
    """The area that has picture in EVERY frame of the part we use (w, h, x, y): a clip whose first second is letterboxed loses the bars too."""
    found = crops(path, seconds)
    if not found:
        return None
    x0, y0 = max(f[3] for f in found), max(f[4] for f in found)
    x1, y1 = min(f[3] + f[1] for f in found), min(f[4] + f[2] for f in found)
    return (x1 - x0) // 2 * 2, (y1 - y0) // 2 * 2, x0, y0


def frame_filter(info: dict, crop) -> str:
    """Video filter that turns one clip into a 1080x1920 picture with no bars."""
    if info["w"] > info["h"]:                                   # landscape: cut the 9:16 middle out of the picture area
        cw, ch, cx, cy = crop or (info["w"], info["h"], 0, 0)
        tw = min(cw, int(ch * 9 / 16) // 2 * 2)
        th = min(ch, int(tw * 16 / 9) // 2 * 2)
        return f"crop={tw}:{th}:{cx + (cw - tw) // 2}:{cy + (ch - th) // 2},scale={W}:{H}"
    return f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"   # portrait: fill, no bars


def fit_size(text: str, font=FONT, start: int = START_SIZE) -> tuple[int, int]:
    """(font size, text width): the biggest size up to `start` whose width fits 90% of the frame (border included)."""
    try:
        from PIL import ImageFont  # noqa: PLC0415
        measure = lambda s: ImageFont.truetype(str(font), s).getlength(text) + 2 * BORDER   # noqa: E731
    except Exception:
        measure = lambda s: 0.62 * s * len(text) + 2 * BORDER                                # noqa: E731  rough when Pillow is missing
    size = start
    while size > MIN_SIZE and measure(size) > MAX_TEXT_W:
        size -= 2
    return size, int(measure(size))


def caption_filter(lines: list[str], tmp: Path, tag: str) -> tuple[str, list[dict]]:
    """drawtext for line 1 (white) and line 2 (yellow). Text goes through small files so no quoting can break the filter."""
    parts, boxes = [], []
    for i, (text, colour, y) in enumerate(zip(lines, ("white", "yellow"), (Y1, Y2))):
        if not text:
            continue
        size, width = fit_size(text)
        (tmp / f"{tag}_{i}.txt").write_text(text, encoding="utf-8")
        parts.append(f"drawtext=fontfile=font.ttf:textfile={tag}_{i}.txt:fontsize={size}:fontcolor={colour}:borderw={BORDER}:bordercolor=black"
                     f":x=(w-text_w)/2:y={y}")
        boxes.append({"text": text, "size": size, "w": width, "x": (W - width) // 2, "y": y, "bottom": y + int(size * 1.25)})
    return ",".join(parts), boxes


def segment(i: int, clip: Path, caption: str, seconds: float, tmp: Path) -> tuple[Path, list[dict]]:
    info = probe(clip)
    dur = min(seconds, info["dur"])
    vf = frame_filter(info, detect_crop(clip) if info["w"] > info["h"] else None)
    cap, boxes = caption_filter((caption.split("|") + [""])[:2], tmp, f"c{i}")
    vf += f",fps={FPS},setsar=1,format=yuv420p,fade=t=in:st=0:d={FADE},fade=t=out:st={dur - FADE:.3f}:d={FADE}" + (f",{cap}" if cap else "")
    out = tmp / f"seg{i}.mp4"
    audio_in = [] if info["audio"] else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
    amap = "0:a" if info["audio"] else "1:a"
    run([tool("ffmpeg"), "-v", "error", "-y", "-i", str(clip), *audio_in, "-t", f"{dur:.3f}", "-filter_complex",
         f"[0:v]{vf}[v];[{amap}]aresample=48000,aformat=channel_layouts=stereo,afade=t=in:d={FADE},afade=t=out:st={dur - FADE:.3f}:d={FADE}[a]",
         "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-c:a", "aac", "-b:a", "192k", out.name], cwd=tmp)
    return out, boxes


def build(out: Path, clips: list[Path], captions: list[str], seconds: float = 6.0, voice: Path | None = None) -> dict:
    out = Path(out).resolve()
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        shutil.copy(FONT, tmp / "font.ttf")
        segs, boxes, cuts, t = [], [], [], 0.0
        for i, clip in enumerate(clips):
            s, b = segment(i, Path(clip).resolve(), captions[i] if i < len(captions) else "", seconds, tmp)
            segs.append(s)
            boxes += b
            t += probe(s)["dur"]
            cuts.append(round(t, 3))
        ins = sum((["-i", s.name] for s in segs), [])
        n = len(segs)
        graph = "".join(f"[{i}:v][{i}:a]" for i in range(n)) + f"concat=n={n}:v=1:a=1[v][a0]"
        extra = []
        if voice:
            extra = ["-i", str(Path(voice).resolve())]
            graph += f";[a0]volume=0.35[bed];[{n}:a]aresample=48000[vo];[bed][vo]amix=inputs=2:duration=first:normalize=0[a1]"
            last = "a1"
        else:
            last = "a0"
        run([tool("ffmpeg"), "-v", "error", "-y", *ins, *extra, "-filter_complex", graph,
             "-map", "[v]", "-map", f"[{last}]", "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
             "-c:a", "pcm_s16le", "-ar", "48000", "mix.mkv"], cwd=tmp)
        run([tool("ffmpeg"), "-v", "error", "-y", "-i", "mix.mkv", "-c:v", "copy", "-af", loudnorm_two_pass(tmp / "mix.mkv"),
             "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", str(out)], cwd=tmp)
    report = qc(out, boxes, cuts[:-1])
    out.with_suffix(".qc.json").write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return report


LOUD = "I=-14:TP=-1.5:LRA=11"


def loudnorm_two_pass(path) -> str:
    """Measure first, then normalise with the measured values (one pass alone lands about 1 LU short on short reels)."""
    out = run([tool("ffmpeg"), "-hide_banner", "-i", str(path), "-af", f"loudnorm={LOUD}:print_format=json", "-vn", "-f", "null", "-"])
    m = json.loads(out[out.rindex("{"):out.rindex("}") + 1])
    return (f"loudnorm={LOUD}:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
            f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")


def loudness(path) -> tuple[float | None, float | None]:
    """(integrated LUFS, true peak dBTP) of a finished file."""
    out = run([tool("ffmpeg"), "-hide_banner", "-i", str(path), "-af", "ebur128=peak=true", "-vn", "-f", "null", "-"])
    i = re.findall(r"I:\s+(-?[\d.]+) LUFS", out)
    tp = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", out)
    return (float(i[-1]) if i else None, float(tp[-1]) if tp else None)


def mean_volume(path) -> float | None:
    out = run([tool("ffmpeg"), "-hide_banner", "-i", str(path), "-af", "volumedetect", "-vn", "-f", "null", "-"])
    m = re.search(r"mean_volume:\s*(-?[\d.]+|-inf) dB", out)
    return None if not m or m.group(1) == "-inf" else float(m.group(1))


def qc(path, boxes: list[dict] | None = None, cuts: list[float] | None = None) -> dict:
    """PASS/FAIL checks on a finished reel. boxes: the caption boxes build() drew (text inside the frame).
    cuts: the cut times; frames inside a fade at a cut (or at the start/end) are allowed to be dark."""
    info = probe(path)
    checks = {"size_1080x1920": (info["w"], info["h"]) == (W, H),
              "length_15_22s": MIN_S <= info["dur"] <= MAX_S}
    edges = [0.0, info["dur"]] + list(cuts or [])
    frames = [f for f in crops(path) if all(abs(f[0] - e) > FADE + 0.1 for e in edges)]
    barred = [round(f[0], 2) for f in frames if f[1] < W - 8 or f[2] < H - 8]
    checks["no_black_bars"] = bool(frames) and not barred
    checks["captions_inside_frame"] = all(0 <= b["x"] and b["w"] <= MAX_TEXT_W and b["bottom"] <= H for b in (boxes or []))
    vol = mean_volume(path) if info["audio"] else None
    checks["audio_present"] = vol is not None and vol > -50
    lufs, peak = loudness(path) if info["audio"] else (None, None)
    checks["loudness_-14_LUFS"] = lufs is not None and abs(lufs + 14) <= 1.0 and peak is not None and peak <= -1.0
    return {"file": str(path), "pass": all(checks.values()), "checks": checks, "duration": round(info["dur"], 2),
            "mean_volume_db": vol, "lufs": lufs, "true_peak_db": peak, "captions": boxes or [], "frames_checked": len(frames), "frames_with_bars": len(barred),
            "first_barred_times": barred[:10]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--clip", action="append", required=True)
    ap.add_argument("--caption", action="append", default=[])
    ap.add_argument("--seconds", type=float, default=6.0)
    ap.add_argument("--voice")
    a = ap.parse_args(argv)
    r = build(Path(a.out), [Path(c) for c in a.clip], a.caption, a.seconds, Path(a.voice) if a.voice else None)
    print(json.dumps(r, ensure_ascii=False, indent=1))
    return 0 if r["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
