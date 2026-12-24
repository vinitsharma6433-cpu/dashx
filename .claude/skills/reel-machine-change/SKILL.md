---
name: reel-machine-change
description: "Safe way to change or debug the DASHX reel machine (cinema, reelfactory, poster, autonomy, SEO tools) and the public site in this repo. Use when a reel is missing, duplicated, failed or not posted, when a story is added, or before editing any workflow or Python file here."
---

# Reel machine change
This repo posts to YouTube, Instagram and Facebook by itself. A careless push can post twice or stop the day.

## Look first
1. `status/daily.md` (newest first): status, failures, what needs the owner.
2. `poster/queue.json`: what is queued. Then the failed Actions run log.
3. `STOP_*` files in the root or `reelfactory/`: a missing reel may be a pause, not a bug.

## Map
- `cinema/`: makes the daily reels now (see `cinema/README.md`). `reelfactory/`: backup factory. `poster/`: posting. `autonomy/`: self-heal and reports. `tools/`: SEO scripts. Root HTML: public website.

## Owner-only files
`autonomy/RULES.json` lists the denied paths, including `.github/**`, `poster/**`, `STOP_*`, `voices.json`, `qc.py`, the guard and the Trust Ladder. Do not edit these, re-seal the rules, or create or remove a stop file unless the owner asks for that exact change.

## Steps
1. New cinema story: add it to `cinema/stories.json`, then `python cinema/make.py check` and `python cinema/make.py stills ID`. Look at the stills.
2. Code change: `python -m unittest discover -s tests`. For `reelfactory/` or `autonomy/`, also run the matching file in `reelfactory/tests/`.
3. Test with `run --count 1`. Never use `--queue` or start a posting workflow without the owner's yes.
4. Do not merge in the 90 minutes before 12:30 or 20:30 IST.

## Content rules
- No fake claims, copied stories, real people, or other brands. Each story is used once.
- Verify any date, record or trivia before it goes in a reel.

## Finish
- Work on a new branch, never straight on the default branch. Show the owner the diff in plain words.
- Say honestly what was tested and what was not. Never print or commit secrets.
