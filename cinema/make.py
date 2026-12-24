"""DASHX Cinema: story -> video -> quality check -> poster queue.

  python cinema/make.py list                     show the story bank and what is used
  python cinema/make.py check                    check every story (scenes, text, DASHX word rules), render nothing
  python cinema/make.py ideas animals heart      questions from cinema/trivia (category, then a word) to turn into new fact stories; check each fact first
  python cinema/make.py stills ID                draw one picture per scene (fast preview)
  python cinema/make.py run --count 1            TEST: render + check, videos stay in cinema/out/, nothing is queued
  python cinema/make.py run --count 2 --queue    also copy passed reels to social/ and append them to poster/queue.json

A reel that fails any check is never queued. It never edits or removes an existing queue entry.
A file named STOP_QUEUE or STOP_CINEMA in the repo root stops it.
"""
import argparse, base64, datetime as dt, json, re, shutil, subprocess, sys, zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
OUT = HERE / "out"
USED = HERE / "used.json"
sys.path.insert(0, str(REPO / "reelfactory"))
sys.path.insert(0, str(HERE))
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
FPS = 30


def bank(): return json.loads((HERE / "stories.json").read_text(encoding="utf-8"))["stories"]
def used(): return json.loads(USED.read_text(encoding="utf-8")) if USED.exists() else {}


class Stage:
    """The browser page that draws the frames."""
    def __enter__(self):
        from playwright.sync_api import sync_playwright
        self.p = sync_playwright().start()
        self.b = self.p.chromium.launch(args=["--allow-file-access-from-files"])
        self.g = self.b.new_page(); self.err = []
        self.g.on("pageerror", lambda e: self.err.append(str(e)))
        self.g.goto((HERE / "index.html").as_uri()); self.g.evaluate("ready")
        self.lengths = self.g.evaluate("lengths()")
        return self
    def __exit__(self, *a): self.b.close(); self.p.stop()
    def load(self, s): return self.g.evaluate("s=>setStory(s)", s)
    def frame(self, t):
        d = self.g.evaluate("t=>at(t)", t)
        if self.err: raise RuntimeError("page error: " + self.err[0])
        return base64.b64decode(d.split(",")[1])


def text_problems(s, lengths):
    from factory import queue as fq
    out = []
    for k in ("id", "yt_title", "hook", "ball", "blocks"):
        if not s.get(k): out.append(f"missing {k}")
    if s.get("ball") not in ("red", "yellow"): out.append("ball must be red or yellow")
    if len(s.get("yt_title", "")) >= 60: out.append("yt_title must be under 60 letters")
    for k in ("word_before", "word_after"):
        if s.get(k) and len(s[k]) != 4: out.append(f"{k} must have exactly 4 letters")
    for b in s["blocks"]:
        if b["scene"] not in lengths: out.append(f"unknown scene {b['scene']}"); continue
        n = lengths[b["scene"]][1]
        if not b.get("say") and len(b.get("lines", [])) != n: out.append(f"{b['scene']} needs {n} line(s)")
    if not s["blocks"][-1]["scene"].startswith("end_"): out.append("the last scene must be an end_ scene")
    if s["blocks"][-1]["scene"] == "end_product" and not s["blocks"][-1].get("img"): out.append("end_product is added by the machine, use another end_ scene")
    b0 = s["blocks"][0]
    if not (b0.get("cap") or b0.get("text") or any(b0.get("lines", []))): out.append("the first scene needs text")
    d = sum(lengths[b["scene"]][0] for b in s["blocks"] if b["scene"] in lengths)
    talk = [b.get("say", "") for b in s["blocks"]]
    if any(talk):
        if not all(talk): out.append("every scene needs a voice line")
        if not 300 <= len("".join(talk)) <= 640: out.append(f"voice text has {len(''.join(talk))} letters (must be 300-640, about 30-55 seconds)")
        if not all(b.get("text") for b in s["blocks"]): out.append("every scene needs its Hinglish text")
    elif not 10 <= d <= 20: out.append(f"length {d:.1f}s (must be 10-20s)")
    words = [s.get("yt_title", ""), s.get("hook", ""), s.get("word_before", ""), s.get("word_after", "")]
    for b in s["blocks"]: words += [" ".join(b.get("lines", [])), b.get("cap", ""), b.get("say", ""), " ".join(b.get("text", []))]
    for w in words: out += [f"'{w}': {p}" for p in fq.banned_problems(w)]
    return out


def ff(*a): return subprocess.run(["ffmpeg", "-hide_banner", "-nostats", *map(str, a)], capture_output=True, text=True, errors="replace")


