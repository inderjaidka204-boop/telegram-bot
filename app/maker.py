"""Mini App maker: idea (text) -> single-file HTML mini app.

Engine: the FREE Pollinations text API (GET text.pollinations.ai/<prompt>).
No key needed. The same free text path already proven in the Sticker Studio
app (AI Shayari). If the free AI is rate-limited (HTTP 402/429) the bot says
so plainly and never pretends the app was made.

Generated apps are saved under APPS_DIR as <id>.html and served by the
FastAPI app at /apps/<id>.html. Honest limit: the free host has no
persistent disk, so apps live only while the container is awake; an
idle sleep / restart can wipe them. At most 50 apps are kept; the oldest
is deleted first.
"""

from __future__ import annotations

import html as html_lib
import os
import re
import time
import urllib.parse
import uuid

import httpx

POLLINATIONS_TEXT_URL = "https://text.pollinations.ai"

MAX_IDEA_CHARS = 500
MAX_APPS_KEPT = 50
GENERATE_TIMEOUT = 120  # seconds; Pollinations can be slow

RATE_LIMIT_TEXT = (
    "Free AI limit — thoda ruk kar dobara try karo. "
    "Free AI ki limit khatam ho gayi hai, kuch der baad phir se bhejo."
)
FAILED_TEXT = (
    "Ban nahi paya — dobara try karo. "
    "AI se jawab nahi mila, idea phir se bhejo."
)


class RateLimitedError(Exception):
    pass


class GenerationError(Exception):
    pass


def build_prompt(idea: str) -> str:
    return (
        "You are a code generator. Return ONLY a complete single-file HTML page "
        "(HTML + CSS + JavaScript in one file). No markdown fences, no "
        "explanations, no text before or after the HTML. Mobile-first design, "
        "Telegram Mini App style: use Telegram WebApp theme variables when "
        "available (var(--tg-theme-bg-color) etc.) with sensible fallbacks, "
        "large touch-friendly buttons, system font. The page must work fully "
        "standalone in a browser with no build step and no external API keys. "
        "Include at least one working interactive feature related to the idea. "
        "App idea: " + idea
    )


def extract_html(raw: str) -> str:
    """Pull the HTML document out of the model's raw reply."""
    text = raw.strip()
    # Strip markdown fences if the model added them anyway.
    text = re.sub(r"^```(?:html)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)
    start = text.lower().find("<!doctype html")
    if start < 0:
        start = text.lower().find("<html")
    end = text.lower().rfind("</html>")
    if start < 0 or end < 0:
        raise GenerationError("no HTML document in model reply")
    return text[start : end + len("</html>")]


def save_app(html_text: str, apps_dir: str) -> str:
    """Save one generated app, return its short id. Keeps at most MAX_APPS_KEPT."""
    os.makedirs(apps_dir, exist_ok=True)
    app_id = uuid.uuid4().hex[:8]
    path = os.path.join(apps_dir, f"{app_id}.html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(html_text)
    # Prune oldest beyond the cap.
    files = [
        os.path.join(apps_dir, n)
        for n in os.listdir(apps_dir)
        if n.endswith(".html")
    ]
    files.sort(key=lambda p: os.path.getmtime(p))
    for old in files[: max(0, len(files) - MAX_APPS_KEPT)]:
        try:
            os.remove(old)
        except OSError:
            pass
    return app_id


async def generate_mini_app(idea: str, client: httpx.AsyncClient | None = None) -> str:
    """Ask the free AI for one HTML file. Raises RateLimitedError / GenerationError.

    Optional POLLINATIONS_TOKEN env var (a free token from
    enter.pollinations.ai) lifts the per-IP daily limit; without it the free
    tier allows ~100 replies a day per IP and answers 402 when exhausted.
    """
    from .bot import make_http_client

    own_client = client is None
    client = client or make_http_client(GENERATE_TIMEOUT)
    try:
        url = POLLINATIONS_TEXT_URL + "/" + urllib.parse.quote(build_prompt(idea))
        token = os.environ.get("POLLINATIONS_TOKEN", "").strip()
        if token:
            url += "?token=" + urllib.parse.quote(token)
        resp = await client.get(url)
        if resp.status_code in (402, 429):
            raise RateLimitedError(f"HTTP {resp.status_code}")
        if resp.status_code != 200:
            raise GenerationError(f"HTTP {resp.status_code}")
        return extract_html(resp.text)
    finally:
        if own_client:
            await client.aclose()


def app_url(base_url: str, app_id: str) -> str:
    return f"{base_url.rstrip('/')}/apps/{app_id}.html"


async def handle_idea(chat_id: int, idea: str, api, ctx) -> None:
    """Full maker flow for one idea: working note -> generate -> reply link."""
    idea = idea.strip()[:MAX_IDEA_CHARS]
    await api.send_message(
        chat_id,
        "Bana raha hoon... \u23f3\nTumhara idea: "
        + html_lib.escape(idea)
        + "\n(1 minute tak lag sakta hai)",
    )
    try:
        html_text = await generate_mini_app(idea, ctx.get("http_client"))
    except RateLimitedError:
        await api.send_message(chat_id, RATE_LIMIT_TEXT)
        return
    except Exception:
        await api.send_message(chat_id, FAILED_TEXT)
        return
    app_id = save_app(html_text, ctx["apps_dir"])
    base_url = (ctx.get("base_url") or "").rstrip("/")
    if base_url:
        url = app_url(base_url, app_id)
        from .bot import webapp_button

        await api.send_message(
            chat_id,
            "Ho gaya! \U0001f389 Tumhari Mini App tayyaar hai:\n" + url,
            reply_markup=webapp_button(url),
        )
    else:
        # No public base URL configured yet (e.g. local dev): share the id.
        await api.send_message(
            chat_id,
            "Ho gaya! \U0001f389 Tumhari Mini App ban gayi (id: "
            + app_id
            + "). Server ka public URL abhi set nahi hai, isliye link nahi "
            "bana — BASE_URL set karte hi link mil jayega.",
        )
