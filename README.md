# Wareles — Telegram Mini App Maker Bot

Telegram bot jo idea se Mini App bana deta hai. User idea bhejta hai
(`/make <idea>` ya seedha message), bot FREE Pollinations text API se ek
single-file HTML Mini App banata hai aur "Mini App kholo" button ke saath
link bhejta hai.

## Kya karta hai

- `/start` — welcome (Hinglish)
- `/help` — commands + honest limits
- `/ping` — alive check (`pong`)
- `/make <idea>` — idea se Mini App banao
- Seedha message (bina command ke) = idea
- Demo Mini App: `/miniapp` — "Saaya — Aaj ki Kahani" (din ke hisaab se
  badalti kahani + "Bot ko bhejo" button)
- Bani hui apps: `/apps/<id>.html`

## Tech

- Python 3.12 + FastAPI, raw Telegram Bot API (httpx) — koi bhari framework
  nahi, 512 MB free container mein fast start.
- Webhook mode (polling nahi — free hosting sota hai, webhook jagata hai).
- Token sirf environment variable `TELEGRAM_BOT_TOKEN` se aata hai — kabhi
  code/repo mein nahi.
- Maker engine: FREE Pollinations text API (koi key nahi chahiye).
  Optional `POLLINATIONS_TOKEN` (enter.pollinations.ai se free) per-IP
  daily limit (~100 replies/day) ko hata deta hai.

## Honest limits

- Bani hui apps simple single-page web apps hoti hain, native apps nahi.
- Banane mein 1 minute tak lag sakta hai.
- Free AI limit (HTTP 402/429) par bot seedha bolega
  "Free AI limit — thoda ruk kar dobara try karo".
- Free hosting ka koi persistent disk nahi hai: bani hui apps container ke
  sone/restart par khatam ho sakti hain (max 50 rakhi jati hain).
- Free SnapDeploy 15 min idle ke baad sota hai — sone ke baad pehle message
  par ~1 minute wake-up lag sakta hai.

## Local run

```bash
cp .env.example .env   # token bharo — .env kabhi commit mat karo
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest tests/ -q
.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Health: `GET /health` → `{"ok": true, ...}`

## Deploy (SnapDeploy, free tier)

Repo: https://github.com/inderjaidka204-boop/telegram-bot

Dashboard: SnapDeploy → Containers → Deploy from GitHub → repo chuno →
env vars set karo (`TELEGRAM_BOT_TOKEN`, `WEBHOOK_SECRET`,
`BASE_URL=https://telegram-bot.containers.snapdeploy.app`) → Deploy.

Ya API se (API key `sd_pat_…` chahiye):

```bash
curl -X POST https://snapdeploy.dev/api/mobile/deploy \
  -H "X-API-Key: <sd_pat_...>" -H "Idempotency-Key: telegram-bot-v1" \
  -H "Content-Type: application/json" \
  -d '{"repo":"inderjaidka204-boop/telegram-bot","name":"telegram-bot","branch":"main","size":"small","env":{"TELEGRAM_BOT_TOKEN":"<bot-token>","WEBHOOK_SECRET":"<secret>","BASE_URL":"https://telegram-bot.containers.snapdeploy.app"}}'
```

Phir webhook set karo (details: TELEGRAM_BOT_SETUP.md).

## Project structure

```
app/
  main.py            FastAPI app: /health, /webhook, /miniapp, /apps/<id>.html
  bot.py             Telegram API client + HTTP client (proxy/CA handling)
  commands.py        /start /help /ping /make + update dispatcher
  maker.py           Pollinations generation + HTML extract + save
  miniapp_demo.html  Demo Mini App (Saaya story of the day)
tests/
  test_bot.py        14 unit tests, no real token, no network
scripts/
  verify_token.py    getMe check — token sirf stdin se (kabhi file mein nahi)
```

Full setup (Hinglish): TELEGRAM_BOT_SETUP.md
