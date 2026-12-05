"""Unit tests for the Wareles Telegram bot. No real token, no network.

Run:  python3 -m pytest tests/ -q
"""

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import httpx  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import commands, maker  # noqa: E402
from app.maker import GenerationError, RateLimitedError  # noqa: E402

SAMPLE_HTML = "<!DOCTYPE html><html><head><title>t</title></head><body>hi</body></html>"


class DummyClient:
    async def aclose(self):
        pass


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


def run(coro):
    return asyncio.run(coro)


# --- maker helpers -------------------------------------------------------

def test_extract_html_strips_fences():
    raw = "```html\n" + SAMPLE_HTML + "\n```"
    assert maker.extract_html(raw) == SAMPLE_HTML


def test_extract_html_no_html_raises():
    with pytest.raises(GenerationError):
        maker.extract_html("sorry, I cannot do that")


def test_save_app_and_prune(tmp_path):
    app_id = maker.save_app(SAMPLE_HTML, str(tmp_path))
    assert (tmp_path / f"{app_id}.html").read_text() == SAMPLE_HTML
    # Fill beyond the cap and check pruning keeps the newest 50.
    for _ in range(maker.MAX_APPS_KEPT + 5):
        maker.save_app(SAMPLE_HTML, str(tmp_path))
    kept = list(tmp_path.glob("*.html"))
    assert len(kept) == maker.MAX_APPS_KEPT


def test_build_prompt_asks_for_html_only():
    p = maker.build_prompt("ek calculator")
    assert "ONLY" in p and "ek calculator" in p


# --- command dispatch ----------------------------------------------------

def test_dispatch_ping():
    api = FakeApi()
    ctx = {"apps_dir": "/tmp", "base_url": "", "http_client": DummyClient()}
    run(
        commands.dispatch_update(
            {"message": {"chat": {"id": 1}, "text": "/ping"}}, api, ctx
        )
    )
    assert len(api.sent) == 1 and api.sent[0]["text"].startswith("pong")
    


def test_dispatch_unknown_command_points_to_help():
    api = FakeApi()
    ctx = {"apps_dir": "/tmp", "base_url": "", "http_client": DummyClient()}
    run(
        commands.dispatch_update(
            {"message": {"chat": {"id": 1}, "text": "/nahi"}}, api, ctx
        )
    )
    assert "/help" in api.sent[0]["text"]
    


def test_dispatch_make_without_idea_asks_for_it():
    api = FakeApi()
    ctx = {"apps_dir": "/tmp", "base_url": "", "http_client": DummyClient()}
    run(
        commands.dispatch_update(
            {"message": {"chat": {"id": 1}, "text": "/make"}}, api, ctx
        )
    )
    assert "Idea to likho" in api.sent[0]["text"]
    


def test_plain_text_idea_makes_app(tmp_path, monkeypatch):
    async def fake_generate(idea, client=None):
        return SAMPLE_HTML

    monkeypatch.setattr(maker, "generate_mini_app", fake_generate)
    api = FakeApi()
    ctx = {
        "apps_dir": str(tmp_path),
        "base_url": "http://test.local",
        "http_client": DummyClient(),
    }
    run(
        commands.dispatch_update(
            {"message": {"chat": {"id": 7}, "text": "ek tip calculator"}},
            api,
            ctx,
        )
    )
    # Working note + result with WebApp button.
    assert len(api.sent) == 2
    assert "Bana raha hoon" in api.sent[0]["text"]
    assert "http://test.local/apps/" in api.sent[1]["text"]
    button = api.sent[1]["reply_markup"]["inline_keyboard"][0][0]
    assert button["web_app"]["url"].startswith("http://test.local/apps/")
    assert len(list(tmp_path.glob("*.html"))) == 1
    


def test_rate_limit_message(tmp_path, monkeypatch):
    async def fake_generate(idea, client=None):
        raise RateLimitedError("HTTP 429")

    monkeypatch.setattr(maker, "generate_mini_app", fake_generate)
    api = FakeApi()
    ctx = {
        "apps_dir": str(tmp_path),
        "base_url": "http://test.local",
        "http_client": DummyClient(),
    }
    run(
        commands.dispatch_update(
            {"message": {"chat": {"id": 7}, "text": "ek ghadi"}}, api, ctx
        )
    )
    assert "Free AI limit" in api.sent[-1]["text"]
    


# --- HTTP endpoints ------------------------------------------------------

def _client_with_env(monkeypatch, **env):
    import importlib

    import app.main as main

    for key, value in env.items():
        monkeypatch.setenv(key, value)
    importlib.reload(main)
    return TestClient(main.app), main


def test_health_reports_unconfigured_without_token(monkeypatch, tmp_path):
    client, main = _client_with_env(
        monkeypatch,
        TELEGRAM_BOT_TOKEN="",
        WEBHOOK_SECRET="",
        BASE_URL="",
        APPS_DIR=str(tmp_path),
    )
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["ok"] is True
    assert resp.json()["bot_configured"] is False


def test_webhook_rejects_bad_secret(monkeypatch, tmp_path):
    client, main = _client_with_env(
        monkeypatch,
        TELEGRAM_BOT_TOKEN="123:fake",
        WEBHOOK_SECRET="s3cret",
        BASE_URL="",
        APPS_DIR=str(tmp_path),
    )
    resp = client.post(
        "/webhook",
        json={"message": {"chat": {"id": 1}, "text": "/ping"}},
        headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
    )
    assert resp.status_code == 403


def test_webhook_accepts_good_secret_and_answers_ping(monkeypatch, tmp_path):
    client, main = _client_with_env(
        monkeypatch,
        TELEGRAM_BOT_TOKEN="123:fake",
        WEBHOOK_SECRET="s3cret",
        BASE_URL="",
        APPS_DIR=str(tmp_path),
    )
    fake = FakeApi()
    monkeypatch.setattr(main, "TelegramApi", lambda token: fake)
    resp = client.post(
        "/webhook",
        json={"message": {"chat": {"id": 1}, "text": "/ping"}},
        headers={"X-Telegram-Bot-Api-Secret-Token": "s3cret"},
    )
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
    # Background task must have run the /ping handler.
    assert fake.sent and fake.sent[0]["text"].startswith("pong")


def test_webhook_503_without_token(monkeypatch, tmp_path):
    client, main = _client_with_env(
        monkeypatch,
        TELEGRAM_BOT_TOKEN="",
        WEBHOOK_SECRET="s3cret",
        BASE_URL="",
        APPS_DIR=str(tmp_path),
    )
    resp = client.post(
        "/webhook",
        json={"message": {"chat": {"id": 1}, "text": "/ping"}},
        headers={"X-Telegram-Bot-Api-Secret-Token": "s3cret"},
    )
    assert resp.status_code == 503


def test_serve_missing_app_404(monkeypatch, tmp_path):
    client, main = _client_with_env(
        monkeypatch,
        TELEGRAM_BOT_TOKEN="",
        WEBHOOK_SECRET="",
        BASE_URL="",
        APPS_DIR=str(tmp_path),
    )
    assert client.get("/apps/deadbeef.html").status_code == 404
    assert client.get("/miniapp").status_code == 200
