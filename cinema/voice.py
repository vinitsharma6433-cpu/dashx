"""The Hindi voice of a reel. Google's free Gemini speech model reads the whole story in one go (so it sounds like one person talking),
then the pauses tell where each line starts. A second, independent check: Groq's free Whisper writes down what it hears, and that must match the story.
Needs GEMINI_API_KEY (GROQ_API_KEY for the check). The sound is kept in cinema/vo/ID.wav + ID.json while the job runs, never in the repo."""
import base64, difflib, json, os, re, time, urllib.error, urllib.request, wave
import numpy as np

STYLE = ("a friendly young Indian man telling his close friend something amazing, face to face; natural everyday spoken Hindi, never like a newsreader or an advertisement; clear words, lively and fairly quick, "
         "real curiosity, a small smile on the jokes, short pauses only")
BASE = "https://generativelanguage.googleapis.com/v1beta/"


norm = lambda s: re.sub(r"[^\u0900-\u097f]+", "", s).replace("़", "").replace("ँ", "ं").replace("।", "")


def call(url, body=None, headers=None, timeout=240):
    data = body if isinstance(body, bytes) or body is None else json.dumps(body).encode()
    with urllib.request.urlopen(urllib.request.Request(url, data, {"User-Agent": "cinema-voice/1.0", "Content-Type": "application/json", **(headers or {})}), timeout=timeout) as r: return json.loads(r.read())


