import asyncio
import html
import json
import logging
import os
import re
import sys
import time
from urllib.parse import unquote, urlsplit

import aiohttp
from telethon import TelegramClient, events, utils
from telethon.errors import ChatAdminRequiredError, FloodWaitError
from telethon.tl import functions, types
from telethon.tl.types import MessageEntityTextUrl

import config as C
import core

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("bot")

STATE_FILE = "state.json"
MAX_SINGLE_MSG_LEN = int(getattr(C, "MAX_SINGLE_MSG_LEN", 4000))
MIN_SINGLE_MSG_ITEMS = int(getattr(C, "MIN_SINGLE_MSG_ITEMS", 8))
MIN_POST_GAP_MINUTES = float(getattr(C, "MIN_POST_GAP_MINUTES", 15))
MIN_POST_GAP_SECONDS = max(MIN_POST_GAP_MINUTES * 60.0, 0.0)
SUB_INTERVAL_HOURS = float(getattr(C, "SUB_INTERVAL_HOURS", 3))
SUB_POOL_MAX = int(getattr(C, "SUB_POOL_MAX", 400))
POSTED_TTL_SECONDS = 7 * 86400
STATE_SAVE_DELAY = 2.0

VALID_SCHEMES = (
    "vmess://",
    "vless://",
    "trojan://",
    "ss://",
    "ssr://",
    "hy2://",
    "hysteria2://",
    "tuic://",
    "wireguard://",
)

