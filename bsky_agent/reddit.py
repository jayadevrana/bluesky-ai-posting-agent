"""READ-ONLY Reddit reader with cached app-only OAuth token.

Auth model: application-only OAuth (`grant_type=client_credentials`). This is a
USERLESS token — it is tied to the app, not to any account login, and carries
no write scope. There is NO username/password anywhere. The reader exposes only
read methods (listings + search); there is no post/comment/vote code path.

The bearer token (the "session") is fetched once, cached to .reddit_token.json
with its expiry, and reused until it expires — so we don't re-auth every run.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Optional

import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
TOKEN_CACHE = ROOT / ".reddit_token.json"  # gitignored
DEFAULT_UA = "bsky-agent:read-only-monitor:v1 (by /u/proalgotrader)"


class RedditReader:
    """Read-only. No write methods exist on this class by design."""

    def __init__(self):
        load_dotenv(ROOT / ".env")
        self.cid = os.environ.get("REDDIT_CLIENT_ID") or ""
        self.csecret = os.environ.get("REDDIT_CLIENT_SECRET") or ""
        self.ua = os.environ.get("REDDIT_USER_AGENT") or DEFAULT_UA
        self.authed = bool(self.cid and self.csecret)
        self.backend = "oauth-app-only" if self.authed else "public-json (likely blocked)"

    # ── token / "session" ──────────────────────────────────────────────
    def _cached_token(self) -> Optional[str]:
        try:
            data = json.loads(TOKEN_CACHE.read_text())
            if data.get("expires_at", 0) > time.time() + 60:
                return data["access_token"]
        except (OSError, json.JSONDecodeError, KeyError):
            pass
        return None

    def login(self) -> str:
        """Fetch (or reuse) the app-only bearer token and cache it."""
        if not self.authed:
            raise RuntimeError(
                "Reddit needs REDDIT_CLIENT_ID + REDDIT_CLIENT_SECRET (a free "
                "'script' app at reddit.com/prefs/apps). Anonymous reads are blocked."
            )
        tok = self._cached_token()
        if tok:
            return tok
        r = httpx.post(
            "https://www.reddit.com/api/v1/access_token",
            data={"grant_type": "client_credentials"},
            auth=(self.cid, self.csecret),
            headers={"User-Agent": self.ua},
            timeout=20,
        )
        r.raise_for_status()
        payload = r.json()
        token = payload["access_token"]
        expires_at = time.time() + int(payload.get("expires_in", 3600))
        try:
            TOKEN_CACHE.write_text(json.dumps({"access_token": token, "expires_at": expires_at}))
            os.chmod(TOKEN_CACHE, 0o600)
        except OSError:
            pass
        return token

    # ── http ───────────────────────────────────────────────────────────
    def _get(self, path: str, params: Optional[dict] = None) -> dict:
        if self.authed:
            token = self.login()
            url = f"https://oauth.reddit.com{path}"
            headers = {"Authorization": f"Bearer {token}", "User-Agent": self.ua}
        else:
            url = f"https://www.reddit.com{path}"
            headers = {"User-Agent": self.ua, "Accept": "application/json"}
        r = httpx.get(url, params=params, headers=headers, timeout=20, follow_redirects=True)
        r.raise_for_status()
        return r.json()

    @staticmethod
    def _norm(d: dict) -> dict:
        return {
            "id": d.get("name", ""),  # fullname, e.g. t3_abc123
            "subreddit": d.get("subreddit", ""),
            "title": d.get("title", ""),
            "author": d.get("author", ""),
            "score": d.get("score", 0),
            "comments": d.get("num_comments", 0),
            "url": "https://reddit.com" + d.get("permalink", ""),
            "selftext": (d.get("selftext", "") or "")[:2000],
            "created": d.get("created_utc", 0),
        }

    # ── reads ──────────────────────────────────────────────────────────
    def listing(self, subreddit: str, sort: str = "hot", limit: int = 6) -> list[dict]:
        data = self._get(f"/r/{subreddit}/{sort}", {"limit": limit})
        return [self._norm(c["data"]) for c in data.get("data", {}).get("children", [])]

    def search(
        self, query: str, subreddit: Optional[str] = None, sort: str = "new", limit: int = 10
    ) -> list[dict]:
        if subreddit:
            path = f"/r/{subreddit}/search"
            params = {"q": query, "sort": sort, "limit": limit, "restrict_sr": "true"}
        else:
            path = "/search"
            params = {"q": query, "sort": sort, "limit": limit}
        data = self._get(path, params)
        return [self._norm(c["data"]) for c in data.get("data", {}).get("children", [])]
