
import base64
import ipaddress
import json
import socket
import time
import urllib.request
import urllib.parse
from pathlib import Path

INPUT = Path("links.txt")
OUTPUT = Path("output.txt")

FALLBACK = "🌐 CDN | Backup"

FLAGS = {
    "DE": "🇩🇪", "FR": "🇫🇷", "NL": "🇳🇱",
    "US": "🇺🇸", "GB": "🇬🇧", "RU": "🇷🇺",
    "TR": "🇹🇷", "FI": "🇫🇮", "SE": "🇸🇪",
    "CH": "🇨🇭", "AT": "🇦🇹", "IT": "🇮🇹",
    "ES": "🇪🇸", "PL": "🇵🇱", "CA": "🇨🇦",
    "JP": "🇯🇵", "SG": "🇸🇬", "HK": "🇭🇰",
    "KR": "🇰🇷", "IN": "🇮🇳", "BR": "🇧🇷",
    "UA": "🇺🇦", "RO": "🇷🇴", "BG": "🇧🇬",
    "CZ": "🇨🇿", "BE": "🇧🇪", "NO": "🇳🇴",
    "DK": "🇩🇰", "IE": "🇮🇪", "AU": "🇦🇺",
    "IR": "🇮🇷", "AE": "🇦🇪", "CY": "🇨🇾",
}

ip_cache = {}
last_request = 0


def decode_base64(value):
    value = value.strip()
    value += "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value).decode("utf-8")


def get_host(link):
    protocol, _, rest = link.partition("://")
    protocol = protocol.lower()

    if protocol == "vmess":
        try:
            data = json.loads(decode_base64(rest.split("#")[0]))
            return data.get("add")
        except Exception:
            return None

    if protocol == "ss":
        raw = rest.split("#")[0].split("?")[0]

        # Legacy Shadowsocks format
        if "@" not in raw:
            try:
                raw = decode_base64(raw)
            except Exception:
                pass

        try:
            parsed = urllib.parse.urlsplit("ss://" + raw)
            return parsed.hostname
        except Exception:
            return None

    try:
        parsed = urllib.parse.urlsplit(link)
        return parsed.hostname
    except Exception:
        return None


def resolve_ip(host):
    try:
        ip = ipaddress.ip_address(host)
        return str(ip) if ip.is_global else None
    except ValueError:
        pass

    try:
        results = socket.getaddrinfo(host, None)
        for result in results:
            address = result[4][0].split("%")[0]
            ip = ipaddress.ip_address(address)
            if ip.is_global:
                return str(ip)
    except Exception:
        pass

    return None


def get_country(ip):
    global last_request

    if ip in ip_cache:
        return ip_cache[ip]

    try:
        # Respect the free API rate limit
        wait = 1.6 - (time.time() - last_request)
        if wait > 0:
            time.sleep(wait)

        url = f"http://ip-api.com/json/{ip}?fields=status,countryCode"
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0"}
        )

        with urllib.request.urlopen(req, timeout=10) as response:
            data = json.loads(response.read().decode())

        last_request = time.time()

        if data.get("status") == "success":
            country = data.get("countryCode")
            flag = FLAGS.get(country)

            if flag:
                ip_cache[ip] = flag
                return flag

    except Exception:
        pass

    ip_cache[ip] = FALLBACK
    return FALLBACK


def process_link(link):
    original, separator, old_remark = link.partition("#")

    host = get_host(original)

    if not host:
        return original + "#" + FALLBACK

    ip = resolve_ip(host)

    if not ip:
        return original + "#" + FALLBACK

    flag = get_country(ip)

    print(f"{host} -> {ip} -> {flag}")

    return original + "#" + flag


def main():
    if not INPUT.exists():
        print("ERROR: links.txt not found!")
        return

    lines = INPUT.read_text(encoding="utf-8-sig").splitlines()
    results = []

    for line in lines:
        line = line.strip()

        if not line or line.startswith("#"):
            continue

        if "://" not in line:
            continue

        try:
            results.append(process_link(line))
        except Exception as error:
            print(f"Error: {error}")
            results.append(line.split("#")[0] + "#" + FALLBACK)

    OUTPUT.write_text(
        "\n".join(results) + ("\n" if results else ""),
        encoding="utf-8"
    )

    print(f"\nDone! {len(results)} configs saved to output.txt")


if __name__ == "__main__":
    main()
