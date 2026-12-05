"""Universe — Telegram bot/channel discovery.

Two sources, no new dependencies (stdlib + httpx only):

1. Curated catalog (data/universe.json): hand-picked real bots and public
   channels. Every username was checked live on t.me (or is a very famous
   official account). Loads lazily and never crashes the bot if the file is
   missing or broken — it just yields an empty catalog.
2. Live "new bots" from storebot.me (the public bot directory): /new fetches
   the directory's homepage and parses the Recently Added bots. If the fetch
   fails or nothing parses, the caller gets an empty list and must say so
   plainly — never fake a list, never invent bots.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

CATALOG_PATH = Path(__file__).resolve().parent.parent / "data" / "universe.json"

STOREBOT_URL = "https://storebot.me/"
STOREBOT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120.0 Safari/537.36"
)

# Fixed display order for categories.
CATEGORY_ORDER = [
    "tools",
    "music",
    "video",
    "stickers",
    "games",
    "movies",
    "news",
    "study",
    "fun",
]

# Telegram usernames are 5-32 chars for new accounts, but short legacy ones
# exist (vid, gif, imdb, NASA, wiki, Like, Vote, pic, ndtv) — allow 3-32.
_USERNAME_RE = re.compile(r"[A-Za-z0-9_]{3,32}")
_STOREBOT_LINK_RE = re.compile(r"(?:t\.me|telegram\.me)/([A-Za-z0-9_]{5,32})")
# Links on the directory's own pages that are not bots.
_SKIP_USERNAMES = {"storebot"}

_CACHE: dict[str, list] = {}


def _valid_entry(entry: object) -> bool:
    if not isinstance(entry, dict):
        return False
    username = entry.get("username")
    if not isinstance(username, str) or not _USERNAME_RE.fullmatch(username):
        return False
    for key in ("name", "category", "desc"):
        value = entry.get(key)
        if not isinstance(value, str) or not value.strip():
            return False
    return entry.get("kind") in ("bot", "channel")


def _load_catalog_file(path: Path | str) -> list:
    """Read + validate the catalog file. Never raises — [] on any problem."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    seen: set[str] = set()
    entries: list = []
    for entry in data:
        if not _valid_entry(entry):
            continue
        key = str(entry["username"]).lower()
        if key in seen:
            continue
        seen.add(key)
        entries.append(entry)
    return entries


def load_catalog(path: Path | str | None = None) -> list:
    """Cached catalog load. Missing/broken file -> [] (bot keeps working)."""
    key = str(path or CATALOG_PATH)
    if key not in _CACHE:
        _CACHE[key] = _load_catalog_file(path or CATALOG_PATH)
    return _CACHE[key]


def search_catalog(entries: list, query: str, limit: int = 8) -> list:
    """Case-insensitive substring search over name, username, desc, category.

    Username/name hits rank first, then description/category hits.
    """
    q = (query or "").strip().lower()
    if not q:
        return []
    strong: list = []
    weak: list = []
    for entry in entries:
        if q in str(entry.get("username", "")).lower() or q in str(
            entry.get("name", "")
        ).lower():
            strong.append(entry)
        elif q in str(entry.get("desc", "")).lower() or q in str(
            entry.get("category", "")
        ).lower():
            weak.append(entry)
    return (strong + weak)[:limit]


def format_entry(entry: dict) -> str:
    """One entry: 'Name — @username — one line' + tappable t.me link."""
    return (
        f"{entry['name']} — @{entry['username']} — {entry['desc']}\n"
        f"https://t.me/{entry['username']}"
    )


def format_by_category(entries: list, per_category: int = 2, header: str = "") -> str:
    """Group entries by category (fixed order), a few top ones each."""
    groups: dict[str, list] = {}
    for entry in entries:
        groups.setdefault(str(entry.get("category", "other")), []).append(entry)
    ordered = [c for c in CATEGORY_ORDER if c in groups] + [
        c for c in groups if c not in CATEGORY_ORDER
    ]
    parts: list[str] = [header] if header else []
    for category in ordered:
        parts.append(f"{category.capitalize()}:")
        for entry in groups[category][:per_category]:
            parts.append(format_entry(entry))
    return "\n\n".join(parts)


def _display_name(username: str) -> str:
    name = re.sub(r"_?bot$", "", username, flags=re.IGNORECASE)
    name = name.replace("_", " ").strip()
    return name.title() if name else username


def parse_new_bots(html: str, limit: int = 10) -> list:
    """Parse storebot.me homepage HTML for Recently Added bots.

    Looks for t.me/<username> links, scoped to the 'Recently Added' section
    when it is present. Names are derived from usernames (the directory page
    gives no separate name field in the links). Returns [] if nothing parses.
    """
    if not isinstance(html, str) or not html:
        return []
    idx = html.lower().find("recently added")
    section = html[idx:] if idx >= 0 else html
    seen: set[str] = set()
    out: list = []
    for match in _STOREBOT_LINK_RE.finditer(section):
        username = match.group(1)
        key = username.lower()
        if key in seen or key in _SKIP_USERNAMES:
            continue
        seen.add(key)
        out.append(
            {
                "username": username,
                "name": _display_name(username),
                "kind": "bot",
                "category": "new",
                "desc": "Storebot.me par naya add hua bot.",
            }
        )
        if len(out) >= limit:
            break
    return out


async def fetch_new_bots(client, url: str = STOREBOT_URL, limit: int = 10) -> list:
    """Fetch the directory's new-bots page live. [] on any failure."""
    get = getattr(client, "get", None)
    if get is None:
        return []
    try:
        resp = await get(
            url,
            headers={"User-Agent": STOREBOT_USER_AGENT},
            timeout=30,
            follow_redirects=True,
        )
    except Exception:
        return []
    if getattr(resp, "status_code", 0) != 200:
        return []
    try:
        return parse_new_bots(getattr(resp, "text", "") or "", limit=limit)
    except Exception:
        return []
