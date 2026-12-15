"""Bruno Bhai episode writer (Dramatron-style, DRY RUN ONLY): logline -> 3 scene beats -> 3-4 Roman Hinglish captions ->
1-2 short Meerut-style Hindi voice lines -> 3 portrait image-to-video prompts -> title + 2-line description + 1 link.
Each episode is graded by a second call and rewritten (at most twice) if weak; the best draft is kept. Output: reelfactory/series/episodes/part_N.json + .md.
It never writes the story bank, never queues and never posts. Model calls go through scripts/refill_bank.ask (Groq first, Gemini fallback).

    python scripts/bruno_episode.py 2 3 4          # needs GROQ_API_KEY and/or GEMINI_API_KEY in the environment
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
SERIES = ROOT / "series" / "bruno_bhai.json"
OUT = ROOT / "series" / "episodes"
LINK = "https://www.amazon.in/dp/B0H4QG8FKG"
MIN_GRADE = 7                      # the average of the editor scores must reach this
FLOOR_GRADE = 6                    # and no single score may be below this
MAX_TRIES = 3                      # first draft + up to 2 rewrites; the best graded draft is kept
GRADE_KEYS = ("hook", "clear", "funny", "cliffhanger", "voice")
BANNED = re.compile(r"\bsheru\b|sachin|tendulkar|kohli|virat|dhoni|rohit|bumrah|gill|pandya|jadeja|temple|mandir|masjid|church|gurudwara|\bgod\b|bhagwan|allah|puja|namaz", re.I)
REF_START = "From the reference image"


def bible() -> dict:
    return json.loads(SERIES.read_text(encoding="utf-8"))


def ending_for(ep: dict) -> str:
    """The words the last caption must contain: the next part's cliffhanger, or the season's own ending."""
    return ep.get("ending") if ep["n"] == 10 else f"Part {ep['n'] + 1} kal"


def title_for(b: dict, ep: dict) -> str:
    return b["title_format"].format(title=ep["title"], n=ep["n"])


def prompt(b: dict, ep: dict, prev: dict | None, feedback: str = "") -> list[dict]:
    cast = "; ".join(f"{c['name']}: {c.get('look', '')} {c.get('role', '')} {c.get('no_reference_rule', '')}".strip() for c in b["cast"])
    sys_msg = (
        "You write ONE short episode of a kids' cartoon reel series for YouTube Shorts and Instagram Reels (15 to 22 seconds, portrait 9:16). "
        "Work like a screenwriter: first the logline, then exactly 3 scene beats, then the text. Reply with ONLY a JSON object:\n"
        '{"logline": "...", "beats": ["...", "...", "..."], "captions": [["white line", "yellow line"], ...3 or 4 pairs], '
        '"voice_lines": ["...", "..."], "video_prompts": ["...", "...", "..."], "description": ["line 1", "line 2"]}\n'
        f"Hero: {b['hero']['name']} - {b['hero']['look']}. Cast: {cast}.\n"
        f"Formula: {' -> '.join(b['formula'])}. The last caption must end the episode with '{ending_for(ep)}'.\n"
        "HOOK (most important): caption 1 must stop the thumb in 2 seconds: a surprise, a dare or a question a kid wants answered "
        "(e.g. 'Ye ball phategi ya nahi?', 'Tiger Bhai ka challenge!'), never a plain 'Bruno ready'. "
        "FUNNY: one clear joke per episode (a mix-up, Bruno's over-the-top swag backfiring, a kid's cheeky line), set up in shot 2 and paid off in shot 3.\n"
        "Rules: " + " ".join(b["rules"]) + "\n"
        "captions: Roman Hinglish (Hindi words in English letters), each line at most 28 characters, punchy; at least one line contains DASHX.\n"
        "voice_lines: 1 or 2 lines in Devanagari Hindi, Meerut gully style (अबे, ओ भाई, बवाल, तगड़ा), at most 8 words each.\n"
        f"video_prompts: exactly 3, one per beat, English, each starts with '{REF_START} of Bruno Bhai,' and describes ONE simple camera shot "
        "of 3 to 5 seconds (motion, camera move, light). Bruno's look never changes. Tiger Bhai has no reference image: show only black paws.\n"
        "The video model starts every shot FROM the reference picture (Bruno standing in the same gully lane), so each shot must stay "
        "in that lane with Bruno in frame doing ONE simple action (swing, toss, look up, point, cheer). No cuts, no 'cut to', no other "
        "location, no other full bodies; another dog may only appear as black paws at the edge of the frame.\n"
        "description: 2 short lines, Roman Hinglish, no hashtags, no price, no 'best'."
    )
    user = f"Episode {ep['n']}: {title_for(b, ep)}. Beat: {ep['beat']}" + (f" Key line: {ep['key_line']}." if ep.get("key_line") else "") \
        + (f" Ending: {ep['ending']}." if ep.get("ending") else "")
    if prev:
        user += f"\nPrevious episode ended with: {prev.get('captions', [[''] * 2])[-1]}"
    if feedback:
        user += f"\nAn editor said this draft was weak, fix it: {feedback}"
    return [{"role": "system", "content": sys_msg}, {"role": "user", "content": user}]


def parse(txt: str) -> dict | None:
    m = re.search(r"\{.*\}", txt or "", re.S)
    try:
        return json.loads(m.group(0)) if m else None
    except Exception:
        return None


def problems(e: dict, n: int, ending: str | None = None) -> list[str]:
    """Our own checks, no model call."""
    out = []
    caps = e.get("captions") or []
    if not (3 <= len(caps) <= 4) or not all(isinstance(c, list) and len(c) == 2 for c in caps):
        out.append("captions must be 3 or 4 pairs of 2 lines")
    flat = [str(x) for c in caps for x in (c if isinstance(c, list) else [c])]
    if any(len(x) > 28 for x in flat):
        out.append("a caption line is longer than 28 characters")
    if not any("DASHX" in x for x in flat):
        out.append("no caption contains DASHX")
    end = (ending or f"Part {n + 1} kal").lower()
    if flat and end not in " ".join(flat[-2:]).lower():
        out.append(f"the last caption does not say '{ending or f'Part {n + 1} kal'}'")
    if len(e.get("beats") or []) != 3:
        out.append("needs exactly 3 beats")
    vp = e.get("video_prompts") or []
    if len(vp) != 3 or not all(str(p).startswith(REF_START) for p in vp):
        out.append(f"needs exactly 3 video prompts that start with '{REF_START}'")
    if any(re.search(r"\bcut to\b|next gully|another street|rooftop view", str(p), re.I) for p in vp):
        out.append("a video prompt leaves the reference lane (cut to / next gully): keep every shot in the same lane")
    vl = e.get("voice_lines") or []
    if not (1 <= len(vl) <= 2) or not all(re.search(r"[ऀ-ॿ]", str(v)) for v in vl):
        out.append("needs 1 or 2 Hindi (Devanagari) voice lines")
    if len(e.get("description") or []) != 2:
        out.append("description must be 2 lines")
    if BANNED.search(json.dumps(e, ensure_ascii=False)):
        out.append("contains a banned name or word (Sheru, a real cricketer or religion)")
    return out


def grade(e: dict, ask) -> dict:
    msg = ("You are a strict editor of kids' comedy reels. Grade this episode plan. Reply with ONLY JSON: "
           '{"hook":1-10,"clear":1-10,"funny":1-10,"cliffhanger":1-10,"voice":1-10,"kid_safe":true|false,"issue":"one short sentence"}. '
           "hook = do the first 2 seconds grab attention; clear = a kid understands what happens from the captions alone; "
           "voice = the Hindi voice lines are natural words a Meerut gully kid really says (an odd or made-up word scores low). "
           "Captions are Roman Hinglish ON PURPOSE (the channel's style): do not mark down for mixing Hindi and English.\n\n"
           + json.dumps(e, ensure_ascii=False))
    code, txt = ask([{"role": "user", "content": msg}], 0.0, 800)
    g = parse(txt) if code == 200 else None
    if not g:
        return {"ok": False, "issue": f"grader unavailable (HTTP {code})"}
    try:
        scores = [int(g.get(k, 0)) for k in GRADE_KEYS]
        g["ok"] = g.get("kid_safe") is True and sum(scores) / len(scores) >= MIN_GRADE and min(scores) >= FLOOR_GRADE
    except Exception:
        g["ok"] = False
    return g


def score(rec: dict) -> float:
    """Which draft to keep: no rule problems first, then the editor's total."""
    g = rec.get("grade") or {}
    total = sum(int(g.get(k, 0) or 0) for k in GRADE_KEYS) if isinstance(g, dict) else 0
    return (0 if rec.get("problems") else 1000) + total


