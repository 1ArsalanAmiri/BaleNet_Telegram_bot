"""
داخل ربات اصلی اجرا می‌شود (همان session):
  1) فوروارد کامل پست پروکسی به گروه‌های فوروارد (هرگز کپی یا ارسال بدون نام)
  2) خواندن منابعی که پیش‌نمایش وب ندارند
"""
import asyncio
import logging
import os
import time

from telethon import errors
from telethon.tl.types import MessageEntityTextUrl

import config as C
import extras
import proxy_poster as pp

log = logging.getLogger("bot")

COOLDOWN = float(getattr(C, "PROXY_GROUP_COOLDOWN_HOURS", 8)) * 3600
lock = asyncio.Lock()  # ارسال کانفیگ و پروکسی هم‌زمان نشوند

_original_dispatch = extras.safe_dispatch


async def _locked_dispatch(*args):
    async with lock:
        await _original_dispatch(*args)


extras.safe_dispatch = _locked_dispatch


def paused():
    return time.time() < extras.guard["pause_until"]


async def forward_post(client, post, targets, forward_one):
    async with lock:
        if paused():
            log.info("فوروارد پروکسی انجام نشد (محافظ اکانت)")
            return
        src = await client.get_input_entity(post["channel"])
        message = await client.get_messages(src, ids=post["id"])
        if not message:
            return
        for item in targets:
            ref, topic = item["chat"], item.get("topic_id")
            name, mark = str(ref).lower(), "proxy:" + str(ref).lower()
            if paused():
                return
            if name not in extras.ALLOWED or name in extras.guard["blocked"]:
                continue
            if time.time() - extras.guard["last"].get(mark, 0) < COOLDOWN:
                continue
            try:
                dst = await client.get_input_entity(ref)
                await forward_one(client, src, dst, [message], topic)
                extras.guard["last"][mark] = time.time()
                extras._save("guard.json", extras.guard)
                log.info("پست پروکسی فوروارد شد به %s ✅", ref)
            except errors.SlowModeWaitError:
                continue
            except errors.FloodWaitError as e:
                await extras._pause(e.seconds + 3600, f"FloodWait {e.seconds}s")
                return
            except (errors.PeerFloodError, errors.UserBannedInChannelError) as e:
                await extras._pause(86400, f"محدودیت اکانت ({type(e).__name__})")
                return
            except Exception as e:  # مثلاً گروهی که فوروارد را بسته: فقط رد می‌شود
                log.info("فوروارد پروکسی به %s ناموفق: %s", ref, type(e).__name__)
            await asyncio.sleep(extras.GROUP_PAUSE)


async def read_sources(client):
    found = {}
    for name in pp.load("proxy_nopreview.json", []):
        try:
            entity = await client.get_input_entity(name)
            async for m in client.iter_messages(entity, limit=60):
                text = [m.raw_text or ""]
                text += [e.url for e in (m.entities or []) if isinstance(e, MessageEntityTextUrl)]
                text += [b.url for row in (m.buttons or []) for b in row if getattr(b, "url", None)]
                for p in pp.parse_links("\n".join(text)):
                    p["time"] = m.date.timestamp()
                    found[pp.key_of(p)] = p
        except errors.FloodWaitError as e:
            log.info("FloodWait هنگام خواندن منابع (%ss)", e.seconds)
            break
        except Exception as e:
            log.info("منبع پروکسی %s خوانده نشد: %s", name, type(e).__name__)
        await asyncio.sleep(3)
    pp.save("proxy_inbox.json", list(found.values()))
    log.info("%d پروکسی از منابع بدون پیش‌نمایش خوانده شد", len(found))


async def run(client, channel, targets, forward_one):
    state = pp.load("proxy_relay.json", {"sent": 0})
    last_read = 0.0
    while True:
        try:
            if os.path.exists("proxy_nopreview.json") and time.time() - last_read > 1800:
                last_read = time.time()
                await read_sources(client)
            post = pp.load("proxy_outbox.json", None)
            # پست قدیمی‌تر از یک ساعت دیگر فوروارد نمی‌شود
            if post and post["id"] != state["sent"] and time.time() - post["time"] < 3600:
                state["sent"] = post["id"]
                pp.save("proxy_relay.json", state)
                await forward_post(client, post, targets, forward_one)
        except Exception as e:
            log.warning("خطا در proxy_relay: %s", e)
        await asyncio.sleep(60)
