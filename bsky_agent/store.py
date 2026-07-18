"""Tiny JSON persistence layer with atomic writes.

Files live in content/:
  post_queue.json    drafts awaiting approval/posting
  posted.json        history of published posts (dedup + don't-repeat)
  follow_queue.json  candidate accounts awaiting approval/following
  follows.json       accounts we've followed
  skip.json          accounts/topics to never surface again
"""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CONTENT = ROOT / "content"


def _path(name: str) -> Path:
    return CONTENT / name


def load(name: str, default: Any) -> Any:
    p = _path(name)
    if not p.exists():
        return default
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return default


def save(name: str, data: Any) -> None:
    CONTENT.mkdir(parents=True, exist_ok=True)
    p = _path(name)
    # Atomic write: write to a temp file in the same dir, then replace.
    fd, tmp = tempfile.mkstemp(dir=str(CONTENT), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(tmp, p)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


# ── Convenience accessors ──────────────────────────────────────────────
def posted_texts() -> list[str]:
    return [p.get("text", "") for p in load("posted.json", [])]


def record_post(entry: dict) -> None:
    hist = load("posted.json", [])
    hist.append(entry)
    save("posted.json", hist)


def followed_dids() -> set[str]:
    return {f.get("did", "") for f in load("follows.json", [])}


def record_follow(entry: dict) -> None:
    hist = load("follows.json", [])
    hist.append(entry)
    save("follows.json", hist)


def skip_dids() -> set[str]:
    return set(load("skip.json", {}).get("dids", []))


def add_skip_did(did: str) -> None:
    data = load("skip.json", {"dids": []})
    if did not in data["dids"]:
        data["dids"].append(did)
        save("skip.json", data)
