"""Compare free Hindi voices on the same script (GitHub only, nothing is posted): python cinema/voice_test.py gemini|chatterbox|kokoro OUTDIR"""
import base64, json, os, re, sys, time, urllib.error, urllib.request, wave
from pathlib import Path
import numpy as np

L = ["सोचो, दुनिया की सबसे ठंडी जगह, और वहाँ खौलता हुआ लावा!", "रोलो बोला, अरे भाई, बर्फ में आग? ये कैसे हो सकता है?", "ये है अंटार्कटिका, जहाँ चारों तरफ सिर्फ बर्फ ही बर्फ है।",
     "और इसी बर्फ के बीच खड़ा है, माउंट एरेबस। एक ज़िंदा ज्वालामुखी!", "इसके अंदर एक झील है। पानी की नहीं, पिघले हुए लावा की झील!", "ये दुनिया का सबसे दक्षिणी ज़िंदा ज्वालामुखी है।",
     "रोलो बोला, मैं तो जैकेट भी लाऊँगा, और पंखा भी!", "ऐसी ही मज़ेदार बातें रोज़ जानने के लिए, फॉलो करो डैश एक्स।"]


def save(p, x, sr):
    x = np.asarray(x, np.float32).reshape(-1)
    with wave.open(str(p), "wb") as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    print(p, f"{len(x) / sr:.1f}s")


def gemini(out):
    key = os.environ["GEMINI_API_KEY"]; base = "https://generativelanguage.googleapis.com/v1beta/"; H = {"x-goog-api-key": key, "Content-Type": "application/json"}
    get = lambda u, b=None: json.loads(urllib.request.urlopen(urllib.request.Request(base + u, json.dumps(b).encode() if b else None, H), timeout=180).read())
    names = [m["name"] for m in get("models?pageSize=1000")["models"] if "tts" in m["name"]]; print("tts models:", names)
    text = "Read this as a lively young Indian storyteller for a short video: natural spoken Hindi, warm, curious, excited, clear, a short pause between the lines. Read only the lines:\n\n" + "\n\n".join(L)
    n = 0
    for voice in ("Puck", "Kore"):
        for m in sorted(names, reverse=True):
            try:
                r = get(m + ":generateContent", {"contents": [{"parts": [{"text": text}]}], "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}}})
                d = r["candidates"][0]["content"]["parts"][0]["inlineData"]; sr = int((re.search(r"rate=(\d+)", d["mimeType"]) or [0, 24000])[1])
                save(out / f"gemini-{voice}.wav", np.frombuffer(base64.b64decode(d["data"]), "<i2") / 32768, sr); print(m, d["mimeType"]); n += 1; break
            except urllib.error.HTTPError as e: print(m, voice, "HTTP", e.code, re.sub(r"\s+", " ", e.read().decode("utf-8", "replace"))[:400])
            except Exception as e: print(m, voice, type(e).__name__, str(e)[:200])
            time.sleep(21)
    return n


def chatterbox(out):
    import torch
    from chatterbox.mtl_tts import ChatterboxMultilingualTTS
    t = time.time(); m = ChatterboxMultilingualTTS.from_pretrained(device="cpu"); print("load", time.time() - t); xs = []
    for l in L:
        t = time.time(); x = m.generate(l, language_id="hi", exaggeration=.6, cfg_weight=.4).squeeze().numpy(); print(f"{len(x) / m.sr:.1f}s of sound in {time.time() - t:.0f}s"); xs += [x, np.zeros(int(.3 * m.sr))]
        save(out / "chatterbox.wav", np.concatenate(xs), m.sr)
    return 1


def kokoro(out):
    from kokoro_onnx import Kokoro
    k = Kokoro("kokoro-v1.0.onnx", "voices-v1.0.bin")
    for v in ("hm_omega", "hf_alpha"):
        xs = []
        for l in L: x, sr = k.create(l, voice=v, speed=1.0, lang="hi"); xs += [x, np.zeros(int(.3 * sr))]
        save(out / f"kokoro-{v}.wav", np.concatenate(xs), sr)
    return 1


out = Path(sys.argv[2]); out.mkdir(exist_ok=True); sys.exit(0 if {"gemini": gemini, "chatterbox": chatterbox, "kokoro": kokoro}[sys.argv[1]](out) else 1)
