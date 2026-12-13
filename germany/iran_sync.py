"""ریمارک واقعی (کشور خروجی + Gemini) روی ایران و سپس اجرای sc.py"""
import asyncio
import json
import logging

import config as C

log = logging.getLogger("bot")


async def _ssh(cmd, data, timeout):
    proc = await asyncio.create_subprocess_exec(
        *C.IRAN_SSH, cmd, stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(proc.communicate(data), timeout)
    except asyncio.TimeoutError:
        proc.kill()
        await proc.wait()
        raise RuntimeError("تایم‌اوت SSH")
    err_text = err.decode("utf-8", errors="ignore")[-600:]
    if proc.returncode != 0:
        raise RuntimeError(err_text)
    if err_text.strip():
        log.info("پیام سرور ایران: %s", err_text.strip())
    return out


async def sync_iran(links):
    if not links:
        return
    try:
        key = getattr(C, "GEMINI_API_KEY", "")
        if not key:
            log.warning("GEMINI_API_KEY تنظیم نشده؛ همه Backup می‌شوند")
        payload = json.dumps({"links": links, "key": key,
                              "model": getattr(C, "GEMINI_MODEL", "gemini-flash-latest")})
        out = await _ssh(f"cd {C.IRAN_DIR} && python3 geo_check.py", payload.encode(), 300)
        if not out.strip():
            raise RuntimeError("خروجی خالی از geo_check.py")
        await _ssh("mkdir -p /root/py && cat > /root/py/links.txt && cd /root/py && python3 sc.py", out, 180)
        log.info("ریمارک‌ها (Gemini: %d) ثبت و sc.py اجرا شد ✅", out.count(b"Gemini"))
    except Exception as e:
        log.warning("خطا در همگام‌سازی با ایران: %s", e)
