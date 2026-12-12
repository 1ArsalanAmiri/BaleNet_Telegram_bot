import asyncio
import html
import json
import logging
import os
import random
import time
from pathlib import Path
from urllib.parse import unquote, urlsplit

import aiohttp
from telethon import Button, TelegramClient, events, utils
from telethon.errors import ChatAdminRequiredError, FloodWaitError
from telethon.extensions import html as tl_html
from telethon.tl import functions, types
from telethon.tl.types import MessageEntityTextUrl

import config as C
import linkutils
from rename.rename_flags import rename_links

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("bot")

BASE_DIR = Path(__file__).resolve().parent


def cfg(name, default):
    return getattr(C, name, default)


CYCLE_SECONDS = float(cfg("CYCLE_MINUTES", 15)) * 60
MIN_POST_GAP = float(cfg("MIN_POST_GAP_MINUTES", 15)) * 60
MAX_AGE = float(cfg("MAX_AGE_HOURS", 24)) * 3600
MAX_MSG_LEN = int(cfg("MAX_SINGLE_MSG_LEN", 4000))
MIN_ITEMS = int(cfg("MIN_SINGLE_MSG_ITEMS", 8))
TOP_N = max(int(cfg("TOP_N", 10)), MIN_ITEMS)
MIN_TO_POST = max(int(cfg("MIN_TO_POST", 10)), MIN_ITEMS)
MAX_CANDIDATES = int(cfg("MAX_TEST_CANDIDATES", 600))
BATCH_SIZE = int(cfg("TEST_BATCH_SIZE", 200))
FAIL_COOLDOWN = float(cfg("RETEST_FAILED_MINUTES", 90)) * 60
MAX_PER_HOST = int(cfg("MAX_PER_HOST", 2))
USE_DEEP_VERIFY = bool(cfg("USE_DEEP_VERIFY", True))
IRAN_PY_DIR = cfg("IRAN_PY_DIR", "/root/py")
POSTED_TTL = 7 * 86400

SUBSCRIPTION_URLS = cfg("SUBSCRIPTION_URLS", [
    "https://sub.shadowproxy66.workers.dev/sub/e298329f-2274-4b24-8d7c-84183c77dba8",
    "https://yamyamproxyy.github.io/Yamyamproxy/data/sub.txt",
    "https://shadowmere.xyz/api/b64sub/",
    "https://sub.vlessfo.ru/vlessforu/working_configs.txt",
    "https://raw.githubusercontent.com/barry-far/V2ray-config/main/Splitted-By-Protocol/vless.txt",
    "https://raw.githubusercontent.com/BlueKnightNet/blueknight_net-sub-link/refs/heads/blue-knight-net/BlueKnight.txt",
    "https://raw.githubusercontent.com/barry-far/V2ray-config/main/Splitted-By-Protocol/ss.txt",
    "https://raw.githubusercontent.com/mhcfpTopic/config/main/xray_final.txt",
    "https://raw.githubusercontent.com/iampedii/whitedns-sub/refs/heads/main/base64.txt",
    "https://raw.githubusercontent.com/patterniha/Free-Configs/main/configs.txt",
    "https://kral.shadowproxy66.cc.cd",
])

REMARKS = [
    "⚡@BaleNet | چنل کانفیگ رایگان⚡️",
    "🤖@BaleNet_robot| تست رایگان از ربات🤖",
    "💎یکماهه 60 تومن|@BaleNet_robot💎",
]

FORWARD_GROUPS = [
    "@chatnakonvaslshimdark", "@Arshiavpn13", "@babakzanjani1", "@V2rayEnglishGP",
    "@Virtuall_activity11", "@es_v2ray", "@Diamond_grooup", "@iSafeNet", "@Vaslshiim",
    "@V2rayraigan1", "@Dr_Npvbnnnnn", "@V2RayPlus_Group", "@ConfigPx", "@IRAN_proxy26",
]
FORWARD_TARGETS = cfg("FORWARD_TARGETS", [
    {"chat": -1001796213998, "topic_id": 108538},
    *[{"chat": g} for g in FORWARD_GROUPS],
])
MONO_TARGETS = cfg("MONO_TARGETS", [
    *[{"chat": c, "mode": "mono"} for c in (
        "@chat_nakone", "@ProxyShady", "https://t.me/+D0G44MyOev8xYzc5", "@Gp_config",
        "@CHTNEDE", "@v2rayNG_Streisand", "@ProxGp", "@v2rayghavii", "@Zero_TunnelIR",
        "@Superv2ray24gp", "@PROXIS_FREE", "@V2FERiGP", "https://t.me/+rLR2XEBCGYI5ZjU0",
    )],
    {"chat": "https://t.me/+pZRccrwLmj41ZDI8", "mode": "quote_expand"},
    *[{"chat": c, "mode": "channel_caption"} for c in (
        "@proxyy_1404", "@ProxyTelCo", "@Levikogap", "@Levikogap2", "@Levikogap3",
    )],
])

