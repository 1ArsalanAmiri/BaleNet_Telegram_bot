import re, shutil
from pathlib import Path

BOT = Path("/root/bot/files")
main, conf = BOT / "main.py", BOT / "config.py"
s = main.read_text(encoding="utf-8")

if "def _visible_len" not in s:
    raise SystemExit("اول fix2.py را اجرا کنید")
if "import extras" in s:
    raise SystemExit("قبلاً اعمال شده")

def sub(old, new):
    global s
    if s.count(old) != 1:
        raise SystemExit(f"پیدا نشد، چیزی تغییر نکرد: {old.strip()[:60]}")
    s = s.replace(old, new)

sub("import config as C\nimport core\n", "import config as C\nimport core\nimport extras\n")
sub('        posted_keys = set(state["posted"].keys())\n',
    '        posted_keys = extras.recently_posted(state["posted"], now)\n')
sub("    good = await remote_test(raw_candidates)\n",
    "    raw_candidates = extras.skip_dead(raw_candidates, core.key)\n"
    "    good = await remote_test(raw_candidates)\n")
sub('    log.info("تعداد کانفیگ‌های سالم پس از تست',
    '    extras.remember_dead(tested_links, good, core.key)\n    log.info("تعداد کانفیگ‌های سالم پس از تست')
sub("    top_entries += [e for e in valid_good if e[0] not in chosen]\n",
    "    top_entries += [e for e in valid_good if e[0] not in chosen]\n"
    '    top_entries = extras.limit_reposts(top_entries, chosen, state["posted"])\n')
sub("    mark_channel_posted()\n\n", "    mark_channel_posted()\n    extras.note_post()\n\n")
sub("    await forward_to_groups(client, sent_msgs)\n", "")
sub("    await send_mono_targets(client, renamed_links, MONO_TARGETS)\n",
    "    await extras.safe_dispatch(\n"
    "        client, sent_msgs, renamed_links, C.TARGET_CHANNEL, FORWARD_TARGETS, MONO_TARGETS,\n"
    "        _forward_single_target,\n"
    '        {"mono": _render_monospace_configs, "quote_expand": _render_quote_expand_configs,\n'
    '         "channel_caption": render_channel_message},\n'
    "    )\n")
sub("    sub_task = asyncio.create_task(subscription_loop(client, bot_client=bot_client))\n",
    "    sub_task = asyncio.create_task(subscription_loop(client, bot_client=bot_client))\n"
    "    watch_task = asyncio.create_task(extras.watchdog())\n")
compile(s, str(main), "exec")

# حذف منبع خراب
c = conf.read_text(encoding="utf-8")
c2, n = re.subn(r"""(["']?)-1002856641168\b\1[ \t]*,?""", "", c)
compile(c2, str(conf), "exec")

shutil.copy2(main, f"{main}.bak3")
shutil.copy2(conf, f"{conf}.bak3")
shutil.copy2(Path(__file__).with_name("extras.py"), BOT / "extras.py")
main.write_text(s, encoding="utf-8")
conf.write_text(c2, encoding="utf-8")
print("OK", "| منبع خراب حذف شد" if n else "| منبع در config.py پیدا نشد")
