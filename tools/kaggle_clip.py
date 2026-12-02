"""DASHX Kaggle clip, Step 1: push ONE test-clip notebook to the owner's private Kaggle account, wait, download the clip.

    python tools/kaggle_clip.py OUT_DIR             # real run (needs KAGGLE_USERNAME and KAGGLE_KEY in the environment)
    python tools/kaggle_clip.py OUT_DIR --dry-run   # only build the notebook folder, call nothing

KAGGLE_KEY may be an old 32-hex API key or a new-style Kaggle API token; both work. Credentials are passed to the kaggle CLI
through the environment only: never written to a file, printed or sent to the notebook. Nothing is posted or committed."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
KERNEL = HERE / "kaggle" / "clip_kernel.py"
SLUG = "dashx-clip-test"
REF_PATH = "reelfactory/assets/bruno_bhai_ref.png"
RAW = "https://raw.githubusercontent.com/{repo}/{sha}/" + REF_PATH
ACCELERATOR = "NvidiaTeslaT4"
RUN_LIMIT_S = 3600        # Kaggle stops the notebook after this
WAIT_LIMIT_S = 4500       # we stop waiting after this (queue time included)
POLL_S = 60


class Fail(Exception):
    pass


def auth_env(env: dict) -> tuple[dict, str]:
    """The environment for the kaggle CLI and the kind of credential. Raises Fail when something is missing."""
    user, key = env.get("KAGGLE_USERNAME", "").strip(), env.get("KAGGLE_KEY", "").strip()
    token = env.get("KAGGLE_API_TOKEN", "").strip()
    if not user:
        raise Fail("KAGGLE_USERNAME is not set")
    if not key and not token:
        raise Fail("KAGGLE_KEY is not set")
    out = {k: v for k, v in env.items() if k not in ("KAGGLE_KEY", "KAGGLE_API_TOKEN")}
    out["KAGGLE_USERNAME"] = user
    if key and re.fullmatch(r"[0-9a-fA-F]{32}", key):
        out["KAGGLE_KEY"] = key
        return out, "legacy key"
    out["KAGGLE_API_TOKEN"] = token or key
    return out, "API token"


def ref_url(env: dict) -> str:
    """The public address of the reference picture at exactly the commit being run."""
    return RAW.format(repo=env.get("GITHUB_REPOSITORY") or "vinitsharma6433-cpu/dashx", sha=env.get("GITHUB_SHA") or "main")


def build(folder: Path, user: str, url: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    src = KERNEL.read_text(encoding="utf-8")
    mark = 'REF_URL = ""'
    if src.count(mark) != 1:
        raise Fail("the notebook has no single REF_URL line")
    (folder / KERNEL.name).write_text(src.replace(mark, "REF_URL = " + json.dumps(url)), encoding="utf-8", newline="\n")
    meta = {"id": f"{user}/{SLUG}", "title": SLUG, "code_file": KERNEL.name, "language": "python", "kernel_type": "script",
            "is_private": "true", "enable_gpu": "true", "enable_internet": "true"}
    (folder / "kernel-metadata.json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
    return folder


def scrub(text: str, env: dict) -> str:
    for k in ("KAGGLE_KEY", "KAGGLE_API_TOKEN"):
        if env.get(k):
            text = text.replace(env[k], "***")
    return text


def cli(args: list[str], env: dict) -> str:
    p = subprocess.run(["kaggle", *args], env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
    out = scrub((p.stdout or "") + (p.stderr or ""), env).strip()
    if p.returncode != 0:
        raise Fail(f"kaggle {' '.join(args[:2])} failed: {out[-600:]}")
    return out


def state(text: str) -> str:
    """'done' | 'failed' | 'waiting' from the text of `kaggle kernels status`."""
    m = re.search(r'has status "([^"]+)"', text)
    s = (m.group(1) if m else "").lower()
    if s.endswith("complete"):
        return "done"
    if "error" in s or "cancel" in s:
        return "failed"
    return "waiting"


def quota(call, env: dict) -> None:
    """GPU quota as the CLI shows it. The command is not in the public docs, so a failure is only a note."""
    try:
        print(call(["quota"], env))
    except Fail as e:
        print(f"quota: not available from this CLI ({str(e)[-160:]})")


def run(out_dir: Path, env: dict, call=cli, sleep=time.sleep, clock=time.time) -> Path:
    env, kind = auth_env(env)
    user = env["KAGGLE_USERNAME"]
    ref = f"{user}/{SLUG}"
    print(f"auth: {kind}")
    folder = build(out_dir / "kernel", user, ref_url(env))
    quota(call, env)
    pushed = call(["kernels", "push", "-p", str(folder), "--accelerator", ACCELERATOR, "-t", str(RUN_LIMIT_S)], env)
    print(pushed)
    if "error" in pushed.lower():
        raise Fail("Kaggle did not accept the notebook (see the line above)")
    t0 = clock()
    while True:
        sleep(POLL_S)                                    # first wait: right after a push the status can still be the previous run's
        text = call(["kernels", "status", ref], env)
        print(text)
        s = state(text)
        if s != "waiting":
            break
        if clock() - t0 > WAIT_LIMIT_S:
            raise Fail("gave up waiting for Kaggle")
    quota(call, env)
    print(f"seconds from push to finish: {round(clock() - t0)}")
    result = out_dir / "result"
    result.mkdir(parents=True, exist_ok=True)
    call(["kernels", "output", ref, "-p", str(result), "-o"], env)       # also on failure: the notebook log explains it
    if s == "failed":
        raise Fail("the Kaggle run failed (log is in the result folder)")
    info = result / "clip.json"
    if info.exists():
        print(info.read_text(encoding="utf-8"))
    clip = result / "clip.mp4"
    if not clip.exists() or clip.stat().st_size < 20_000:
        raise Fail("Kaggle finished but there is no usable clip.mp4")
    print(f"clip: {clip} ({clip.stat().st_size} bytes)")
    return clip


def main(argv: list[str]) -> int:
    out = Path(argv[0] if argv and not argv[0].startswith("-") else "output/kaggle")
    try:
        if "--dry-run" in argv:
            print(f"dry run: notebook folder built in {build(out / 'kernel', 'dry-run-user', ref_url(dict(os.environ)))}; Kaggle was not called")
            return 0
        run(out, dict(os.environ))
        return 0
    except Fail as e:
        print(f"::error::{e}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