BUTTONS = [
    ("💎 یک ماهه فقط 60 تومن 💎", "https://t.me/BaleNet_robot", "green"),
    ("🎁 تست یک روزه رایگان 🎁", "https://t.me/BaleNet_robot", "blue"),
    ("🔥 کانفیگ رایگان یکماهه (100% تخفیف) 🔥", "https://t.me/BaleNet_robot", "red"),
]
CAPTION = "{n} عدد کانفیگ پرسرعت و تست شده🔋✅\nری اکشن بزنین تا بتونم براتون کانفیگ های بهتر بذارم🙏⭐️"
LINKS = [
    ("BaleNet | کانال کانفیگ ، پروکسی و فیلترشکن رایگان", "https://t.me/Balenet"),
    ("BaleNet_Robot | تست رایگان و خرید سرویس اختصاصی", "https://t.me/Balenet_robot"),
]


def build_markup():
    try:
        rows = []
        for text, url, color in BUTTONS:
            style = types.KeyboardButtonStyle(
                bg_success=color == "green" or None,
                bg_primary=color == "blue" or None,
                bg_danger=color == "red" or None,
            )
            button = types.KeyboardInlineButton(
                text=text, type=types.InlineButtonTypeUrl(url=url), style=style)
            rows.append(types.KeyboardInlineButtonRow(buttons=[button]))
        return types.ReplyInlineMarkup(rows=rows)
    except (AttributeError, TypeError):
        return [[Button.url(text, url)] for text, url, _ in BUTTONS]


# ---------- State ----------
STATE_FILE = BASE_DIR / "state.json"
state = {"pool": {}, "posted": {}, "failed": {}, "hosts": {}, "cooldown": {},
         "synced_msg": 0, "last_post": 0.0}


def load_state():
    if not STATE_FILE.exists():
        return
    try:
        loaded = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        for name, default in state.items():
            if isinstance(loaded.get(name), type(default)):
                state[name] = loaded[name]
    except Exception as e:
        STATE_FILE.replace(STATE_FILE.with_suffix(".broken"))
        log.warning("state.json خراب بود و کنار گذاشته شد: %s", e)


def save_state():
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, STATE_FILE)


def prune_state():
    now = time.time()
    state["pool"] = {k: v for k, v in state["pool"].items() if now - v["time"] < MAX_AGE}
    state["posted"] = {k: t for k, t in state["posted"].items() if now - t < POSTED_TTL}
    state["failed"] = {k: t for k, t in state["failed"].items() if now - t < FAIL_COOLDOWN}
    if len(state["hosts"]) > 5000:
        state["hosts"] = dict(list(state["hosts"].items())[-3000:])


# ---------- Collect ----------
async def message_links(msg) -> list:
    text = msg.raw_text or ""
    text += "".join("\n" + e.url for e in (msg.entities or [])
                    if isinstance(e, MessageEntityTextUrl))
    links = linkutils.extract(text)
    name = ((msg.file.name if msg.file else "") or "").lower()
    if name.endswith((".txt", ".conf")) and (msg.file.size or 0) < 1_000_000:
        try:
            data = await asyncio.wait_for(msg.download_media(bytes), 25)
            links += linkutils.extract((data or b"").decode("utf-8", errors="ignore"))
        except Exception as e:
            log.warning("دانلود فایل ناموفق: %s", e)
    return list(dict.fromkeys(links))


