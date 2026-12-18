"""
جمع‌آوری پروکسی از کانال‌های عمومی، تست روی ایران و ارسال با ربات.
از اکانت کاربری استفاده نمی‌کند.   اجرا:  python proxy_poster.py [--dry-run]
"""
import asyncio
import html
import json
import logging
import os
import re
import sys
import time
from urllib.parse import parse_qs, quote, urlsplit

import aiohttp

import config as C
import extras

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("proxy")

SOURCES = getattr(C, "PROXY_SOURCES", [
    "ProxyDaemi", "ProxyMTProto", "proxymtprotoir", "TProxyRU", "iRoProxy", "iMTProto",
    "proxyy", "proxy4", "YamYamProxy", "filembad", "WarpConnectt",
    "chatnakonn", "chat_naakon", "chat_nakoni", "ProxGp", "Myporoxy", "TelMTProto", "pr_kc",
])
CHANNEL = getattr(C, "PROXY_CHANNEL", C.TARGET_CHANNEL)
TOP_N = int(getattr(C, "PROXY_TOP_N", 10))
MIN_N = int(getattr(C, "PROXY_MIN_N", 5))
REPEAT_HOURS = float(getattr(C, "PROXY_REPEAT_HOURS", 6))
MAX_REPEATS = int(getattr(C, "PROXY_MAX_REPEATS", 3))

LINK_RE = re.compile(r"(?:tg://proxy|(?:https?://)?(?<![\w.])t(?:elegram)?\.me/proxy)\?[^\s\"'<>]+", re.I)

BUTTONS = [
    ("💎 یک ماهه فقط 60 تومن 💎", "https://t.me/BaleNet_robot", "success"),
    ("🎁 تست یک روزه رایگان 🎁", "https://t.me/BaleNet_robot", "primary"),
    ("🔥 کانفیگ رایگان یکماهه (100% تخفیف) 🔥", "https://t.me/BaleNet_robot", "danger"),
    ("♻ پروکسی های رایگان اختصاصی ♻", "https://t.me/BaleNet", "success"),
]


def session():
    connector = None
    if getattr(C, "TELEGRAM_PROXY", None):
        from aiohttp_socks import ProxyConnector
        connector = ProxyConnector.from_url(C.TELEGRAM_PROXY)
    return aiohttp.ClientSession(connector=connector, timeout=aiohttp.ClientTimeout(total=30),
                                 headers={"User-Agent": "Mozilla/5.0"})


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save(path, data):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(path + ".tmp", path)


def parse_links(page):
    # بعضی صفحه‌ها & را دو بار کدگذاری کرده‌اند (&amp;amp;)
    while (decoded := html.unescape(page)) != page:
        page = decoded
    found = []
    for url in LINK_RE.findall(page):
        q = parse_qs(urlsplit(url).query)
        try:
            server = q["server"][0].strip().rstrip(".")
            port = int(q["port"][0])
            secret = q["secret"][0].strip().replace(" ", "+")
        except (KeyError, ValueError):
            continue
        if server and 0 < port < 65536 and re.fullmatch(r"[A-Za-z0-9+/=_-]{16,600}", secret):
            found.append({"server": server, "port": port, "secret": secret})
    return found


async def collect():
    proxies, no_preview = {}, []
    async with session() as s:
        for name in SOURCES:
            before, count, posts = None, 0, 0
            try:
                for _ in range(2):  # دو صفحه آخر
                    url = f"https://t.me/s/{name}" + (f"?before={before}" if before else "")
                    async with s.get(url) as r:
                        page = await r.text()
                    for p in parse_links(page):
                        proxies[(p["server"].lower(), p["port"], p["secret"])] = p
                        count += 1
                    ids = [int(x) for x in re.findall(r'data-post="[^"/]+/(\d+)"', page)]
                    posts += len(ids)
                    if not ids:
                        break
                    before = min(ids)
            except Exception as e:
                log.warning("منبع %s: %s", name, type(e).__name__)
            if posts == 0:
                no_preview.append(name)  # گروه یا بدون پیش‌نمایش؛ ربات اصلی می‌خواند
            log.info("%s: %d لینک", name, count)
    save("proxy_nopreview.json", no_preview)
    for p in load("proxy_inbox.json", []):
        if time.time() - p.get("time", 0) < 86400:
            item = {k: p[k] for k in ("server", "port", "secret")}
            proxies[(item["server"].lower(), item["port"], item["secret"])] = item
    return list(proxies.values())


