"""Take in a batch of fact stories written elsewhere (for example by ChatGPT).

  python cinema/intake.py batch.json                 check every story, change nothing
  python cinema/intake.py batch.json --add ID ID     also add these stories to cinema/stories.json

Name an ID after --add only when someone has read its proof pages: this file can tell that a link opens, not that it proves the fact.
"""
import argparse, json, re, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse
import make

KEEP = ("id", "yt_title", "hook", "ball", "blocks")
norm = lambda s: re.sub(r"[^a-z0-9]+", " ", str(s).lower()).strip()


def questions():
    out = {}
    for f in (make.HERE / "trivia" / "categories").iterdir():
        for q, a in re.findall(r"#Q (.+?)\n\^ (.+?)\n", f.read_text(encoding="utf-8", errors="replace"), re.S): out.setdefault(norm(q), set()).add(norm(a))
    return out


def opens(url):
    u = urlparse(str(url)); h = u.hostname or ""
    if u.scheme != "https" or "." not in h or re.fullmatch(r"[\d.]+", h): return "not a normal https link"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=15) as r: return "" if r.status == 200 else f"status {r.status}"
    except Exception as e: return f"does not open by itself, look at it by hand ({str(e)[:60]})"


def problems(s, lengths, qs, seen):
    if not isinstance(s, dict) or not isinstance(s.get("blocks"), list) or not s["blocks"] or not all(isinstance(b, dict) and isinstance(b.get("scene"), str) for b in s["blocks"]): return ["no usable blocks"]
    if not re.fullmatch(r"[a-z0-9-]{3,40}", str(s.get("id", ""))): return ["id must be small letters, digits and dashes"]
    out = make.text_problems(s, lengths); q = norm(s.get("original_question", ""))
    if q not in qs: out.append("question is not in OpenTriviaQA")
    elif norm(s.get("original_answer", "")) not in qs[q]: out.append("answer is not the one in OpenTriviaQA")
    for k in (s["id"], norm(s.get("yt_title", "")), q):
        if k and k in seen: out.append(f"already have '{k}'")
        seen.add(k)
    for b in s["blocks"]:
        for i, l in enumerate([*b.get("lines", []), b.get("cap", "")]):
            if len(l) > (9 if i == 0 and b["scene"] in ("sky", "stumps") else 28): out.append(f"'{l}' is too long for {b['scene']}")
            if not l.isascii(): out.append(f"'{l}': the screen font has English letters only")
        if b["scene"] == "rolo" and b.get("bg", "jungle") not in ("jungle", "city", "space", "fort", "dawn", "sea", "ancient", "ice", "lab", "volcano", "desert"): out.append(f"unknown rolo bg {b.get('bg')}")
        poses = b.get("pose") or []; poses = [poses] if isinstance(poses, str) else poses
        if poses and (b["scene"] != "rolo" or len(poses) > 2 or any(x not in ("think", "shock", "laugh", "point", "angry") for x in poses)): out.append(f"bad pose {poses}")
    src = s.get("sources") or []
    if len({(urlparse(str(u)).hostname or "").removeprefix("www.") for u in src}) < 2: out.append("needs links from 2 different sites")
    if s.get("confidence") != "high": out.append("confidence is not high")
    return out


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("file"); ap.add_argument("--add", nargs="+", default=[]); a = ap.parse_args()
    rows = json.loads(Path(a.file).read_text(encoding="utf-8-sig")); rows = rows if isinstance(rows, list) else rows.get("stories", [])
    path = make.HERE / "stories.json"; old = json.loads(path.read_text(encoding="utf-8")); qs = questions(); good = {}
    seen = {k for s in old["stories"] for k in (s["id"], norm(s["yt_title"]), norm(s.get("question", ""))) if k}
    with make.Stage() as st: res = [(s, problems(s, st.lengths, qs, seen)) for s in rows]
    links = sorted({str(u) for s, p in res if not p for u in s["sources"]})
    with ThreadPoolExecutor(8) as ex: state = dict(zip(links, ex.map(opens, links)))
    for s, p in res:
        i = s.get("id") if isinstance(s, dict) else "?"
        if p: print("BAD ", i, "; ".join(p)); continue
        good[i] = s; print("GOOD", i, "|", s.get("fact_en", ""))
        for u in s["sources"]: print("      ", u, "|", state[str(u)] or "opens")
    print(f"{len(good)} good, {len(rows) - len(good)} bad")
    wrong = [i for i in a.add if i not in good]
    if wrong: print("NOTHING ADDED, not good:", ", ".join(wrong)); return 1
    if a.add:
        old["stories"] += [{**{k: good[i][k] for k in KEEP}, "source": good[i]["sources"], "question": good[i]["original_question"]} for i in dict.fromkeys(a.add)]
        path.write_bytes((json.dumps(old, ensure_ascii=False, indent=1) + "\n").encode()); print("ADDED", *dict.fromkeys(a.add))
    return 0


if __name__ == "__main__": sys.exit(main())
