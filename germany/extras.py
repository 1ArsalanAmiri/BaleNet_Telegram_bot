"""حافظه کانفیگ‌های خراب، ارسال مجدد، هشدار ادمین و محافظ ارسال گروهی"""
import asyncio
import json
import logging
import os
import time

import aiohttp
from telethon import errors

import config as C

log = logging.getLogger("bot")

ADMIN_ID = int(getattr(C, "ADMIN_ID", 5737414011))
DEAD_TTL = float(getattr(C, "DEAD_TTL_HOURS", 3)) * 3600
REPOST_AFTER = float(getattr(C, "REPOST_AFTER_HOURS", 6)) * 3600
MAX_REPOSTS = int(getattr(C, "MAX_REPOSTS_PER_POST", 5))
ALERT_AFTER = float(getattr(C, "ALERT_AFTER_MINUTES", 60)) * 60
GROUP_COOLDOWN = float(getattr(C, "GROUP_COOLDOWN_HOURS", 6)) * 3600
GROUP_PAUSE = float(getattr(C, "GROUP_SEND_PAUSE", 20))
# فقط گروه‌هایی که ادمینشان هستید یا اجازه گرفته‌اید
ALLOWED = {str(x).lower() for x in getattr(C, "ALLOWED_GROUPS", [])}


def _load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save(path, data):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(path + ".tmp", path)


dead = _load("dead.json")
guard = _load("guard.json")
for name, default in (("last", {}), ("blocked", []), ("pause_until", 0)):
    guard.setdefault(name, default)


def _key(link, keyfn):
    try:
        return keyfn(link)
    except Exception:
        return None


# ---------- حافظه خراب‌ها ----------
def skip_dead(links, keyfn):
    now = time.time()
    fresh = [x for x in links if now - dead.get(_key(x, keyfn), 0) > DEAD_TTL]
    log.info("%d لینک خراب اخیر دوباره تست نمی‌شود", len(links) - len(fresh))
    return fresh


def remember_dead(tested, good, keyfn):
    if not good:  # احتمال قطعی شبکه؛ چیزی خراب حساب نشود
        return
    now = time.time()
    ok = {_key(r.get("link"), keyfn) for r in good}
    for k in [k for k, t in dead.items() if now - t > DEAD_TTL]:
        del dead[k]
    for link in tested:
        k = _key(link, keyfn)
        if k and k not in ok:
            dead[k] = now
    for k in ok:
        dead.pop(k, None)
    _save("dead.json", dead)


# ---------- ارسال مجدد ----------
def recently_posted(posted, now):
    return {k for k, t in posted.items() if now - float(t) < REPOST_AFTER}


def limit_reposts(entries, verified, posted):
    """تکراری فقط اگر در تست عمیق تایید شده باشد، و حداکثر MAX_REPOSTS مورد"""
    out, reposts = [], 0
    for entry in entries:
        k = entry[0]
        if k in posted:
            if k not in verified or reposts >= MAX_REPOSTS:
                continue
            reposts += 1
        out.append(entry)
    return out


# ---------- هشدار ----------
_last_post = time.time()
_last_alert = 0.0


def note_post():
    global _last_post
    _last_post = time.time()


async def alert(text):
    token = getattr(C, "BOT_TOKEN", None)
    if not token:
        log.warning("BOT_TOKEN تنظیم نشده؛ هشدار ارسال نشد")
        return
    try:
        conn = None
        if getattr(C, "TELEGRAM_PROXY", None):
            from aiohttp_socks import ProxyConnector
            conn = ProxyConnector.from_url(C.TELEGRAM_PROXY)
        timeout = aiohttp.ClientTimeout(total=20)
        async with aiohttp.ClientSession(connector=conn, timeout=timeout) as s:
            async with s.post(f"https://api.telegram.org/bot{token}/sendMessage",
                              json={"chat_id": ADMIN_ID, "text": text}) as r:
                if r.status != 200:
                    log.warning("هشدار ارسال نشد: %s", await r.text())
    except Exception as e:
        log.warning("هشدار ارسال نشد: %s", type(e).__name__)


async def watchdog():
    global _last_alert
    while True:
        await asyncio.sleep(300)
        now = time.time()
        if now - _last_post > ALERT_AFTER and now - _last_alert > ALERT_AFTER:
            _last_alert = now
            await alert(f"⚠️ ربات {int((now - _last_post) / 60)} دقیقه است پستی نفرستاده. لاگ را ببینید.")


# ---------- محافظ ارسال با اکانت کاربر ----------
async def _pause(seconds, reason):
    guard["pause_until"] = time.time() + seconds
    _save("guard.json", guard)
    await alert(f"⛔️ ارسال گروهی {int(seconds / 3600)} ساعت متوقف شد: {reason}")


async def safe_dispatch(client, sent_msgs, links, source, forwards, monos, forward_one, renderers):
    if time.time() < guard["pause_until"]:
        log.info("ارسال گروهی متوقف است (محافظ اکانت)")
        return
    jobs = [("forward", x) for x in forwards] + [(x.get("mode", "mono"), x) for x in monos]
    for mode, item in jobs:
        ref, topic = item["chat"], item.get("topic_id")
        name = str(ref).lower()
        if name not in ALLOWED or name in guard["blocked"]:
            continue
        if time.time() - guard["last"].get(name, 0) < GROUP_COOLDOWN:
            continue
        try:
            dst = await client.get_input_entity(ref)
            if mode == "forward":
                src = await client.get_input_entity(source)
                await forward_one(client, src, dst, sent_msgs, topic)
            else:
                render = renderers.get(mode, renderers["mono"])
                await client.send_message(dst, render(links), parse_mode="html",
                                          link_preview=False, reply_to=topic)
            guard["last"][name] = time.time()
            _save("guard.json", guard)
            log.info("ارسال شد به %s ✅", ref)
        except errors.SlowModeWaitError:
            guard["last"][name] = time.time()
        except errors.FloodWaitError as e:
            await _pause(e.seconds + 3600, f"FloodWait {e.seconds}s")
            return
        except (errors.PeerFloodError, errors.UserBannedInChannelError) as e:
            await _pause(86400, f"محدودیت اکانت ({type(e).__name__})")
            return
        except (errors.ChatWriteForbiddenError, errors.ChannelPrivateError,
                errors.ChatAdminRequiredError) as e:
            guard["blocked"].append(name)
            _save("guard.json", guard)
            await alert(f"گروه {ref} از لیست ارسال کنار رفت: {type(e).__name__}")
        except Exception as e:
            log.info("خطا در ارسال به %s: %s", ref, e)
        await asyncio.sleep(GROUP_PAUSE)
