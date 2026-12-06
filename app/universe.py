"""Universe — Telegram bot/channel discovery.

Two sources, no new dependencies (stdlib + httpx only):

1. Curated catalog (data/universe.json): hand-picked real bots and public
   channels. Every username was checked live on t.me (or is a very famous
   official account). Loads lazily and never crashes the bot if the file is
   missing or broken — it just yields an empty catalog.
2. Live "new bots" from the TGbox awesome-telegram README (regenerated
   daily): /new fetches the raw README and parses the "Recently added"
   table, keeping only bot rows, newest first. If the fetch fails or
   nothing parses, the caller gets an empty list and must say so plainly
   — never fake a list, never invent bots.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

CATALOG_PATH = Path(__file__).resolve().parent.parent / "data" / "universe.json"

TGBOX_README_URL = (
    "https://raw.githubusercontent.com/TGrpg/awesome-telegram/main/README.md"
)
TGBOX_USER_AGENT = (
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
# TGbox detail link: https://tgbox.cc/en/detail/<slug>/
_TGBOX_DETAIL_RE = re.compile(r"tgbox\.cc/en/detail/([^/\)\s]+)/?")
# First cell of a Recently-added row: | [Name](https://tgbox.cc/.../detail/<slug>/) |
_TGBOX_ROW_LINK_RE = re.compile(
    r"^\|\s*\[(?P<name>[^\]]+)\]\((?P<link>[^)]+)\)\s*\|"
)
_DATE_RE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")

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
    """One entry: 'Name — @username — one line' + tappable link.

    Entries with an explicit "url" (TGbox fallback for slugs that are not
    valid Telegram usernames) link there instead of t.me/<username>.
    """
    if entry.get("url"):
        return f"{entry['name']} — {entry['desc']}\n{entry['url']}"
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


def _parse_tgbox_row(line: str) -> dict | None:
    """Parse one Recently-added table row, or None if it is not a bot row.

    Row format:
    | [Name](https://tgbox.cc/en/detail/<slug>/) | bot · <Category> |
      <Listed YYYY-MM-DD> | <About> |
    The TGbox detail slug matches the @username; when it cannot be a valid
    Telegram username the entry links to the TGbox detail page instead.
    """
    match = _TGBOX_ROW_LINK_RE.match(line.strip())
    if not match:
        return None
    name = match.group("name").strip().removesuffix("✔️").strip()
    slug_match = _TGBOX_DETAIL_RE.search(match.group("link"))
    if not slug_match or not name:
        return None
    slug = slug_match.group(1)
    rest = line[match.end():].split("|")
    if len(rest) < 3:
        return None
    kind_category = rest[0].strip()
    kind = kind_category.split("·", 1)[0].strip().lower()
    if kind != "bot":
        return None
    category = (
        kind_category.split("·", 1)[1].strip()
        if "·" in kind_category
        else "new"
    )
    date_match = _DATE_RE.search(rest[1])
    if not date_match:
        return None
    try:
        listed = date(int(date_match.group(1)), int(date_match.group(2)),
                      int(date_match.group(3)))
    except ValueError:
        return None
    about = " | ".join(part.strip() for part in rest[2:]).strip()
    desc = about or "TGbox par naya add hua bot."
    if len(desc) > 120:
        desc = desc[:117].rstrip() + "…"
    entry: dict = {
        "username": slug,
        "name": name,
        "kind": "bot",
        "category": category or "new",
        "desc": desc,
        "_listed": listed,
    }
    if not _USERNAME_RE.fullmatch(slug):
        entry["url"] = f"https://tgbox.cc/en/detail/{slug}/"
    return entry


def parse_new_bots(text: str, limit: int = 8) -> list:
    """Parse the TGbox awesome-telegram README for Recently Added bots.

    Scopes to the '🆕 Recently added' section (stops at the next '## '
    heading), keeps only bot rows, sorts by Listed date desc, takes the
    top `limit`. Returns [] if nothing parses.
    """
    if not isinstance(text, str) or not text:
        return []
    lines = text.splitlines()
    start = None
    for i, line in enumerate(lines):
        if "recently added" in line.lower():
            start = i
            break
    if start is None:
        return []
    seen: set[str] = set()
    out: list = []
    for line in lines[start + 1:]:
        stripped = line.strip()
        if stripped.startswith("## "):
            break
        if not stripped.startswith("|"):
            continue
        entry = _parse_tgbox_row(stripped)
        if entry is None:
            continue
        key = str(entry["username"]).lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(entry)
    out.sort(key=lambda e: e["_listed"], reverse=True)
    for entry in out:
        entry.pop("_listed", None)
    return out[:limit]


async def fetch_new_bots(client, url: str = TGBOX_README_URL, limit: int = 8) -> list:
    """Fetch the TGbox README live. [] on any failure."""
    get = getattr(client, "get", None)
    if get is None:
        return []
    try:
        resp = await get(
            url,
            headers={"User-Agent": TGBOX_USER_AGENT},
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
