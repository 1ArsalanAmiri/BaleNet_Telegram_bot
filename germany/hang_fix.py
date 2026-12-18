"""اجرا: /root/bot/files/venv/bin/python3 hang_fix.py  (همه‌چیز یا هیچ‌چیز)"""
import os
import shutil
import sys

BOT = sys.argv[1] if len(sys.argv) > 1 else "/root/bot/files"
os.chdir(BOT)

FORWARD_REQ_OLD = "                await client(functions.messages.ForwardMessagesRequest(\n"
FORWARD_REQ_NEW = "                await asyncio.wait_for(client(functions.messages.ForwardMessagesRequest(\n"
FORWARD_END_OLD = '                    drop_author=item.get("hide") or None,\n                ))\n'
FORWARD_END_NEW = '                    drop_author=item.get("hide") or None,\n                )), 45)\n'
BUDGET_OLD = "            if extras.budget() <= 0:\n                return\n"
BUDGET_NEW = ('            if extras.budget() <= 0:\n                log.info("سقف ارسال این ساعت پر است")\n'
              "                return\n")
CONN_OLD = "            except ConnectionError:\n                return\n"
CONN_NEW = ('            except (ConnectionError, asyncio.TimeoutError):\n'
            '                log.warning("ارسال به %s: قطع اتصال یا تایم‌اوت", ref)\n                return\n')

CHANGES = {
    "proxy_relay.py": [
        (FORWARD_REQ_OLD, FORWARD_REQ_NEW), (FORWARD_END_OLD, FORWARD_END_NEW),
        (BUDGET_OLD, BUDGET_NEW), (CONN_OLD, CONN_NEW),
        ('                    state = {"sent": post["id"], "done": []}\n',
         '                    state = {"sent": post["id"], "done": []}\n'
         '                    log.info("پست پروکسی جدید (id=%s)؛ شروع فوروارد", post["id"])\n'),
    ],
    "npv_relay.py": [
        (FORWARD_REQ_OLD, FORWARD_REQ_NEW), (FORWARD_END_OLD, FORWARD_END_NEW),
        (BUDGET_OLD, BUDGET_NEW), (CONN_OLD, CONN_NEW),
    ],
    "extras.py": [
        ("        if budget() <= 0:\n            return\n        try:\n            dst = await resolve(client, ref)\n",
         '        if budget() <= 0:\n            log.info("سقف ارسال این ساعت پر است")\n            return\n'
         "        try:\n            dst = await asyncio.wait_for(resolve(client, ref), 45)\n"),
        ("                await forward_one(client, src, dst, sent_msgs, topic)\n",
         "                await asyncio.wait_for(forward_one(client, src, dst, sent_msgs, topic), 60)\n"),
        ('                await client.send_message(dst, render(links), parse_mode="html",\n'
         "                                          link_preview=False, reply_to=topic)\n",
         '                await asyncio.wait_for(client.send_message(\n'
         '                    dst, render(links), parse_mode="html", link_preview=False, reply_to=topic), 45)\n'),
        ("        except errors.SlowModeWaitError:\n            guard[\"last\"][name] = time.time()\n",
         '        except (ConnectionError, asyncio.TimeoutError):\n'
         '            log.warning("ارسال به %s: قطع اتصال یا تایم‌اوت", ref)\n            return\n'
         "        except errors.SlowModeWaitError:\n            guard[\"last\"][name] = time.time()\n"),
        ('    jobs = [("forward", x)', '    log.info("شروع ارسال گروهی")\n    jobs = [("forward", x)'),
        ("_tasks = {}\n", "_tasks = {}\n_started = {}\n"),
        ('    if name in _tasks and not _tasks[name].done():\n'
         '        coro.close()\n'
         '        log.info("کار قبلی «%s» هنوز تمام نشده؛ این دور رد شد", name)\n'
         '        return\n',
         '    old = _tasks.get(name)\n'
         '    if old and not old.done():\n'
         '        if time.time() - _started.get(name, 0) < 900:\n'
         '            coro.close()\n'
         '            log.info("کار قبلی «%s» هنوز تمام نشده؛ این دور رد شد", name)\n'
         '            return\n'
         '        old.cancel()  # بیش از ۱۵ دقیقه گیر کرده\n'
         '        log.warning("کار «%s» گیر کرده بود و لغو شد", name)\n'),
        ("    _tasks[name] = task\n", "    _tasks[name] = task\n    _started[name] = time.time()\n"),
    ],
    "forwarder.py": [
        ("import logging\nimport os\n", "import asyncio\nimport logging\nimport os\n"),
        ("        await _client.connect()\n",
         "        await asyncio.wait_for(_client.connect(), 60)\n"),
        ("        client = make_client()\n"
         "        await client.connect()\n"
         "        if not await client.is_user_authorized():\n"
         "            await client.disconnect()\n"
         '            log.warning("session اکانت فوروارد معتبر نیست")\n'
         "            return None\n"
         "        await client.get_dialogs()\n"
         "        _client = client\n",
         "        client = make_client()\n"
         "        try:\n"
         "            await asyncio.wait_for(client.connect(), 60)\n"
         "            if not await asyncio.wait_for(client.is_user_authorized(), 30):\n"
         "                await client.disconnect()\n"
         '                log.warning("session اکانت فوروارد معتبر نیست")\n'
         "                return None\n"
         "            await asyncio.wait_for(client.get_dialogs(), 120)\n"
         "        except Exception as e:\n"
         '            log.warning("اتصال اکانت فوروارد برقرار نشد: %s", type(e).__name__)\n'
         "            try:\n"
         "                await client.disconnect()\n"
         "            except Exception:\n"
         "                pass\n"
         "            return None\n"
         "        _client = client\n"),
    ],
}

out = {}
for name, changes in CHANGES.items():
    try:
        s = open(name, encoding="utf-8").read()
    except FileNotFoundError:
        if name == "npv_relay.py":
            continue
        raise
    if "asyncio.wait_for(client.get_dialogs()" in s or "_started" in s or "), 45)" in s:
        raise SystemExit("قبلاً اعمال شده")
    for old, new in changes:
        if s.count(old) != 1:
            raise SystemExit(f"{name}: پیدا نشد، چیزی تغییر نکرد:\n{old}")
        s = s.replace(old, new)
    compile(s, name, "exec")
    out[name] = s
for name, s in out.items():
    shutil.copy2(name, name + ".hang")
    open(name, "w", encoding="utf-8").write(s)
print("OK ✅", list(out))
