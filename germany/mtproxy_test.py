"""
روی سرور ایران. ورودی: [{"server","port","secret"}, ...]  خروجی: پروکسی‌های سالم و پایدار
تست واقعی: هندشیک MTProxy و دریافت پاسخ resPQ از دیتاسنتر تلگرام (نه فقط پینگ پورت).
"""
import asyncio
import base64
import hashlib
import hmac
import json
import os
import random
import statistics
import struct
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))

try:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    def aes_ctr(key, iv):
        return Cipher(algorithms.AES(key), modes.CTR(iv)).encryptor().update
except ImportError:
    import pyaes

    def aes_ctr(key, iv):
        counter = pyaes.Counter(int.from_bytes(iv, "big"))
        return pyaes.AESModeOfOperationCTR(key, counter=counter).encrypt

TIMEOUT = 6.0
CONCURRENCY = 30
ROUNDS = 5
MIN_OK = 4
CCS = b"\x14\x03\x03\x00\x01\x01"


def parse_secret(text):
    """(کلید ۱۶ بایتی، padded، دامنه fake-TLS)"""
    def valid(b):
        return b is not None and (len(b) == 16 or (len(b) == 17 and b[0] == 0xDD)
                                  or (len(b) > 17 and b[0] == 0xEE))
    raw = None
    try:
        raw = bytes.fromhex(text)
    except ValueError:
        pass
    if not valid(raw):
        t = text.replace("+", "-").replace("/", "_").rstrip("=")
        raw = base64.urlsafe_b64decode(t + "=" * (-len(t) % 4))
    if not valid(raw):
        raise ValueError("bad secret")
    if len(raw) == 16:
        return raw, False, None
    if raw[0] == 0xDD:
        return raw[1:], True, None
    return raw[1:17], True, raw[17:]


def client_hello(key, domain):
    def ext(kind, data):
        return struct.pack(">HH", kind, len(data)) + data

    exts = (
        ext(0, struct.pack(">HBH", len(domain) + 3, 0, len(domain)) + domain)
        + ext(0x17, b"") + ext(0xFF01, b"\x00")
        + ext(0x0A, bytes.fromhex("0006001d00170018"))
        + ext(0x0B, b"\x01\x00")
        + ext(0x10, bytes.fromhex("000c02683208687474702f312e31"))
        + ext(0x0D, bytes.fromhex("0012040308040401050308050501080606010201"))
        + ext(0x33, bytes.fromhex("0024001d0020") + os.urandom(32))
        + ext(0x2D, b"\x01\x01") + ext(0x2B, bytes.fromhex("0403040303"))
    )
    ciphers = bytes.fromhex("130113021303c02bc02fc02cc030cca9cca8c013c014009c009d002f0035")
    head = (b"\x03\x03" + bytes(32) + b"\x20" + os.urandom(32)
            + struct.pack(">H", len(ciphers)) + ciphers + b"\x01\x00")
    padding = 508 - len(head) - 2 - len(exts) - 4
    if padding >= 0:
        exts += ext(0x15, bytes(padding))
    body = head + struct.pack(">H", len(exts)) + exts
    handshake = b"\x01" + len(body).to_bytes(3, "big") + body
    hello = bytearray(b"\x16\x03\x01" + struct.pack(">H", len(handshake)) + handshake)
    digest = hmac.new(key, hello, hashlib.sha256).digest()
    stamp = struct.pack("<I", int(time.time()))
    client_random = digest[:28] + bytes(a ^ b for a, b in zip(digest[28:], stamp))
    hello[11:43] = client_random
    return bytes(hello), client_random


async def read_record(reader):
    head = await reader.readexactly(5)
    return head, await reader.readexactly(int.from_bytes(head[3:], "big"))