async def test_on_iran(proxies):
    proc = await asyncio.create_subprocess_exec(
        *C.IRAN_SSH, f"cd {C.IRAN_DIR} && python3 mtproxy_test.py",
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(proc.communicate(json.dumps(proxies).encode()), 600)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise RuntimeError("تست ایران تایم‌اوت خورد")
    log.info("ایران: %s", err.decode(errors="ignore").strip()[-500:])
    if proc.returncode != 0:
        raise RuntimeError("mtproxy_test.py ناموفق بود")
    return json.loads(out)


def key_of(p):
    return f"{p['server'].lower()}:{p['port']}:{p['secret']}"


def net_of(p):
    """محدوده: دو بخش اول IP، یا دامنه اصلی"""
    parts = p["server"].lower().split(".")
    if len(parts) == 4 and all(x.isdigit() for x in parts):
        return ".".join(parts[:2])
    return ".".join(parts[-2:])


def select(results, history):
    """تازه‌ها اول؛ تکراری‌های اخیر حداکثر MAX_REPEATS (مگر برای رسیدن به حداقل)"""
    now = time.time()
    recent = lambda r: now - history.get(key_of(r), 0) < REPEAT_HOURS * 3600
    chosen, per_server, repeats = [], {}, 0
    for r in sorted(results, key=recent):  # مرتب‌سازی پایدار: ترتیب کیفیت حفظ می‌شود
        name = r["server"].lower()
        if len(chosen) == TOP_N or per_server.get(name, 0) >= 2 or sum(net_of(c) == net_of(r) for c in chosen) >= 3:
            continue
        if recent(r):
            if repeats >= MAX_REPEATS and len(chosen) >= MIN_N:
                continue
            repeats += 1
        per_server[name] = per_server.get(name, 0) + 1
        chosen.append(r)
    return chosen


def build_message(proxies):
    links = []
    for p in proxies:
        url = (f"https://t.me/proxy?server={quote(p['server'])}&port={p['port']}"
               f"&secret={quote(p['secret'], safe='')}")
        e = html.escape(url)
        links.append(f'<a href="{e}">{e}</a>')
    return (
        "<blockquote>" + "\n\n".join(links) + "</blockquote>\n\n"
        "پروکسی اختصاصی کانال ⚡️\n"
        "وصل شید و لذت ببرید از سرعتش ♻️\n"
        "ری اکشن بزنید و برای دوستاتون هم ارسال کنید 💎\n\n"
        '<b><a href="https://t.me/BaleNet_Support">شما هم میتونید با چنل خودتون اسپانسر پروکسی های ما بشید!</a></b>\n\n'
        '<blockquote><a href="https://t.me/Balenet">BaleNet | کانال کانفیگ ، پروکسی و فیلترشکن رایگان</a></blockquote>\n'
        '<blockquote><a href="https://t.me/balenet_robot">BaleNet_Robot | تست رایگان و خرید سرویس اختصاصی</a></blockquote>'
    )


async def post(text):
    payload = {
        "chat_id": CHANNEL,
        "text": text,
        "parse_mode": "HTML",
        "link_preview_options": {"is_disabled": True},
        "reply_markup": {"inline_keyboard": [
            [{"text": t, "url": u, "style": style}] for t, u, style in BUTTONS]},
    }
    async with session() as s:
        async with s.post(f"https://api.telegram.org/bot{C.BOT_TOKEN}/sendMessage", json=payload) as r:
            data = await r.json()
    if not data.get("ok"):
        raise RuntimeError(data.get("description"))
    return data["result"]["message_id"]


async def main():
    dry = "--dry-run" in sys.argv
    try:
        proxies = await collect()
        log.info("%d پروکسی یکتا پیدا شد", len(proxies))
        if not proxies:
            raise RuntimeError("هیچ پروکسی از منابع خوانده نشد")
        history = load("proxy_history.json", {})
        best = select(await test_on_iran(proxies), history)
        for p in best:
            log.info("%s:%s ok=%s/5 median=%sms jitter=%sms",
                     p["server"], p["port"], p["ok"], p["median"], p["jitter"])
        if len(best) < MIN_N:
            raise RuntimeError(f"فقط {len(best)} پروکسی پایدار پیدا شد")
        text = build_message(best)
        if dry:
            print(text)
        else:
            message_id = await post(text)
            now = time.time()
            history = {k: t for k, t in history.items() if now - t < 7 * 86400}
            history.update({key_of(p): now for p in best})
            save("proxy_history.json", history)
            # ربات اصلی همین پست را به گروه‌ها فوروارد می‌کند
            save("proxy_outbox.json", {"id": message_id, "channel": CHANNEL, "time": now})
            log.info("ارسال شد ✅ (%d پروکسی)", len(best))
    except Exception as e:
        log.error("خطا: %s", e)
        if not dry:
            await extras.alert(f"⚠️ ربات پروکسی: {e}")
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