def write_one(b: dict, ep: dict, prev: dict | None, ask) -> dict:
    """One episode: draft, check, grade, at most MAX_TRIES - 1 rewrites; the best draft is saved."""
    tries, feedback, rec, best = [], "", {}, None
    for attempt in range(1, MAX_TRIES + 1):
        code, txt = ask(prompt(b, ep, prev, feedback), 0.8, 2500)
        e = parse(txt) if code == 200 else None
        if not e:
            tries.append({"attempt": attempt, "http": code, "error": "no usable JSON"})
            feedback = "Reply with ONLY the JSON object."
            continue
        probs = problems(e, ep["n"], ending_for(ep))
        g = grade(e, ask) if not probs else {"ok": False, "issue": "; ".join(probs)}
        tries.append({"attempt": attempt, "http": code, "problems": probs, "grade": g})
        rec = {**e, "title": title_for(b, ep), "link": LINK, "grade": g, "problems": probs}
        if best is None or score(rec) > score(best):
            best = rec
        if not probs and g.get("ok"):
            break
        feedback = "; ".join(probs) or g.get("issue", "")
    rec = best or rec
    import refill_bank as rb  # noqa: PLC0415
    return {"part": ep["n"], "provider": rb.STATE.get("provider"), "tries": tries, "episode": rec,
            "status": "ok" if rec and not rec.get("problems") and rec.get("grade", {}).get("ok") else "weak"}


