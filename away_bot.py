"""
Telegram Auto-Away (Premium nahi chahiye) - sab kuch bot ke andar se

Env variables (hosting panel me): API_ID, API_HASH, BOT_TOKEN, OWNER_ID

Bot commands (sirf owner):
  /login        -> bot me hi apna account login karo (phone -> code -> 2FA)
  /on  /off     -> away chalu / band
  /status       -> sab kuch dekho
  /clearphoto   -> photo hata do
  /session      -> session string (backup)
  /debug        -> DM aane pe bot batayega kya hua
  Photo + caption bhejo -> photo + text set
  Sirf text bhejo       -> text update
"""
import json
import os
import re
import time

from telethon import TelegramClient, events
from telethon.errors import SessionPasswordNeededError
from telethon.sessions import StringSession

API_ID = int(os.environ["API_ID"])
API_HASH = os.environ["API_HASH"]
BOT_TOKEN = os.environ["BOT_TOKEN"]
OWNER_ID = int(os.environ["OWNER_ID"])

COOLDOWN_SECONDS = 0  # 0 = har msg pe reply
STATE_FILE = "state.json"
PHOTO_FILE = "away_photo.jpg"
DEFAULT_TEXT = "Hey! Main abhi offline hoon, thodi der me reply karunga."


def load():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    return {"on": False, "text": DEFAULT_TEXT, "has_photo": False, "replied": {}, "session": ""}


def save():
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False)


state = load()
saved_session = os.environ.get("SESSION_STRING") or state.get("session", "")

user = TelegramClient(StringSession(saved_session), API_ID, API_HASH)
bot = TelegramClient(StringSession(), API_ID, API_HASH)

login = {"step": None, "phone": None, "hash": None}


# ---------------- Debug: galat OWNER_ID pakadne ke liye ----------------
@bot.on(events.NewMessage(incoming=True, func=lambda e: e.is_private and e.sender_id != OWNER_ID))
async def not_owner(event):
    await event.reply(
        f"Tumhari id: {event.sender_id}\n"
        f"OWNER_ID abhi: {OWNER_ID}\n"
        "Dono alag hain to hosting me OWNER_ID ki value upar wali id se badlo aur redeploy karo."
    )


# ---------------- Control bot ----------------
@bot.on(events.NewMessage(incoming=True, from_users=OWNER_ID, func=lambda e: e.is_private))
async def control(event):
    txt = (event.raw_text or "").strip()

    # ---- login flow ----
    if login["step"] and not txt.startswith("/"):
        try:
            if login["step"] == "phone":
                login["phone"] = txt.replace(" ", "")
                r = await user.send_code_request(login["phone"])
                login["hash"] = r.phone_code_hash
                login["step"] = "code"
                await event.reply(
                    "Telegram app me code aaya hoga.\n"
                    "Code SPACE ke saath bhejo, jaise: 1 2 3 4 5\n"
                    "(seedha bhejoge to Telegram code block kar deta hai)"
                )
            elif login["step"] == "code":
                code = re.sub(r"\D", "", txt)
                await event.delete()
                try:
                    await user.sign_in(login["phone"], code, phone_code_hash=login["hash"])
                except SessionPasswordNeededError:
                    login["step"] = "password"
                    await bot.send_message(OWNER_ID, "2-step password bhejo (msg delete ho jayega).")
                    return
                await finish_login()
            elif login["step"] == "password":
                await event.delete()
                await user.sign_in(password=txt)
                await finish_login()
        except Exception as e:
            login["step"] = None
            await bot.send_message(OWNER_ID, f"Login fail: {e}\n/login se dobara try karo.")
        return

    if txt == "/start":
        await event.reply(
            "Commands: /login /on /off /status /clearphoto /session /debug\n"
            "Photo+caption bhejo to away message set ho jayega."
        )
    elif txt == "/login":
        if await user.is_user_authorized():
            await event.reply("Pehle se login hai ✅")
            return
        login["step"] = "phone"
        await event.reply("Apna phone number bhejo country code ke saath, jaise +919876543210")
    elif txt == "/on":
        if not await user.is_user_authorized():
            await event.reply("Pehle /login karo.")
            return
        state["on"] = True
        save()
        await event.reply("Away ON ✅")
    elif txt == "/off":
        state["on"] = False
        state["replied"] = {}
        save()
        await event.reply("Away OFF ❌")
    elif txt == "/clearphoto":
        state["has_photo"] = False
        save()
        await event.reply("Photo hata di.")
    elif txt == "/debug":
        state["debug"] = not state.get("debug", False)
        save()
        await event.reply(f"Debug {'ON' if state['debug'] else 'OFF'}. Ab DM aane pe main bataunga kya hua.")
    elif txt == "/session":
        s = state.get("session") or "Abhi login nahi hai."
        await event.reply(f"{s}\n\n(Kisi ko mat dena)")
    elif txt == "/status":
        auth = await user.is_user_authorized()
        await event.reply(
            f"Login: {'haan' if auth else 'nahi'}\n"
            f"Away: {'ON' if state['on'] else 'OFF'}\n"
            f"Photo: {'haan' if state['has_photo'] else 'nahi'}\n"
            f"Text: {state['text']}"
        )
    elif event.photo:
        await event.download_media(file=PHOTO_FILE)
        state["has_photo"] = True
        if txt:
            state["text"] = txt
        save()
        await event.reply("Photo + text save ✅")
    elif txt and not txt.startswith("/"):
        state["text"] = txt
        save()
        await event.reply("Text update ✅")


