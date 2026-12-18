"""
تست واقعی مسیر فوروارد با اکانت دوم. به گروه‌ها پیامی نمی‌فرستد؛
فقط یک فوروارد به Saved Messages همان اکانت انجام می‌دهد.
اجرا: /root/bot/files/venv/bin/python3 forward_test.py
"""
import asyncio
import glob
import json
import logging
import os
import re
import subprocess
import sys
import time
import traceback

os.chdir("/root/bot/files")
sys.path.insert(0, "/root/bot/files")
logging.basicConfig(level=logging.WARNING, format="%(message)s")


def sh(cmd):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout.strip()


def step(name, ok, detail=""):
    print(("✅ " if ok else "❌ ") + name + (f"  {detail}" if detail else ""))
    return ok


# ───── ۱. آیا سرویس کد جدید را اجرا می‌کند؟ ─────
started = sh("systemctl show v2raybot -p ActiveEnterTimestamp --value")
start_ts = int(sh(f"date -d '{started}' +%s") or 0)
newest = max(glob.glob("*.py"), key=os.path.getmtime)
print(f"شروع سرویس: {started}")
print(f"جدیدترین فایل کد: {newest} ({time.strftime('%Y-%m-%d %H:%M', time.gmtime(os.path.getmtime(newest)))} UTC)")
stale = os.path.getmtime(newest) > start_ts
step("سرویس بعد از آخرین تغییر کد ری‌استارت شده", not stale,
     "← ری‌استارت لازم است: systemctl restart v2raybot" if stale else "")

# ───── ۲. لاگ اخیر بدون نویز ─────
print("\n── لاگ ۲۰ دقیقه اخیر ──")
noise = "Got difference|سابسکریپشن|کانفیگ جدید|Starting direct|Connect|Disconnect"
print(sh(f"journalctl -u v2raybot --since '20 min ago' --no-pager -o cat | grep -vE '{noise}' | tail -25") or "(خالی)")

# ───── ۳. تست زنده (سرویس موقتاً متوقف می‌شود) ─────
sh("systemctl stop v2raybot")
try:
    import config as C
    import extras
    import forwarder
    import proxy_relay
    from telethon.tl import functions
    from telethon.tl.types import InputPeerSelf

    async def run():
        print("\n── تست زنده ──")
        t = time.time()
        client = await forwarder.get_client()
        if not step("اتصال و ورود اکانت دوم", client is not None, f"{time.time() - t:.1f}s"):
            return
        me = await client.get_me()
        step("هویت اکانت", True, me.username or str(me.id))

        post = None
        try:
            post = json.load(open("proxy_outbox.json"))
        except Exception:
            pass
        step("پست پروکسی ثبت‌شده", bool(post), f"id={post['id']} کانال={post['channel']}" if post else "")
        if post:
            try:
                src = await asyncio.wait_for(extras.resolve(client, post["channel"]), 45)
                await asyncio.wait_for(client(functions.messages.ForwardMessagesRequest(
                    from_peer=src, id=[post["id"]], random_id=[int.from_bytes(os.urandom(8), "big", signed=True)],
                    to_peer=InputPeerSelf())), 45)
                step("فوروارد واقعی پست پروکسی به Saved Messages", True)
            except Exception as e:
                step("فوروارد واقعی پست پروکسی به Saved Messages", False, f"{type(e).__name__}: {e}")

        for item in proxy_relay.TARGETS:
            try:
                await asyncio.wait_for(extras.resolve(client, item["chat"]), 45)
                step(f"یافتن گروه {item['chat']}", True)
            except Exception as e:
                step(f"یافتن گروه {item['chat']}", False, f"{type(e).__name__}")
            await asyncio.sleep(1)
        await client.disconnect()

    asyncio.run(run())
except Exception:
    traceback.print_exc()
finally:
    sh("systemctl start v2raybot")
    print("\nسرویس دوباره روشن شد")