def render(stage, s, seed):
    import sound
    OUT.mkdir(exist_ok=True); name = f"cine-{s['id']}"
    vo = None
    if s["blocks"][0].get("say"):
        import voice
        vo, dur = voice.speak(s, OUT); s = {**s, "blocks": [{**b, "dur": d} for b, d in zip(s["blocks"], dur)]}
        if not 28 <= sum(dur) <= 58: raise RuntimeError(f"voice reel is {sum(dur):.0f}s, must be 28-58s")
    total = stage.load(s); sound.make(s, stage.lengths, OUT / f"{name}.wav", seed, vo)
    silent = OUT / f"{name}.silent.mp4"
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", str(FPS), "-i", "-", "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
                          "-c:v", "libx264", "-crf", "23", "-preset", "medium", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", str(silent)], stdin=subprocess.PIPE)
    for i in range(round(total * FPS)): p.stdin.write(stage.frame(i / FPS + 1e-5))
    p.stdin.close()
    if p.wait(): raise RuntimeError("ffmpeg failed")
    mp4 = OUT / f"{name}.mp4"
    r = ff("-y", "-i", silent, "-i", OUT / f"{name}.wav", "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-af", "loudnorm=I=-14.5:TP=-2.5:LRA=9,aresample=48000,alimiter=limit=0.75:attack=2:release=60:level=false", "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", mp4)
    if r.returncode: raise RuntimeError(r.stderr[-300:])
    silent.unlink(); (OUT / f"{name}.wav").unlink()
    return mp4, total


def inspect(mp4, total):
    """Every check must pass."""
    bad = []
    i = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration,size:stream=codec_name,codec_type,width,height,r_frame_rate", "-of", "json", str(mp4)], capture_output=True, text=True).stdout or "{}")
    v = next((x for x in i.get("streams", []) if x["codec_type"] == "video"), {}); a = next((x for x in i.get("streams", []) if x["codec_type"] == "audio"), None)
    if (v.get("width"), v.get("height"), v.get("r_frame_rate"), v.get("codec_name")) != (1080, 1920, "30/1", "h264"): bad.append(f"wrong video format {v}")
    if abs(float(i.get("format", {}).get("duration", 0)) - total) > .2: bad.append("wrong length")
    if int(i.get("format", {}).get("size", 0)) > 60e6: bad.append("file is over 60 MB")
    if not a: bad.append("no sound")
    e = ff("-i", mp4, "-af", "volumedetect", "-vn", "-f", "null", "-").stderr
    m, p = re.search(r"mean_volume: (-?[\d.]+)", e), re.search(r"max_volume: (-?[\d.]+)", e)
    if not m or float(m[1]) < -26: bad.append(f"sound too quiet ({m and m[1]} dB)")
    if not p or float(p[1]) > -.2: bad.append(f"sound is clipping ({p and p[1]} dB)")
    e = ff("-i", mp4, "-vf", "blackdetect=d=0.2:pix_th=0.06,freezedetect=n=-60dB:d=1.5", "-an", "-f", "null", "-").stderr
    if "black_duration" in e: bad.append("black frames")
    if "freeze_duration" in e: bad.append("frozen picture")
    return bad


def pick(count, today, only=None, talking=False):
    u = used(); rows = [s for s in bank() if (s["id"] == only if only else s["id"] not in u)]
    if only: return rows
    md = today.strftime("%m-%d"); live = []
    for s in rows:
        if talking and (s.get("hold") or not s["blocks"][0].get("say")): continue      # only reels with a voice are posted (owner, 2026-12-24); "hold" waits for the owner's OK
        w = s.get("dates")                                   # ["12-24","12-25"] = only on these days
        if w and not (w[0] <= md <= w[1]): continue
        live.append((0 if w else 1, s))
    live = [s for _, s in sorted(live, key=lambda x: x[0])]
    return live[:count]


