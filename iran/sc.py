#!/usr/bin/env python3
"""مدیریت External Links در پنل 3x-ui: حالت تکی (--email)، همه (--all) و مانیتورینگ (--watch)."""
import argparse
import base64
import json
import os
import signal
import sys
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(line_buffering=True)

HERE = Path(__file__).resolve().parent
LINKS_FILE = HERE / "links.txt"
ENV_FILE = HERE / "xui.env"
SCHEMES = ("vless://", "vmess://", "trojan://", "ss://", "ssr://", "hysteria://", "hysteria2://",
           "hy2://", "tuic://", "wireguard://", "wg://", "warp://", "anytls://", "juicity://",
           "socks://", "socks5://", "naive+https://", "ssh://")


def load_env():
    """از طریق SSH متغیرهای systemd در دسترس نیستند، پس از xui.env هم خوانده می‌شود."""
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            name, sep, value = line.strip().partition("=")
            if sep and not name.startswith("#"):
                os.environ.setdefault(name.strip(), value.strip().strip("\"'"))


load_env()
BASE_URL = os.getenv("XUI_BASE_URL", "").rstrip("/")
API_TOKEN = os.getenv("XUI_API_TOKEN", "")
SESSION = requests.Session()
SESSION.headers.update({"Authorization": f"Bearer {API_TOKEN}", "Accept": "application/json"})


def remark_of(link: str) -> str:
    if link.lower().startswith("vmess://"):
        try:
            raw = link[8:].split("#")[0]
            data = json.loads(base64.b64decode(raw + "=" * (-len(raw) % 4)))
            return str(data.get("ps") or "Backup")
        except Exception:
            pass
    if link.lower().startswith("ssr://"):
        try:
            def dec(v):
                return base64.urlsafe_b64decode(v + "=" * (-len(v) % 4)).decode()
            return dec(dec(link[6:]).split("remarks=")[1].split("&")[0]) or "Backup"
        except Exception:
            pass
    return urllib.parse.unquote(link.partition("#")[2]).strip() or "Backup"


def load_external_links() -> list:
    result = []
    for line in LINKS_FILE.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        remark, value = "", line
        # قالب "remark|link" فقط وقتی خط با خود لینک شروع نشده باشد
        if not line.lower().startswith(SCHEMES) and "|" in line:
            head, _, tail = line.rpartition("|")
            remark, value = head.strip(), tail.strip()
        if not value.lower().startswith(SCHEMES):
            print(f"[!] خط نامعتبر رد شد: {line[:40]}")
            continue
        result.append({"kind": "link", "enable": True, "expiryTime": 0, "namePrefix": "",
                       "remark": remark or remark_of(value), "value": value})
    if not result:
        raise ValueError(f"هیچ لینک معتبری در {LINKS_FILE} نیست")
    return result


def get_all_emails() -> list:
    emails, page = {}, 1
    while True:
        r = SESSION.get(f"{BASE_URL}/panel/api/clients/list/paged",
                        params={"page": page, "pageSize": 100}, timeout=15)
        r.raise_for_status()
        resp = r.json()
        if isinstance(resp, dict) and resp.get("success") is False:
            raise RuntimeError(f"خطای API: {resp.get('msg')}")
        obj = resp.get("obj", resp) if isinstance(resp, dict) else resp
        total = None
        if isinstance(obj, dict):
            total = obj.get("total") or obj.get("totalCount")
            obj = obj.get("items") or obj.get("list") or obj.get("data") or []
        before = len(emails)
        for entry in obj or []:
            client = entry.get("client") if isinstance(entry.get("client"), dict) else entry
            email = str(client.get("email") or "").strip()
            if email:
                emails[email] = None
        if len(emails) == before or len(obj) < 100 or (total and len(emails) >= int(total)):
            return list(emails)
        page += 1


def set_links(email: str, ext_links: list) -> bool:
    url = f"{BASE_URL}/panel/api/clients/{urllib.parse.quote(email, safe='')}/externalLinks"
    error = ""
    for attempt in range(3):
        try:
            r = SESSION.post(url, json={"externalLinks": ext_links}, timeout=20)
            r.raise_for_status()
            resp = r.json()
            if not (isinstance(resp, dict) and resp.get("success") is False):
                return True
            error = resp.get("msg")
        except Exception as exc:
            error = exc
        time.sleep(attempt + 1)
    print(f"[✗] {email}: {error}")
    return False


def apply(emails: list, ext_links: list) -> list:
    # همزمانی کم تا دیتابیس پنل قفل نشود
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda e: set_links(e, ext_links), emails))
    done = [e for e, ok in zip(emails, results) if ok]
    print(f"[نتیجه] {len(done)} از {len(emails)} کلاینت آپدیت شدند.")
    return done


def watch(interval: int):
    interval = max(1, interval)
    known = None
    while True:
        try:
            current = set(get_all_emails())
            if known is None:
                known = current
                print(f"[watcher] آماده، {len(known)} کلاینت")
            else:
                known &= current
                new = sorted(current - known)
                if new:
                    known.update(apply(new, load_external_links()))
        except Exception as exc:
            print(f"[watcher-err] {exc}")
        time.sleep(interval)


def main() -> int:
    parser = argparse.ArgumentParser(description="مدیریت External Links در 3x-ui")
    parser.add_argument("--all", action="store_true")
    parser.add_argument("--email")
    parser.add_argument("--watch", action="store_true")
    parser.add_argument("--interval", type=int, default=5)
    args = parser.parse_args()
    if not BASE_URL or not API_TOKEN:
        print(f"[!] XUI_BASE_URL و XUI_API_TOKEN را در {ENV_FILE} تنظیم کنید", file=sys.stderr)
        return 1
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        if args.watch:
            watch(args.interval)
        ext_links = load_external_links()
        emails = [args.email.strip()] if args.email else get_all_emails()
        return 0 if len(apply(emails, ext_links)) == len(emails) else 1
    except KeyboardInterrupt:
        return 0
    except Exception as exc:
        print(f"[!] خطای بحرانی: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
