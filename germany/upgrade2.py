import shutil
import subprocess
import sys
from pathlib import Path

BOT = Path("/root/bot/files")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(BOT))
import config as C

main = BOT / "main.py"
s = main.read_text(encoding="utf-8")
if "import iran_sync" in s:
    raise SystemExit("قبلاً اعمال شده")

def sub(old, new):
    global s
    if s.count(old) != 1:
        raise SystemExit(f"پیدا نشد، چیزی تغییر نکرد: {old.strip()}")
    s = s.replace(old, new)

sub("import extras\n", "import extras\nimport iran_sync\n")
sub("    await _sync_channel_configs_to_iran(sent_msgs, fitted_items)\n", "")
sub("    await extras.safe_dispatch(\n",
    "    await iran_sync.sync_iran(_extract_channel_configs(sent_msgs, fitted_items))\n"
    "    await extras.safe_dispatch(\n")
compile(s, str(main), "exec")

# اول فایل روی ایران، بعد تغییر آلمان
subprocess.run([*C.IRAN_SSH, f"cd {C.IRAN_DIR} && cat > geo_check.py"],
               input=(HERE / "geo_check.py").read_bytes(), check=True)

shutil.copy2(main, f"{main}.bak5")
shutil.copy2(HERE / "iran_sync.py", BOT / "iran_sync.py")
main.write_text(s, encoding="utf-8")
with open(BOT / "config.py", "a", encoding="utf-8") as f:
    f.write("\nGROUP_COOLDOWN_HOURS = 4\nGROUP_SEND_PAUSE = 20\n")
print("OK")
