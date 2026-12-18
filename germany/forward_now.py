"""
فوروارد آخرین پیام کانال به گروه‌های پروکسی، با همان مسیر کد سرویس.
اگر گیر کند، خطی که در آن گیر کرده چاپ می‌شود.
اجرا: /root/bot/files/venv/bin/python3 forward_now.py
"""
import asyncio
import logging
import os
import subprocess
import sys
import time

BOT = os.getenv("BOT_DIR", "/root/bot/files")
os.chdir(BOT)
sys.path.insert(0, BOT)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
for noisy in ("telethon", "asyncio"):
    logging.getLogger(noisy).setLevel(logging.ERROR)


def sh(cmd):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True).stdout.strip()


async def latest_post(client, channel):
    import extras
    src = await asyncio.wait_for(extras.resolve(client, channel), 45)
    messages = await asyncio.wait_for(client.get_messages(src, limit=1), 45)
    return {"channel": channel, "id": messages[0].id, "time": time.time()}


async def phase_relay(client, post, forwarder, timeout=270):
    """همان مسیر سرویس: forwarder.forward_post"""
    done = []
    before = time.time()
    task = asyncio.create_task(forwarder.forward_post(None, post, done))
    finished, _ = await asyncio.wait({task}, timeout=timeout)
    if not finished:
        print("\n❌ گیر کرد! دقیقاً اینجا منتظر مانده:")
        coro = task.get_coro()
        while coro is not None:  # زنجیره await تا عمیق‌ترین نقطه
            frame = getattr(coro, "cr_frame", None)
            if frame is not None:
                print(f"  {os.path.basename(frame.f_code.co_filename)}:{frame.f_lineno}  {frame.f_code.co_name}")
            coro = getattr(coro, "cr_await", None)
        task.cancel()
    elif task.exception():
        print("\n❌ خطا:", repr(task.exception()))
    print(f"مسیر سرویس: {len(done)} گروه پردازش شد ({time.time() - before:.0f}s)")
    return len(done)


async def phase_direct(client, post, extras, targets, functions, pause=20):
    """روش مستقیم؛ فقط اگر مسیر سرویس چیزی نفرستاد"""
    from telethon import errors
    sent = 0
    src = await extras.resolve(client, post["channel"])
    for item in targets:
        name = str(item["chat"]).lower()
        try:
            dst = await asyncio.wait_for(extras.resolve(client, item["chat"]), 45)
            await asyncio.wait_for(client(functions.messages.ForwardMessagesRequest(
                from_peer=src, id=[post["id"]],
                random_id=[int.from_bytes(os.urandom(8), "big", signed=True)], to_peer=dst,
                top_msg_id=item.get("topic"), drop_author=item.get("hide") or None)), 45)
            print("✅ فرستاده شد:", item["chat"])
            extras.guard["last"]["proxy:" + name] = time.time()
            extras._save("guard.json", extras.guard)
            sent += 1
        except (errors.FloodWaitError, errors.PeerFloodError, errors.UserBannedInChannelError) as e:
            print("⛔️ توقف فوری، تلگرام محدودیت داد:", type(e).__name__)
            break
        except Exception as e:
            print("❌", item["chat"], type(e).__name__, str(e)[:80])
        await asyncio.sleep(pause)
    return sent


def main():
    sh("systemctl stop v2raybot")
    try:
        import extras
        import forwarder
        import proxy_relay
        from telethon.tl import functions

        async def run():
            client = await forwarder.get_client()
            if not client:
                print("❌ اکانت دوم وصل نشد")
                return
            post = await latest_post(client, "@Balenet")
            print(f"آخرین پیام کانال: id={post['id']}")
            if await phase_relay(client, post, forwarder) == 0:
                print("\n── روش مستقیم ──")
                sent = await phase_direct(client, post, extras, proxy_relay.TARGETS, functions)
                print(f"روش مستقیم: {sent} گروه")
            await client.disconnect()

        asyncio.run(run())
    finally:
        sh("systemctl start v2raybot")
        print("\nسرویس دوباره روشن شد")


if __name__ == "__main__":
    main()
