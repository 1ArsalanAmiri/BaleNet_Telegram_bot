#!/usr/bin/env python3
"""
مدیریت External Links در پنل 3x-ui (سنایی) v3.7.0
پشتیبانی از حالت تکی (--email)، همه کلاینت‌ها (--all) و مانیتورینگ مداوم (--watch).
"""

import argparse
import os
import signal
import sys
import time
import urllib.parse
from pathlib import Path

import requests

# اطمینان از چاپ لحظه‌ای لاگ‌ها (مناسب برای systemd / journalctl)
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(line_buffering=True)

BASE_URL = os.getenv("XUI_BASE_URL", "https://d3.clmusic.ir:8080/z5URMzAmqAVdFFfmIL").rstrip("/")
API_TOKEN = os.getenv("XUI_API_TOKEN", "0J8D35z6bbYQzc0F7pavqYI0iBk6HQkjBsSsPF3GoHp3cZFz")
LINKS_FILE = Path(__file__).resolve().parent / "links.txt"

SUPPORTED_SCHEMES = ("vless://", "vmess://", "trojan://", "ss://", "hysteria2://", "hy2://", "tuic://", "wireguard://")

RUNNING = True


def _handle_stop(signum, _frame):
    global RUNNING
    RUNNING = False
    print(f"[info] دریافت سیگنال {signum}، خروج ایمن...", flush=True)


signal.signal(signal.SIGTERM, _handle_stop)
signal.signal(signal.SIGINT, _handle_stop)


def build_session() -> requests.Session:
    s = requests.Session()
    s.headers.update({
        "Authorization": f"Bearer {API_TOKEN}",
        "Accept": "application/json",
    })
    return s


SESSION = build_session()


def extract_remark_from_link(link: str) -> str:
    if "#" in link:
        raw_remark = link.split("#", 1)[1].strip()
        if raw_remark:
            try:
                decoded = urllib.parse.unquote(raw_remark).strip()
                if decoded:
                    return decoded
            except Exception:
                pass
            return raw_remark
    return "Backup"


def load_links_from_file(path: Path) -> list[tuple[str, str]]:
    if not path.exists():
        raise FileNotFoundError(f"فایل لینک‌ها پیدا نشد: {path}")

    links: list[tuple[str, str]] = []
    with path.open("r", encoding="utf-8") as f:
        for line_num, raw_line in enumerate(f, start=1):
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue

            if "|" in line:
                remark, _, value = line.partition("|")
                remark = remark.strip() or extract_remark_from_link(value.strip())
                value = value.strip()
            else:
                value = line
                remark = extract_remark_from_link(value)

            if not value.lower().startswith(SUPPORTED_SCHEMES):
                print(f"[!] خط {line_num} لینک معتبری نیست و رد شد: {line[:60]}...")
                continue

            links.append((remark, value))

    if not links:
        raise ValueError(f"هیچ لینک معتبری داخل {path} پیدا نشد.")

    return links


def build_external_links(links: list[tuple[str, str]]) -> list[dict]:
    return [
        {
            "kind": "link",
            "enable": True,
            "expiryTime": 0,
            "namePrefix": "",
            "remark": remark,
            "value": value,
        }
        for remark, value in links
    ]


def get_all_emails() -> list[str]:
    emails: list[str] = []
    seen: set[str] = set()
    page = 1
    page_size = 100

    while True:
        r = SESSION.get(
            f"{BASE_URL}/panel/api/clients/list/paged",
            params={"page": page, "pageSize": page_size, "sort": "remaining", "order": "descend"},
            timeout=15,
        )
        r.raise_for_status()
        resp = r.json()

        if isinstance(resp, dict) and resp.get("success") is False:
            raise RuntimeError(f"خطای API در دریافت کلاینت‌ها: {resp.get('msg')}")

        obj = resp.get("obj", resp) if isinstance(resp, dict) else resp

        if isinstance(obj, list):
            items = obj
            total = None
        elif isinstance(obj, dict):
            raw_items = obj.get("items")
            if raw_items is None:
                raw_items = obj.get("list")
            if raw_items is None:
                raw_items = obj.get("data")
            items = raw_items if isinstance(raw_items, list) else []
            total = obj.get("total") or obj.get("totalCount") or obj.get("count")
        else:
            items = []
            total = None

        if not items:
            break

        for entry in items:
            if not isinstance(entry, dict):
                continue
            client = entry.get("client")
            if not isinstance(client, dict):
                client = entry
            email = client.get("email")
            if isinstance(email, str):
                email = email.strip()
                if email and email not in seen:
                    seen.add(email)
                    emails.append(email)

        if total is not None and len(seen) >= int(total):
            break
        if len(items) < page_size:
            break
        page += 1

    return emails


