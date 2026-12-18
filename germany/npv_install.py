"""اجرا روی آلمان: /root/bot/files/venv/bin/python3 npv_install.py"""
import shutil
import subprocess
from pathlib import Path

BOT = Path("/root/bot/files")

NPV = '''"""بخش NPV پنل: آماده‌سازی لینک‌ها و انتشار فایل خروجی اپ"""
import html
import json
import os
import time

import aiohttp

import config as C
import core

ADMIN = int(getattr(C, "ADMIN_ID", 5737414011))
COUNT = int(getattr(C, "NPV_COUNT", 20))
NAME = "@BaleNet | پرسرعت و رایگان"
USER_MESSAGE = """⚡️هرشب ۵٠٠ گیگ رایگان تو چنل⚡️

کانفیگ پرسرعت و بی نهایت و رایگان

🔋حتی در نت ملی🔋

❗️جوین شو تا قطع نشی❗️
📲 @BaleNet | کانال رسمی
🤖 @BaleNet_Robot | دریافت تست از ربات"""
CAPTION = (
    "🔋100GB🔋\\n\\n⚡️فعال⚡️\\nتست پنل پرسرعت ⚡️⚡️⚡️\\n\\n"
    '<a href="https://t.me/BaleNet">BaleNet | کانال کانفیگ ، پروکسی و فیلترشکن رایگان</a>\\n\\n'
    '<a href="https://t.me/BaleNet_Robot">BaleNet_Robot | تست رایگان و خرید سرویس اختصاصی</a>'
)


def api(token, method):
    return f"https://api.telegram.org/bot{token}/{method}"


async def say(s, text):
    await s.post(api(C.PANEL_BOT_TOKEN, "sendMessage"),
                 json={"chat_id": ADMIN, "text": text, "parse_mode": "HTML"})


async def send_file(s, token, chat, data, filename, caption=""):
    form = aiohttp.FormData()
    form.add_field("chat_id", str(chat))
    form.add_field("caption", caption)
    form.add_field("parse_mode", "HTML")
    form.add_field("document", data, filename=filename)
    async with s.post(api(token, "sendDocument"), data=form) as r:
        reply = await r.json()
    if not reply.get("ok"):
        raise RuntimeError(reply.get("description"))
    return reply["result"]["message_id"]


async def prepare(s):
    try:
        with open("good.json", encoding="utf-8") as f:
            links = json.load(f)["links"][:COUNT]
    except Exception:
        links = []
    if not links:
        await say(s, "هنوز کانفیگ سالمی ثبت نشده؛ بعد از یک دور تست دوباره امتحان کنید.")
        return
    named = [core.rename(x, f"@BaleNet | {i}") for i, x in enumerate(links, 1)]
    await send_file(s, C.PANEL_BOT_TOKEN, ADMIN, "\\n".join(named).encode(), "links.txt",
                    f"{len(named)} کانفیگ سالم")
    await say(s, "۱. همه متن فایل را کپی و در NPV Tunnel وارد کنید (Import from clipboard)\\n"
                 "۲. خروجی <code>.npvs</code> بگیرید: <b>Lock it</b> و <b>Anyone with the app</b>\\n"
                 f"۳. نام فایل:\\n<code>{html.escape(NAME)}</code>\\n"
                 f"۴. Message for users:\\n<pre>{html.escape(USER_MESSAGE)}</pre>\\n"
                 "۵. فایل را همین‌جا بفرستید تا منتشر شود.")


async def publish(s, document):
    if not document.get("file_name", "").lower().endswith(".npvs"):
        await say(s, "فقط فایل <code>.npvs</code> بفرستید.")
        return
    try:
        async with s.get(api(C.PANEL_BOT_TOKEN, "getFile"),
                         params={"file_id": document["file_id"]}) as r:
            path = (await r.json())["result"]["file_path"]
        async with s.get(f"https://api.telegram.org/file/bot{C.PANEL_BOT_TOKEN}/{path}") as r:
            r.raise_for_status()
            data = await r.read()
        message_id = await send_file(s, C.BOT_TOKEN, C.TARGET_CHANNEL, data, NAME + ".npvs", CAPTION)
    except Exception as e:
        await say(s, f"انتشار ناموفق: {type(e).__name__}")
        return
    with open("npv_outbox.json.tmp", "w") as f:
        json.dump({"id": message_id, "channel": C.TARGET_CHANNEL, "time": time.time()}, f)
    os.replace("npv_outbox.json.tmp", "npv_outbox.json")
    await say(s, "✅ در کانال منتشر شد؛ فوروارد گروه‌ها تا چند دقیقه دیگر انجام می‌شود.")
'''