async def collect_message(msg):
    when = msg.date.timestamp() if msg.date else time.time()
    if time.time() - when > MAX_AGE:
        return
    for link in await message_links(msg):
        k = linkutils.key(link)
        if k not in state["posted"]:
            state["pool"].setdefault(k, {"link": link, "time": when})


async def fetch_subscriptions() -> list:
    async def fetch(session, url):
        try:
            async with session.get(url.split("#")[0]) as resp:
                resp.raise_for_status()
                body = bytearray()
                async for chunk in resp.content.iter_chunked(65536):
                    body += chunk
                    if len(body) > 8_000_000:
                        break
            links = linkutils.extract(body.decode("utf-8", errors="ignore"))
            log.info("%d کانفیگ از %s", len(links), urlsplit(url).netloc)
            return links
        except Exception as e:
            log.warning("سابسکریپشن %s: %s", urlsplit(url).netloc, e or type(e).__name__)
            return []

    async with aiohttp.ClientSession(
        timeout=aiohttp.ClientTimeout(total=25, connect=8),
        headers={"User-Agent": "Mozilla/5.0 (compatible; ConfigFetcher/1.0)"},
    ) as session:
        results = await asyncio.gather(*(fetch(session, u) for u in SUBSCRIPTION_URLS))
    for links in results:
        random.shuffle(links)
    # به‌صورت نوبتی ترکیب می‌شود تا یک منبع بزرگ کل ظرفیت تست را نگیرد
    mixed = []
    for i in range(max(map(len, results), default=0)):
        mixed.extend(r[i] for r in results if i < len(r))
    return mixed


# ---------- SSH / Test ----------
async def run_ssh(command: str, data: str, timeout: float) -> str:
    proc = await asyncio.create_subprocess_exec(
        *C.IRAN_SSH, command,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(data.encode()), timeout)
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()
    if proc.returncode != 0:
        tail = (err or out).decode(errors="ignore")[-400:]
        raise RuntimeError(f"SSH rc={proc.returncode}: {tail}")
    return out.decode("utf-8", errors="ignore")


def number(value, default=None):
    try:
        n = float(value)
        return n if 0 <= n < 999990 else default
    except (TypeError, ValueError):
        return default


def passed(row) -> bool:
    return isinstance(row, dict) and bool(row.get("link")) and not any(
        row.get(f) is False for f in ("ok", "alive", "success", "passed"))


def quality(row) -> float:
    """هرچه کمتر بهتر: تاخیر، منهای امتیاز سرعت، بعلاوه‌ی سابقه‌ی ناپایداری هاست."""
    delay = number(row.get("delay")) or number(row.get("ping")) or 5000
    speed = number(row.get("speed_kbps"), 0)
    reliability = state["hosts"].get(linkutils.get_host(row["link"]), 0.5)
    return delay - min(speed, 5000) / 10 + (1 - reliability) * 300


