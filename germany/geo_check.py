"""
روی سرور ایران. ورودی stdin: {"links": [...], "key": "...", "model": "..."}
خروجی: لینک‌ها با ریمارک «پرچم | Gemini» یا «پرچم | Backup»
کشور از IP خروجی خود کانفیگ گرفته می‌شود، نه آدرس سرور.
"""
import asyncio
import json
import os
import sys
import tempfile
import time
from urllib.parse import quote

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BASE, "lib"))
os.chdir(BASE)

import aiohttp
from aiohttp_socks import ProxyConnector

import config as C
import core

CACHE_FILE = "gemini_cache.json"
CACHE_TTL = 12 * 3600
# ipinfo اول، چون مسیرش به ترافیک گوگل نزدیک‌تر است (کانفیگ‌های Worker مسیر جدا برای Cloudflare دارند)
GEO_URLS = (("https://ipinfo.io/json", "ip", "country"),
            ("http://ip-api.com/json", "query", "countryCode"))
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/130.0 Safari/537.36"}

try:
    with open(CACHE_FILE, encoding="utf-8") as f:
        cache = json.load(f)
except Exception:
    cache = {}


def flag(code):
    if not code or len(code) != 2 or not code.isalpha():
        return "🌐"
    return "".join(chr(0x1F1E6 + ord(c) - ord("A")) for c in code.upper())


async def exit_info(session):
    for url, ip_field, cc_field in GEO_URLS:
        try:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=8)) as r:
                data = await r.json(content_type=None)
            if data.get(cc_field):
                return data.get(ip_field), data[cc_field]
        except Exception:
            continue
    return None, None


async def gemini_ok(session, ip, key, model):
    """True فقط وقتی سایت باز شود و Gemini واقعاً جواب بدهد"""
    hit = cache.get(ip)
    if hit and time.time() - hit[1] < CACHE_TTL:
        return hit[0]
    if not key:
        return False
    try:
        async with session.get("https://gemini.google.com/app",
                               timeout=aiohttp.ClientTimeout(total=12)) as r:
            url = str(r.url)
            if r.status != 200 or "available-regions" in url or "/sorry" in url:
                cache[ip] = [False, time.time()]
                return False

        api = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        body = {"contents": [{"parts": [{"text": "Reply with the single word OK"}]}]}
        async with session.post(api, json=body, headers={"x-goog-api-key": key},
                                timeout=aiohttp.ClientTimeout(total=25)) as r:
            status, data = r.status, await r.json(content_type=None)
        if status == 200:
            parts = data["candidates"][0]["content"]["parts"]
            ok = any(p.get("text", "").strip() for p in parts)
        else:
            message = str(data.get("error", {}).get("message", ""))[:150]
            print(f"gemini {ip}: {status} {message}", file=sys.stderr)
            if "location is not supported" not in message:
                return False  # مشکل کلید یا سهمیه: نتیجه ذخیره نشود
            ok = False
        cache[ip] = [ok, time.time()]
        return ok
    except Exception as e:
        print(f"gemini {ip}: {type(e).__name__}", file=sys.stderr)
        return False


async def check(link, key, model, sem):
    country, ok, proc, path = None, False, None, None
    async with sem:
        try:
            engine, ob, _, _ = core.parse(link)
            port = core.free_port()
            fd, path = tempfile.mkstemp(suffix=".json")
            with os.fdopen(fd, "w") as f:
                json.dump(core.core_config(engine, ob, port), f)
            proc = await asyncio.create_subprocess_exec(
                C.XRAY_PATH if engine == "xray" else C.SINGBOX_PATH, "run", "-c", path,
                stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
            await core.wait_port(port, proc)
            conn = ProxyConnector.from_url(f"socks5://127.0.0.1:{port}", rdns=True)
            async with aiohttp.ClientSession(connector=conn, headers=UA) as s:
                ip, country = await exit_info(s)
                if ip:
                    ok = await gemini_ok(s, ip, key, model)
        except Exception as e:
            print(f"check failed: {type(e).__name__}", file=sys.stderr)
        finally:
            if proc and proc.returncode is None:
                proc.kill()
                await proc.wait()
            if path and os.path.exists(path):
                os.unlink(path)

    remark = f"{flag(country)} | {'Gemini' if ok else 'Backup'}"
    try:
        out = core.rename(link, remark)
    except Exception:
        return link
    # sc.py ریمارک را از بعد # می‌خواند (برای vmess هم لازم است)
    return out + "#" + quote(remark) if out.lower().startswith("vmess://") else out


async def run(data):
    sem = asyncio.Semaphore(3)
    return await asyncio.gather(*(check(x, data.get("key"), data.get("model"), sem)
                                  for x in data["links"]))


if __name__ == "__main__":
    data = json.load(sys.stdin)
    results = asyncio.run(run(data))
    with open(CACHE_FILE, "w", encoding="utf-8") as f:
        json.dump({k: v for k, v in cache.items() if time.time() - v[1] < CACHE_TTL}, f)
    print("\n".join(results))
