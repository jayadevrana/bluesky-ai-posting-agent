#!/usr/bin/env python
"""bsky-agent CLI.

Commands:
  test                 Verify login works.
  draft [-n N]         Generate N drafts (default 1) -> review queue.
  queue                Show the pending post queue.
  approve <i>|all      Publish queued draft(s). Removes them from the queue.
  reject <i>|all       Drop queued draft(s) without posting.
  post "text"          Post an exact string immediately (manual, $0, no AI).
  discover             Find relevant accounts -> follow queue (or follow if auto).
  follows              Show the pending follow queue.
  follow <i>|all       Follow queued candidate(s).
  run                  One full cycle: draft + discover, honoring config modes.
  status               Show counts + recent activity.

Run `python cli.py <command>` from the project root (uses the venv:
  ./.venv/bin/python cli.py <command>).
"""
from __future__ import annotations

import sys

from bsky_agent import run, store


def _print_draft(i, d):
    n = len(d["text"])
    print(f"  [{i}] ({n} chars) {d['text']}")
    if d.get("hashtags"):
        print(f"        #" + "  #".join(d["hashtags"]))


def cmd_test(args):
    c = run.get_client()
    print(f"✅ Logged in as @{c.me.handle} ({c.me.display_name or 'no display name'})")
    print(f"   followers={c.me.followers_count}  follows={c.me.follows_count}  posts={c.me.posts_count}")


def cmd_draft(args):
    n = 1
    if "-n" in args:
        n = int(args[args.index("-n") + 1])
    config = run.load_config()
    print(f"Generating {n} draft(s) with Sonnet 5…")
    drafts = run.draft_posts(config, n)
    run.queue_drafts(drafts)
    print(f"Queued {len(drafts)} draft(s). Review with: cli.py queue")
    for i, d in enumerate(store.load("post_queue.json", [])):
        _print_draft(i, d)


def cmd_queue(args):
    q = store.load("post_queue.json", [])
    if not q:
        print("Post queue is empty. Generate with: cli.py draft")
        return
    print(f"Pending posts ({len(q)}):")
    for i, d in enumerate(q):
        _print_draft(i, d)


def cmd_approve(args):
    if not args:
        print("Usage: cli.py approve <index>|all")
        return
    config = run.load_config()
    q = store.load("post_queue.json", [])
    if not q:
        print("Nothing to approve.")
        return
    idxs = list(range(len(q))) if args[0] == "all" else [int(args[0])]
    c = run.get_client()
    keep = []
    for i, d in enumerate(q):
        if i in idxs:
            res = run.publish(c, config, d["text"], d.get("hashtags"))
            print(f"✅ Posted: {res['uri']}")
        else:
            keep.append(d)
    store.save("post_queue.json", keep)


def cmd_reject(args):
    q = store.load("post_queue.json", [])
    if not args or not q:
        print("Usage: cli.py reject <index>|all")
        return
    if args[0] == "all":
        store.save("post_queue.json", [])
        print("Cleared the post queue.")
        return
    i = int(args[0])
    dropped = q.pop(i)
    store.save("post_queue.json", q)
    print(f"Dropped: {dropped['text'][:60]}…")


def cmd_post(args):
    if not args:
        print('Usage: cli.py post "your exact text"')
        return
    text = " ".join(args)
    config = run.load_config()
    c = run.get_client()
    res = run.publish(c, config, text, [])
    print(f"✅ Posted: {res['uri']}")


def cmd_discover(args):
    config = run.load_config()
    c = run.get_client()
    print("Searching Bluesky for relevant accounts…")
    cands = run.discover_accounts(c, config)
    if not cands:
        print("No new on-topic accounts found this run.")
        return
    if config["follow"]["mode"] == "auto":
        for cand in cands:
            run.do_follow(c, cand)
            print(f"➕ Followed @{cand['handle']} ({cand['followers']} followers)")
    else:
        store.save("follow_queue.json", cands)
        print(f"Queued {len(cands)} candidate(s). Review with: cli.py follows")
        for i, cand in enumerate(cands):
            print(f"  [{i}] @{cand['handle']} · {cand['followers']} followers · {cand['display_name']}")
            if cand["description"]:
                print(f"        {cand['description'][:100]}")


