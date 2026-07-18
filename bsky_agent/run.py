"""Orchestration: load config + env, build a logged-in client, and provide
the high-level actions the CLI calls (draft, post, discover, follow)."""
from __future__ import annotations

import os
from pathlib import Path

import yaml
from dotenv import load_dotenv

from . import discover as discover_mod
from . import generate, store
from .client import BskyClient

ROOT = Path(__file__).resolve().parent.parent


def load_config() -> dict:
    with open(ROOT / "config.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def get_client() -> BskyClient:
    load_dotenv(ROOT / ".env")
    handle = os.environ.get("BSKY_HANDLE")
    pw = os.environ.get("BSKY_APP_PASSWORD")
    if not handle or not pw:
        raise SystemExit(
            "Missing BSKY_HANDLE / BSKY_APP_PASSWORD. Copy .env.example to .env "
            "and fill them in (use an App Password)."
        )
    c = BskyClient(handle, pw)
    c.login()
    return c


# ── content ────────────────────────────────────────────────────────────
def draft_posts(config: dict, n: int) -> list[dict]:
    """Generate n drafts, rotating topics, avoiding recent repeats."""
    avoid = store.posted_texts() + [d["text"] for d in store.load("post_queue.json", [])]
    topics = config["topics"]
    posted_count = len(store.load("posted.json", []))
    drafts = []
    for i in range(n):
        topic = topics[(posted_count + i) % len(topics)]
        text = generate.generate_post(config, topic, avoid)
        draft = {"text": text, "topic": topic, "hashtags": config["hashtags"][:3]}
        drafts.append(draft)
        avoid.append(text)
    return drafts


def queue_drafts(drafts: list[dict]) -> None:
    q = store.load("post_queue.json", [])
    q.extend(drafts)
    store.save("post_queue.json", q)


def publish(bsky: BskyClient, config: dict, text: str, hashtags=None) -> dict:
    # Distinguish None (use defaults) from [] (caller wants no hashtags).
    tags = config["hashtags"][:3] if hashtags is None else hashtags
    result = bsky.post(text, tags)
    store.record_post({"text": result["text"], "uri": result["uri"]})
    return result


# ── follow ───────────────────────────────────────────────────────────--
def discover_accounts(bsky: BskyClient, config: dict) -> list[dict]:
    following = bsky.my_following_dids()
    return discover_mod.discover(bsky, config, following)


def do_follow(bsky: BskyClient, candidate: dict) -> str:
    uri = bsky.follow(candidate["did"])
    store.record_follow(
        {"did": candidate["did"], "handle": candidate["handle"], "uri": uri}
    )
    return uri