SUBSCRIPTION_URLS = getattr(C, "SUBSCRIPTION_URLS", [
    "https://sub.shadowproxy66.workers.dev/sub/e298329f-2274-4b24-8d7c-84183c77dba8#ShadowProxy66(2)",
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
    "@chatnakonvaslshimdark",
    "@Arshiavpn13","@babakzanjani1",
    "@V2rayEnglishGP","@Virtuall_activity11","@Superv2ray24gp",
    "@es_v2ray", "@Diamond_grooup", "@iSafeNet", "@Vaslshiim",
    "@V2rayraigan1", "@Dr_Npvbnnnnn", "@Virtuall_activity11", "@V2RayPlus_Group", "@ConfigPx", "@IRAN_proxy26",
]

FORWARD_TARGETS = getattr(C, "FORWARD_TARGETS", [
    {"chat": -1001796213998, "topic_id": 108538},
    *[{"chat": g, "topic_id": None} for g in FORWARD_GROUPS],
])

# حالت‌های ارسال بدون نام فرستنده (hide sender name):
# - mode="mono": فقط کانفیگ‌ها به صورت Monospace (<pre>...</pre>)
# - mode="quote_expand": کانفیگ‌ها داخل Quote جمع‌شده (<blockquote expandable>...</blockquote>)
# - mode="channel_caption": متن کامل همراه با کپشن عادی داخل کانال (بدون برچسب فوروارد)
MONO_TARGETS = getattr(C, "MONO_TARGETS", [
    {"chat": "@chat_nakone", "topic_id": None, "mode": "mono"},
    {"chat": "https://t.me/+pZRccrwLmj41ZDI8", "topic_id": None, "mode": "quote_expand"},
    {"chat": "@ProxyShady", "topic_id": None, "mode": "mono"},
    {"chat": "https://t.me/+D0G44MyOev8xYzc5", "topic_id": None, "mode": "mono"},
    {"chat": "@Gp_config", "topic_id": None, "mode": "mono"},
    {"chat": "@proxyy_1404", "topic_id": None, "mode": "channel_caption"},
    {"chat": "@ProxyTelCo", "topic_id": None, "mode": "channel_caption"},    
    {"chat": "@Levikogap", "topic_id": None, "mode": "channel_caption"},
    {"chat": "@Levikogap2", "topic_id": None, "mode": "channel_caption"},
    {"chat": "@Levikogap3", "topic_id": None, "mode": "channel_caption"},
    {"chat": "@CHTNEDE", "topic_id": None, "mode": "mono"},
    {"chat": "@v2rayNG_Streisand", "topic_id": None, "mode": "mono"},
    {"chat": "@ProxGp", "topic_id": None, "mode": "mono"},
    {"chat": "@v2rayghavii", "topic_id": None, "mode": "mono"},
    {"chat": "@Zero_TunnelIR", "topic_id": None, "mode": "mono"},
    {"chat": "@Superv2ray24gp", "topic_id": None, "mode": "mono"},
    {"chat": "@PROXIS_FREE", "topic_id": None, "mode": "mono"},
    {"chat": "@V2FERiGP", "topic_id": None, "mode": "mono"},
    {"chat": "https://t.me/+rLR2XEBCGYI5ZjU0", "topic_id": None, "mode": "mono"},
])

INLINE_BUTTONS_SPEC = [
    ("💎 یک ماهه فقط 60 تومن 💎", "https://t.me/BaleNet_robot", "green"),
    ("🎁 تست یک روزه رایگان 🎁", "https://t.me/BaleNet_robot", "blue"),
    ("🔥 کانفیگ رایگان یکماهه (100% تخفیف) 🔥", "https://t.me/BaleNet_robot", "red"),
]

CAPTION = """10 عدد کانفیگ پرسرعت و تست شده🔋✅
ری اکشن بزنین تا بتونم براتون کانفیگ های بهتر بذارم🙏⭐️"""

LINKS = [
    ("BaleNet | کانال کانفیگ ، پروکسی و فیلترشکن رایگان", "https://t.me/Balenet"),
    ("BaleNet_Robot | تست رایگان و خرید سرویس اختصاصی", "https://t.me/Balenet_robot"),
]

state = {
    "pool": {},
    "sub_pool": {},
    "posted": {},
}

_state_lock = asyncio.Lock()
_test_lock = asyncio.Lock()
_post_gap_lock = asyncio.Lock()
_save_task: asyncio.Task | None = None
_dirty = False
_last_channel_post_at: float = 0.0


async def wait_for_post_gap(label: str):
    """اطمینان می‌دهد بین دو پیام ارسالی به کانال حداقل 15 دقیقه وقفه وجود داشته باشد"""
    global _last_channel_post_at
    if MIN_POST_GAP_SECONDS <= 0:
        return
    async with _post_gap_lock:
        if _last_channel_post_at > 0:
            elapsed = time.monotonic() - _last_channel_post_at
            remaining = MIN_POST_GAP_SECONDS - elapsed
            if remaining > 0:
                log.info(
                    "وقفه بین پیام‌ها: %.0f ثانیه تا پایان 15 دقیقه صبر می‌شود (%s) ...",
                    remaining,
                    label,
                )
                await asyncio.sleep(remaining)


def mark_channel_posted():
    global _last_channel_post_at
    _last_channel_post_at = time.monotonic()


def _build_colored_markup():
    rows = []
    for text, url, style_name in INLINE_BUTTONS_SPEC:
        s = (style_name or "").strip().lower()
        style = None
        if hasattr(types, "KeyboardButtonStyle"):
            style = types.KeyboardButtonStyle(
                bg_success=True if s in ("green", "success") else None,
                bg_primary=True if s in ("blue", "primary") else None,
                bg_danger=True if s in ("red", "danger") else None,
            )

        btn_type = types.InlineButtonTypeUrl(url=url)
        btn = types.KeyboardInlineButton(text=text, type=btn_type, style=style)
        rows.append(types.KeyboardInlineButtonRow(buttons=[btn]))

    return types.ReplyInlineMarkup(rows=rows)


REPLY_MARKUP = _build_colored_markup()


def _write_state_unlocked():
    global _dirty
    tmp_path = f"{STATE_FILE}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp_path, STATE_FILE)
    _dirty = False


async def _flush_later():
    global _save_task
    try:
        await asyncio.sleep(STATE_SAVE_DELAY)
        async with _state_lock:
            if _dirty:
                _write_state_unlocked()
    except asyncio.CancelledError:
        pass
    finally:
        _save_task = None


async def schedule_save(immediate: bool = False):
    global _dirty, _save_task
    async with _state_lock:
        _dirty = True
        if immediate:
            if _save_task and not _save_task.done():
                _save_task.cancel()
                _save_task = None
            _write_state_unlocked()
            return
        if _save_task is None or _save_task.done():
            _save_task = asyncio.create_task(_flush_later())


def load_state():
    global state
    if not os.path.exists(STATE_FILE):
        return
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            loaded = json.load(f)
        if isinstance(loaded, dict):
            state["pool"] = loaded.get("pool") if isinstance(loaded.get("pool"), dict) else {}
            state["sub_pool"] = loaded.get("sub_pool") if isinstance(loaded.get("sub_pool"), dict) else {}
            state["posted"] = loaded.get("posted") if isinstance(loaded.get("posted"), dict) else {}
    except Exception as e:
        log.warning("فایل %s قابل خواندن نبود؛ با وضعیت خالی شروع می‌شود: %s", STATE_FILE, e)
        state = {"pool": {}, "sub_pool": {}, "posted": {}}


def _is_plausible_config(link: str) -> bool:
    if not isinstance(link, str):
        return False
    s = link.strip()
    if len(s) < 12 or len(s) > 4096:
        return False
    if any(ch in s for ch in ("\r", "\n", "\x00")):
        return False
    lower = s.lower()
    return lower.startswith(VALID_SCHEMES)


def _trim_sub_pool_unlocked():
    sub_pool = state.setdefault("sub_pool", {})
    if len(sub_pool) <= SUB_POOL_MAX:
        return
    sorted_items = sorted(
        sub_pool.items(),
        key=lambda kv: float(kv[1].get("time", 0.0)),
        reverse=True,
    )
    state["sub_pool"] = dict(sorted_items[:SUB_POOL_MAX])


async def add_to_bucket(bucket_name: str, links, when: float, check_age: bool = True) -> int:
    max_age_sec = getattr(C, "MAX_AGE_HOURS", 24) * 3600
    if check_age and (time.time() - when > max_age_sec):
        return 0

    async with _state_lock:
        pool = state.setdefault("pool", {})
        sub_pool = state.setdefault("sub_pool", {})
        posted = state.setdefault("posted", {})
        target_bucket = state.setdefault(bucket_name, {})

        new_count = 0
        seen_in_batch = set()
        for link in links:
            if not _is_plausible_config(link):
                continue
            clean_link = link.strip()
            try:
                k = core.key(clean_link)
            except Exception:
                continue
            if not k or k in seen_in_batch:
                continue
            seen_in_batch.add(k)

            if k in pool or k in sub_pool or k in posted:
                continue

            target_bucket[k] = {"link": clean_link, "time": when}
            new_count += 1

        if bucket_name == "sub_pool":
            _trim_sub_pool_unlocked()

    if new_count:
        await schedule_save(immediate=False)
    return new_count


async def add(links, when: float):
    new_count = await add_to_bucket("pool", links, when, check_age=True)
    if new_count:
        log.info("%d کانفیگ جدید (صف: %d)", new_count, len(state["pool"]))


async def handle(msg):
    if not msg:
        return
    text = msg.raw_text or ""
    text += "".join(
        "\n" + e.url
        for e in (msg.entities or [])
        if isinstance(e, MessageEntityTextUrl) and getattr(e, "url", None)
    )
    links = core.extract(text)
    if msg.file and (msg.file.name or "").lower().endswith(".txt") and (msg.file.size or 0) < 1_000_000:
        try:
            data = await asyncio.wait_for(msg.download_media(bytes), timeout=25)
            if data:
                links += core.extract(data.decode("utf-8", errors="ignore"))
        except Exception as e:
            log.warning("خطا در دانلود فایل متنی پیام: %s", e)

    ts = msg.date.timestamp() if getattr(msg, "date", None) else time.time()
    await add(links, ts)


async def fetch_subscriptions():
    """لینک‌های سابسکریپشن را به صورت ناهمگام و ایمن دریافت و استخراج می‌کند"""
    if not SUBSCRIPTION_URLS:
        return []

    extracted = []
    timeout = aiohttp.ClientTimeout(total=20, connect=8)
    headers = {"User-Agent": "Mozilla/5.0 (compatible; ConfigFetcher/1.0)"}

    async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
        for raw_url in SUBSCRIPTION_URLS:
            clean_url = str(raw_url).split("#", 1)[0].strip()
            if not clean_url:
                continue
            try:
                async with session.get(clean_url) as resp:
                    if resp.status != 200:
                        log.warning("سابسکریپشن %s وضعیت %s برگرداند", clean_url, resp.status)
                        continue
                    body = await resp.text(errors="ignore")
                    links = core.extract(body)
                    log.info("از سابسکریپشن %s تعداد %d کانفیگ استخراج شد", clean_url, len(links))
                    extracted.extend(links)
            except asyncio.TimeoutError:
                log.warning("تایم‌اوت در دریافت سابسکریپشن %s", clean_url)
            except Exception as e:
                log.warning("خطا در دریافت سابسکریپشن %s: %s", clean_url, e)

    return extracted


def _msg_len(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2


def render_channel_message(links) -> str:
    quotes = "\n".join(
        f'<blockquote><a href="{html.escape(u, quote=True)}">{html.escape(t)}</a></blockquote>'
        for t, u in LINKS
    )
    body = f"<pre>{html.escape(chr(10).join(links))}</pre>"
    caption = CAPTION.replace("10", str(len(links)), 1)
    return f"{body}\n\n{caption}\n\n{quotes}"


def _render_single_message(links) -> str:
    return render_channel_message(links)


def _render_monospace_configs(links) -> str:
    return f"<pre>{html.escape(chr(10).join(links))}</pre>"


def _render_quote_expand_configs(links) -> str:
    inner = html.escape(chr(10).join(links))
    return f"<blockquote expandable>{inner}</blockquote>"


def fit_single_message(items, max_len: int = MAX_SINGLE_MSG_LEN, min_items: int = MIN_SINGLE_MSG_ITEMS):
    """
    کانفیگ‌ها را در قالب دقیقاً 1 پیام جا می‌دهد؛ اگر طول پیام از max_len بیشتر باشد،
    از انتها یکی‌یکی کم می‌کند (مثلاً از 10 به 9 یا 8) ولی اگر به کمتر از min_items
    (پیش‌فرض 8) برسد، ارسال را لغو می‌کند.
    """
    fitted = list(items)
    while len(fitted) >= min_items:
        text = _render_single_message([x["renamed_link"] for x in fitted])
        if _msg_len(text) <= max_len:
            return fitted, text
        fitted.pop()
    return [], ""


def _select_diverse_top(valid_good, top_n: int, diversify: bool = False):
    if not diversify or len(valid_good) <= top_n:
        return valid_good[:top_n]

    by_proto: dict[str, list[tuple[str, dict]]] = {}
    for k, r in valid_good:
        proto = (r.get("link", "").split("://", 1)[0] or "other").lower()
        by_proto.setdefault(proto, []).append((k, r))

    selected = []
    used_keys = set()
    proto_lists = list(by_proto.values())

    idx = 0
    while len(selected) < top_n:
        progressed = False
        for bucket in proto_lists:
            if idx < len(bucket):
                k, r = bucket[idx]
                if k not in used_keys:
                    selected.append((k, r))
                    used_keys.add(k)
                    progressed = True
                    if len(selected) >= top_n:
                        break
        if not progressed:
            break
        idx += 1

    if len(selected) < top_n:
        for k, r in valid_good:
            if k not in used_keys:
                selected.append((k, r))
                used_keys.add(k)
                if len(selected) >= top_n:
                    break

    return selected


async def _send_via_client(sender_client: TelegramClient, text: str, with_buttons: bool):
    target = await asyncio.wait_for(sender_client.get_entity(C.TARGET_CHANNEL), timeout=20)
    kwargs = {
        "parse_mode": "html",
        "link_preview": False,
    }
    if with_buttons:
        kwargs["buttons"] = REPLY_MARKUP

    for attempt in range(1, 4):
        try:
            msg = await asyncio.wait_for(
                sender_client.send_message(target, text, **kwargs),
                timeout=25,
            )
            return [msg]
        except ChatAdminRequiredError as e:
            raise RuntimeError(
                f"فرستنده در کانال مقصد ({C.TARGET_CHANNEL}) دسترسی ادمین/ارسال پست ندارد: {e}"
            ) from e
        except FloodWaitError as e:
            wait_sec = min(int(e.seconds) + 1, 60)
            log.warning("محدودیت FloodWait هنگام ارسال به کانال (%s ثانیه) - تلاش %d/3", e.seconds, attempt)
            await asyncio.sleep(wait_sec)
        except Exception as e:
            if attempt == 3:
                raise
            await asyncio.sleep(2 * attempt)
    raise RuntimeError("ارسال به کانال ناموفق بود")


async def send(user_client: TelegramClient, text: str, bot_client: TelegramClient | None = None):
    """
    اگر bot_client موجود باشد، پیام را همراه با دکمه‌های شیشه‌ای رنگی با ربات در کانال ارسال می‌کند؛
    در غیر این صورت از user_client استفاده می‌کند.
    """
    if bot_client is not None:
        try:
            return await _send_via_client(bot_client, text, with_buttons=True)
        except ChatAdminRequiredError:
            log.warning("ربات در کانال مقصد ادمین نیست؛ تلاش با اکانت کاربری ...")
        except Exception as e:
            log.warning("ارسال با ربات ناموفق بود (%s)؛ تلاش با اکانت کاربری ...", e)

    try:
        return await _send_via_client(user_client, text, with_buttons=True)
    except Exception as e:
        err_lower = str(e).lower()
        if "button" in err_lower or "markup" in err_lower or "style" in err_lower or "bot_method_invalid" in err_lower:
            log.warning("دکمه شیشه‌ای رنگی پشتیبانی نشد؛ پیام بدون دکمه ارسال می‌شود")
            return await _send_via_client(user_client, text, with_buttons=False)
        raise


async def _forward_single_target(
    client: TelegramClient,
    src_entity,
    dst_entity,
    sent_msgs,
    topic_id,
):
    msg_ids = [m.id for m in sent_msgs if getattr(m, "id", None) is not None]
    if not msg_ids:
        return

    if topic_id is not None:
        from_peer = await client.get_input_entity(src_entity)
        to_peer = await client.get_input_entity(dst_entity)
        random_ids = [int.from_bytes(os.urandom(8), "big", signed=True) for _ in msg_ids]
        req = functions.messages.ForwardMessagesRequest(
            from_peer=from_peer,
            id=msg_ids,
            random_id=random_ids,
            to_peer=to_peer,
            top_msg_id=int(topic_id),
        )
        await asyncio.wait_for(client(req), timeout=25)
    else:
        await asyncio.wait_for(
            client.forward_messages(
                dst_entity,
                sent_msgs,
                from_peer=src_entity,
            ),
            timeout=25,
        )


async def forward_to_groups(client: TelegramClient, sent_msgs):
    """پست منتشرشده را از کانال با اکانت کاربر به سوپرگروه/تاپیک و گروه‌های مقصد فوروارد می‌کند"""
    if not FORWARD_TARGETS or not sent_msgs:
        return

    try:
        src_entity = await asyncio.wait_for(client.get_entity(C.TARGET_CHANNEL), timeout=20)
    except Exception as e:
        log.warning("خطا در دریافت کانال مبدا برای فوروارد: %s", e)
        return

    for item in FORWARD_TARGETS:
        if isinstance(item, dict):
            chat_ref = item.get("chat")
            topic_id = item.get("topic_id")
        else:
            chat_ref = item
            topic_id = None

        if not chat_ref:
            continue

        try:
            dst_entity = await asyncio.wait_for(client.get_entity(chat_ref), timeout=20)
            await _forward_single_target(client, src_entity, dst_entity, sent_msgs, topic_id)
            log.info("فوروارد شد به %s (topic=%s) ✅", chat_ref, topic_id)
            await asyncio.sleep(2)
        except FloodWaitError as e:
            log.info("محدودیت FloodWait در فوروارد به %s (%s ثانیه) - نادیده گرفته شد", chat_ref, e.seconds)
            await asyncio.sleep(1)
        except Exception as e:
            log.info("محدودیت/خطا در فوروارد به %s (topic=%s) - نادیده گرفته شد: %s", chat_ref, topic_id, e)
            await asyncio.sleep(1)


async def send_mono_targets(client: TelegramClient, links, targets):
    """
    کانفیگ‌ها را بدون نمایش نام فرستنده (hide sender name) در مقصدهای مشخص‌شده ارسال می‌کند:
    - mode="mono": فقط کانفیگ‌ها به صورت Monospace (<pre>...</pre>)
    - mode="quote_expand": کانفیگ‌ها داخل Quote جمع‌شده (<blockquote expandable>...</blockquote>)
    - mode="channel_caption": متن کامل همراه با کپشن عادی داخل کانال
    اگر هر مقصد محدودیت یا خطایی داشته باشد، نادیده گرفته شده و به مقصد بعدی می‌رود.
    """
    if not targets or not links:
        return

    mono_html = _render_monospace_configs(links)
    quote_expand_html = _render_quote_expand_configs(links)
    channel_caption_html = render_channel_message(links)

    for item in targets:
        if isinstance(item, dict):
            chat_ref = item.get("chat")
            topic_id = item.get("topic_id")
            mode = (item.get("mode") or "mono").strip().lower()
        else:
            chat_ref = item
            topic_id = None
            mode = "mono"

        if not chat_ref:
            continue

        if mode == "quote_expand":
            payload = quote_expand_html
        elif mode == "channel_caption":
            payload = channel_caption_html
        else:
            payload = mono_html

        if _msg_len(payload) > 4096:
            log.info("طول متن برای %s در حالت %s از 4096 بیشتر شد - نادیده گرفته شد", chat_ref, mode)
            continue

        try:
            dst_entity = await asyncio.wait_for(client.get_entity(chat_ref), timeout=20)
            await asyncio.wait_for(
                client.send_message(
                    dst_entity,
                    payload,
                    parse_mode="html",
                    link_preview=False,
                    reply_to=topic_id,
                ),
                timeout=25,
            )
            log.info("ارسال بدون نام فرستنده (%s) انجام شد به %s ✅", mode, chat_ref)
            await asyncio.sleep(2)
        except FloodWaitError as e:
            log.info("محدودیت FloodWait برای %s (%s ثانیه) - نادیده گرفته شد", chat_ref, e.seconds)
            await asyncio.sleep(1)
        except Exception as e:
            log.info("محدودیت/خطا در ارسال به %s (mode=%s) - نادیده گرفته شد: %s", chat_ref, mode, e)
            await asyncio.sleep(1)



_CHANNEL_LINK_RE = re.compile(r"(?:vmess|vless|trojan|ss)://[^\s\"'<>]+", re.IGNORECASE)


def _extract_channel_configs(sent_msgs, fitted_items) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()

    def _add(raw_link: str) -> None:
        s = (raw_link or "").strip()
        if not s:
            return
        for m in _CHANNEL_LINK_RE.finditer(s):
            c = m.group(0).strip()
            if c not in seen:
                seen.add(c)
                found.append(c)

    if sent_msgs:
        msgs = sent_msgs if isinstance(sent_msgs, (list, tuple)) else [sent_msgs]
        for msg in msgs:
            txt = getattr(msg, "message", None) or getattr(msg, "text", None) or ""
            if txt:
                _add(txt)

    if not found and fitted_items:
        for item in fitted_items:
            if isinstance(item, dict):
                _add(item.get("renamed_link") or item.get("link") or item.get("raw_link") or "")
            elif isinstance(item, str):
                _add(item)

    if not found and os.path.isfile("/root/bot/files/best_conf_channel.txt"):
        try:
            with open("/root/bot/files/best_conf_channel.txt", "r", encoding="utf-8", errors="ignore") as cf:
                _add(cf.read())
        except Exception:
            pass

    return found


async def _sync_channel_configs_to_iran(sent_msgs, fitted_items) -> None:
    try:
        ch_links = _extract_channel_configs(sent_msgs, fitted_items)
        if not ch_links:
            log.info("کانفیگی برای همگام‌سازی با سرور ایران یافت نشد.")
            return

        rename_dir = "/root/bot/files/rename"
        in_file = os.path.join(rename_dir, "links.txt")
        out_file = os.path.join(rename_dir, "output.txt")
        script_file = os.path.join(rename_dir, "rename_flags.py")

        os.makedirs(rename_dir, exist_ok=True)
        with open(in_file, "w", encoding="utf-8") as f:
            f.write("\n".join(ch_links) + "\n")

        payload_to_iran = "\n".join(ch_links) + "\n"
        if os.path.isfile(script_file):
            proc_r = await asyncio.create_subprocess_exec(
                sys.executable,
                "rename_flags.py",
                cwd=rename_dir,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            r_out, r_err = await asyncio.wait_for(proc_r.communicate(), timeout=120.0)
            if proc_r.returncode == 0 and os.path.isfile(out_file):
                with open(out_file, "r", encoding="utf-8", errors="ignore") as of:
                    out_txt = of.read().strip()
                if out_txt:
                    payload_to_iran = out_txt + "\n"
            else:
                log.warning(
                    "rename_flags.py خروجی ناموفق داد (rc=%s): %s",
                    proc_r.returncode,
                    (r_err or r_out).decode("utf-8", errors="ignore")[-250:],
                )

        remote_cmd = "mkdir -p /root/py && cat > /root/py/links.txt && cd /root/py && python3 sc.py"
        proc_i = await asyncio.create_subprocess_exec(
            *C.IRAN_SSH,
            remote_cmd,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        i_out, i_err = await asyncio.wait_for(
            proc_i.communicate(payload_to_iran.encode("utf-8")),
            timeout=max(int(getattr(C, "REMOTE_TIMEOUT", 120)), 180),
        )
        if proc_i.returncode != 0:
            log.warning(
                "خطا در ارسال به /root/py/links.txt یا اجرای sc.py روی ایران: %s",
                i_err.decode("utf-8", errors="ignore")[-300:],
            )
            return

        if i_out:
            log.info("خروجی sc.py در ایران: %s", i_out.decode("utf-8", errors="ignore").strip()[-300:])
        log.info("کانفیگ‌های کانال با rename_flags ریمارک شدند، به /root/py/links.txt فرستاده شدند و sc.py اجرا شد ✅")
    except Exception as e:
        log.warning("خطا در جریان همگام‌سازی کانال به ایران: %s", e)


async def dispatch_after_publish(client: TelegramClient, sent_msgs, fitted_items):
    """پس از انتشار در کانال، فوروارد عادی و ارسال‌های بدون نام فرستنده را انجام می‌دهد"""
    await forward_to_groups(client, sent_msgs)
    renamed_links = [item["renamed_link"] for item in fitted_items]
    await send_mono_targets(client, renamed_links, MONO_TARGETS)
    await _sync_channel_configs_to_iran(sent_msgs, fitted_items)


async def remote_test(links):
    """لینک‌ها را به صورت نوبتی از طریق SSH به سرور ایران می‌دهد و نتیجه را می‌گیرد"""
    async with _test_lock:
        t0 = time.monotonic()
        proc = await asyncio.create_subprocess_exec(
            *C.IRAN_SSH,
            f"cd {C.IRAN_DIR} && python3 tester.py",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            out, err = await asyncio.wait_for(
                proc.communicate(json.dumps(links).encode("utf-8")),
                timeout=C.REMOTE_TIMEOUT,
            )
        except asyncio.TimeoutError:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
            raise RuntimeError("تست روی سرور ایران تایم‌اوت خورد")
        except Exception:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
            raise

        if proc.returncode != 0:
            err_tail = err.decode("utf-8", errors="ignore")[-500:]
            raise RuntimeError("تست روی سرور ایران ناموفق: " + err_tail)

        elapsed = time.monotonic() - t0
        log.debug("تست SSH برای %d کانفیگ در %.1f ثانیه انجام شد", len(links), elapsed)
        return json.loads(out.decode("utf-8", errors="ignore"))


async def _run_live_pipeline_15m(
    user_client: TelegramClient,
    bot_client: TelegramClient | None = None,
):
    """هر 15 دقیقه: استخراج لحظه‌ای ساب + منابع -> حذف تکراری و نامعتبر -> تست -> مرتب‌سازی پینگ/سرعت -> ریمارک -> ارسال فوری 10 تای اول"""
    now = time.time()
    max_age_sec = getattr(C, "MAX_AGE_HOURS", 24) * 3600

    # 1. جمع‌آوری لحظه‌ای کانفیگ‌های سابسکریپشن + کانفیگ‌های موجود در pool
    sub_links = []
    try:
        sub_links = await fetch_subscriptions()
    except Exception as e:
        log.warning("خطا در استخراج لحظه‌ای سابسکریپشن: %s", e)

    async with _state_lock:
        state.setdefault("pool", {})
        state.setdefault("sub_pool", {})
        state.setdefault("posted", {})

        state["posted"] = {
            k: t for k, t in state["posted"].items()
            if (now - float(t)) < POSTED_TTL_SECONDS
        }
        state["pool"] = {
            k: v for k, v in state["pool"].items()
            if (now - float(v.get("time", 0))) < max_age_sec
        }
        pool_links = [
            v.get("link") for v in state["pool"].values()
            if v.get("link")
        ]
        posted_keys = set(state["posted"].keys())

    raw_candidates = []
    seen_raw = set()
    for lnk in (pool_links + list(sub_links or [])):
        if not lnk or not _is_plausible_config(lnk):
            continue
        clean = lnk.strip()
        if clean in seen_raw:
            continue
        try:
            k = core.key(clean)
        except Exception:
            continue
        if not k or k in posted_keys:
            continue
        seen_raw.add(clean)
        raw_candidates.append(clean)

    if not raw_candidates:
        log.info("هیچ کانفیگ جدید/معتبری برای تست در چرخه 15 دقیقه‌ای پیدا نشد")
        return

    # 2, 3, 4. حذف تکراری/نامعتبر + تست (TCP/HTTP/Real Delay) + حذف خطا/timeout + مرتب‌سازی بر اساس delay و ping
    log.info("شروع تست لحظه‌ای %d کانفیگ (سابسکریپشن لحظه‌ای + منابع) ...", len(raw_candidates))
    good = await remote_test(raw_candidates)
    log.info("تعداد کانفیگ‌های سالم پس از تست و مرتب‌سازی: %d", len(good or []))

    if not good:
        return

    # مرتب‌سازی صریح بر اساس delay (سرعت/تاخیر) و سپس ping
    good_sorted = sorted(
        good,
        key=lambda r: (
            r.get("delay") if r.get("delay") is not None else 999999,
            r.get("ping") if r.get("ping") is not None else 999999,
        ),
    )

    alive_keys = set()
    valid_good = []
    try:
        top20 = good_sorted[:20]
        with open("/root/bot/files/top20_latest.txt", "w", encoding="utf-8") as tf:
            for idx, it in enumerate(top20, 1):
                tf.write(
                    f"{idx}. delay={it.get('delay')}ms | "
                    f"speed={it.get('speed_kbps', 0)}KB/s | "
                    f"ping={it.get('ping')}ms\n{it.get('link', '')}\n\n"
                )
    except Exception:
        pass
    for r in good_sorted:
        lnk = r.get("link")
        if not lnk:
            continue
        try:
            k = core.key(lnk)
            if k and k not in alive_keys and k not in posted_keys:
                alive_keys.add(k)
                valid_good.append((k, r))
        except Exception:
            continue

    # پاکسازی کانفیگ‌های ازرده‌شده/ناموفق از pool تا در صف باقی نمانند
    async with _state_lock:
        pool_ref = state.setdefault("pool", {})
        for k in list(pool_ref.keys()):
            if k not in alive_keys:
                pool_ref.pop(k, None)
    await schedule_save(immediate=False)

    min_required = max(int(getattr(C, "MIN_TO_POST", 10)), MIN_SINGLE_MSG_ITEMS)
    if len(valid_good) < min_required:
        log.info(
            "تعداد کانفیگ سالم (%d) کمتر از حداقل %d است؛ ارسال انجام نشد",
            len(valid_good),
            min_required,
        )
        return

    # 5 & 6. انتخاب 10 کانفیگ اول، اعمال ریمارک فعلی و ارسال فوری
    top_n = max(int(getattr(C, "TOP_N", 10)), MIN_SINGLE_MSG_ITEMS)
    top_entries = valid_good[:top_n]

    prepared = [
        {
            "key": k,
            "raw": r,
            "renamed_link": core.rename(r["link"], REMARKS[(idx - 1) % len(REMARKS)]),
        }
        for idx, (k, r) in enumerate(top_entries, 1)
    ]

    fitted, text = fit_single_message(prepared, MAX_SINGLE_MSG_LEN, MIN_SINGLE_MSG_ITEMS)
    if not fitted or len(fitted) < MIN_SINGLE_MSG_ITEMS:
        log.info("پس از قالب‌بندی پیام، تعداد کانفیگ‌ها کمتر از حد نصاب شد؛ ارسال نشد")
        return

    for item in fitted:
        r = item["raw"]
        log.info("  delay=%sms ping=%s", r.get("delay"), r.get("ping"))

    sent_msgs = await send(user_client, text, bot_client=bot_client)
    mark_channel_posted()

    async with _state_lock:
        pool_ref = state.setdefault("pool", {})
        sub_pool_ref = state.setdefault("sub_pool", {})
        posted_ref = state.setdefault("posted", {})
        for item in fitted:
            k = item["key"]
            pool_ref.pop(k, None)
            sub_pool_ref.pop(k, None)
            posted_ref[k] = now

    await schedule_save(immediate=True)
    log.info("ارسال فوری انجام شد ✅ (%d کانفیگ برتر در 1 پیام)", len(fitted))
    _save_top5_to_best_conf(fitted)
    await dispatch_after_publish(user_client, sent_msgs, fitted)


async def cycle(user_client: TelegramClient, bot_client: TelegramClient | None = None):
    await _run_live_pipeline_15m(user_client, bot_client=bot_client)


async def subscription_loop(user_client: TelegramClient, bot_client: TelegramClient | None = None):
    """دریافت و بروزرسانی دوره‌ای سابسکریپشن هم‌گام با چرخه 15 دقیقه‌ای"""
    interval_sec = 900.0
    while True:
        await asyncio.sleep(interval_sec)


def telethon_proxy():
    if not getattr(C, "TELEGRAM_PROXY", None):
        return None
    u = urlsplit(C.TELEGRAM_PROXY)
    return {
        "proxy_type": u.scheme,
        "addr": u.hostname,
        "port": u.port,
        "rdns": True,
        "username": unquote(u.username) if u.username else None,
        "password": unquote(u.password) if u.password else None,
    }

# === 3H BEST CONF RENAME & IRAN PIPELINE ===
BEST_CONF_FILE = "/root/bot/files/best_conf_channel.txt"
RENAME_DIR = "/root/bot/files/rename"
RENAME_LINKS_FILE = os.path.join(RENAME_DIR, "links.txt")
RENAME_OUTPUT_FILE = os.path.join(RENAME_DIR, "output.txt")
_three_hour_lock = asyncio.Lock()


def _extract_link_from_item(item) -> str:
    if isinstance(item, str):
        return item.strip()
    if isinstance(item, dict):
        raw_obj = item.get("raw")
        if isinstance(raw_obj, dict):
            for k in ("link", "config", "uri", "url", "raw_link"):
                val = raw_obj.get(k)
                if isinstance(val, str) and val.strip():
                    return val.strip()
        for k in ("link", "config", "uri", "url", "raw_link", "renamed_link"):
            val = item.get(k)
            if isinstance(val, str) and val.strip():
                return val.strip()
    return ""


def _save_top5_to_best_conf(fitted_items) -> None:
    """نگه‌داری سوابق انتشار در صورت نیاز (پایپلاین 3 ساعته مستقیماً از تمام سورس‌ها می‌خواند)"""
    if not fitted_items:
        return
    top5 = []
    for it in fitted_items[:5]:
        link = _extract_link_from_item(it)
        if link:
            top5.append(link)
    if not top5:
        return
    os.makedirs(os.path.dirname(BEST_CONF_FILE), exist_ok=True)
    with open(BEST_CONF_FILE, "a", encoding="utf-8") as f:
        for l in top5:
            f.write(l + "\n")


def _parse_positive_float(val):
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
        if num > 0 and num < 999990.0:
            return num
    except Exception:
        return None
    return None


def _parse_nonneg_float(val, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return default
    try:
        num = float(val)
        if num >= 0 and num < 1e12:
            return num
    except Exception:
        return default
    return default


def _stability_penalty(row: dict) -> float:
    """امتیاز منفیِ ناپایداری (0 = کاملاً پایدار و بدون خطا)"""
    if not isinstance(row, dict):
        return 100.0
    penalty = 0.0
    for flag in ("ok", "alive", "success", "stable", "passed"):
        if flag in row and row.get(flag) is False:
            penalty += 50.0
    for err_key in ("error", "err", "fail_reason", "status"):
        err_val = row.get(err_key)
        if isinstance(err_val, str) and err_val.strip().lower() in ("error", "fail", "failed", "timeout", "dead"):
            penalty += 30.0
        elif err_key != "status" and err_val:
            penalty += 20.0
    loss_val = row.get("loss") or row.get("packet_loss") or row.get("loss_rate")
    loss_num = _parse_nonneg_float(loss_val, default=0.0)
    if loss_num > 0:
        penalty += min(loss_num, 100.0)
    return penalty


def _is_xui_safe_link(link: str) -> bool:
    """حذف لینک‌های بیش‌ازحد طولانی یا دارای پارامترهای ناسازگار با پارس 3x-ui"""
    if not _is_plausible_config(link):
        return False
    s = link.strip()
    if len(s) > 650:
        return False
    lower = s.lower()
    if "mlkem768" in lower or "marambashi" in lower or "xhttp" in lower:
        return False
    if lower.startswith("vmess://"):
        import base64
        payload = s[8:].split("#", 1)[0].strip()
        padded = payload + "=" * ((4 - len(payload) % 4) % 4)
        for dec_fn in (base64.b64decode, base64.urlsafe_b64decode):
            try:
                raw_json = dec_fn(padded).decode("utf-8", errors="ignore")
                obj = json.loads(raw_json)
                if isinstance(obj, dict) and str(obj.get("net", "")).strip().lower() in ("xhttp", "splithttp"):
                    return False
                break
            except Exception:
                continue
    return True


def _filter_under_150_and_rank_top10(candidate_links: list[str], test_res) -> list[str]:
    """
    1) کانفیگ‌های با پینگ/تاخیر کمتر از 150ms را نگه می‌دارد و بقیه را حذف می‌کند.
    2) بر اساس سرعت (speed_kbps نزولی)، پایداری و تاخیر (delay/ping صعودی) مرتب می‌کند.
    3) 10 کانفیگ برتر را برمی‌گرداند.
    """
    rows = []
    if isinstance(test_res, list):
        rows = test_res
    elif isinstance(test_res, dict):
        for k in ("results", "items", "data", "configs"):
            if isinstance(test_res.get(k), list):
                rows = test_res[k]
                break

    link_to_key = {}
    for lnk in candidate_links:
        try:
            k = core.key(lnk)
            if k and k not in link_to_key:
                link_to_key[lnk] = k
        except Exception:
            continue

    qualified = []
    seen_keys = set()

    for idx, row in enumerate(rows):
        link = _extract_link_from_item(row)
        if not link and idx < len(candidate_links):
            link = candidate_links[idx]
        if not link or not _is_xui_safe_link(link):
            continue

        try:
            k = core.key(link)
        except Exception:
            continue
        if not k or k in seen_keys:
            continue

        ping_ms = None
        delay_ms = None
        speed_kbps = 0.0
        stab_pen = 100.0

        if isinstance(row, dict):
            ping_ms = _parse_positive_float(row.get("ping"))
            delay_ms = _parse_positive_float(row.get("delay"))
            stab_pen = _stability_penalty(row)
            if stab_pen >= 50.0:
                continue
            for sp_key in ("speed_kbps", "speed", "download_kbps", "dl_speed", "kbps"):
                sp_val = _parse_nonneg_float(row.get(sp_key), default=-1.0)
                if sp_val >= 0:
                    speed_kbps = sp_val
                    break

        # معیار پینگ کمتر از 150: اگر ping موجود باشد آن را و در غیر این صورت delay را می‌سنجیم
        effective_ping = ping_ms if ping_ms is not None else delay_ms
        if effective_ping is None or effective_ping >= MAX_PING_MS:
            continue

        effective_delay = delay_ms if delay_ms is not None else effective_ping
        seen_keys.add(k)

        # کلید مرتب‌سازی:
        # 1) پایداری بیشتر (کمترین جریمه)
        # 2) سرعت بیشتر (بیشترین speed_kbps -> منفی برای مرتب‌سازی صعودی)
        # 3) تاخیر/پینگ کمتر
        rank_key = (
            stab_pen,
            -speed_kbps,
            effective_delay,
            effective_ping,
            idx,
        )
        qualified.append((rank_key, link))

    qualified.sort(key=lambda x: x[0])
    return [lnk for _, lnk in qualified[:10]]


async def _collect_all_sources_links(user_client: TelegramClient | None = None) -> list[str]:
    """جمع‌آوری کانفیگ‌ها از تمام سورس‌ها (subscription ها + منابع تلگرامی/pool)"""
    now = time.time()
    max_age_sec = getattr(C, "MAX_AGE_HOURS", 24) * 3600

    # 1. دریافت لحظه‌ای از تمام لینک‌های سابسکریپشن
    sub_links = []
    try:
        sub_links = await fetch_subscriptions()
    except Exception as e:
        log.warning("خطا در جمع‌آوری سابسکریپشن‌ها در پایپلاین 3 ساعته: %s", e)

    # 2. در صورت در دسترس بودن کلاینت تلگرام، تلاش برای دریافت پیام‌های اخیر از C.SOURCES
    if user_client is not None:
        for src in getattr(C, "SOURCES", []):
            try:
                entity = await asyncio.wait_for(user_client.get_entity(src), timeout=15)
                async for msg in user_client.iter_messages(entity, limit=15):
                    await handle(msg)
            except Exception:
                continue

    # 3. ترکیب pool و sub_pool و حذف موارد منتشرشده اخیر
    async with _state_lock:
        pool_ref = state.setdefault("pool", {})
        sub_pool_ref = state.setdefault("sub_pool", {})
        posted_ref = state.setdefault("posted", {})

        posted_keys = {
            k for k, t in posted_ref.items()
            if (now - float(t)) < POSTED_TTL_SECONDS
        }
        pool_links = [
            v.get("link") for v in pool_ref.values()
            if v.get("link") and ((now - float(v.get("time", now))) <= max_age_sec * 2)
        ]
        sub_pool_links = [
            v.get("link") for v in sub_pool_ref.values()
            if v.get("link")
        ]

    merged_raw = []
    seen_links = set()
    seen_keys = set()

    for lnk in (list(sub_links or []) + pool_links + sub_pool_links):
        if not lnk or not _is_plausible_config(lnk):
            continue
        clean = lnk.strip()
        if clean in seen_links:
            continue
        try:
            k = core.key(clean)
        except Exception:
            continue
        if not k or k in seen_keys or k in posted_keys:
            continue
        seen_links.add(clean)
        seen_keys.add(k)
        merged_raw.append(clean)

    return merged_raw


async def _push_top10_to_iran_and_run_sc(top10_links: list[str]) -> None:
    # --- POOL_SYNC_START ---
    try:
        import glob as _glob, re as _re
        _pool_candidates = [l.strip() for l in (top10_links or []) if l and l.strip()]
        _link_pat = _re.compile(r"(?:vmess|vless|trojan|ss)://[^\s\"'<>]+", _re.IGNORECASE)
        for _fp in sorted(_glob.glob("/root/bot/files/*.txt")) + sorted(_glob.glob("/root/bot/**/*.txt", recursive=True)):
            if os.path.isfile(_fp) and os.path.getsize(_fp) < 2_000_000:
                try:
                    with open(_fp, "r", encoding="utf-8", errors="ignore") as _f:
                        for _m in _link_pat.finditer(_f.read()):
                            _pool_candidates.append(_m.group(0).strip())
                except Exception:
                    pass
        _pool_payload = "\n".join(_pool_candidates[:250]) + "\n"
        _pool_proc = await asyncio.create_subprocess_exec(
            *C.IRAN_SSH,
            "python3 -c \"import sys,os; p='/opt/v2ray_tester/candidates_pool.txt'; os.makedirs(os.path.dirname(p),exist_ok=True); old=[x.strip() for x in (open(p,encoding='utf-8').read().splitlines() if os.path.exists(p) else []) if x.strip()]; new=[x.strip() for x in sys.stdin.read().splitlines() if x.strip()]; seen=set(); merged=[]; [merged.append(x) or seen.add(x) for x in new+old if x not in seen]; open(p,'w',encoding='utf-8').write('\\n'.join(merged[:200])+'\\n')\"",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await asyncio.wait_for(_pool_proc.communicate(_pool_payload.encode('utf-8')), timeout=30.0)
    except Exception as _pe:
        log.warning("خطا در آپدیت candidates_pool.txt روی ایران: %s", _pe)
    # --- POOL_SYNC_END ---

    try:
        _pool_payload = "\n".join([l.strip() for l in top10_links if l.strip()]) + "\n"
        _pool_proc = await asyncio.create_subprocess_exec(
            *C.IRAN_SSH,
            "python3 -c \"import sys,os; p='/opt/v2ray_tester/candidates_pool.txt'; os.makedirs(os.path.dirname(p),exist_ok=True); old=[x.strip() for x in (open(p,encoding='utf-8').read().splitlines() if os.path.exists(p) else []) if x.strip()]; new=[x.strip() for x in sys.stdin.read().splitlines() if x.strip()]; seen=set(); merged=[]; [merged.append(x) or seen.add(x) for x in new+old if x not in seen]; open(p,'w',encoding='utf-8').write('\\n'.join(merged[:200])+'\\n')\"",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        await asyncio.wait_for(_pool_proc.communicate(_pool_payload.encode('utf-8')), timeout=30.0)
    except Exception as _pe:
        log.warning("خطا در آپدیت candidates_pool.txt روی ایران: %s", _pe)

    # --- CHANNEL_TAIL_SYNC_START ---
    try:
        import glob as _cglob, re as _cre
        _ch_pat = _cre.compile(r"(?:vmess|vless|trojan|ss)://[^\s\"'<>]+", _cre.IGNORECASE)
        _ch_last10 = []
        # اولویت با آخرین فایل‌های خروجی/لاگ تولیدشده توسط ربات
        _cand_files = sorted(
            [p for p in _cglob.glob("/root/bot/**/*.txt", recursive=True) + _cglob.glob("/root/bot/**/*.log", recursive=True) if os.path.isfile(p) and "/backups/" not in p],
            key=lambda p: os.path.getmtime(p),
            reverse=True,
        )
        for _cfp in _cand_files:
            if os.path.getsize(_cfp) < 5_000_000:
                try:
                    with open(_cfp, "r", encoding="utf-8", errors="ignore") as _cf:
                        _found = [_m.group(0).strip() for _m in _ch_pat.finditer(_cf.read())]
                        if _found:
                            _ch_last10 = _found[-10:]
                            break
                except Exception:
                    pass
        if not _ch_last10 and top10_links:
            _ch_last10 = [l.strip() for l in top10_links[-10:] if l and l.strip()]
        if _ch_last10:
            _ch_payload = "\n".join(dict.fromkeys(_ch_last10)) + "\n"
            _ch_proc = await asyncio.create_subprocess_exec(
                *C.IRAN_SSH,
                "python3 /opt/v2ray_tester/channel_remark_append.py",
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            await asyncio.wait_for(_ch_proc.communicate(_ch_payload.encode('utf-8')), timeout=30.0)
    except Exception as _ce:
        log.warning("خطا در ارسال 10 کانفیگ آخر کانال: %s", _ce)
    # --- CHANNEL_TAIL_SYNC_END ---
    gem_proc = await asyncio.create_subprocess_exec(
        *C.IRAN_SSH,
        "python3 /opt/v2ray_tester/gemini_remark.py /root/py/links.txt",
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    gem_out, gem_err = await asyncio.wait_for(gem_proc.communicate(), timeout=180.0)
    if gem_out:
        log.info("ریمارک Gemini/Backup روی ایران:\n%s", gem_out.decode("utf-8", errors="ignore").strip())
    if gem_err and gem_proc.returncode != 0:
        log.warning("خطای gemini_remark روی ایران: %s", gem_err.decode("utf-8", errors="ignore")[-250:])
    """انتقال 10 کانفیگ برتر به /root/py/links.txt در سرور ایران و اجرای sc.py"""
    payload_text = "\n".join(top10_links).strip() + "\n"

    # همگام‌سازی محلی فایل ریمارک در صورت وجود
    try:
        os.makedirs(RENAME_DIR, exist_ok=True)
        with open(RENAME_LINKS_FILE, "w", encoding="utf-8") as f:
            f.write(payload_text)
        rename_script = os.path.join(RENAME_DIR, "rename_flags.py")
        if os.path.exists(rename_script):
            proc_rename = await asyncio.create_subprocess_exec(
                sys.executable,
                "rename_flags.py",
                cwd=RENAME_DIR,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            await asyncio.wait_for(proc_rename.communicate(), timeout=120)
            if os.path.exists(RENAME_OUTPUT_FILE):
                with open(RENAME_OUTPUT_FILE, "r", encoding="utf-8") as rf:
                    out_txt = rf.read().strip()
                if out_txt:
                    payload_text = out_txt + "\n"
    except Exception as e:
        log.warning("به‌روزرسانی محلی rename نادیده گرفته شد و لیست 10 کانفیگ برتر مستقیماً ارسال می‌شود: %s", e)

    remote_cmd = (
        "mkdir -p /root/py && cat > /root/py/links.txt && cd /root/py && python3 sc.py"
    )
    proc_iran = await asyncio.create_subprocess_exec(
        *C.IRAN_SSH,
        remote_cmd,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out_i, err_i = await asyncio.wait_for(
        proc_iran.communicate(payload_text.encode("utf-8")),
        timeout=max(int(getattr(C, "REMOTE_TIMEOUT", 120)), 180),
    )
    if proc_iran.returncode != 0:
        raise RuntimeError(
            "خطا در ارسال به /root/py/links.txt یا اجرای sc.py در سرور ایران: "
            + err_i.decode("utf-8", errors="ignore")[-500:]
        )
    if out_i:
        log.info("خروجی sc.py در ایران: %s", out_i.decode("utf-8", errors="ignore").strip()[-300:])
    log.info("10 کانفیگ برتر در /root/py/links.txt سرور ایران ذخیره و sc.py اجرا شد ✅")


async def deep_verify_iran(links: list[str], top_k: int = 10) -> list[str]:
    """تست عمیق پایداری چندمرحله‌ای و سرعت دانلود واقعی با deep_verify.py روی سرور ایران"""
    if not links:
        return []
    candidates = links[:30]
    async with _test_lock:
        proc = await asyncio.create_subprocess_exec(
            *C.IRAN_SSH,
            "cd /opt/v2ray_tester && python3 /opt/v2ray_tester/deep_verify.py",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            out, err = await asyncio.wait_for(
                proc.communicate(json.dumps(candidates).encode("utf-8")),
                timeout=120.0,
            )
        except asyncio.TimeoutError:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
            log.warning("deep_verify.py تایم‌اوت خورد؛ استفاده از رتبه‌بندی مرحله اول")
            return links[:top_k]
        except Exception:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
            log.exception("خطا در اجرای deep_verify.py؛ استفاده از رتبه‌بندی مرحله اول")
            return links[:top_k]

        if proc.returncode != 0:
            log.warning("deep_verify.py با کد %s خارج شد: %s", proc.returncode, err.decode("utf-8", errors="ignore")[-300:])
            return links[:top_k]

        try:
            rows = json.loads(out.decode("utf-8", errors="ignore"))
        except Exception:
            log.warning("خروجی نامعتبر از deep_verify.py؛ استفاده از رتبه‌بندی مرحله اول")
            return links[:top_k]

    if not isinstance(rows, list):
        return links[:top_k]

    verified = []
    seen = set()
    for r in rows:
        if not isinstance(r, dict) or not r.get("ok"):
            continue
        lnk = (r.get("link") or "").strip()
        if not lnk or not _is_xui_safe_link(lnk):
            continue
        try:
            k = core.key(lnk)
        except Exception:
            k = lnk
        if k in seen:
            continue
        seen.add(k)
        score = float(r.get("score") or 0.0)
        speed = float(r.get("speed_kbps") or 0.0)
        verified.append((score, speed, lnk))

    if not verified:
        log.warning("هیچ کانفیگی در deep_verify تایید نهایی نشد؛ استفاده از رتبه‌بندی مرحله اول")
        return links[:top_k]

    verified.sort(key=lambda x: (x[0], x[1]), reverse=True)
    log.info(
        "تست عمیق (deep_verify) روی %d کانفیگ انجام شد؛ %d کانفیگ تایید شدند (بهترین سرعت: %.1f KB/s)",
        len(candidates),
        len(verified),
        verified[0][1],
    )
    return [item[2] for item in verified[:top_k]]




async def main():
    load_state()

    proxy = telethon_proxy()
    client = TelegramClient("user", C.API_ID, C.API_HASH, proxy=proxy)
    await client.start()
    await asyncio.wait_for(client.get_dialogs(), timeout=30)

    bot_client: TelegramClient | None = None
    bot_token = getattr(C, "BOT_TOKEN", None)
    if bot_token:
        try:
            bot_client = TelegramClient("bot_sender", C.API_ID, C.API_HASH, proxy=proxy)
            await bot_client.start(bot_token=bot_token)
            log.info("کلاینت ربات برای ارسال پیام‌های دکمه‌دار فعال شد ✅")
        except Exception as e:
            log.warning("فعال‌سازی کلاینت ربات ناموفق بود (%s)؛ از اکانت کاربر استفاده می‌شود", e)
            bot_client = None

    chats = []
    for src in getattr(C, "SOURCES", []):
        try:
            entity = await asyncio.wait_for(client.get_entity(src), timeout=20)
            chats.append(utils.get_peer_id(entity))
        except Exception as e:
            log.warning("منبع %s: %s", src, e)

    if not chats:
        raise SystemExit("هیچ منبع معتبری نیست")

    async def on_message(event):
        try:
            await handle(event.message)
        except Exception:
            log.exception("خطا در پردازش پیام ورودی")

    client.add_event_handler(on_message, events.NewMessage(chats=chats))
    client.add_event_handler(on_message, events.MessageEdited(chats=chats))

    backfill_limit = int(getattr(C, "BACKFILL_MESSAGES", 0))
    if backfill_limit > 0:
        for chat in chats:
            try:
                async for msg in client.iter_messages(chat, limit=backfill_limit):
                    await handle(msg)
            except Exception as e:
                log.warning("خطا در خواندن پیام‌های قبلی چت %s: %s", chat, e)

    sub_task = asyncio.create_task(subscription_loop(client, bot_client=bot_client))

    try:
        while True:
            try:
                await cycle(client, bot_client=bot_client)
            except Exception:
                log.exception("خطا در چرخه اصلی")
            await asyncio.sleep(900.0)
    finally:
        sub_task.cancel()
        await asyncio.gather(sub_task, return_exceptions=True)
        await schedule_save(immediate=True)
        if bot_client is not None:
            await bot_client.disconnect()
        await client.disconnect()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        log.info("برنامه متوقف شد.")
