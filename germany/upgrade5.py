import shutil
from pathlib import Path

BOT = Path("/root/bot/files")
REPO = Path("/root/BaleNet_Telegram_bot/germany")

FORWARDER = '''"""همه ارسال‌های گروهی با اکانت دوم (forwarder.session). هرگز به اکانت اصلی برنمی‌گردد."""
import logging
import os

from telethon import TelegramClient

import config as C
import extras
import proxy_relay

log = logging.getLogger("bot")
_client = None


def make_client():
    proxy = None
    if getattr(C, "TELEGRAM_PROXY", None):
        from urllib.parse import unquote, urlsplit
        u = urlsplit(C.TELEGRAM_PROXY)
        proxy = {"proxy_type": u.scheme, "addr": u.hostname, "port": u.port, "rdns": True,
                 "username": unquote(u.username) if u.username else None,
                 "password": unquote(u.password) if u.password else None}
    return TelegramClient("forwarder", C.API_ID, C.API_HASH, proxy=proxy)


async def get_client():
    global _client
    if _client is None:
        if not os.path.exists("forwarder.session"):
            log.info("اکانت فوروارد هنوز وارد نشده؛ ارسال گروهی انجام نشد")
            return None
        client = make_client()
        await client.connect()
        if not await client.is_user_authorized():
            await client.disconnect()
            log.warning("session اکانت فوروارد معتبر نیست")
            return None
        await client.get_dialogs()
        _client = client
    return _client


_dispatch = extras.safe_dispatch
_forward_post = proxy_relay.forward_post


async def safe_dispatch(_main_client, *args):
    client = await get_client()
    if client:
        await _dispatch(client, *args)


async def forward_post(_main_client, post, done):
    client = await get_client()
    if client:
        await _forward_post(client, post, done)


extras.safe_dispatch = safe_dispatch
proxy_relay.forward_post = forward_post
'''

LOGIN = '''"""یک بار اجرا: ورود اکانت دوم و بررسی عضویت در گروه‌ها"""
import asyncio

import extras
import forwarder
import main
import proxy_relay


async def run():
    client = forwarder.make_client()
    await client.start()  # شماره، کد و در صورت وجود رمز دومرحله‌ای
    await client.get_dialogs()
    refs = [x["chat"] for x in main.FORWARD_TARGETS + main.MONO_TARGETS
            if str(x["chat"]).lower() in extras.ALLOWED]
    refs += [x["chat"] for x in proxy_relay.TARGETS]
    for ref in dict.fromkeys(refs):
        try:
            await client.get_permissions(ref, "me")
            print("✅", ref)
        except Exception as e:
            print("❌", ref, type(e).__name__)
        await asyncio.sleep(3)
    await client.disconnect()
    # توقف مربوط به اکانت قبلی بود؛ زمان‌بندی گروه‌ها حفظ می‌شود
    extras.guard["pause_until"] = 0
    extras._save("guard.json", extras.guard)


asyncio.run(run())
'''

NET = '''def net_of(p):
    """محدوده: دو بخش اول IP، یا دامنه اصلی"""
    parts = p["server"].lower().split(".")
    if len(parts) == 4 and all(x.isdigit() for x in parts):
        return ".".join(parts[:2])
    return ".".join(parts[-2:])


def select(results, history):
'''


def patch(path, changes):
    s = path.read_text(encoding="utf-8")
    for old, new in changes:
        if s.count(old) != 1:
            raise SystemExit(f"پیدا نشد در {path}: {old.strip()}")
        s = s.replace(old, new)
    compile(s, str(path), "exec")
    return s


results = {}
for folder in (BOT, REPO):
    poster = folder / "proxy_poster.py"
    if "def net_of" not in poster.read_text(encoding="utf-8"):
        results[poster] = patch(poster, (
            ("def select(results, history):\n", NET),
            ("per_server.get(name, 0) >= 2:\n",
             "per_server.get(name, 0) >= 2 or sum(net_of(c) == net_of(r) for c in chosen) >= 3:\n"),
        ))
main_py = BOT / "main.py"
if "import forwarder" not in main_py.read_text(encoding="utf-8"):
    results[main_py] = patch(main_py, (("import proxy_relay\n", "import proxy_relay\nimport forwarder\n"),))
compile(FORWARDER, "forwarder.py", "exec")
compile(LOGIN, "login_forwarder.py", "exec")

(BOT / "forwarder.py").write_text(FORWARDER, encoding="utf-8")
(BOT / "login_forwarder.py").write_text(LOGIN, encoding="utf-8")
for path, text in results.items():
    shutil.copy2(path, f"{path}.bak8")
    path.write_text(text, encoding="utf-8")
print("OK")