RELAY = '''"""فوروارد فایل NPV به گروه‌های آزاد با اکانت دوم"""
import asyncio
import logging
import os
import time

from telethon import errors
from telethon.tl import functions

import extras
import forwarder
import proxy_poster as pp
import proxy_relay as pr

log = logging.getLogger("bot")
# همان گروه‌های آزاد؛ در گروه تاپیک‌دار، تاپیک کانفیگ
TARGETS = [{**t, "topic": 108538} if t.get("topic") == 108613 else t for t in pr.TARGETS]


async def send(client, post, done):
    for item in TARGETS:
        ref = item["chat"]
        name = str(ref).lower()
        async with pr.lock:
            if pr.paused():
                return
            if name in done or name in extras.guard["blocked"]:
                continue
            if name in extras.FAST and not pr.is_due(name):
                continue  # دقیقه‌های بعد دوباره
            try:
                await client(functions.messages.ForwardMessagesRequest(
                    from_peer=await pr.peer(client, post["channel"]),
                    id=[post["id"]],
                    random_id=[int.from_bytes(os.urandom(8), "big", signed=True)],
                    to_peer=await pr.peer(client, ref),
                    top_msg_id=item.get("topic"),
                    drop_author=item.get("hide") or None,
                ))
                if name in extras.FAST:
                    extras.guard["last"][name] = time.time()
                    extras._save("guard.json", extras.guard)
                log.info("فایل NPV فرستاده شد به %s ✅", ref)
            except errors.SlowModeWaitError:
                continue
            except errors.FloodWaitError as e:
                await extras._pause(e.seconds + 3600, f"FloodWait {e.seconds}s")
                return
            except (errors.PeerFloodError, errors.UserBannedInChannelError) as e:
                await extras._pause(86400, f"محدودیت اکانت ({type(e).__name__})")
                return
            except Exception as e:
                log.info("ارسال NPV به %s ناموفق: %s", ref, type(e).__name__)
            done.append(name)
            await asyncio.sleep(extras.GROUP_PAUSE)


async def run():
    while True:
        try:
            post = pp.load("npv_outbox.json", None)
            if post and time.time() - post["time"] < 6 * 3600 and forwarder.allowed():
                state = pp.load("npv_relay.json", {})
                if state.get("sent") != post["id"]:
                    state = {"sent": post["id"], "done": []}
                client = await forwarder.get_client()
                if client:
                    await send(client, post, state["done"])
                    pp.save("npv_relay.json", state)
        except Exception as e:
            log.warning("خطا در npv_relay: %s", e)
        await asyncio.sleep(60)
'''

files = {n: (BOT / n).read_text(encoding="utf-8") for n in ("panel.py", "main.py")}
if "import npv" in files["panel.py"]:
    raise SystemExit("قبلاً نصب شده")


def sub(name, old, new):
    if files[name].count(old) != 1:
        raise SystemExit(f"{name}: پیدا نشد، چیزی تغییر نکرد:\n{old}")
    files[name] = files[name].replace(old, new)


sub("panel.py", "import control\n", "import control\nimport npv\n")
sub("panel.py", '        [b("📜 لاگ", "log"),',
    '        [b("📦 ساخت فایل NPV", "npv", "primary")],\n        [b("📜 لاگ", "log"),')
sub("panel.py", "    if query:\n        (text, keys), note",
    '''    if query and query["data"] == "npv":
        await call(s, "answerCallbackQuery", callback_query_id=query["id"])
        await npv.prepare(s)
        return
    if message and message.get("document") and message["chat"]["id"] == ADMIN:
        await npv.publish(s, message["document"])
        return
    if query:
        (text, keys), note''')
sub("main.py", "import control\n", "import control\nimport npv_relay\n")
sub("main.py", "    relay_task = asyncio.create_task(\n",
    "    npv_task = asyncio.create_task(npv_relay.run())\n    relay_task = asyncio.create_task(\n")

files["npv.py"], files["npv_relay.py"] = NPV, RELAY
for name, text in files.items():
    compile(text, name, "exec")
for name, text in files.items():
    if (BOT / name).exists():
        shutil.copy2(BOT / name, BOT / f"{name}.npv")
    (BOT / name).write_text(text, encoding="utf-8")
for service in ("v2raybot", "balenet-panel"):
    subprocess.run(["systemctl", "restart", service], check=True)
print("نصب شد ✅")
