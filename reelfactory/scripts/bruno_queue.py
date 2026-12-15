"""Queue step for a finished Bruno Bhai dry run. OFF by default: it then only writes the entry it WOULD add.

    python scripts/bruno_queue.py 2              # run from reelfactory/, after scripts/bruno_dry_run.py 2

Reads dry_run/part_N/report.json + series/episodes/part_N.json. The reel is eligible only if ALL hold:
  - QC passed (bruno_edit.qc) and the episode status is "ok" (rules + editor grade)
  - title, captions and description pass the DASHX word rules (factory.queue.banned_problems)
  - social/bruno-bhai-part-N.mp4 is not in the queue yet
Switch: BRUNO_QUEUE=on in the environment. Anything else (default) = OFF: writes dry_run/part_N/queue_entry.json and stops.
ON: copies the reel to ../social/bruno-bhai-part-N.mp4 and APPENDS one entry to ../poster/queue.json at the next free Bruno
slot (BRUNO_SLOTS, separate from the factory's 12:30/20:30), using the factory's append-only writer and its safety checks.
It never edits or removes an existing entry and never runs the poster. Committing/pushing is left to the workflow.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parent
sys.path.insert(0, str(ROOT))
from factory import queue as fq  # noqa: E402
from factory import seo  # noqa: E402

BRUNO_SLOTS = ["17:30"]          # one Bruno reel a day, between the factory's two slots
NETWORKS = ["youtube", "instagram", "facebook"]


def entry_for(n: int, e: dict, when: str) -> dict:
    hook = e["description"][0] if e.get("description") else e["title"]
    caption, insta = fq.captions_for(hook)
    return {
        "title": f"bruno-bhai-part-{n} DASHX",
        "yt_title": fq.youtube_title(e["title"]),
        "media": f"https://vinitsharma6433-cpu.github.io/dashx/social/bruno-bhai-part-{n}.mp4",
        "when": when,
        "networks": list(NETWORKS),
        "caption": caption,
        "captions": {"youtube": caption, "instagram": insta, "facebook": insta},
        "comments": [seo.first_comment()],
        "status": "scheduled",
    }


def check(n: int, report: dict, e: dict, queue: dict) -> list[str]:
    why = []
    if not report.get("qc_pass"):
        why.append("QC did not pass")
    if report.get("episode_status") != "ok":
        why.append(f"episode status is {report.get('episode_status')!r}, not 'ok' (editor grade too low)")
    text = " ".join([e.get("title", ""), *("|".join(c) for c in e.get("captions", [])), *e.get("description", [])])
    text = re.sub(r"(?i)\bpart\s*\d+\b", "Part", text)       # the series' own "Part 3 kal" is not a price or a stat claim
    why += [f"word rule: {p}" for p in fq.banned_problems(text)]
    if any(str(p.get("media", "")).endswith(f"/bruno-bhai-part-{n}.mp4") for p in queue.get("posts", [])):
        why.append("already in the queue")
    return why


def main(n: int, now: dt.datetime | None = None) -> int:
    out = ROOT / "dry_run" / f"part_{n}"
    report = json.loads((out / "report.json").read_text(encoding="utf-8"))
    e = json.loads((ROOT / "series" / "episodes" / f"part_{n}.json").read_text(encoding="utf-8"))["episode"]
    qfile = REPO / "poster" / "queue.json"
    old = qfile.read_text(encoding="utf-8")
    queue = json.loads(old)
    now = now or dt.datetime.now(fq.IST)
    slot = fq.free_slots([p.get("when", "") for p in queue["posts"]], now,
                         {**fq.DEFAULTS, "slots": BRUNO_SLOTS}, 1)[0]
    entry = entry_for(n, e, slot)
    why = check(n, report, e, queue)
    on = os.environ.get("BRUNO_QUEUE", "off").strip().lower() == "on"
    result = {"part": n, "switch": "on" if on else "off", "eligible": not why, "reasons": why, "slot": slot, "queued": False}
    if on and not why:
        shutil.copy(out / "reel.mp4", REPO / "social" / f"bruno-bhai-part-{n}.mp4")
        new = fq.append_entries(old, [entry])
        fq.verify_append_only(old, new, 1)
        qfile.write_text(new, encoding="utf-8", newline="")
        result["queued"] = True
    (out / "queue_entry.json").write_text(json.dumps({**result, "entry": entry}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 2))
