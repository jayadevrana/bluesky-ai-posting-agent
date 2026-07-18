"""Thin wrapper around the atproto Client: login (with session caching),
posting with proper RichText facets, account search, and following.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable, Optional

from atproto import Client, client_utils
from atproto.exceptions import AtProtocolError

ROOT = Path(__file__).resolve().parent.parent
SESSION_FILE = ROOT / ".session_string.txt"  # gitignored

MAX_GRAPHEMES = 300  # Bluesky hard limit


class BskyClient:
    def __init__(self, handle: str, app_password: str):
        self.handle = handle
        self._app_password = app_password
        self.client = Client()
        self.me = None  # ProfileViewDetailed after login

    # ── auth ───────────────────────────────────────────────────────────
    def login(self) -> None:
        """Reuse a cached session if possible (avoids tight login rate limits),
        otherwise log in with the app password and cache the new session."""
        cached = self._read_session()
        if cached:
            try:
                self.me = self.client.login(session_string=cached)
                return
            except AtProtocolError:
                pass  # stale/expired — fall through to password login
        self.me = self.client.login(self.handle, self._app_password)
        self._write_session()

    def _read_session(self) -> Optional[str]:
        try:
            return SESSION_FILE.read_text(encoding="utf-8").strip() or None
        except OSError:
            return None

    def _write_session(self) -> None:
        try:
            SESSION_FILE.write_text(self.client.export_session_string(), encoding="utf-8")
            os.chmod(SESSION_FILE, 0o600)
        except OSError:
            pass

    # ── posting ────────────────────────────────────────────────────────
    @staticmethod
    def build_richtext(text: str, hashtags: Optional[Iterable[str]] = None):
        """Turn plain text + hashtags into a TextBuilder with clickable facets.
        URLs in the body are auto-linked; hashtags are appended as #tags."""
        tb = client_utils.TextBuilder()
        # Auto-link bare URLs in the text.
        import re

        parts = re.split(r"(https?://\S+)", text)
        for part in parts:
            if part.startswith("http"):
                tb.link(part, part)
            elif part:
                tb.text(part)
        tags = list(hashtags or [])
        if tags:
            tb.text("\n\n")
            for i, tag in enumerate(tags):
                clean = tag.lstrip("#")
                tb.tag(f"#{clean}", clean)
                if i != len(tags) - 1:
                    tb.text(" ")
        return tb

    def post(self, text: str, hashtags: Optional[Iterable[str]] = None) -> dict:
        tb = self.build_richtext(text, hashtags)
        built = tb.build_text()
        if len(built) > MAX_GRAPHEMES:
            raise ValueError(
                f"Post is {len(built)} chars; Bluesky limit is {MAX_GRAPHEMES}. "
                "Trim the text or reduce hashtags."
            )
        resp = self.client.send_post(tb)
        return {"uri": resp.uri, "cid": resp.cid, "text": built}

    # ── discovery / follow ─────────────────────────────────────────────
    def search_actors(self, query: str, limit: int = 25):
        resp = self.client.app.bsky.actor.search_actors(params={"q": query, "limit": limit})
        return resp.actors or []

    def search_post_authors(self, query: str, limit: int = 25):
        """Find people actively posting about a keyword (often higher-signal
        than the actor directory)."""
        resp = self.client.app.bsky.feed.search_posts(params={"q": query, "limit": limit})
        authors = {}
        for post in resp.posts or []:
            a = post.author
            authors[a.did] = a
        return list(authors.values())

    def get_profile(self, actor: str):
        """ProfileViewDetailed — includes followers_count / posts_count."""
        return self.client.get_profile(actor=actor)

    def my_following_dids(self) -> set[str]:
        dids: set[str] = set()
        cursor = None
        while True:
            resp = self.client.get_follows(actor=self.me.did, cursor=cursor, limit=100)
            for f in resp.follows or []:
                dids.add(f.did)
            cursor = resp.cursor
            if not cursor:
                break
        return dids

    def follow(self, did: str) -> str:
        resp = self.client.follow(did)
        return resp.uri
