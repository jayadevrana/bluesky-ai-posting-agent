"""bsky-agent — a small, ToS-friendly Bluesky automation agent.

Drafts posts in your voice with Sonnet 5, optionally gates them behind human
review, publishes to Bluesky via the open AT Protocol, and discovers/follows
relevant accounts in your niche. No stealth, no scraping, no burner accounts.
"""

__all__ = ["client", "generate", "discover", "store", "run"]
