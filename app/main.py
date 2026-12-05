"""Wareles — Telegram Mini App Maker bot. FastAPI server, webhook mode.

Endpoints:
  GET  /                  service landing (JSON)
  GET  /health            {"ok": true, ...} — also reports bot_configured
  GET  /miniapp           demo Telegram Mini App (Saaya story of the day)
  GET  /apps/<id>.html    a generated mini app
  POST /webhook           Telegram updates (secret_token header checked)

Configuration (environment variables only — never in code or files):
  TELEGRAM_BOT_TOKEN  BotFather token. If unset the server still runs but
                      the bot is unconfigured: /health reports
                      bot_configured=false and /webhook answers 503.
  WEBHOOK_SECRET      Secret Telegram sends as X-Telegram-Bot-Api-Secret-Token.
                      If unset, /webhook is disabled (404).
  BASE_URL            Public URL of this server, e.g.
                      https://telegram-bot.containers.snapdeploy.app
                      Used to build Mini App links. If unset, maker replies
                      carry the app id only.
  APPS_DIR            Where generated apps are saved (default: apps).
  PORT                Port uvicorn listens on (SnapDeploy injects it).
"""

from __future__ import annotations

import os
from pathlib import Path

import httpx
from fastapi import BackgroundTasks, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from . import commands
from .bot import TelegramApi, make_http_client

BASE_DIR = Path(__file__).resolve().parent
APPS_DIR = os.environ.get("APPS_DIR", str(BASE_DIR / "apps"))
BASE_URL = os.environ.get("BASE_URL", "").strip()
WEBHOOK_SECRET = os.environ.get("WEBHOOK_SECRET", "")
BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")

app = FastAPI(title="Wareles — Telegram Mini App Maker")


def _ctx() -> dict:
    return {
        "apps_dir": APPS_DIR,
        "base_url": BASE_URL,
        "http_client": make_http_client(130),
    }


def _api() -> TelegramApi | None:
    if not BOT_TOKEN:
        return None
    return TelegramApi(BOT_TOKEN)


@app.get("/")
async def index():
    return {
        "service": "wareles-telegram-bot",
        "description": "Telegram Mini App Maker bot (webhook mode)",
        "health": "/health",
        "demo_mini_app": "/miniapp",
        "bot_configured": bool(BOT_TOKEN),
    }


@app.get("/health")
async def health():
    apps = 0
    try:
        apps = len([p for p in Path(APPS_DIR).glob("*.html")])
    except OSError:
        pass
    return {
        "ok": True,
        "service": "wareles-telegram-bot",
        "bot_configured": bool(BOT_TOKEN),
        "apps_saved": apps,
    }


@app.get("/miniapp")
async def miniapp():
    return FileResponse(BASE_DIR / "miniapp_demo.html", media_type="text/html")


@app.get("/apps/{app_id}.html")
async def serve_app(app_id: str):
    if not app_id.isalnum() or len(app_id) > 16:
        raise HTTPException(status_code=404, detail="not found")
    path = Path(APPS_DIR) / f"{app_id}.html"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="app not found")
    return FileResponse(path, media_type="text/html")


@app.get("/debug-outbound")
async def debug_outbound():
    """Diagnostic: can this container reach api.telegram.org?

    Returns getMe (public bot username/id) on success, or the error.
    Temporary — remove once outbound is verified working.
    """
    if not BOT_TOKEN:
        return {"ok": False, "error": "bot token not configured"}
    try:
        api = TelegramApi(BOT_TOKEN)
        try:
            me = await api.get_me()
        finally:
            await api.close()
        return {"ok": True, "getMe": me.get("result", {})}
    except Exception as exc:  # noqa: BLE001 — diagnostic endpoint
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


@app.post("/webhook")
async def webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
):
    if not WEBHOOK_SECRET:
        raise HTTPException(status_code=404, detail="webhook not configured")
    if x_telegram_bot_api_secret_token != WEBHOOK_SECRET:
        raise HTTPException(status_code=403, detail="bad secret token")
    api = _api()
    if api is None:
        raise HTTPException(status_code=503, detail="bot token not configured")
    try:
        update = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="bad update")
    if not isinstance(update, dict):
        raise HTTPException(status_code=400, detail="bad update")
    ctx = _ctx()
    background_tasks.add_task(_process_update, update, api, ctx)
    return JSONResponse({"ok": True})


async def _process_update(update: dict, api: TelegramApi, ctx: dict) -> None:
    try:
        await commands.dispatch_update(update, api, ctx)
    except Exception:
        # Never let one bad update kill the worker; Telegram retries.
        pass
    finally:
        try:
            await ctx["http_client"].aclose()
        except Exception:
            pass
        try:
            await api.close()
        except Exception:
            pass