def set_external_links(email: str, ext_links: list[dict]) -> bool:
    safe_email = urllib.parse.quote(email, safe="")
    url = f"{BASE_URL}/panel/api/clients/{safe_email}/externalLinks"
    try:
        r = SESSION.post(url, json={"externalLinks": ext_links}, timeout=15)
        if r.status_code != 200:
            print(f"[!] HTTP {r.status_code} برای {email}: {r.text[:200]}")
            return False
        resp = r.json()
        if isinstance(resp, dict) and resp.get("success") is False:
            print(f"[!] ناموفق برای {email}: {resp.get('msg')}")
            return False
        return True
    except Exception as exc:
        print(f"[!] خطا در ارسال لینک برای {email}: {exc}")
        return False


def apply_to_emails(emails: list[str], ext_links: list[dict]) -> list[str]:
    succeeded: list[str] = []
    for email in emails:
        if set_external_links(email, ext_links):
            succeeded.append(email)
            print(f"[✓] {email}")
        else:
            print(f"[✗] {email}")
    print(f"[نتیجه] {len(succeeded)} از {len(emails)} کلاینت آپدیت شدند.")
    return succeeded


def watch_new_clients(interval: int = 5) -> None:
    interval = max(1, interval)
    print(f"[watcher] شروع مانیتورینگ کلاینت‌های جدید (بازه: {interval} ثانیه)...")

    # بارگذاری اولیه لیست لینک‌ها برای اطمینان از صحت فایل قبل از شروع لوپ
    _ = build_external_links(load_links_from_file(LINKS_FILE))

    known_emails: set[str] = set()
    while RUNNING:
        try:
            known_emails = set(get_all_emails())
            print(f"[watcher] آماده شد. تعداد کلاینت‌های موجود: {len(known_emails)}")
            break
        except Exception as exc:
            print(f"[watcher-init-err] {exc} — تلاش مجدد در {interval} ثانیه...")
            time.sleep(interval)

    while RUNNING:
        time.sleep(interval)
        if not RUNNING:
            break

        try:
            current_emails = set(get_all_emails())
        except Exception as exc:
            print(f"[watcher-err] خطا در دریافت لیست کلاینت‌ها: {exc}")
            continue

        # اگر کلاینتی حذف شده بود، مجموعه را همگام می‌کنیم
        if current_emails < known_emails:
            removed = sorted(known_emails - current_emails)
            print(f"[watcher] کلاینت‌های حذف‌شده از لیست: {removed}")
            known_emails &= current_emails

        new_emails = sorted(current_emails - known_emails)
        if not new_emails:
            continue

        print(f"[watcher] کلاینت جدید شناسایی شد: {new_emails}")
        try:
            ext_links = build_external_links(load_links_from_file(LINKS_FILE))
        except Exception as exc:
            print(f"[watcher-err] خطا در خواندن {LINKS_FILE}: {exc}")
            continue

        succeeded = apply_to_emails(new_emails, ext_links)
        # فقط ایمیل‌هایی که واقعاً موفق شدند به known_emails اضافه می‌شوند
        known_emails.update(succeeded)


def main() -> int:
    parser = argparse.ArgumentParser(description="مدیریت External Links در 3x-ui")
    parser.add_argument("--all", action="store_true", help="اعمال لینک‌ها به همه کلاینت‌ها و خروج")
    parser.add_argument("--email", type=str, help="اعمال لینک‌ها فقط به یک email مشخص")
    parser.add_argument("--watch", action="store_true", help="اجرای مداوم و تشخیص خودکار کلاینت جدید")
    parser.add_argument("--interval", type=int, default=5, help="بازه بررسی در حالت --watch (ثانیه)")
    args = parser.parse_args()

    if not API_TOKEN or not BASE_URL:
        print("[!] BASE_URL یا API_TOKEN تنظیم نشده است.", file=sys.stderr)
        return 1

    try:
        if args.email:
            email = args.email.strip()
            if not email:
                print("[!] مقدار --email خالی است.", file=sys.stderr)
                return 1
            ext_links = build_external_links(load_links_from_file(LINKS_FILE))
            succeeded = apply_to_emails([email], ext_links)
            return 0 if succeeded else 1

        if args.all:
            ext_links = build_external_links(load_links_from_file(LINKS_FILE))
            emails = get_all_emails()
            apply_to_emails(emails, ext_links)
            return 0

        if args.watch:
            watch_new_clients(interval=args.interval)
            return 0

        # حالت پیش‌فرض بدون آرگومان: اعمال به همه کلاینت‌ها
        ext_links = build_external_links(load_links_from_file(LINKS_FILE))
        emails = get_all_emails()
        apply_to_emails(emails, ext_links)
        return 0

    except Exception as exc:
        print(f"[!] خطای بحرانی: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
