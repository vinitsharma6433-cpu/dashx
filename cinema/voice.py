"""The Hindi voice of a reel. Google's free Gemini speech model reads the whole story in one go (so it sounds like one person talking),
then the pauses tell where each line starts. A second, independent check: Groq's free Whisper writes down what it hears, and that must match the story.
Needs GEMINI_API_KEY (GROQ_API_KEY for the check). The sound is kept in cinema/vo/ID.wav + ID.json while the job runs, never in the repo."""
import base64, difflib, json, os, re, time, urllib.error, urllib.request, wave
import numpy as np

STYLE = ("Speak as a friendly young Indian man telling his close friend something amazing, face to face. Natural everyday spoken Hindi, never like a newsreader or an advertisement. Clear words, medium-fast, "
         "lively ups and downs, real curiosity, a small smile on the jokes, a tiny pause after an important word. Leave a short pause between paragraphs. Say only these paragraphs, word for word:\n\n")
BASE = "https://generativelanguage.googleapis.com/v1beta/"


def call(url, body=None, headers=None, timeout=240):
    data = body if isinstance(body, bytes) or body is None else json.dumps(body).encode()
    with urllib.request.urlopen(urllib.request.Request(url, data, {"User-Agent": "cinema-voice/1.0", "Content-Type": "application/json", **(headers or {})}), timeout=timeout) as r: return json.loads(r.read())


def gemini(lines, voice):
    key = os.environ.get("GEMINI_API_KEY", "")
    if not key: raise RuntimeError("no GEMINI_API_KEY")
    H = {"x-goog-api-key": key}; names = sorted((m["name"] for m in call(BASE + "models?pageSize=1000", None, H)["models"] if "tts" in m["name"]), key=lambda n: ("pro" in n, [-float(x) for x in re.findall(r"\d+(?:\.\d+)?", n)[:1]]))
    print("speech models:", ", ".join(names)); why = ""
    for n in names:
        for wait in (0, 25):
            time.sleep(wait)
            try:
                r = call(f"{BASE}{n}:generateContent", {"contents": [{"parts": [{"text": STYLE + "\n\n".join(lines)}]}], "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}}}, H)
                d = r["candidates"][0]["content"]["parts"][0]["inlineData"]; print("voice:", n, voice)
                return np.frombuffer(base64.b64decode(d["data"]), "<i2").astype(np.float32) / 32768, int((re.search(r"rate=(\d+)", d["mimeType"]) or [0, 24000])[1])
            except urllib.error.HTTPError as e: why = f"{n}: HTTP {e.code}"; print(why)
            except Exception as e: why = f"{n}: {type(e).__name__}"; print(why)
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


def heard(path):
    """What Whisper hears, or None when the check is not possible."""
    key = os.environ.get("GROQ_API_KEY", "")
    if not key: return None
    b = "xxCINEMAxx"; f = lambda n, v: f'--{b}\r\nContent-Disposition: form-data; name="{n}"\r\n\r\n{v}\r\n'.encode()
    body = f("model", "whisper-large-v3") + f("language", "hi") + f"--{b}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"a.wav\"\r\nContent-Type: audio/wav\r\n\r\n".encode() + open(path, "rb").read() + f"\r\n--{b}--\r\n".encode()
    try: return call("https://api.groq.com/openai/v1/audio/transcriptions", body, {"Authorization": "Bearer " + key, "Content-Type": "multipart/form-data; boundary=" + b})["text"]
    except Exception as e: print("voice check not possible:", type(e).__name__, getattr(e, "code", "")); return None


def speak(story, folder):
    """Makes the voice and returns (wav path, seconds of every block)."""
    folder.mkdir(exist_ok=True); wav, info = folder / f"{story['id']}.wav", folder / f"{story['id']}.json"; lines = [b["say"] for b in story["blocks"]]
    if wav.exists() and info.exists() and (d := json.loads(info.read_text(encoding="utf-8")))["lines"] == lines: return wav, d["dur"]
    norm = lambda s: re.sub(r"[^\u0900-\u097f]+", "", s).replace("़", "").replace("ँ", "ं"); why = ""
    for voice in (story.get("voice", "Puck"), "Charon"):
        x, sr = gemini(lines, voice); x = tidy(x, sr); x = x / np.abs(x).max() * .89
        with wave.open(str(wav), "wb") as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes((x * 32767).astype("<i2").tobytes())
        t = heard(wav); same = 1 if t is None else difflib.SequenceMatcher(None, norm(t), norm("".join(lines)), autojunk=False).ratio(); print(f"voice {len(x) / sr:.1f}s, match {same:.2f}"); print("heard:", t)
        if same < .8: why = f"the voice says something else ({same:.2f})"; continue
        s = starts(x, sr, lines); dur = [round(b - a, 3) for a, b in zip(s, s[1:] + [len(x) / sr + 1.5])]; print("seconds per scene:", dur)
        info.write_text(json.dumps({"lines": lines, "dur": dur}, ensure_ascii=False), encoding="utf-8"); return wav, dur
    raise RuntimeError(why)
