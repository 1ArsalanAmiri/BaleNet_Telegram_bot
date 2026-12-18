"""
تشخیص: /root/bot/files/venv/bin/python3 forward_doctor.py          (فقط می‌خواند)
اصلاح : /root/bot/files/venv/bin/python3 forward_doctor.py --fix
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time

BOT = "/root/bot/files"
os.chdir(BOT)
sys.path.insert(0, BOT)

if "--fix" in sys.argv:
    s = open("main.py", encoding="utf-8").read()
    new = '''    from_peer = await client.get_input_entity(src_entity)
    to_peer = await client.get_input_entity(dst_entity)
    req = functions.messages.ForwardMessagesRequest(
        from_peer=from_peer,
        id=msg_ids,
        random_id=[int.from_bytes(os.urandom(8), "big", signed=True) for _ in msg_ids],
        to_peer=to_peer,
        top_msg_id=int(topic_id) if topic_id is not None else None,
    )
    await asyncio.wait_for(client(req), timeout=25)


'''
    s, n = re.subn(r"    if topic_id is not None:\n        from_peer = await client\.get_input_entity\(src_entity\).*?(?=async def forward_to_groups)",
                   lambda m: new, s, flags=re.S)
    if n != 1:
        raise SystemExit("پیدا نشد؛ چیزی تغییر نکرد (شاید قبلاً اعمال شده)")
    compile(s, "main.py", "exec")
    shutil.copy2("main.py", "main.py.doctor")
    open("main.py", "w", encoding="utf-8").write(s)
    print("OK ✅ فوروارد کانفیگ حالا مثل پروکسی با شناسه پیام انجام می‌شود؛ ربات را ری‌استارت کنید")
    sys.exit()

import config as C
import extras
import proxy_relay
import main

now = time.time()
ago = lambda t: "هیچ‌وقت" if not t else f"{int((now - t) / 60)} دقیقه پیش"


def load(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


try:
    import control
    ctl = control.get()
except Exception:
    control, ctl = None, {"groups_on": True}

guard = extras.guard
pause_min = max(0, guard["pause_until"] - now) / 60
if control and ctl.get("unpause", 0) > guard.get("unpaused_at", 0):
    pause_min = 0
budget = extras.budget()
service = subprocess.run(["systemctl", "is-active", "v2raybot"], capture_output=True, text=True).stdout.strip()

print("════ شرایط کلی ════")
print(f"سرویس ربات:              {service or '؟'}")
print(f"session اکانت دوم:        {'هست' if os.path.exists('forwarder.session') else '❌ نیست'}")
print(f"فوروارد گروه‌ها در پنل:    {'روشن' if ctl.get('groups_on') else '❌ خاموش'}")
print(f"توقف محافظ:              {'❌ %.0f دقیقه دیگر' % pause_min if pause_min else 'ندارد'}")
print(f"سقف ساعتی:               {budget} از {extras.MAX_PER_HOUR if hasattr(extras, 'MAX_PER_HOUR') else '؟'} باقی‌مانده")
print(f"cooldown کانفیگ/پروکسی:   {extras.GROUP_COOLDOWN / 3600:g}h / {proxy_relay.COOLDOWN / 3600:g}h")
print(f"مسدودهای موقت:           {list(guard['blocked']) or 'ندارد'}")


def cfg_state(item):
    name = str(item["chat"]).lower()
    if name not in extras.ALLOWED:
        return "در ALLOWED_GROUPS نیست"
    if name in guard["blocked"]:
        return "مسدود موقت (ارسال بسته بوده)"
    last, wait = guard["last"].get(name, 0), extras.GROUP_COOLDOWN
    if name in extras.FAST:
        last, wait = max(last, guard["last"].get("proxy:" + name, 0)), extras.FAST[name]
    left = wait - (now - last)
    return f"cooldown {left / 60:.0f} دقیقه" if left > 0 else "آماده"


print("\n════ کانفیگ (آخرین ارسال به گروه‌ها) ════")
ready = 0
for item in main.FORWARD_TARGETS + main.MONO_TARGETS:
    state = cfg_state(item)
    ready += state == "آماده"
    if state != "در ALLOWED_GROUPS نیست":
        print(f"  {str(item['chat'])[:38]:38} {state}")
print(f"  → آماده: {ready}")

print("\n════ پروکسی ════")
post = load("proxy_outbox.json")
state = load("proxy_relay.json", {})
if post:
    print(f"آخرین پست پروکسی: {ago(post['time'])} (id={post['id']}) | ارسال‌شده به {len(state.get('done', [])) if state.get('sent') == post['id'] else 0} گروه")
    if now - post["time"] > 3600:
        print("  ⚠️ پست بیش از یک ساعت قدیمی است؛ تا پست بعدی چیزی فوروارد نمی‌شود")
else:
    print("هنوز پستی ثبت نشده")
for item in proxy_relay.TARGETS:
    name = str(item["chat"]).lower()
    done = state.get("sent") == (post or {}).get("id") and name in state.get("done", [])
    due = proxy_relay.is_due(name)
    print(f"  {str(item['chat'])[:38]:38} {'انجام شده' if done else ('آماده' if due else 'cooldown')}")

print("\n════ رویدادهای ۲ ساعت اخیر ════")
log = subprocess.run("journalctl -u v2raybot --since '2 hours ago' --no-pager -o cat", shell=True,
                     capture_output=True, text=True).stdout.splitlines()
keep = [x[:160] for x in log if re.search("فرستاده شد|ارسال شد به|ناموفق|خطا در ارسال|متوقف|توقف|کار قبلی|Traceback|ERROR", x)]
print("\n".join(keep[-18:]) or "رویدادی ثبت نشده")

print("\n════ نتیجه ════")
if not os.path.exists("forwarder.session"):
    print("❌ اکانت دوم وارد نشده: login_forwarder.py را اجرا کنید")
elif not ctl.get("groups_on"):
    print("❌ فوروارد گروه‌ها در پنل خاموش است")
elif pause_min:
    print(f"❌ علت: توقف محافظ، {pause_min:.0f} دقیقه دیگر؛ تلگرام ارسال این اکانت را محدود کرده بود")
elif budget <= 0:
    print("⏳ سقف ارسال این ساعت پر شده؛ ساعت بعد ادامه می‌یابد")
elif not ready and not any(proxy_relay.is_due(str(i['chat']).lower()) for i in proxy_relay.TARGETS):
    print("⏳ همه گروه‌ها در cooldown هستند؛ این طبیعی است")
else:
    print("✅ هیچ مانعی نیست؛ ارسال با پست بعدی انجام می‌شود. اگر نشد، خط‌های «ناموفق» بالا را بفرستید")