async def stage_one(candidates: list) -> list:
    good = []
    for start in range(0, len(candidates), BATCH_SIZE):
        batch = candidates[start:start + BATCH_SIZE]
        try:
            out = await run_ssh(f"cd {C.IRAN_DIR} && python3 tester.py",
                                json.dumps(batch), C.REMOTE_TIMEOUT)
            rows = [r for r in json.loads(out) if passed(r)]
        except Exception as e:
            log.warning("تست دسته %d ناموفق: %s", start // BATCH_SIZE + 1, e or type(e).__name__)
            continue
        alive = {linkutils.key(r["link"]) for r in rows}
        # اگر کل دسته صفر شد احتمالاً مشکل از تستر یا شبکه است، نه کانفیگ‌ها
        if alive:
            for link in batch:
                k, host = linkutils.key(link), linkutils.get_host(link)
                ok = k in alive
                state["hosts"][host] = 0.7 * state["hosts"].get(host, 0.5) + 0.3 * ok
                if ok:
                    state["failed"].pop(k, None)
                else:
                    state["failed"][k] = time.time()
                    state["pool"].pop(k, None)  # فقط موارد تست‌شده حذف می‌شوند
        good += rows
    return good


async def deep_verify(rows: list) -> list:
    """تست دوم روی بهترین‌ها؛ تاییدشده‌ها اول قرار می‌گیرند. در صورت خطا ترتیب قبلی می‌ماند."""
    if not USE_DEEP_VERIFY or not rows:
        return rows
    try:
        out = await run_ssh("cd /opt/v2ray_tester && python3 deep_verify.py",
                            json.dumps([r["link"] for r in rows[:30]]), 150)
        checked = {linkutils.key(r["link"]): r for r in json.loads(out) if r.get("link")}
    except Exception as e:
        log.warning("deep_verify در دسترس نبود: %s", e or type(e).__name__)
        return rows
    verified, others = [], []
    for row in rows:
        result = checked.get(linkutils.key(row["link"]))
        if result is None:
            others.append(row)
        elif result.get("ok"):
            row["score"] = number(result.get("score"), 0)
            row["speed_kbps"] = number(result.get("speed_kbps"), row.get("speed_kbps", 0))
            verified.append(row)
    verified.sort(key=lambda r: (r["score"], number(r.get("speed_kbps"), 0)), reverse=True)
    return verified + others


def pick_top(rows: list) -> list:
    selected, per_host, seen = [], {}, set()
    for row in rows:
        k, host = linkutils.key(row["link"]), linkutils.get_host(row["link"])
        if k in seen or k in state["posted"] or per_host.get(host, 0) >= MAX_PER_HOST:
            continue
        seen.add(k)
        per_host[host] = per_host.get(host, 0) + 1
        selected.append(row)
        if len(selected) == TOP_N:
            break
    return selected


# ---------- Render / Send ----------
def pre(links) -> str:
    return f"<pre>{html.escape(chr(10).join(links))}</pre>"


def render_channel(links) -> str:
    quotes = "\n".join(
        f'<blockquote><a href="{html.escape(u)}">{html.escape(t)}</a></blockquote>' for t, u in LINKS)
    return f"{pre(links)}\n\n{CAPTION.format(n=len(links))}\n\n{quotes}"


def visible_len(markup: str) -> int:
    """تلگرام طول متن بدون تگ‌های HTML را حساب می‌کند."""
    text, _ = tl_html.parse(markup)
    return len(text.encode("utf-16-le")) // 2


async def publish(user, bot, text):
    for name, client in (("bot", bot), ("user", user)):
        if client is None:
            continue
        for buttons in (build_markup(), None):
            try:
                target = await asyncio.wait_for(client.get_entity(C.TARGET_CHANNEL), 20)
                return await client.send_message(
                    target, text, parse_mode="html", link_preview=False, buttons=buttons)
            except ChatAdminRequiredError:
                log.warning("%s در کانال دسترسی ارسال ندارد", name)
                break
            except FloodWaitError as e:
                log.warning("FloodWait %s ثانیه برای %s", e.seconds, name)
                break
            except Exception as e:
                # فقط خطای دکمه بدون دکمه تکرار می‌شود؛ تکرار بقیه ممکن است پست دوبل بسازد
                if not any(w in str(e).lower() for w in ("button", "markup", "style")):
                    log.warning("ارسال با %s ناموفق: %s", name, e)
                    break
    raise RuntimeError("ارسال به کانال ناموفق بود")


async def to_targets(user, targets, action, label, done):
    for item in targets:
        item = item if isinstance(item, dict) else {"chat": item}
        ref = item.get("chat")
        name = str(ref).lower()
        if not ref or name in done or state["cooldown"].get(name, 0) > time.time():
            continue
        done.add(name)
        try:
            entity = await asyncio.wait_for(user.get_entity(ref), 20)
            await asyncio.wait_for(action(entity, item), 25)
            log.info("%s به %s ✅", label, ref)
        except Exception as e:
            wait_sec = getattr(e, "seconds", None) or (
                86400 if any(w in type(e).__name__ for w in ("Forbidden", "Banned", "Private")) else 0)
            if wait_sec:
                state["cooldown"][name] = time.time() + wait_sec
            log.info("%s به %s ناموفق: %s", label, ref, e or type(e).__name__)
        await asyncio.sleep(random.uniform(2, 4))


async def dispatch(user, msg, links):
    done = set()  # هیچ مقصدی در یک دور دو پیام نمی‌گیرد
    source = await user.get_input_entity(C.TARGET_CHANNEL)

    async def forward(entity, item):
        if item.get("topic_id") is None:
            await user.forward_messages(entity, msg.id, from_peer=source)
        else:
            await user(functions.messages.ForwardMessagesRequest(
                from_peer=source, id=[msg.id],
                random_id=[int.from_bytes(os.urandom(8), "big", signed=True)],
                to_peer=await user.get_input_entity(entity),
                top_msg_id=int(item["topic_id"])))

    async def copy(entity, item):
        mode = item.get("mode", "mono")
        if mode == "channel_caption":
            payload = render_channel(links)
        elif mode == "quote_expand":
            payload = f"<blockquote expandable>{html.escape(chr(10).join(links))}</blockquote>"
        else:
            payload = pre(links)
        if visible_len(payload) > 4096:
            raise ValueError("پیام طولانی‌تر از حد تلگرام است")
        await user.send_message(entity, payload, parse_mode="html",
                                link_preview=False, reply_to=item.get("topic_id"))

    await to_targets(user, FORWARD_TARGETS, forward, "فوروارد", done)
    await to_targets(user, MONO_TARGETS, copy, "ارسال", done)
    save_state()


# ---------- Channel -> Iran (sc.py) ----------
sync_queue: asyncio.Queue = asyncio.Queue()
queued_ids = set()
country_hints = {}


def submit_sync(msg):
    """هم پست‌های خود ربات و هم پست‌های دستی کانال از این مسیر عبور می‌کنند."""
    if msg.id > state["synced_msg"] and msg.id not in queued_ids:
        queued_ids.add(msg.id)
        sync_queue.put_nowait(msg)


async def sync_to_iran(msg) -> bool:
    links = await message_links(msg)
    if not links:
        return False
    renamed = await asyncio.to_thread(rename_links, links, country_hints)
    payload = "".join(x + "\n" for x in renamed)
    rename_dir = BASE_DIR / "rename"
    (rename_dir / "links.txt").write_text("".join(x + "\n" for x in links), encoding="utf-8")
    (rename_dir / "output.txt").write_text(payload, encoding="utf-8")
    command = (f"mkdir -p {IRAN_PY_DIR} && cd {IRAN_PY_DIR} && cat > links.txt.tmp "
               "&& mv links.txt.tmp links.txt && python3 sc.py")
    out = await run_ssh(command, payload, max(C.REMOTE_TIMEOUT, 180))
    log.info("sc.py اجرا شد ✅ (%d کانفیگ)\n%s", len(renamed), out.strip()[-300:])
    return True


async def sync_worker():
    while True:
        msg = await sync_queue.get()
        for attempt in range(1, 4):
            # اگر پست جدیدتری در صف است، تلاش برای قدیمی‌تر بی‌فایده است
            if attempt > 1 and not sync_queue.empty():
                break
            try:
                if await sync_to_iran(msg):
                    state["synced_msg"] = max(state["synced_msg"], msg.id)
                    save_state()
                break
            except Exception as e:
                log.warning("همگام‌سازی پیام %s (تلاش %d): %s", msg.id, attempt, e or type(e).__name__)
                await asyncio.sleep(20 * attempt)
        queued_ids.discard(msg.id)


# ---------- Main cycle ----------
async def cycle(user, bot):
    subs = await fetch_subscriptions()
    prune_state()
    pool = [v["link"] for v in sorted(state["pool"].values(), key=lambda v: -v["time"])]
    candidates = {}
    for link in pool + subs:
        k = linkutils.key(link)
        if k not in state["posted"] and k not in state["failed"]:
            candidates.setdefault(k, link)
            if len(candidates) >= MAX_CANDIDATES:
                break
    if not candidates:
        log.info("کانفیگ جدیدی برای تست نیست")
        return

    log.info("تست %d کانفیگ ...", len(candidates))
    good = sorted(await stage_one(list(candidates.values())), key=quality)
    good = await deep_verify(good)
    save_state()
    top = pick_top(good)
    log.info("سالم: %d، انتخاب‌شده: %d", len(good), len(top))
    (BASE_DIR / "top20_latest.txt").write_text("".join(
        f"{i}. delay={r.get('delay')}ms speed={r.get('speed_kbps', 0)}KB/s\n{r['link']}\n\n"
        for i, r in enumerate(good[:20], 1)), encoding="utf-8")
    if len(top) < MIN_TO_POST:
        log.info("کمتر از حداقل %d؛ ارسال نشد (سالم‌ها در صف می‌مانند)", MIN_TO_POST)
        for row in good:
            state["pool"].setdefault(linkutils.key(row["link"]),
                                     {"link": row["link"], "time": time.time()})
        save_state()
        return

    country_hints.clear()
    for row in top:
        if row.get("country"):
            country_hints[linkutils.key(row["link"])] = row["country"]

    links = [linkutils.set_remark(r["link"], REMARKS[i % len(REMARKS)]) for i, r in enumerate(top)]
    while len(links) >= MIN_ITEMS and visible_len(render_channel(links)) > MAX_MSG_LEN:
        links.pop()
    if len(links) < MIN_ITEMS:
        log.info("پیام در حد مجاز جا نشد")
        return

    await asyncio.sleep(max(0, state["last_post"] + MIN_POST_GAP - time.time()))
    msg = await publish(user, bot, render_channel(links))
    now = state["last_post"] = time.time()
    for link in links:
        k = linkutils.key(link)
        state["posted"][k] = now
        state["pool"].pop(k, None)
    save_state()
    submit_sync(msg)  # بدون انتظار برای پایان فورواردها
    await dispatch(user, msg, links)


def telethon_proxy():
    url = cfg("TELEGRAM_PROXY", None)
    if not url:
        return None
    u = urlsplit(url)
    return {
        "proxy_type": u.scheme, "addr": u.hostname, "port": u.port, "rdns": True,
        "username": unquote(u.username) if u.username else None,
        "password": unquote(u.password) if u.password else None,
    }


async def main():
    os.chdir(BASE_DIR)  # فایل‌های session کنار اسکریپت
    load_state()
    proxy = telethon_proxy()
    user = TelegramClient("user", C.API_ID, C.API_HASH, proxy=proxy)
    await user.start()
    try:
        await asyncio.wait_for(user.get_dialogs(), 90)
    except asyncio.TimeoutError:
        log.warning("دریافت لیست گفتگوها طول کشید")

    bot = None
    if cfg("BOT_TOKEN", None):
        try:
            bot = TelegramClient("bot_sender", C.API_ID, C.API_HASH, proxy=proxy)
            await bot.start(bot_token=C.BOT_TOKEN)
        except Exception as e:
            log.warning("ربات فعال نشد: %s", e)
            bot = None

    target = await user.get_entity(C.TARGET_CHANNEL)
    target_id = utils.get_peer_id(target)
    sources = []
    for src in cfg("SOURCES", []):
        try:
            peer = utils.get_peer_id(await asyncio.wait_for(user.get_entity(src), 20))
            if peer != target_id:
                sources.append(peer)
        except Exception as e:
            log.warning("منبع %s: %s", src, e)

    async def on_source(event):
        try:
            await collect_message(event.message)
        except Exception:
            log.exception("خطا در پردازش منبع")

    async def on_channel(event):
        submit_sync(event.message)

    if sources:
        user.add_event_handler(on_source, events.NewMessage(chats=sources))
        user.add_event_handler(on_source, events.MessageEdited(chats=sources))
    user.add_event_handler(on_channel, events.NewMessage(chats=[target_id]))

    worker = asyncio.create_task(sync_worker())

    # آخرین پست کانال که هنگام خاموش بودن ربات همگام نشده
    async for msg in user.iter_messages(target, limit=10):
        if await message_links(msg):
            submit_sync(msg)
            break

    limit = int(cfg("BACKFILL_MESSAGES", 0))
    for chat in sources if limit > 0 else []:
        try:
            async for msg in user.iter_messages(chat, limit=limit):
                await collect_message(msg)
        except Exception as e:
            log.warning("backfill %s: %s", chat, e)

    try:
        while True:
            started = time.monotonic()
            try:
                await cycle(user, bot)
            except Exception:
                log.exception("خطا در چرخه اصلی")
            await asyncio.sleep(max(60, CYCLE_SECONDS - (time.monotonic() - started)))
    finally:
        worker.cancel()
        save_state()
        if bot:
            await bot.disconnect()
        await user.disconnect()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        log.info("برنامه متوقف شد.")