def obfuscated_init(key, padded):
    bad = (b"HEAD", b"POST", b"GET ", b"OPTI", b"\x16\x03\x01\x02", b"\xdd" * 4, b"\xee" * 4)
    while True:
        init = bytearray(os.urandom(64))
        if init[0] != 0xEF and bytes(init[:4]) not in bad and bytes(init[4:8]) != bytes(4):
            break
    init[56:60] = (b"\xdd" if padded else b"\xee") * 4
    init[60:62] = (2).to_bytes(2, "little", signed=True)
    reverse = bytes(init[8:56])[::-1]
    encrypt = aes_ctr(hashlib.sha256(bytes(init[8:40]) + key).digest(), bytes(init[40:56]))
    decrypt = aes_ctr(hashlib.sha256(reverse[:32] + key).digest(), reverse[32:48])
    encrypted = encrypt(bytes(init))
    return bytes(init[:56]) + encrypted[56:], encrypt, decrypt


async def probe(server, port, secret):
    key, padded, domain = parse_secret(secret)
    start = time.perf_counter()
    reader, writer = await asyncio.open_connection(server, port)
    try:
        if domain is not None:
            hello, client_random = client_hello(key, domain)
            writer.write(hello)
            reply = b""
            for expected in (0x16, 0x14, 0x17):
                head, body = await read_record(reader)
                if head[0] != expected:
                    raise ValueError("bad TLS reply")
                reply += head + body
            zeroed = reply[:11] + bytes(32) + reply[43:]
            if hmac.new(key, client_random + zeroed, hashlib.sha256).digest() != reply[11:43]:
                raise ValueError("bad server digest")

        init, encrypt, decrypt = obfuscated_init(key, padded)
        nonce = os.urandom(16)
        message = (bytes(8) + struct.pack("<qi", int(time.time() * 2**32) & ~3, 20)
                   + struct.pack("<I", 0xBE7E8EF1) + nonce)
        if padded:
            message += os.urandom(random.randint(0, 3))
        data = init + encrypt(struct.pack("<I", len(message)) + message)
        if domain is not None:
            data = CCS + b"\x17\x03\x03" + struct.pack(">H", len(data)) + data
        writer.write(data)
        await writer.drain()

        buffer = bytearray()

        async def read(size):
            while len(buffer) < size:
                if domain is None:
                    chunk = await reader.read(4096)
                    if not chunk:
                        raise ValueError("closed")
                else:
                    head, chunk = await read_record(reader)
                    if head[0] != 0x17:
                        continue
                buffer.extend(decrypt(chunk))
            out = bytes(buffer[:size])
            del buffer[:size]
            return out

        length = int.from_bytes(await read(4), "little")
        if not 40 <= length <= 2048:
            raise ValueError("bad length")
        answer = await read(length)
        if answer[20:24] != struct.pack("<I", 0x05162463) or answer[24:40] != nonce:
            raise ValueError("not resPQ")
        return int((time.perf_counter() - start) * 1000)
    finally:
        writer.close()


async def try_probe(item, sem):
    async with sem:
        try:
            return await asyncio.wait_for(
                probe(item["server"], int(item["port"]), item["secret"]), TIMEOUT)
        except Exception:
            return None


async def run(items):
    sem = asyncio.Semaphore(CONCURRENCY)
    first = await asyncio.gather(*(try_probe(x, sem) for x in items))
    alive = sorted((ms, i) for i, ms in enumerate(first) if ms is not None)[:60]
    print(f"first pass: {len(alive)}/{len(items)} alive", file=sys.stderr)

    async def stability(item):
        times = []
        for _ in range(ROUNDS):
            await asyncio.sleep(1.5)
            ms = await try_probe(item, sem)
            if ms is not None:
                times.append(ms)
        if len(times) < MIN_OK:
            return None
        return {**item, "ok": len(times), "median": int(statistics.median(times)),
                "jitter": max(times) - min(times)}

    results = await asyncio.gather(*(stability(items[i]) for _, i in alive))
    return sorted((r for r in results if r), key=lambda r: (-r["ok"], r["median"] + r["jitter"] / 2))


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run(json.load(sys.stdin)))))