async def finish_login():
    login["step"] = None
    state["session"] = user.session.save()
    save()
    await bot.send_message(OWNER_ID, "Login ho gaya ✅\nAb photo/text bhejo aur /on karo.")


# ---------------- Auto reply (tumhare account se) ----------------
@user.on(events.NewMessage(incoming=True, func=lambda e: e.is_private))
async def auto_reply(event):
    async def dbg(msg):
        print("DBG:", msg)
        if state.get("debug"):
            try:
                await bot.send_message(OWNER_ID, "🔍 " + msg)
            except Exception:
                pass

    try:
        await dbg(f"DM aaya (id {event.sender_id}), away={'ON' if state['on'] else 'OFF'}")
        if not state["on"]:
            await dbg("Skip: away OFF hai, /on karo")
            return
        sender = await event.get_sender()
        if sender is None:
            await dbg("Skip: sender nahi mila")
            return
        if getattr(sender, "bot", False):
            await dbg("Skip: sender bot hai")
            return
        if sender.id == OWNER_ID:
            await dbg("Skip: ye tumhari apni id hai, dusre account se msg karo")
            return

        now = time.time()
        if now - state["replied"].get(str(sender.id), 0) < COOLDOWN_SECONDS:
            await dbg("Skip: cooldown")
            return
        state["replied"][str(sender.id)] = now
        save()

        if state["has_photo"] and os.path.exists(PHOTO_FILE):
            await user.send_file(event.chat_id, PHOTO_FILE, caption=state["text"])
        else:
            await user.send_message(event.chat_id, state["text"])
        await dbg("Reply bhej diya ✅")
    except Exception as e:
        await dbg(f"ERROR: {e}")


async def main():
    await bot.start(bot_token=BOT_TOKEN)
    await user.connect()
    try:
        if await user.is_user_authorized():
            await bot.send_message(OWNER_ID, "Bot chalu ✅ (login already hai)")
        else:
            await bot.send_message(OWNER_ID, "Bot chalu ✅ Pehle /login karo.")
    except Exception as e:
        print("Startup msg nahi gaya (pehle bot ko /start bhejo):", e)
    print("Bot running...")
    await bot.run_until_disconnected()


if __name__ == "__main__":
    bot.loop.run_until_complete(main())
