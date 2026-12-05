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


def build_prompt(idea: str, attempt: int = 1) -> str:
    # SHORT on purpose: the free text model's reply gets cut off around
    # ~5000 chars, and a long reply comes back truncated (no <script>, no
    # </html>) — the bot then has to reject it. A compact page fits.
    base = (
        "You are a code generator. Return ONLY a complete single-file HTML page. "
        "No markdown fences, no explanations, no text before or after the HTML. "
        "Keep it SHORT: under 3500 characters total — minimal CSS, compact "
        "JavaScript, no long styling. Mobile-first, Telegram Mini App style "
        "(var(--tg-theme-bg-color) etc. with fallbacks), large touch-friendly "
        "buttons, system font. Must work fully standalone, no build step, no "
        "API keys. Include at least one working interactive feature. "
        "App idea: " + idea
    )
    if attempt == 2:
        return base + " (Short version, please — keep it compact.)"
    if attempt >= 3:
        return base + " (Very short version — minimal code only.)"
    return base


def extract_html(raw: str) -> str:
    """Pull the HTML document out of the model's raw reply.

    A missing </html> does not always mean the page is broken: the model
    sometimes finishes the app (complete <script> or </body>) but drops the
    trailing tags, and browsers render that fine — so salvage it. But a
    reply cut off before the script is finished is a genuinely broken app
    (e.g. a game with no game logic) and must be rejected, not delivered.
    """
    text = raw.strip()
    # Strip markdown fences if the model added them anyway.
    text = re.sub(r"^```(?:html)?\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```$", "", text)
    start = text.lower().find("<!doctype html")
    if start < 0:
        start = text.lower().find("<html")
    if start < 0:
        raise GenerationError("no HTML document in model reply")
    end = text.lower().rfind("</html>")
    if end >= 0:
        return text[start : end + len("</html>")]
    lower = text.lower()
    if "</script>" in lower or "</body>" in lower:
        return text[start:]
    raise GenerationError("truncated HTML document in model reply")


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

    Retries up to 3 times on transient failures (5xx, network errors, bad
    or truncated replies). Each retry nudges the prompt shorter — and so gets
    a fresh, uncached generation, which also helps when the first reply was
    cut off. A rate limit (402/429) is never retried: the bot reports it.
    """
    import asyncio

    from .bot import make_http_client

    own_client = client is None
    client = client or make_http_client(GENERATE_TIMEOUT)
    try:
        last_error: Exception | None = None
        for attempt in range(1, 4):
            url = POLLINATIONS_TEXT_URL + "/" + urllib.parse.quote(
                build_prompt(idea, attempt)
            )
            token = os.environ.get("POLLINATIONS_TOKEN", "").strip()
            if token:
                url += "?token=" + urllib.parse.quote(token)
            try:
                resp = await client.get(url)
            except Exception as exc:  # noqa: BLE001 — logged, then retried
                last_error = exc
                print(
                    f"[maker] attempt {attempt}: request failed: "
                    f"{type(exc).__name__}: {exc}",
                    flush=True,
                )
                if attempt < 3:
                    await asyncio.sleep(3)
                    continue
                raise GenerationError(f"request failed: {exc}") from exc
            if resp.status_code in (402, 429):
                raise RateLimitedError(f"HTTP {resp.status_code}")
            if resp.status_code != 200:
                last_error = GenerationError(f"HTTP {resp.status_code}")
                print(
                    f"[maker] attempt {attempt}: HTTP {resp.status_code}",
                    flush=True,
                )
                if attempt < 3:
                    await asyncio.sleep(3)
                    continue
                raise last_error
            try:
                return extract_html(resp.text)
            except GenerationError as exc:
                last_error = exc
                print(
                    f"[maker] attempt {attempt}: {exc} "
                    f"(body {len(resp.text)} chars)",
                    flush=True,
                )
                if attempt < 3:
                    await asyncio.sleep(3)
                    continue
                raise
        raise GenerationError(str(last_error) if last_error else "unknown error")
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
    except Exception as exc:  # noqa: BLE001 — logged for container logs
        print(f"[maker] idea failed: {type(exc).__name__}: {exc}", flush=True)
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
