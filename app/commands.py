"""Command handlers. Adding a new command = one function + @command("name").

Every handler gets (message, api, ctx, arg):
  message: the raw Telegram message dict
  api:     TelegramApi (send_message etc.)
  ctx:     dict of shared objects (config, apps dir, http client, ...)
  arg:     text after the command, "" if none
"""

from __future__ import annotations

from . import maker, universe

COMMANDS: dict[str, object] = {}


def command(name: str):
    def deco(fn):
        COMMANDS[name] = fn
        return fn

    return deco


START_TEXT = (
    "Namaste! \U0001f44b Main **Wareles** hoon — Mini App Maker bot.\n\n"
    "Mujhe koi bhi idea bhejo, main uski ek chhoti web Mini App bana doonga.\n"
    "Jaise: `ek simple calculator`, `mujhe ek to-do list app chahiye`, "
    "`cricket score counter`.\n\n"
    "Commands:\n"
    "/make <idea> — idea se Mini App banao\n"
    "/help — saare commands aur limits\n"
    "/ping — bot zinda hai ya nahi, check karo\n\n"
    "Universe — Telegram ki duniya dhoondo:\n"
    "/search <word> — bot/channel dhoondo (jaise /search music)\n"
    "/bots — best bots, category-wise\n"
    "/channels — best channels\n"
    "/new — aaj ke naye bots (storebot.me se, live)\n\n"
    "Seedha idea likh kar bhej do — command likhne ki zaroorat nahi. "
    "Bas ek baat: ye simple single-page web apps banata hai, bade native "
    "apps nahi."
)

HELP_TEXT = (
    "Commands:\n"
    "/start — welcome aur intro\n"
    "/make <idea> — idea se Mini App banao (jaise: /make ek tip calculator)\n"
    "/help — ye list\n"
    "/ping — bot alive check\n\n"
    "Universe — Telegram ki duniya dhoondo:\n"
    "/search <word> — catalog mein bot/channel dhoondo (jaise /search music)\n"
    "/bots — categories ke best bots\n"
    "/channels — best channels\n"
    "/new — storebot.me se aaj ke naye bots (live)\n\n"
    "Bina command ke bhi idea bhej sakte ho — jo bhi message bhejoge, "
    "use idea maan kar Mini App ban jayegi.\n\n"
    "Honest limits:\n"
    "- Bani hui apps simple single-page web apps hoti hain, native apps nahi.\n"
    "- Banane mein 1 minute tak lag sakta hai.\n"
    "- Free AI kabhi-kabhi limit par aa jata hai (402/429) — tab bot seedha "
    "bolega 'Free AI limit — thoda ruk kar dobara try karo', banne ka natak "
    "nahi karega.\n"
    "- Bani hui apps is server par tab tak rehti hain jab tak server chalta "
    "hai; free hosting sone/restart par purani apps khatam ho sakti hain.\n"
    "- Universe catalog mein chune hue mashhoor bots/channels hain; /new "
    "storebot.me se live laata hai — agar site na khule to bot seedha "
    "bata dega, list banane ka natak nahi karega."
)


@command("start")
async def cmd_start(message, api, ctx, arg):
    await api.send_message(message["chat"]["id"], START_TEXT)


@command("help")
async def cmd_help(message, api, ctx, arg):
    await api.send_message(message["chat"]["id"], HELP_TEXT)


@command("ping")
async def cmd_ping(message, api, ctx, arg):
    await api.send_message(message["chat"]["id"], "pong \U0001f3d3")


@command("make")
async def cmd_make(message, api, ctx, arg):
    chat_id = message["chat"]["id"]
    idea = (arg or "").strip()
    if not idea:
        await api.send_message(
            chat_id,
            "Idea to likho! Jaise: /make ek simple calculator\n"
            "Ya seedha idea likh kar bhej do, bina /make ke.",
        )
        return
    await maker.handle_idea(chat_id, idea, api, ctx)


@command("search")
async def cmd_search(message, api, ctx, arg):
    chat_id = message["chat"]["id"]
    query = (arg or "").strip()
    if not query:
        await api.send_message(
            chat_id,
            "Kya dhoondu? Jaise: /search music\nYa /search game, /search news likho.",
        )
        return
    entries = universe.search_catalog(universe.load_catalog(), query, limit=8)
    if not entries:
        await api.send_message(
            chat_id,
            f"'{query}' ke liye kuch nahi mila.\n"
            "Doosra word try karo — jaise /search music, /search game, "
            "/search news. Ya /bots se categories dekho.",
        )
        return
    lines = [f"'{query}' — {len(entries)} mile:\n"] + [
        universe.format_entry(e) for e in entries
    ]
    await api.send_message(chat_id, "\n\n".join(lines))


@command("bots")
async def cmd_bots(message, api, ctx, arg):
    chat_id = message["chat"]["id"]
    entries = [e for e in universe.load_catalog() if e["kind"] == "bot"]
    if not entries:
        await api.send_message(
            chat_id,
            "Catalog abhi khaali hai — thodi der baad /bots dobara try karo.",
        )
        return
    await api.send_message(
        chat_id,
        universe.format_by_category(entries, per_category=2, header="Bots — category-wise:"),
    )


@command("channels")
async def cmd_channels(message, api, ctx, arg):
    chat_id = message["chat"]["id"]
    entries = [e for e in universe.load_catalog() if e["kind"] == "channel"]
    if not entries:
        await api.send_message(
            chat_id,
            "Catalog abhi khaali hai — thodi der baad /channels dobara try karo.",
        )
        return
    await api.send_message(
        chat_id,
        universe.format_by_category(
            entries, per_category=3, header="Channels — category-wise:"
        ),
    )


@command("new")
async def cmd_new(message, api, ctx, arg):
    chat_id = message["chat"]["id"]
    await api.send_message(chat_id, "Naye bots dhoond raha hoon... ⏳\n(storebot.me se)")
    entries = await universe.fetch_new_bots(ctx.get("http_client"))
    if not entries:
        await api.send_message(
            chat_id,
            "Storebot.me abhi nahi khula — naye bots nahi mile.\n"
            "Thodi der baad /new dobara try karo.",
        )
        return
    lines = ["Naye bots (storebot.me — Recently Added):\n"] + [
        universe.format_entry(e) for e in entries
    ]
    await api.send_message(chat_id, "\n\n".join(lines))


async def dispatch_update(update: dict, api, ctx) -> None:
    """Route one Telegram update to a command or to the idea maker."""
    message = update.get("message") or {}
    text = (message.get("text") or "").strip()
    chat = message.get("chat") or {}
    chat_id = chat.get("id")
    if not chat_id or not text:
        return
    if text.startswith("/"):
        parts = text.split(None, 1)
        name = parts[0][1:].split("@")[0]
        arg = parts[1] if len(parts) > 1 else ""
        fn = COMMANDS.get(name)
        if fn is not None:
            await fn(message, api, ctx, arg)
        else:
            await api.send_message(
                chat_id, "Ye command nahi jaanta. /help likho — saare commands mil jayenge."
            )
        return
    # Plain text = a mini-app idea.
    await maker.handle_idea(chat_id, text, api, ctx)
