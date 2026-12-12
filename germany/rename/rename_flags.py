"""ریمارک کانفیگ‌ها بر اساس کشور. هم به‌صورت ماژول و هم مستقل (links.txt -> output.txt)."""
import ipaddress
import json
import socket
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import linkutils  # noqa: E402

# IP های Anycast کلادفلر کشور واقعی سرور را نشان نمی‌دهند
CLOUDFLARE = [ipaddress.ip_network(n) for n in (
    "173.245.48.0/20", "103.21.244.0/22", "103.22.200.0/22", "103.31.4.0/22",
    "141.101.64.0/18", "108.162.192.0/18", "190.93.240.0/20", "188.114.96.0/20",
    "197.234.240.0/22", "198.41.128.0/17", "162.158.0.0/15", "104.16.0.0/13",
    "104.24.0.0/14", "172.64.0.0/13", "131.0.72.0/22", "2606:4700::/32", "2a06:98c0::/29",
)]
_cache = {}  # ip -> country code (فقط نتایج موفق)


def flag(code: str) -> str:
    return "".join(chr(0x1F1E6 + ord(c) - ord("A")) for c in code)


def resolve(host: str):
    try:
        ip = ipaddress.ip_address(host)
        return str(ip) if ip.is_global else None
    except ValueError:
        pass
    try:
        infos = sorted(socket.getaddrinfo(host, None), key=lambda i: i[0] != socket.AF_INET)
        for info in infos:
            ip = ipaddress.ip_address(info[4][0].split("%")[0])
            if ip.is_global:
                return str(ip)
    except Exception:
        pass
    return None


def resolve_all(hosts) -> dict:
    pool = ThreadPoolExecutor(max_workers=20)
    futures = {pool.submit(resolve, h): h for h in set(hosts) if h}
    done, _ = wait(futures, timeout=20)
    pool.shutdown(wait=False, cancel_futures=True)
    return {futures[f]: f.result() for f in done}


def is_cdn(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    return any(addr in net for net in CLOUDFLARE)


def lookup(ips):
    """درخواست دسته‌ای (تا 100 آی‌پی در هر درخواست)."""
    todo = sorted({ip for ip in ips if ip not in _cache})
    for start in range(0, len(todo), 100):
        chunk = todo[start:start + 100]
        req = urllib.request.Request(
            "http://ip-api.com/batch?fields=status,countryCode,query",
            data=json.dumps(chunk).encode(),
            headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"},
        )
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=10) as resp:
                    for row in json.load(resp):
                        code = str(row.get("countryCode") or "")
                        if row.get("status") == "success" and len(code) == 2 and code.isalpha():
                            _cache[row["query"]] = code.upper()
                break
            except Exception as exc:
                print(f"GeoIP error: {exc}", file=sys.stderr)
                time.sleep(2 * (attempt + 1))


def rename_links(links, hints=None) -> list:
    """hints: {key: کد کشور خروجی که تستر از داخل خود پروکسی گرفته} (دقیق‌ترین منبع)."""
    hints = hints or {}
    hosts = [linkutils.get_host(x) for x in links]
    ips = resolve_all(hosts)
    lookup(ip for ip in ips.values() if ip and not is_cdn(ip))

    result, counters = [], {}
    for link, host in zip(links, hosts):
        code = str(hints.get(linkutils.key(link)) or "").upper()
        ip = ips.get(host)
        if not (len(code) == 2 and code.isascii() and code.isalpha()):
            code = _cache.get(ip) if ip and not is_cdn(ip) else None
        if code:
            label = f"{flag(code)} {code}"
        else:
            label = "🌐 CDN" if ip and is_cdn(ip) else "🌐 Unknown"
        counters[label] = counters.get(label, 0) + 1
        result.append(linkutils.set_remark(link, f"{label} {counters[label]}"))
    return result


def main():
    source = HERE / "links.txt"
    if not source.exists():
        sys.exit("ERROR: links.txt not found!")
    links = linkutils.extract(source.read_text(encoding="utf-8-sig"))
    results = rename_links(links)
    (HERE / "output.txt").write_text("".join(x + "\n" for x in results), encoding="utf-8")
    print(f"Done! {len(results)} configs saved to output.txt")


if __name__ == "__main__":
    main()
