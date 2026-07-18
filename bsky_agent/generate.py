"""Generate post drafts in the user's voice with Sonnet 5.

Two backends, tried in this order:
  1. Anthropic API   — if ANTHROPIC_API_KEY is set (needed on servers/CI).
  2. `claude` CLI    — free with your Claude Code subscription (local use).

Both call the SAME model (claude-sonnet-5), so output quality is identical;
the CLI path just bills against your existing Claude Code plan instead of the API.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from typing import Optional

MODEL_API = "claude-sonnet-5"
MODEL_CLI = "sonnet"  # CLI alias resolves to the latest Sonnet


def _build_prompt(config: dict, topic: str, avoid: list[str]) -> str:
    persona = config["persona"]
    voice = "\n".join(f"- {v}" for v in config["voice"])
    avoid_block = ""
    if avoid:
        recent = "\n".join(f"- {a[:120]}" for a in avoid[-15:])
        avoid_block = (
            "\n\nDo NOT repeat the substance of these recent posts:\n" + recent
        )
    return f"""You write Bluesky posts for {persona['name']} — {persona['handle_note']}.

About them:
{persona['bio']}

Voice rules:
{voice}

Write ONE Bluesky post about this topic:
"{topic}"

Hard requirements:
- Under {config['max_chars']} characters TOTAL (this is a hard platform limit). Aim for 180-260.
- No hashtags (they are added separately). No surrounding quotes. No emoji spam (0-1 max).
- No financial advice, no return promises. Educational, peer-to-peer.
- Make it concrete and useful on its own — a real tip, not a teaser.
- Output ONLY the post text. No preamble, no "Here's a post:", nothing else.{avoid_block}"""


def _via_api(prompt: str) -> Optional[str]:
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return None
    try:
        import anthropic
    except ImportError:
        return None
    client = anthropic.Anthropic(api_key=key)
    msg = client.messages.create(
        model=MODEL_API,
        max_tokens=400,
        messages=[{"role": "user", "content": prompt}],
    )
    return "".join(block.text for block in msg.content if block.type == "text").strip()


def _via_cli(prompt: str) -> Optional[str]:
    if not shutil.which("claude"):
        return None
    try:
        proc = subprocess.run(
            ["claude", "-p", "--model", MODEL_CLI],
            input=prompt,
            capture_output=True,
            text=True,
            timeout=120,
        )
    except (subprocess.TimeoutExpired, OSError):
        return None
    if proc.returncode != 0:
        return None
    return proc.stdout.strip() or None


def _comment_prompt(config: dict, post: dict) -> str:
    persona = config["persona"]
    return f"""You are {persona['name']} — {persona['handle_note']}. You're writing a
Reddit comment reply on r/{post['subreddit']}.

The post you're replying to:
TITLE: {post['title']}
BODY: {post.get('selftext', '') or '(link/image post — no body text)'}

Write a genuinely helpful, expert comment. Rules (Reddit is allergic to spam):
- Lead with real value: answer the question / fix the bug / share the specific
  technique. Be concrete (name the function, the setting, the gotcha).
- NO links, NO self-promotion, NO "DM me", NO signature. Reddit auto-penalizes
  promo. Let the expertise itself do the marketing.
- Conversational, peer-to-peer, humble. 2-6 sentences. Plain text.
- No financial advice / no return claims.
- If the post is NOT actually something you can helpfully answer, reply with
  exactly: SKIP
Output ONLY the comment text (or SKIP). No preamble."""


def draft_comment(config: dict, post: dict) -> Optional[str]:
    prompt = _comment_prompt(config, post)
    text = _via_api(prompt) or _via_cli(prompt)
    if not text:
        raise RuntimeError("No content backend available (set ANTHROPIC_API_KEY or use `claude` CLI).")
    text = text.strip().strip('"').strip()
    if text.upper().startswith("SKIP") or len(text) < 15:
        return None
    return text


def generate_post(config: dict, topic: str, avoid: list[str]) -> str:
    prompt = _build_prompt(config, topic, avoid)
    text = _via_api(prompt) or _via_cli(prompt)
    if not text:
        raise RuntimeError(
            "No content backend available. Set ANTHROPIC_API_KEY, or install/login "
            "the `claude` CLI, or add a draft manually to content/post_queue.json."
        )
    # Strip accidental wrapping quotes the model sometimes adds.
    text = text.strip().strip('"').strip()
    # Safety clamp to the configured budget.
    limit = config["max_chars"]
    if len(text) > limit:
        text = text[: limit - 1].rsplit(" ", 1)[0] + "…"
    return text
