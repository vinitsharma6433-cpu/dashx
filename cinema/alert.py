"""Tells the owner when the Cinema machine needs a look: one GitHub issue "DASHX CINEMA ALERT", opened, updated and closed by itself (GitHub sends the mail).

  python cinema/alert.py            print what is wrong, touch nothing
  python cinema/alert.py --issue    also open, update or close the issue (needs GITHUB_TOKEN and GITHUB_REPOSITORY)
"""
import datetime as dt, json, os, sys, urllib.parse, urllib.request
import make

TITLE = "DASHX CINEMA ALERT"
NIGHT, WRITER = "dashx-cinema.yml", "dashx-cinema-stories.yml"


def api(method, path, body=None):
    r = urllib.request.Request(f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}{path}", json.dumps(body).encode() if body is not None else None,
                               {"Authorization": "Bearer " + os.environ["GITHUB_TOKEN"], "Accept": "application/vnd.github+json", "User-Agent": "dashx-cinema"}, method=method)
    with urllib.request.urlopen(r, timeout=40) as f: return json.loads(f.read() or "null")


def night(runs, now):
    """The newest finished nightly run must be good and not older than a day and a half."""
    done = [r for r in runs if r["status"] == "completed" and r["conclusion"] != "cancelled"]
    if not done: return []
    r = done[0]; age = (now - dt.datetime.fromisoformat(r["created_at"].replace("Z", "+00:00"))).total_seconds() / 3600
    if r["conclusion"] != "success": return [("night", "Raat ki reel poori nahi bani", f"Aakhri raat ka run fail hua: {r['html_url']}", "Agli raat machine khud dobara koshish karegi. 2 din lagataar aaye to Claude ko ye link bhejo.")]
    if age > 36: return [("night-late", "Raat ka run chala hi nahi", f"Aakhri run {age:.0f} ghante purana hai: {r['html_url']}", "GitHub > Actions > DASHX Cinema kholo aur dekho ki workflow band (disabled) to nahi hai.")]
    return []


def posts(rows, now):
    """Queue length, and every post of the last 3 days that did not go out on all its networks."""
    out = []; live = [p for p in rows if not p.get("skipped")]; at = lambda p: dt.datetime.fromisoformat(p["when"])
    coming = sum(now < at(p) for p in live)
    if coming < 4: out.append(("queue", "Post khatam hone wale hain" if coming else "Aage ke liye koi post nahi hai", f"Sirf {coming} post line mein hain (roz 2 jaati hain).", "Upar raat ke run ki galti dekho. Kuch na dikhe to Claude ko batao."))
    for p in live:
        if not dt.timedelta(hours=3) < now - at(p) < dt.timedelta(days=3): continue
        res = p.get("results") or {}; bad = [n for n in p.get("networks", []) if (res.get(n) or {}).get("ok") is not True]
        if bad:
            why = "; ".join(f"{n}: {str((res.get(n) or {}).get('error') or 'koi jawab nahi')[:160]}" for n in bad)
            out.append(("post-" + p["media"].rsplit("/", 1)[-1] + "-" + "-".join(bad), f"Reel {', '.join(bad)} par nahi gayi", f"{p['media'].rsplit('/', 1)[-1]}, {p['when'][:16].replace('T', ' ')}. {why}", "Token ya login ki galti ho to 'DASHX ALERT' issue mein tareeka likha hai."))
    return out


def stock(left, runs, cricket=None):
    """left = all voice stories. cricket = only the cricket ones, given while the machine posts cricket only (the machine cannot write those by itself)."""
    out = []
    if cricket is not None and cricket < 8: out.append(("cricket", "Cricket ki kahaniyan kam bachi hain", f"Sirf {cricket} bachi hain, yaani {cricket // 2} din. Khatam hone par fact wali reel jayegi.", "Claude ko bolo: nayi cricket kahaniyan likho."))
    if left < 8: out.append(("stock", "Nayi kahaniyan kam bachi hain", f"Awaaz wali sirf {left} kahaniyan bachi hain, yaani {left // 2} din.", "Machine roz khud likhti hai. Number 2 din tak na badhe to Claude ko batao."))
    last = [r["conclusion"] for r in runs if r["status"] == "completed" and r["conclusion"] != "cancelled"][:3]
    if len(last) == 3 and "success" not in last: out.append(("writer", "Kahani likhne wala hissa 3 baar fail hua", f"Dekho: {runs[0]['html_url']}", "Claude ko ye link bhejo."))
    return out


def text(found, now):
    rows = [f"## {i}. {t}\n{what}\n\nKya karna hai: {todo}\n" for i, (_, t, what, todo) in enumerate(found, 1)]
    return "Reel machine (Cinema) mein ye dikkat hai.\n\n" + "\n".join(rows) + f"\n---\nSab theek hote hi ye issue apne aap band ho jayega. Aakhri check: {now.astimezone(make.IST):%d %b %Y %H:%M} IST\n<!-- keys:{','.join(sorted(k for k, *_ in found))} -->"


def sync(found, now):
    """One open issue. A comment (and so a new mail) only when a new problem appears."""
    old = next((i for i in api("GET", "/issues?state=open&per_page=100") if i["title"] == TITLE and "pull_request" not in i), None)
    if not found:
        if old: api("POST", f"/issues/{old['number']}/comments", {"body": "Sab theek hai, band kar raha hoon."}); api("PATCH", f"/issues/{old['number']}", {"state": "closed"}); return "closed"
        return "nothing to report"
    if not old: return "opened " + api("POST", "/issues", {"title": TITLE, "body": text(found, now), "assignees": [os.environ["GITHUB_REPOSITORY"].split("/")[0]]})["html_url"]
    before = (old["body"] or "").rsplit("<!-- keys:", 1)[-1].split(" -->")[0].split(","); new = [t for k, t, *_ in found if k not in before]
    api("PATCH", f"/issues/{old['number']}", {"body": text(found, now)})
    if new: api("POST", f"/issues/{old['number']}/comments", {"body": "Nayi dikkat: " + "; ".join(new)})
    return "updated"


def main():
    now = dt.datetime.now(dt.timezone.utc); has = bool(os.environ.get("GITHUB_TOKEN")); found = []
    if any((make.REPO / f).exists() for f in ("STOP_CINEMA", "STOP_QUEUE")): print("the machine is paused on purpose"); return 0
    runs = lambda w, q="": api("GET", f"/actions/workflows/{w}/runs?branch=main&per_page=20{q}")["workflow_runs"] if has else []
    ready = make.ready()
    found += night(runs(NIGHT, "&event=schedule"), now) + posts(make.queued()[1], now) + stock(len(ready), runs(WRITER, "&event=schedule"), sum(s.get("kind") == "cricket" for s in ready) if make.queued()[2].get("kind") == "cricket" else None)
    print(text(found, now) if found else "all good")
    if "--issue" in sys.argv: print(sync(found, now))
    return 0


if __name__ == "__main__": sys.exit(main())