def with_product(s, n, stage, force=False):
    """Every config "product_every"-th reel ends with a real product (4 = one reel every second day; 0 = never). The next product each time, see products.json."""
    every = json.loads((HERE / "config.json").read_text()).get("product_every", 0); f = HERE / "products.json"
    if not f.exists() or not (force or every and n % every == every - 1): return s
    rows = json.loads(f.read_text(encoding="utf-8")); p = rows[n // (every or 1) % len(rows)]
    new = {**s, "blocks": s["blocks"][:-1] + [{**{k: v for k, v in s["blocks"][-1].items() if k in ("say", "text")}, "scene": "end_product", "lines": p["lines"], "img": p["img"], "ball": p["ball"]}], "product": p}
    if text_problems(new, stage.lengths) or not (HERE / "a" / "p" / p["img"]).exists(): print("::warning::product ad left out:", p["img"]); return s
    stage.g.evaluate("n=>loadProduct(n)", p["img"]); print("PRODUCT", s["id"], "ends with", p["lines"][0]); return new


def queue(done, now):
    from factory import queue as fq, seo
    q = REPO / "poster" / "queue.json"; old = q.read_bytes().decode("utf-8"); posts = json.loads(old)["posts"]
    cfg = {**fq.load_config(), **json.loads((HERE / "config.json").read_text())}
    names = {p["media"].rsplit("/", 1)[-1] for p in posts}
    done = [(s, m) for s, m in done if m.name not in names and not (REPO / "social" / m.name).exists()]
    entries = []
    for (s, m), when in zip(done, fq.free_slots([p["when"] for p in posts if not p.get("skipped")], now, cfg, len(done))):
        w = s.get("dates")
        if w and not (w[0] <= when[5:10] <= w[1]): print(f"NOT QUEUED {s['id']}: next free slot {when} is outside its dates"); continue
        yt, ig = fq.captions_for(s["hook"])
        entries.append((s, m, {"title": f"{m.stem} DASHX", "yt_title": fq.youtube_title(s["yt_title"]), "media": cfg["pages_base"] + m.name, "when": when, "networks": cfg["networks"],
                               "caption": yt, "captions": {"youtube": yt, "instagram": ig, "facebook": ig}, "comments": [seo.first_comment() + (f"\n\nIs reel wala {s['product']['lines'][0]}: {s['product']['link']}" if s.get("product") else "")], "status": "scheduled"}))
    if not entries: return
    new = fq.append_entries(old, [e for _, _, e in entries]); fq.verify_append_only(old, new, len(entries))
    u = used()
    for s, m, e in entries: shutil.copy2(m, REPO / "social" / m.name); u[s["id"]] = e["when"]; print("QUEUED", s["id"], e["when"])
    q.write_bytes(new.encode("utf-8")); USED.write_text(json.dumps(u, indent=1) + "\n")


def ideas(cat, word):
    for f in sorted((HERE / "trivia" / "categories").iterdir()):
        if cat and f.name != cat: continue
        for q, a in re.findall(r"#Q (.+?)\n\^ (.+?)\n", f.read_text(encoding="utf-8", errors="replace"), re.S):
            if not word or word.lower() in (q + a).lower(): print(f"[{f.name}] {' '.join(q.split())} => {a}")


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["list", "check", "stills", "run", "ideas"]); ap.add_argument("id", nargs="?"); ap.add_argument("word", nargs="?")
    ap.add_argument("--count", type=int, default=1); ap.add_argument("--queue", action="store_true"); ap.add_argument("--product", action="store_true", help="end every reel of this run with a product"); a = ap.parse_args()
    for f in ("STOP_QUEUE", "STOP_CINEMA"):
        if (REPO / f).exists(): print(f, "exists: nothing was done"); return 0
    now = dt.datetime.now(IST)
    if a.cmd == "ideas": ideas(a.id, a.word); return 0
    if a.cmd == "list":
        u = used()
        for s in bank(): print(("used " + u[s["id"]][:10] if s["id"] in u else "ready          "), s["id"], "|", s["yt_title"], "|", s.get("dates", ""))
        print("left:", sum(s["id"] not in u for s in bank())); return 0
    with Stage() as st:
        if a.cmd == "check":
            n = 0
            ids = [s["id"] for s in bank()]
            if len(ids) != len(set(ids)): print("FAIL two stories share an id"); n += 1
            for s in bank():
                p = text_problems(s, st.lengths); n += bool(p); print("FAIL" if p else "ok  ", s["id"], "; ".join(p))
            return 1 if n else 0
        todo = pick(a.count, now + dt.timedelta(days=0), a.id, talking=a.queue)
        if not todo: print("::warning::no unused story fits today (only stories with a voice are queued), add stories to cinema/stories.json"); return 0
        if a.cmd == "stills":
            OUT.mkdir(exist_ok=True); st.load(todo[0]); t = 0
            for i, b in enumerate(todo[0]["blocks"]):
                d = st.lengths[b["scene"]][0]; (OUT / f"still-{i}.jpg").write_bytes(st.frame(t + d * .72)); t += d
            return 0
        done, failed = [], 0
        for i, s in enumerate(todo):
            s = with_product(s, len(used()) + i, st, a.product); p = text_problems(s, st.lengths)
            if not p:
                try: mp4, total = render(st, s, zlib.crc32(s["id"].encode())); p = inspect(mp4, total)
                except Exception as e: p = [f"{type(e).__name__}: {e}"]              # one bad reel must not lose the others
            if p: failed += 1; print("FAILED", s["id"], "; ".join(p))
            else: done.append((s, mp4)); print("PASSED", s["id"], f"{total:.1f}s", mp4)
    if a.queue and done: queue(done, now)
    left = sum(s["id"] not in used() for s in bank())
    if left < 6: print(f"::warning::only {left} cinema stories left, add more to cinema/stories.json")
    return 1 if failed else 0


if __name__ == "__main__": sys.exit(main())
