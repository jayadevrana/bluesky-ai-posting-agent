"""Find and rank relevant accounts (Pine Script / MT5 / algo-trading) to follow.

Strategy:
  - Pull candidates two ways: the actor directory AND people actively posting
    about each keyword (higher signal).
  - Gate on a relevance term appearing in handle/displayName/bio.
  - Enrich the top candidates with follower counts; drop tiny/empty accounts.
  - Dedup against who you already follow and your skip list.
  - Score by relevance-term hits + a mild follower bonus.
"""
from __future__ import annotations

from . import store


def _text_blob(profile) -> str:
    parts = [
        getattr(profile, "handle", "") or "",
        getattr(profile, "display_name", "") or "",
        getattr(profile, "description", "") or "",
    ]
    return " ".join(parts).lower()


def _is_relevant(blob: str, relevance_terms: list[str]) -> int:
    return sum(1 for t in relevance_terms if t.lower() in blob)


def discover(bsky, config: dict, already_following: set[str]) -> list[dict]:
    fcfg = config["follow"]
    relevance_terms = fcfg["relevance_terms"]
    skip = store.skip_dids()
    seen_dids = set(already_following) | skip | {bsky.me.did}

    candidates: dict[str, object] = {}
    for kw in fcfg["keywords"]:
        for actor in bsky.search_actors(kw, limit=25):
            candidates.setdefault(actor.did, actor)
        for author in bsky.search_post_authors(kw, limit=25):
            candidates.setdefault(author.did, author)

    scored: list[dict] = []
    for did, prof in candidates.items():
        if did in seen_dids:
            continue
        blob = _text_blob(prof)
        rel = _is_relevant(blob, relevance_terms)
        if rel == 0:
            continue  # off-topic — skip
        scored.append({"did": did, "profile": prof, "relevance": rel, "blob": blob})

    # Rank by relevance first; enrich only the promising ones to limit API calls.
    scored.sort(key=lambda c: c["relevance"], reverse=True)

    results: list[dict] = []
    for c in scored[: fcfg["max_follows_per_run"] * 3]:
        try:
            detailed = bsky.get_profile(c["did"])
        except Exception:
            continue
        followers = getattr(detailed, "followers_count", 0) or 0
        if followers < fcfg["min_followers"]:
            continue
        results.append(
            {
                "did": c["did"],
                "handle": detailed.handle,
                "display_name": getattr(detailed, "display_name", "") or "",
                "description": (getattr(detailed, "description", "") or "")[:200],
                "followers": followers,
                "relevance": c["relevance"],
                "score": c["relevance"] * 10 + min(followers, 5000) / 1000,
            }
        )

    results.sort(key=lambda r: r["score"], reverse=True)
    return results[: fcfg["max_follows_per_run"]]
