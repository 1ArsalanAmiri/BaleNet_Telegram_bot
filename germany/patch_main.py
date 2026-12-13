#!/usr/bin/env python3
"""اصلاحات germany/main.py  |  اجرا:  python3 patch_main.py /path/to/main.py"""
import shutil
import sys
from pathlib import Path

CHANGES = [
    ("import os\nimport re\n",
     "import os\nimport random\nimport re\n"),
    # متغیر تعریف‌نشده
    ("STATE_SAVE_DELAY = 2.0\n",
     'STATE_SAVE_DELAY = 2.0\nMAX_PING_MS = float(getattr(C, "MAX_PING_MS", 150))\n'),
    # hy2/tuic هم به ایران همگام شوند
    ('_CHANNEL_LINK_RE = re.compile(r"(?:vmess|vless|trojan|ss)://',
     '_CHANNEL_LINK_RE = re.compile(r"(?:vmess|vless|trojan|ss|hysteria2|hy2|tuic)://'),
    # سقف زمانی تستر
    ('f"cd {C.IRAN_DIR} && python3 tester.py",',
     'f"cd {C.IRAN_DIR} && TEST_BUDGET={max(int(C.REMOTE_TIMEOUT * 0.75), 10)} REPORT_TESTED=1 python3 tester.py",'),
    # تا همه سابسکریپشن‌ها به مرور تست شوند
    ("    raw_candidates = []\n    seen_raw = set()\n",
     "    sub_links = list(sub_links or [])\n    random.shuffle(sub_links)\n"
     "    raw_candidates = []\n    seen_raw = set()\n"),
    ("    good = await remote_test(raw_candidates)\n",
     "    good = await remote_test(raw_candidates)\n"
     "    if isinstance(good, dict):\n"
     '        tested_links, good = good.get("tested") or [], good.get("good") or []\n'
     "    else:\n"
     "        tested_links = raw_candidates\n"
     "    tested_keys = set()\n"
     "    for lnk in tested_links:\n"
     "        try:\n"
     "            tested_keys.add(core.key(lnk))\n"
     "        except Exception:\n"
     "            continue\n"),
    # فقط کانفیگ‌هایی که واقعاً تست و رد شده‌اند از صف حذف شوند
    ("            if k not in alive_keys:\n                pool_ref.pop(k, None)\n",
     "            if k in tested_keys and k not in alive_keys:\n                pool_ref.pop(k, None)\n"),
    # فعال‌سازی deep_verify
    ("    top_entries = valid_good[:top_n]\n",
     '    by_link = {r["link"]: (k, r) for k, r in valid_good}\n'
     "    verified = await deep_verify_iran(list(by_link)[:30], top_k=top_n)\n"
     "    top_entries = [by_link[x] for x in verified if x in by_link]\n"
     "    chosen = {k for k, _ in top_entries}\n"
     "    top_entries += [e for e in valid_good if e[0] not in chosen][: top_n - len(top_entries)]\n"),
    ('"cd /opt/v2ray_tester && python3 /opt/v2ray_tester/deep_verify.py",',
     'f"cd {C.IRAN_DIR} && python3 deep_verify.py",'),
    ("if not lnk or not _is_xui_safe_link(lnk):\n            continue\n        try:\n            k = core.key(lnk)\n        except Exception:\n            k = lnk\n",
     "if not lnk:\n            continue\n        try:\n            k = core.key(lnk)\n        except Exception:\n            k = lnk\n"),
]


def main():
    path = Path(sys.argv[1] if len(sys.argv) > 1 else "main.py")
    text = path.read_text(encoding="utf-8")
    for number, (old, new) in enumerate(CHANGES, 1):
        count = text.count(old)
        if count != 1:
            sys.exit(f"تغییر شماره {number}: {count} مورد پیدا شد (باید ۱ باشد). فایل دست نخورد.")
        text = text.replace(old, new)
    compile(text, str(path), "exec")
    shutil.copy2(path, f"{path}.bak")
    path.write_text(text, encoding="utf-8")
    print(f"انجام شد ✅ نسخه قبلی: {path}.bak")


if __name__ == "__main__":
    main()
