# Telegram Bot Setup — Wareles (Mini App Maker)

Ye guide Inder ke liye hai — seedhe steps, Hinglish mein.

## Bot kya hai

**Wareles** — Telegram bot jo idea se Mini App bana deta hai. Tum idea
bhejo ("ek simple calculator"), bot ek chhoti web Mini App bana kar link
bhej dega, "Mini App kholo" button ke saath.

Bot ka username: **@Wareles_bot** (ban gaya hai)

## Step 1 — Bot banao (HO GAYA)

Telegram mein @BotFather kholo → `/newbot` bhejo → naam do → username
chuno (`@Wareles_bot`). BotFather ek token dega — **yeh token kabhi
chat mein mat likho, kisi ko mat bhejo**. Sirf Secure Vault wale form
mein daalo (neeche Step 2 dekho).

## Step 2 — Token surakshit tareeke se do

Token kabhi chat mein paste mat karo. Jisne deploy karna hai, use token
Secure Vault ke form se do — wahan se seedha server ki setting mein
jayega, kahin save nahi hoga.

## Step 3 — Server par deploy karo (SnapDeploy, free)

1. GitHub repo: https://github.com/inderjaidka204-boop/telegram-bot
2. SnapDeploy kholo → **Containers** → **Deploy from GitHub** → repo
   `inderjaidka204-boop/telegram-bot` chuno.
3. Environment variables set karo:
   - `TELEGRAM_BOT_TOKEN` = BotFather wala token
   - `WEBHOOK_SECRET` = koi bhi lambi random string (jaise 32 akshar) —
     jo yahan doge, wahi webhook set karte waqt use hogi
   - `BASE_URL` = `https://telegram-bot.containers.snapdeploy.app`
4. **Deploy** dabao. Pehla build 2-3 minute leta hai.
5. Deploy hote hi check karo — browser mein kholo:
   `https://telegram-bot.containers.snapdeploy.app/health`
   Isme `{"ok": true, ...}` aana chahiye.

Agar container ka naam `telegram-bot` pehle se liya hua ho, to SnapDeploy
alag naam dega — tab `BASE_URL` ko usi naam ke hisaab se badlo.

## Step 4 — Webhook set karo

Deploy ke baad Telegram ko batana hai ki messages kahan bhejne hain.
Ye command chalao (TOKEN aur SECRET apne wale daalo — ye command
kisi file mein save mat karo):

```bash
curl -X POST "https://api.telegram.org/bot<TOKEN>/setWebhook" \
  -d "url=https://telegram-bot.containers.snapdeploy.app/webhook" \
  -d "secret_token=<WEBHOOK_SECRET>"
```

Jawab mein `{"ok": true, ...}` aana chahiye.

Check karo:

```bash
curl "https://api.telegram.org/bot<TOKEN>/getWebhookInfo"
```

Isme `url` mein tumhara SnapDeploy URL dikhna chahiye aur
`last_error_message` nahi hona chahiye.

## Step 5 — Menu Button lagao (Demo Mini App)

Telegram mein @BotFather kholo:

1. `/mybots` → **@Wareles_bot** chuno
2. **Bot Settings** → **Menu Button** → **Configure Menu Button**
3. URL daalo: `https://telegram-bot.containers.snapdeploy.app/miniapp`
4. Button ka text: `Mini App kholo`

Ab bot ke neeche menu button se demo Mini App ("Saaya — Aaj ki Kahani")
khulegi.

## Step 6 — Test karo

Telegram mein **@Wareles_bot** kholo aur bhejo:

- `/start` — welcome aana chahiye
- `/ping` — jawab `pong` aana chahiye
- `ek simple calculator` — bot "Bana raha hoon..." bolega, phir Mini App
  ka link bhejega (1 minute tak lag sakta hai)

## Honest limits (pehle se bata raha hoon)

- **Free hosting sota hai:** SnapDeploy free container 15 minute idle ke
  baad so jata hai. Sone ke baad pehle message par ~1 minute lag sakta
  hai (wake-up). Ye free tier ki limit hai — fix ke liye paid Always-On
  host chahiye, woh tumhara faisla hoga, baad mein.
- **Free AI limit:** Mini App banane wala AI free hai — ek IP se din mein
  ~100 replies. Limit khatam ho to bot seedha bolega "Free AI limit —
  thoda ruk kar dobara try karo". Optional: enter.pollinations.ai se free
  token lekar `POLLINATIONS_TOKEN` env var mein daal do, limit hat jayegi.
- **Bani hui apps hamesha nahi rehti:** Free hosting mein disk save nahi
  hoti — container ke sone/restart par purani bani apps khatam ho sakti
  hain. Zaroori app ka link turant khol kar dekh lo.
- **Ye simple web apps banata hai:** Single-page web Mini Apps — bade
  native apps ya Play Store wale apps nahi.

## Agar kuch gadbad ho

- `/health` nahi khul raha → SnapDeploy mein container **Stopped** to
  nahi hai? **Wake/Start** dabao, 1 minute ruko.
- Bot jawab nahi de raha → pehle `getWebhookInfo` check karo (Step 4) —
  `last_error_message` mein wajah likhi hogi.
- "Free AI limit" aa raha hai → raat 12 baje (UTC) limit reset hoti hai,
  ya `POLLINATIONS_TOKEN` daalo.
