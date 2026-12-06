"""Unit tests for the Universe discovery mode. No real token, no network.

Run:  python3 -m pytest tests/ -q
"""

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from app import commands, universe  # noqa: E402


class FakeApi:
    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, reply_markup=None):
        self.sent.append(
            {"chat_id": chat_id, "text": text, "reply_markup": reply_markup}
        )
        return {"ok": True}

    async def close(self):
        pass


class DummyClient:
    """No .get — like the ctx client shape used in other tests."""

    async def aclose(self):
        pass


class FakeHttpResponse:
    def __init__(self, status_code=200, text=""):
        self.status_code = status_code
        self.text = text


class FakeHttpClient:
    """Mocked directory fetch: canned HTML or a raised error."""

    def __init__(self, html=None, status_code=200, error=None):
        self.html = html
        self.status_code = status_code
        self.error = error
        self.calls = []

    async def get(self, url, headers=None, timeout=None, **kwargs):
        self.calls.append(url)
        if self.error is not None:
            raise self.error
        return FakeHttpResponse(self.status_code, self.html or "")

    async def aclose(self):
        pass


def run(coro):
    return asyncio.run(coro)


def _ctx(http_client=None):
    return {
        "apps_dir": "/tmp",
        "base_url": "",
        "http_client": http_client or DummyClient(),
    }


# --- catalog -------------------------------------------------------------

def test_catalog_loads_with_required_fields():
    entries = universe.load_catalog()
    assert len(entries) >= 40
    kinds = set()
    categories = set()
    usernames = set()
    for entry in entries:
        assert set(entry) >= {"username", "name", "kind", "category", "desc"}
        assert entry["kind"] in ("bot", "channel")
        for key in ("username", "name", "category", "desc"):
            assert isinstance(entry[key], str) and entry[key].strip()
        assert universe._USERNAME_RE.fullmatch(entry["username"])
        key = entry["username"].lower()
        assert key not in usernames
        usernames.add(key)
        kinds.add(entry["kind"])
        categories.add(entry["category"])
    assert kinds == {"bot", "channel"}
    assert len(categories) >= 6


def test_catalog_missing_file_returns_empty(tmp_path):
    assert universe._load_catalog_file(tmp_path / "nope.json") == []
    bad = tmp_path / "bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert universe._load_catalog_file(bad) == []
    wrong_shape = tmp_path / "shape.json"
    wrong_shape.write_text('{"a": 1}', encoding="utf-8")
    assert universe._load_catalog_file(wrong_shape) == []


def test_catalog_known_entries_present():
    entries = universe.load_catalog()
    by_username = {e["username"].lower(): e for e in entries}
    assert by_username["botfather"]["kind"] == "bot"
    assert by_username["telegram"]["kind"] == "channel"
    assert by_username["vkm_bot"]["category"] == "music"
    assert by_username["imdb"]["category"] == "movies"


# --- search --------------------------------------------------------------

def test_search_finds_known_entries():
    entries = universe.load_catalog()
    hits = universe.search_catalog(entries, "music")
    usernames = [e["username"].lower() for e in hits]
    assert "vkm_bot" in usernames
    hits = universe.search_catalog(entries, "quiz")
    assert any(e["username"].lower() == "quizbot" for e in hits)
    hits = universe.search_catalog(entries, "BOTFATHER")
    assert hits and hits[0]["username"].lower() == "botfather"


def test_search_gibberish_returns_nothing():
    entries = universe.load_catalog()
    assert universe.search_catalog(entries, "zxqvkj") == []
    assert universe.search_catalog(entries, "") == []
    assert universe.search_catalog(entries, "   ") == []


def test_search_caps_at_limit():
    entries = universe.load_catalog()
    hits = universe.search_catalog(entries, "bot", limit=3)
    assert len(hits) == 3


# --- /new parsing + fetching ----------------------------------------------

TGBOX_README = """
# Awesome Telegram

## 🔥 Most popular

| Name | Category | Size | About |
| --- | --- | ---: | --- |
| [Spam Info Bot](https://tgbox.cc/en/detail/spambot/) ✔️ | bot · Utilities | 35.5M | The official Spam Info Bot. |

## 🆕 Recently added

| Name | Category | Listed | About |
| --- | --- | ---: | --- |
| [Sticker Maker](https://tgbox.cc/en/detail/photostickermakerbot/) | bot · Stickers & Emoji | 2026-12-04 | Turn one photo into a personal Telegram sticker pack. |
| [Cool Quiz](https://tgbox.cc/en/detail/coolquiz_bot/) | bot · Games & Fun | 2026-12-03 | A quiz bot for groups. |
| [Single Game Collection](https://tgbox.cc/en/detail/danji_game/) | channel · Games | 2026-12-04 | Every day new single-player games. |
| [Snake Game](https://tgbox.cc/en/detail/snakegamebot/) | bot · Games & Fun | 2026-12-02 | Play snake inside Telegram. |
| [Cool Quiz](https://tgbox.cc/en/detail/coolquiz_bot/) | bot · Games & Fun | 2026-12-03 | Duplicate row, same slug. |
| [Hyphen Bot](https://tgbox.cc/en/detail/my-cool-bot/) | bot · Utilities | 2026-12-01 | Slug with a hyphen is not a Telegram username. |
| [Bad Date Bot](https://tgbox.cc/en/detail/baddatebot/) | bot · Utilities | 2026-13-40 | Impossible date, must be skipped. |

## Channels

| Name | Subscribers | About |
| --- | ---: | --- |
| [Later Bot](https://tgbox.cc/en/detail/laterbot/) | 1K | After the section ends — must not parse. |
"""


