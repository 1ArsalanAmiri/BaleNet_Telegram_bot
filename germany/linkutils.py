"""استخراج، تشخیص هاست، کلید یکتا و تغییر ریمارک برای همه‌ی انواع کانفیگ."""
import base64
import hashlib
import html
import json
import re
from urllib.parse import quote, unquote

SCHEMES = (
    "vmess", "vless", "trojan", "ss", "ssr", "hysteria2", "hysteria", "hy2",
    "tuic", "wireguard", "wg", "warp", "anytls", "juicity", "socks5", "socks",
    "naive+https", "ssh",
)
_LINK_RE = re.compile(
    r"(?<![A-Za-z0-9+])(?:%s)://[^\s<>\"'`]+" % "|".join(re.escape(s) for s in SCHEMES),
    re.IGNORECASE,
)


def b64decode(value: str) -> str:
    value = re.sub(r"\s+", "", value).replace("-", "+").replace("_", "/").rstrip("=")
    return base64.b64decode(value + "=" * (-len(value) % 4), validate=True).decode("utf-8")


def _b64url(value: str) -> str:
    return base64.urlsafe_b64encode(value.encode()).decode().rstrip("=")


def _vmess_json(link: str):
    try:
        data = json.loads(b64decode(link.split("://", 1)[1].split("#")[0].split("?")[0]))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _wireguard_from_ini(text: str) -> list:
    """فایل‌های .conf وایرگارد را به لینک wireguard:// تبدیل می‌کند."""
    links = []
    for block in re.split(r"(?im)^(?=\s*\[Interface\])", text):
        values = {}
        for line in block.splitlines():
            m = re.match(r"\s*([A-Za-z0-9]+)\s*=\s*(.+?)\s*$", line)
            if m:
                key, val = m.group(1).lower(), m.group(2)
                values[key] = f"{values[key]},{val}" if key in ("address",) and key in values else val
        if not all(k in values for k in ("privatekey", "publickey", "endpoint")):
            continue
        params = [
            f"{name}={quote(values[src], safe='')}"
            for src, name in (("publickey", "publickey"), ("presharedkey", "presharedkey"),
                              ("address", "address"), ("mtu", "mtu"), ("reserved", "reserved"))
            if src in values
        ]
        links.append(
            f"wireguard://{quote(values['privatekey'], safe='')}@{values['endpoint']}?{'&'.join(params)}#WG"
        )
    return links


def get_host(link: str) -> str:
    scheme, sep, rest = link.partition("://")
    if not sep:
        return ""
    scheme = scheme.lower()
    try:
        if scheme == "vmess":
            data = _vmess_json(link)
            if data:
                return str(data.get("add") or "").strip().strip("[]")
        if scheme == "ssr":
            main = b64decode(rest.split("#")[0]).split("/?")[0]
            return main.rsplit(":", 5)[0].strip("[]")
        body = rest.split("#")[0].split("?")[0]
        if scheme == "ss" and "@" not in body:
            body = b64decode(body.rstrip("/"))
        hostport = body.rsplit("@", 1)[-1].split("/")[0]
        if hostport.startswith("["):
            return hostport[1:].split("]")[0]
        host, colon, _port = hostport.rpartition(":")
        return host if colon else hostport
    except Exception:
        return ""


def is_valid(link: str) -> bool:
    return (
        isinstance(link, str)
        and 12 <= len(link) <= 4096
        and bool(_LINK_RE.fullmatch(link))
        and bool(get_host(link))
    )


def extract(text: str) -> list:
    """لینک‌ها را از متن عادی، سابسکریپشن base64 یا فایل وایرگارد بیرون می‌کشد."""
    if not text:
        return []
    found = [html.unescape(m.group(0)).rstrip(".,;") for m in _LINK_RE.finditer(text)]
    found += _wireguard_from_ini(text)
    if not found and "://" not in text:
        try:
            decoded = b64decode(text)
            if "://" in decoded:
                return extract(decoded)
        except Exception:
            pass
    return list(dict.fromkeys(x for x in found if is_valid(x)))


def key(link: str) -> str:
    """کلید یکتا؛ دو کانفیگ که فقط ریمارک متفاوت دارند یکی حساب می‌شوند."""
    scheme, _, rest = link.strip().partition("://")
    scheme = {"hy2": "hysteria2", "wg": "wireguard"}.get(scheme.lower(), scheme.lower())
    body = rest.split("#")[0]
    if scheme == "vmess":
        data = _vmess_json(link)
        if data:
            data.pop("ps", None)
            body = json.dumps({k: str(v) for k, v in data.items()}, sort_keys=True)
    elif scheme == "ssr":
        try:
            body = b64decode(body).split("/?")[0]
        except Exception:
            pass
    return hashlib.sha1(f"{scheme}://{body}".encode()).hexdigest()


def get_remark(link: str) -> str:
    if link.lower().startswith("vmess://"):
        data = _vmess_json(link)
        if data:
            return str(data.get("ps") or "")
    if link.lower().startswith("ssr://"):
        try:
            found = re.search(r"remarks=([^&]*)", b64decode(link[6:].split("#")[0]))
            if found:
                return b64decode(found.group(1))
        except Exception:
            pass
    return unquote(link.partition("#")[2])


def set_remark(link: str, name: str) -> str:
    scheme = link.partition("://")[0].lower()
    if scheme == "vmess":
        data = _vmess_json(link)
        if data:
            data["ps"] = name
            raw = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
            return "vmess://" + base64.b64encode(raw).decode()
    if scheme == "ssr":
        try:
            decoded = b64decode(link.split("://", 1)[1].split("#")[0])
            main, _, query = decoded.partition("/?")
            params = [p for p in query.split("&") if p and not p.startswith("remarks=")]
            params.append("remarks=" + _b64url(name))
            return "ssr://" + _b64url(f"{main}/?{'&'.join(params)}")
        except Exception:
            pass
    # فقط کاراکترهای مشکل‌ساز encode می‌شوند تا پیام کانال طولانی و ناخوانا نشود
    safe_name = name.replace("%", "%25").replace("#", "%23").replace(" ", "%20").replace("|", "%7C")
    return link.partition("#")[0] + "#" + safe_name
