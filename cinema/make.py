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
    words = [re.sub("कमर[ाेों]|जंगल", "घर", w) for w in words]            # the word rules find "मरा" in कमरा (room) and "जंग" in जंगल (forest)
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


def fits(s, md): w = s.get("dates"); return not w or w[0] <= md <= w[1]          # ["12-24","12-25"] = only on these days


def pick(count, today, only=None):
    """Stories for a test run."""
    if only: return [s for s in bank() if s["id"] == only]
    u = used(); return sorted((s for s in bank() if s["id"] not in u and fits(s, today.strftime("%m-%d"))), key=lambda s: not s.get("dates"))[:count]


def ready():
    """Stories the nightly run may post: with a voice (owner, 2026-12-24), not used yet, not on "hold"."""
    u = used(); return [s for s in bank() if s["id"] not in u and s["blocks"][0].get("say") and not s.get("hold")]


def wanted(when):
    """config "kind": "cricket" or "fact" = every reel of that kind (owner, 2026-12-30: cricket does better on Instagram).
    "both" = one cricket and one fact reel a day; which of them comes at 12:30 swaps every day (test plan from 2026-12-28)."""
    k = json.loads((HERE / "config.json").read_text()).get("kind", "both")
    if k != "both": return k
    d = dt.datetime.fromisoformat(when); noon = d.hour < 16
    return "cricket" if noon == ((d.date() - dt.date(2026, 12, 28)).days % 2 == 0) else "fact"


def choose(rows, when):
    """The next story for this slot, or None. The wanted kind first, any other kind when that has run out."""
    ok = [s for s in rows if fits(s, when[5:10])]
    return next(iter(sorted(ok, key=lambda s: (not s.get("dates"), s.get("kind", "fact") != wanted(when)))), None)


def with_product(s, n, stage, force=False):
    """Every config "product_every"-th reel ends with a real product (4 = one reel every second day; 0 = never). The next product each time, see products.json."""
    every = json.loads((HERE / "config.json").read_text()).get("product_every", 0); f = HERE / "products.json"
    if not f.exists() or not (force or every and n % every == every - 1): return s
    rows = json.loads(f.read_text(encoding="utf-8")); p = rows[n // (every or 1) % len(rows)]
    new = {**s, "blocks": s["blocks"][:-1] + [{**{k: v for k, v in s["blocks"][-1].items() if k in ("say", "text")}, "scene": "end_product", "lines": p["lines"], "img": p["img"], "ball": p["ball"]}], "product": p}
    if text_problems(new, stage.lengths) or not (HERE / "a" / "p" / p["img"]).exists(): print("::warning::product ad left out:", p["img"]); return s
    stage.g.evaluate("n=>loadProduct(n)", p["img"]); print("PRODUCT", s["id"], "ends with", p["lines"][0]); return new


def queued():
    """(text of poster/queue.json, its posts, settings)"""
    from factory import queue as fq
    old = (REPO / "poster" / "queue.json").read_bytes().decode("utf-8")
    return old, json.loads(old)["posts"], {**fq.load_config(), **json.loads((HERE / "config.json").read_text())}


def open_slots(now, most):
    """The slots to fill tonight: the queue is kept "ahead" posts long, so one bad night never leaves a day empty."""
    from factory import queue as fq
    _, posts, cfg = queued(); whens = [p["when"] for p in posts if not p.get("skipped")]
    coming = sum(dt.datetime.fromisoformat(w) > now for w in whens); n = min(most, cfg.get("ahead", 10) - coming); print(coming, "posts are waiting in the queue")
    return fq.free_slots(whens, now, cfg, n) if n > 0 else []


def queue(done):
    from factory import queue as fq, seo
    old, posts, cfg = queued(); names = {p["media"].rsplit("/", 1)[-1] for p in posts}; entries = []
    for s, m, when in done:
        if m.name in names or (REPO / "social" / m.name).exists(): print("NOT QUEUED, already there:", m.name); continue
        yt, ig = fq.captions_for(s["hook"])
        entries.append((s, m, {"title": f"{m.stem} DASHX", "yt_title": fq.youtube_title(s["yt_title"]), "media": cfg["pages_base"] + m.name, "when": when, "networks": cfg["networks"],
                               "caption": yt, "captions": {"youtube": yt, "instagram": ig, "facebook": ig}, "comments": [seo.first_comment() + (f"\n\nIs reel wala {s['product']['lines'][0]}: {s['product']['link']}" if s.get("product") else "")], "status": "scheduled"}))
    if not entries: return
    new = fq.append_entries(old, [e for _, _, e in entries]); fq.verify_append_only(old, new, len(entries))
    u = used()
    for s, m, e in entries: shutil.copy2(m, REPO / "social" / m.name); u[s["id"]] = e["when"]; print("QUEUED", s["id"], e["when"])
    (REPO / "poster" / "queue.json").write_bytes(new.encode("utf-8")); USED.write_text(json.dumps(u, indent=1) + "\n")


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
        def one(s, n):
            """Make one reel. The video, or None when a check failed: a bad reel never stops the others."""
            try:
                s = with_product(s, n, st, a.product); p = text_problems(s, st.lengths)
                if not p: mp4, total = render(st, s, zlib.crc32(s["id"].encode())); p = inspect(mp4, total)
            except Exception as e: p = [f"{type(e).__name__}: {e}"]
            if p: print("FAILED", s["id"], "; ".join(p)); st.err.clear(); return None
            print("PASSED", s["id"], f"{total:.1f}s", mp4); return s, mp4
        if a.queue:
            slots, rows, done, tries = open_slots(now, a.count), ready(), [], 0
            for when in slots:
                while tries < len(slots) + 3 and (s := choose(rows, when)):           # after a failed reel the next story takes its place; it is tried again another night
                    rows.remove(s); tries += 1; r = one(s, len(used()) + len(done))
                    if r: done.append((*r, when)); break
            if done: queue(done)
            print(f"{len(done)} of {len(slots)} reels made and queued, {len(ready())} voice stories left")
            if len(done) < len(slots): print("::error::fewer reels than planned")
            return 1 if len(done) < len(slots) else 0
        todo = pick(a.count, now, a.id)
        if not todo: print("::warning::no unused story, add stories to cinema/stories.json"); return 0
        if a.cmd == "stills":
            OUT.mkdir(exist_ok=True); st.load(todo[0]); t = 0
            for i, b in enumerate(todo[0]["blocks"]):
                d = st.lengths[b["scene"]][0]; (OUT / f"still-{i}.jpg").write_bytes(st.frame(t + d * .72)); t += d
            return 0
        return 0 if all([one(s, len(used()) + i) for i, s in enumerate(todo)]) else 1


if __name__ == "__main__": sys.exit(main())
