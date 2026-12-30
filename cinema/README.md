# DASHX Cinema
Cinematic DASHX ball reels made only with code. No AI credits, no API keys.

- `stories.json`: the story bank. One story = one reel. Add stories here.
- `engine.js` + `a/`: the scenes and product pictures. `sound.py`: music and effects.
- `make.py`: `list`, `check`, `stills ID`, `run --count 1` (test), `run --count 2 --queue` (real).
- `config.json`: `"kind"` is `cricket` (every reel), `fact` (every reel) or `both` (one of each a day). When that kind has run out, the other kind is used.
- `used.json`: stories already queued. Each story is used once.
- Pause: create a file `STOP_CINEMA` in the repo root.
