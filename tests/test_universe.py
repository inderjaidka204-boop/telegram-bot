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

STOREBOT_HTML = """
<html><body><h2>Recently Added</h2>
<div class="bot-card"><a href="https://t.me/coolquiz_bot">Cool Quiz</a></div>
<div class="bot-card"><a href="https://t.me/snakegamebot">Snake Game</a></div>
<div class="bot-card"><a href="https://t.me/coolquiz_bot">Cool Quiz again</a></div>
<div class="bot-card"><a href="https://t.me/storebot">Storebot itself</a></div>
</body></html>
"""


def test_parse_new_bots_from_recently_added():
    bots = universe.parse_new_bots(STOREBOT_HTML, limit=10)
    usernames = [b["username"] for b in bots]
    assert usernames == ["coolquiz_bot", "snakegamebot"]
    assert all(b["kind"] == "bot" for b in bots)
    assert bots[0]["name"] == "Coolquiz"


def test_parse_new_bots_empty_html():
    assert universe.parse_new_bots("") == []
    assert universe.parse_new_bots("<html></html>") == []


def test_fetch_new_bots_ok():
    client = FakeHttpClient(html=STOREBOT_HTML)
    bots = run(universe.fetch_new_bots(client))
    assert [b["username"] for b in bots] == ["coolquiz_bot", "snakegamebot"]
    assert client.calls and client.calls[0].startswith("https://storebot.me")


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
            _ctx(FakeHttpClient(html=STOREBOT_HTML)),
        )
    )
    # Wait note + results.
    assert len(api.sent) == 2
    assert "dhoond raha hoon" in api.sent[0]["text"]
    assert "coolquiz_bot" in api.sent[1]["text"]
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
    assert "nahi khula" in api.sent[1]["text"]


def test_help_and_start_mention_universe():
    assert "/search" in commands.HELP_TEXT
    assert "/new" in commands.HELP_TEXT
    assert "/bots" in commands.START_TEXT
    assert "/channels" in commands.START_TEXT