def to_md(r: dict) -> str:
    e = r["episode"]
    if not e:
        return f"# Part {r['part']}: not written ({r['tries']})\n"
    L = [f"# {e['title']}", f"Status: {r['status']} | provider: {r['provider']} | grade: {json.dumps(e.get('grade'), ensure_ascii=False)}", "",
         f"**Logline:** {e.get('logline', '')}", "", "**Beats**", *[f"{i + 1}. {x}" for i, x in enumerate(e.get("beats", []))], "",
         "**Captions**", *[f"- {c[0]} / {c[1]}" for c in e.get("captions", []) if isinstance(c, list) and len(c) == 2], "",
         "**Voice lines**", *[f"- {v}" for v in e.get("voice_lines", [])], "",
         "**Video prompts**", *[f"{i + 1}. {p}" for i, p in enumerate(e.get("video_prompts", []))], "",
         "**Description**", *e.get("description", []), e["link"]]
    return "\n".join(L) + "\n"


def main(parts: list[int], ask=None) -> int:
    import refill_bank as rb  # noqa: PLC0415
    ask = ask or rb.ask
    rb.CALLS["n"] = rb.load_usage()
    b = bible()
    eps = {e["n"]: e for e in b["episodes"]}
    OUT.mkdir(parents=True, exist_ok=True)
    prev = None
    for n in parts:
        if n not in eps:
            print(f"part {n}: not in the season plan")
            continue
        r = write_one(b, eps[n], prev, ask)
        (OUT / f"part_{n}.json").write_text(json.dumps(r, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        (OUT / f"part_{n}.md").write_text(to_md(r), encoding="utf-8", newline="\n")
        print(f"part {n}: {r['status']} via {r['provider']} | tries: {[(t['attempt'], t['http']) for t in r['tries']]}")
        prev = r["episode"] or prev
    return 0


if __name__ == "__main__":
    sys.exit(main([int(x) for x in sys.argv[1:]] or [2, 3, 4]))