def cmd_follows(args):
    q = store.load("follow_queue.json", [])
    if not q:
        print("Follow queue is empty. Populate with: cli.py discover")
        return
    print(f"Pending follows ({len(q)}):")
    for i, cand in enumerate(q):
        print(f"  [{i}] @{cand['handle']} · {cand['followers']} followers · {cand['display_name']}")


def cmd_follow(args):
    if not args:
        print("Usage: cli.py follow <index>|all")
        return
    q = store.load("follow_queue.json", [])
    if not q:
        print("Nothing queued. Run: cli.py discover")
        return
    idxs = list(range(len(q))) if args[0] == "all" else [int(args[0])]
    c = run.get_client()
    keep = []
    for i, cand in enumerate(q):
        if i in idxs:
            run.do_follow(c, cand)
            print(f"➕ Followed @{cand['handle']}")
        else:
            keep.append(cand)
    store.save("follow_queue.json", keep)


def cmd_run(args):
    config = run.load_config()
    c = run.get_client()
    # Posts
    n = config["posting"]["posts_per_run"]
    drafts = run.draft_posts(config, n)
    if config["posting"]["mode"] == "auto":
        for d in drafts:
            res = run.publish(c, config, d["text"], d.get("hashtags"))
            print(f"✅ Auto-posted: {res['uri']}")
    else:
        run.queue_drafts(drafts)
        print(f"Queued {len(drafts)} draft(s) for review (cli.py queue).")
    # Follows
    if config["follow"]["enabled"]:
        cands = run.discover_accounts(c, config)
        if config["follow"]["mode"] == "auto":
            for cand in cands:
                run.do_follow(c, cand)
                print(f"➕ Auto-followed @{cand['handle']}")
        else:
            store.save("follow_queue.json", cands)
            print(f"Queued {len(cands)} follow candidate(s) (cli.py follows).")


def _print_reddit(posts, show_text=False):
    for p in posts:
        print(f"  r/{p['subreddit']} · ▲{p['score']} · 💬{p['comments']} · u/{p['author']}")
        print(f"    {p['title']}")
        if show_text and p["selftext"]:
            print(f"    “{p['selftext'][:160].strip()}…”")
        print(f"    {p['url']}")


def _reader():
    from bsky_agent.reddit import RedditReader

    r = RedditReader()
    print(f"[Reddit · READ-ONLY · backend: {r.backend}]")
    return r


def cmd_reddit(args):
    """Digest of latest posts across configured subreddits."""
    config = run.load_config()
    rcfg = config["reddit"]
    r = _reader()
    sort = args[0] if args else "hot"
    for sub in rcfg["subreddits"]:
        try:
            posts = r.listing(sub, sort=sort, limit=rcfg["digest_limit"])
        except Exception as e:
            print(f"  (skipped r/{sub}: {e})")
            continue
        if posts:
            print(f"\n=== r/{sub} ({sort}) ===")
            _print_reddit(posts)


def cmd_reddit_search(args):
    if not args:
        print('Usage: cli.py reddit-search "<query>" [subreddit]')
        return
    query = args[0]
    sub = args[1] if len(args) > 1 else None
    r = _reader()
    posts = r.search(query, subreddit=sub, sort="new", limit=15)
    print(f"\n=== search: {query!r}{' in r/' + sub if sub else ''} ({len(posts)}) ===")
    _print_reddit(posts, show_text=True)


def cmd_reddit_leads(args):
    """READ-ONLY: surface threads where people ask for help/hire. You decide
    whether to respond manually — nothing is posted."""
    config = run.load_config()
    rcfg = config["reddit"]
    phrases = [p.lower() for p in rcfg["lead_phrases"]]
    r = _reader()
    seen = set()
    hits = []
    for sub in rcfg["subreddits"]:
        try:
            posts = r.listing(sub, sort="new", limit=25)
        except Exception:
            continue
        for p in posts:
            blob = (p["title"] + " " + p["selftext"]).lower()
            if any(ph in blob for ph in phrases) and p["url"] not in seen:
                seen.add(p["url"])
                hits.append(p)
    print(f"\n=== potential leads (help/hire intent) — {len(hits)} found ===")
    print("Read-only: review these and reply manually if relevant.\n")
    _print_reddit(hits, show_text=True)