def sound_in(d):
    """The first base64 sound anywhere in an answer, as (samples, rate)."""
    if isinstance(d, dict):
        x = d.get("data")
        if isinstance(x, str) and len(x) > 5000:
            raw = base64.b64decode(x); rate = int((re.search(r"rate=(\d+)", str(d.get("mime_type") or d.get("mimeType") or "")) or [0, 24000])[1])
            if raw[:4] == b"RIFF": rate = int.from_bytes(raw[24:28], "little"); k = raw.index(b"data") + 8; n = int.from_bytes(raw[k - 4:k], "little"); raw = raw[k:k + n] if 5000 < n <= len(raw) - k else raw[k:]    # what follows the sound is not sound
            return np.frombuffer(raw[:len(raw) // 2 * 2], "<i2").astype(np.float32) / 32768, rate
        d = list(d.values())
    if isinstance(d, list):
        for v in d:
            if (r := sound_in(v)) is not None: return r
    return None


def gemini(lines, voice):
    """The text is read word for word; how to say it goes in its own field, so it is never read aloud."""
    key = os.environ.get("GEMINI_API_KEY", "")
    if not key: raise RuntimeError("no GEMINI_API_KEY")
    why = ""
    for n in ("gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"):
        for wait in (0, 30, 60):
            time.sleep(wait)
            try:
                r = call(BASE + "interactions", {"model": n, "input": [{"type": "user_input", "content": [{"type": "text", "text": "\n\n".join(lines), "annotations": [{"type": "speech_metadata", "style": STYLE}]}]}],
                                                 "response_format": {"type": "audio"}, "generation_config": {"speech_config": [{"voice": voice}]}}, {"x-goog-api-key": key})
                a = sound_in(r)
                if a: print("voice:", n, voice); return a
                why = f"{n}: no sound in the answer {str(r)[:200]}"
            except urllib.error.HTTPError as e: why = f"{n}: HTTP {e.code} " + re.sub(r"\s+", " ", e.read().decode("utf-8", "replace"))[:300]
            except Exception as e: why = f"{n}: {type(e).__name__}"
            print(why)
            if "HTTP 400" in why or "HTTP 404" in why or "per day" in why: break      # free: 10 readings a day for each of the two models
    raise RuntimeError("no voice: " + why)


def tidy(x, sr, longest=.55):
    """Cut the silence at both ends and shorten long pauses."""
    h = sr // 100; e = np.sqrt((x[:len(x) // h * h].reshape(-1, h) ** 2).mean(1)); loud = e > max(.006, .03 * np.percentile(e, 95)); i = np.flatnonzero(loud)
    keep = np.zeros(len(loud), bool); keep[max(0, i[0] - 4):i[-1] + 12] = True; run = 0; cap = int(longest * 100)
    for k in range(i[0], i[-1] + 1):
        run = 0 if loud[k] else run + 1
        if run > cap: keep[k] = False
    return x[:len(loud) * h].reshape(-1, h)[keep].reshape(-1)


def starts(x, sr, lines):
    """Start second of every line: the pauses that best fit how long each line is."""
    h = sr // 100; e = np.sqrt((x[:len(x) // h * h].reshape(-1, h) ** 2).mean(1)); q = e < max(.008, .04 * np.percentile(e, 95)); gaps = []; s = None
    for i, v in enumerate([*q, False]):
        if v and s is None: s = i
        if not v and s is not None:
            if i - s >= 12 and s > 5: gaps.append((s / 100, i / 100))
            s = None
    total = len(x) / sr; w = np.array([len(l) + 6 for l in lines], float); want = np.cumsum(w)[:-1] / w.sum() * total; n = len(want)
    cost = lambda j, g: abs((g[0] + g[1]) / 2 - want[j]) - 4.5 * min(.6, g[1] - g[0])
    best = [[(1e9, -1)] * len(gaps) for _ in range(n)]
    for j in range(n):
        for k, g in enumerate(gaps):
            p = (0, -1) if j == 0 else min(((best[j - 1][m][0], m) for m in range(k) if g[0] - gaps[m][1] > .8), default=(1e9, -1)); best[j][k] = (p[0] + cost(j, g), p[1])
    if len(gaps) < n: raise RuntimeError("too few pauses in the voice")
    k = min(range(len(gaps)), key=lambda k: best[-1][k][0]); out = []
    if best[-1][k][0] > 1e8: raise RuntimeError("the pauses do not fit the lines")
    for j in range(n - 1, -1, -1): out.append(gaps[k][1] - .08); k = best[j][k][1]
    return [0.0] + out[::-1]


def exact(words, lines, x, sr):
    """Start second of every line from Whisper's word times (None when they do not fit)."""
    a, at = "", []
    for w in words or []: k = norm(w["word"]); a += k; at += [float(w["start"])] * len(k)
    b = "".join(map(norm, lines)); m = {}
    for i, j, n in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks():
        if n >= 3: m.update({j + k: at[i + k] for k in range(n)})
    out, pos = [0.0], 0; h = sr // 100; e = np.sqrt((x[:len(x) // h * h].reshape(-1, h) ** 2).mean(1))
    for l in lines[:-1]:
        pos += len(norm(l)); t = next((m[k] for k in range(pos, pos + 5) if k in m), None)
        if t is None: return None
        lo, hi = max(0, int(t * 100) - 45), min(len(e), int(t * 100) + 15); w = np.convolve(e, np.ones(8) / 8, "same")[lo:hi]    # the quietest moment around it
        if not len(w): return None
        out.append((lo + int(np.argmin(w))) / 100)
    return out if all(q - p > .8 for p, q in zip(out, out[1:])) else None


def heard(path, model="whisper-large-v3"):
    """What Whisper hears, or None when the check is not possible."""
    key = os.environ.get("GROQ_API_KEY", "")
    if not key: return None
    b = "xxCINEMAxx"; f = lambda n, v: f'--{b}\r\nContent-Disposition: form-data; name="{n}"\r\n\r\n{v}\r\n'.encode()
    body = f("model", model) + f("language", "hi") + f("response_format", "verbose_json") + f("timestamp_granularities[]", "word") + f"--{b}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a.wav\"\r\nContent-Type: audio/wav\r\n\r\n".encode() + open(path, "rb").read() + f"\r\n--{b}--\r\n".encode()
    try: return call("https://api.groq.com/openai/v1/audio/transcriptions", body, {"Authorization": "Bearer " + key, "Content-Type": "multipart/form-data; boundary=" + b})
    except Exception as e: print("voice check not possible:", type(e).__name__, getattr(e, "code", "")); return None


def speak(story, folder):
    """Makes the voice and returns (wav path, seconds of every block)."""
    folder.mkdir(exist_ok=True); wav, info = folder / f"{story['id']}.wav", folder / f"{story['id']}.json"; lines = [b["say"] for b in story["blocks"]]
    if wav.exists() and info.exists() and (d := json.loads(info.read_text(encoding="utf-8")))["lines"] == lines: return wav, d["dur"]
    why = ""
    for voice in (story.get("voice", "Achird"), "Puck"):
        x, sr = gemini(lines, voice); x = tidy(x, sr); k = sr // 50; x[:k] *= np.linspace(0, 1, k); x[-k:] *= np.linspace(1, 0, k); x = x / np.abs(x).max() * .89
        with wave.open(str(wav), "wb") as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes((x * 32767).astype("<i2").tobytes())
        for m in ("whisper-large-v3", "whisper-large-v3-turbo"):      # Whisper sometimes skips a part, so a bad result is listened to again
            t = heard(wav, m); text = (t or {}).get("text", ""); same = 1 if t is None else difflib.SequenceMatcher(None, norm(text), norm("".join(lines)), autojunk=False).ratio(); print(f"voice {len(x) / sr:.1f}s, match {same:.2f}"); print("heard:", text)
            if same >= .8: break
        if same < .8 or len(re.findall("[A-Za-z]", text)) > 120:      # some English words are fine (stump, match), read-aloud instructions are not
            why = f"the voice says something else ({same:.2f})"; print(why); continue
        s = exact((t or {}).get("words"), lines, x, sr); print("line times from", "the words" if s else "the pauses"); s = s or starts(x, sr, lines)
        dur = [round(b - a, 3) for a, b in zip(s, s[1:] + [len(x) / sr + 1.5])]; print("seconds per scene:", dur)
        info.write_text(json.dumps({"lines": lines, "dur": dur}, ensure_ascii=False), encoding="utf-8"); return wav, dur
    raise RuntimeError(why)