def test_parse_new_bots_from_recently_added():
    bots = universe.parse_new_bots(TGBOX_README, limit=8)
    usernames = [b["username"] for b in bots]
    # Newest first, channel + duplicate + bad-date rows dropped.
    assert usernames == [
        "photostickermakerbot",
        "coolquiz_bot",
        "snakegamebot",
        "my-cool-bot",
    ]
    assert all(b["kind"] == "bot" for b in bots)
    assert bots[0]["name"] == "Sticker Maker"
    assert bots[0]["category"] == "Stickers & Emoji"
    assert bots[0]["desc"].startswith("Turn one photo")
    assert "https://t.me/photostickermakerbot" in universe.format_entry(bots[0])
    # Hyphen slug: not a valid Telegram username -> TGbox detail link.
    assert bots[-1].get("url") == "https://tgbox.cc/en/detail/my-cool-bot/"
    assert "tgbox.cc/en/detail/my-cool-bot" in universe.format_entry(bots[-1])
    assert "t.me/my-cool-bot" not in universe.format_entry(bots[-1])


def test_parse_new_bots_empty_text():
    assert universe.parse_new_bots("") == []
    assert universe.parse_new_bots("# Awesome Telegram\n\nNo table here.\n") == []
    assert universe.parse_new_bots(None) == []


def test_fetch_new_bots_ok():
    client = FakeHttpClient(html=TGBOX_README)
    bots = run(universe.fetch_new_bots(client))
    assert [b["username"] for b in bots] == [
        "photostickermakerbot",
        "coolquiz_bot",
        "snakegamebot",
        "my-cool-bot",
    ]
    assert client.calls and client.calls[0].startswith(
        "https://raw.githubusercontent.com/TGrpg/awesome-telegram"
    )


def test_fetch_new_bots_failed_fetch_graceful():
    assert run(universe.fetch_new_bots(FakeHttpClient(error=ConnectionError("down")))) == []
    assert run(universe.fetch_new_bots(FakeHttpClient(status_code=503, html="nope"))) == []
    assert run(universe.fetch_new_bots(DummyClient())) == []
    assert run(universe.fetch_new_bots(None)) == []


# --- command dispatch ------------------------------------------------------

def test_dispatch_search_finds_and_misses():
    api = FakeApi()
    run(
        commands.dispatch_update(
            {"message": {"chat": {"id": 1}, "text": "/search music"}}, api, _ctx()
        )
    )
    assert len(api.sent) == 1
    assert "vkm_bot" in api.sent[0]["text"]
    assert "https://t.me/vkm_bot" in api.sent[0]["text"]

    api = FakeApi()
    run(
        commands.dispatch_update(
            {"message": {"chat": {"id": 1}, "text": "/search zxqvkj"}}, api, _ctx()
        )
    )
    assert "nahi mila" in api.sent[0]["text"]


def test_dispatch_search_without_word_asks():
    api = FakeApi()
    run(
        commands.dispatch_update(
            {"message": {"chat": {"id": 1}, "text": "/search"}}, api, _ctx()
        )
    )
    assert "Kya dhoondu" in api.sent[0]["text"]


def test_dispatch_bots_and_channels():
    api = FakeApi()
    run(
        commands.dispatch_update(
            {"message": {"chat": {"id": 1}, "text": "/bots"}}, api, _ctx()
        )
    )
    assert len(api.sent) == 1
    assert "BotFather" in api.sent[0]["text"]
    assert "Tools:" in api.sent[0]["text"]

    api = FakeApi()
    run(
        commands.dispatch_update(
            {"message": {"chat": {"id": 1}, "text": "/channels"}}, api, _ctx()
        )
    )
    assert len(api.sent) == 1
    assert "Telegram News" in api.sent[0]["text"]
    assert "News:" in api.sent[0]["text"]


def test_dispatch_new_ok_and_failed():
    api = FakeApi()
    run(
        commands.dispatch_update(
            {"message": {"chat": {"id": 1}, "text": "/new"}},
            api,
            _ctx(FakeHttpClient(html=TGBOX_README)),
        )
    )
    # Wait note + results.
    assert len(api.sent) == 2
    assert "dhoond raha hoon" in api.sent[0]["text"]
    assert "photostickermakerbot" in api.sent[1]["text"]
    assert "https://t.me/snakegamebot" in api.sent[1]["text"]

    api = FakeApi()
    run(
        commands.dispatch_update(
            {"message": {"chat": {"id": 1}, "text": "/new"}},
            api,
            _ctx(FakeHttpClient(error=ConnectionError("down"))),
        )
    )
    assert len(api.sent) == 2
    assert "nahi khuli" in api.sent[1]["text"]


def test_help_and_start_mention_universe():
    assert "/search" in commands.HELP_TEXT
    assert "/new" in commands.HELP_TEXT
    assert "/bots" in commands.START_TEXT
    assert "/channels" in commands.START_TEXT