def cmd_reddit_research(args):
    """READ-ONLY research: find relevant posts for a topic, draft a comment for
    each with Sonnet 5, and queue them. You verify and post manually — the agent
    NEVER posts to Reddit."""
    if not args:
        print('Usage: cli.py reddit-research "<topic>" [count]')
        return
    topic = args[0]
    want = int(args[1]) if len(args) > 1 else 4
    config = run.load_config()
    rcfg = config["reddit"]
    from bsky_agent import generate
    from bsky_agent.reddit import RedditReader

    r = RedditReader()
    print(f"[Reddit · READ-ONLY · backend: {r.backend}]")
    # Gather candidate posts across the configured subreddits.
    posts, seen = [], set()
    for sub in rcfg["subreddits"]:
        try:
            for p in r.search(topic, subreddit=sub, sort="new", limit=6):
                if p["url"] not in seen and p.get("selftext"):
                    seen.add(p["url"])
                    posts.append(p)
        except Exception as e:
            print(f"  (search r/{sub} failed: {e})")
    # Prefer real discussion: text posts with some engagement, newest first.
    posts.sort(key=lambda p: (p["comments"], p["created"]), reverse=True)
    if not posts:
        print("No matching text posts found. Try a broader topic.")
        return

    drafts = []
    for p in posts[:want]:
        try:
            comment = generate.draft_comment(config, p)
        except Exception as e:
            print(f"  (draft failed: {e})")
            continue
        if not comment:
            continue  # model said SKIP
        drafts.append({"post_url": p["url"], "post_title": p["title"],
                       "subreddit": p["subreddit"], "comment": comment})

    store.save("comment_queue.json", drafts)
    print(f"\nDrafted {len(drafts)} comment(s) — VERIFY then post manually:\n")
    for i, d in enumerate(drafts):
        print(f"[{i}] r/{d['subreddit']} — {d['post_title'][:80]}")
        print(f"    {d['post_url']}")
        print(f"    ┌ DRAFT COMMENT ─────────────────────────────")
        for line in d["comment"].splitlines():
            print(f"    │ {line}")
        print(f"    └────────────────────────────────────────────\n")


def cmd_reddit_comments(args):
    """Show the queued comment drafts again (read-only; copy-paste to post)."""
    drafts = store.load("comment_queue.json", [])
    if not drafts:
        print("No drafted comments. Run: cli.py reddit-research \"<topic>\"")
        return
    for i, d in enumerate(drafts):
        print(f"[{i}] r/{d['subreddit']} — {d['post_url']}")
        print(f"    {d['comment']}\n")


def cmd_status(args):
    posted = store.load("posted.json", [])
    pq = store.load("post_queue.json", [])
    follows = store.load("follows.json", [])
    fq = store.load("follow_queue.json", [])
    print("bsky-agent status")
    print(f"  posts published: {len(posted)}   pending in queue: {len(pq)}")
    print(f"  accounts followed: {len(follows)}   pending in queue: {len(fq)}")
    if posted:
        print(f"  last post: {posted[-1]['text'][:70]}")


COMMANDS = {
    "test": cmd_test,
    "draft": cmd_draft,
    "queue": cmd_queue,
    "approve": cmd_approve,
    "reject": cmd_reject,
    "post": cmd_post,
    "discover": cmd_discover,
    "follows": cmd_follows,
    "follow": cmd_follow,
    "run": cmd_run,
    "status": cmd_status,
    "reddit": cmd_reddit,
    "reddit-search": cmd_reddit_search,
    "reddit-leads": cmd_reddit_leads,
    "reddit-research": cmd_reddit_research,
    "reddit-comments": cmd_reddit_comments,
}


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print(__doc__)
        sys.exit(0 if len(sys.argv) < 2 else 1)
    COMMANDS[sys.argv[1]](sys.argv[2:])


if __name__ == "__main__":
    main()
