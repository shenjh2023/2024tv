from __future__ import annotations
import base64
import binascii
import bisect
import hashlib
import json
import os
import random
import re
import struct
import sys
import tempfile
import concurrent.futures
import gzip
from collections import deque
import uuid
import threading
import time
from collections.abc import Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from html import unescape as _html_unescape
from typing import Any
from urllib.parse import parse_qs, quote, urlencode, urlparse
import requests
try:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
except ImportError:
    hashes = None
    Cipher = algorithms = modes = None
try:
    from Crypto.Cipher import AES as CryptoAES
except ImportError:
    CryptoAES = None
try:
    from base.spider import Spider as _BaseSpider
except Exception:
    try:
        import sys as _sys
        _sys.path.append("..")
        from base.spider import Spider as _BaseSpider
    except Exception:

        class _BaseSpider:
            pass

if Cipher is not None:
    AES_BACKEND = "cryptography"
elif CryptoAES is not None:
    AES_BACKEND = "pycryptodome"
else:
    AES_BACKEND = "none"

class _PureAES128:

    _S = (
        99,124,119,123,242,107,111,197,48,1,103,43,254,215,171,118,202,130,201,125,250,89,71,240,
        173,212,162,175,156,164,114,192,183,253,147,38,54,63,247,204,52,165,229,241,113,216,49,21,
        4,199,35,195,24,150,5,154,7,18,128,226,235,39,178,117,9,131,44,26,27,110,90,160,82,59,214,
        179,41,227,47,132,83,209,0,237,32,252,177,91,106,203,190,57,74,76,88,207,208,239,170,251,67,
        77,51,133,69,249,2,127,80,60,159,168,81,163,64,143,146,157,56,245,188,182,218,33,16,255,243,
        210,205,12,19,236,95,151,68,23,196,167,126,61,100,93,25,115,96,129,79,220,34,42,144,136,70,
        238,184,20,222,94,11,219,224,50,58,10,73,6,36,92,194,211,172,98,145,149,228,121,231,200,55,
        109,141,213,78,169,108,86,244,234,101,122,174,8,186,120,37,46,28,166,180,198,232,221,116,31,
        75,189,139,138,112,62,181,102,72,3,246,14,97,53,87,185,134,193,29,158,225,248,152,17,105,
        217,142,148,155,30,135,233,206,85,40,223,140,161,137,13,191,230,66,104,65,153,45,15,176,84,
        187,22
    )
    _RCON = (0x00,0x01,0x02,0x04,0x08,0x10,0x20,0x40,0x80,0x1B,0x36)

    def __init__(self, key: bytes):
        if len(key) != 16:
            raise ValueError("AES-128 only")
        self._rk = self._expand(key)

    def _expand(self, key: bytes):
        s = self._S
        w = list(key)
        for i in range(4, 44):
            t0, t1, t2, t3 = w[-4], w[-3], w[-2], w[-1]
            if i % 4 == 0:
                t0, t1, t2, t3 = s[t1], s[t2], s[t3], s[t0]
                t0 ^= self._RCON[i // 4]
            base = (i - 4) * 4
            w.extend((w[base] ^ t0, w[base + 1] ^ t1, w[base + 2] ^ t2, w[base + 3] ^ t3))
        return w

    @staticmethod

    def _xtime(a: int) -> int:
        return ((a << 1) ^ 0x1B) & 0xFF if (a & 0x80) else ((a << 1) & 0xFF)

    def encrypt_block(self, block: bytes) -> bytes:
        s = list(block)
        rk = self._rk
        for i in range(16):
            s[i] ^= rk[i]
        for rnd in range(1, 10):
            s = [self._S[b] for b in s]
            s = [s[0], s[5], s[10], s[15], s[4], s[9], s[14], s[3],
                 s[8], s[13], s[2], s[7], s[12], s[1], s[6], s[11]]
            for c in range(4):
                i = c * 4
                a, b, c0, d = s[i], s[i + 1], s[i + 2], s[i + 3]
                t = a ^ b ^ c0 ^ d
                u = a
                a ^= t ^ self._xtime(a ^ b)
                b ^= t ^ self._xtime(b ^ c0)
                c0 ^= t ^ self._xtime(c0 ^ d)
                d ^= t ^ self._xtime(d ^ u)
                s[i], s[i + 1], s[i + 2], s[i + 3] = a, b, c0, d
            off = rnd * 16
            for i in range(16):
                s[i] ^= rk[off + i]
        s = [self._S[b] for b in s]
        s = [s[0], s[5], s[10], s[15], s[4], s[9], s[14], s[3],
             s[8], s[13], s[2], s[7], s[12], s[1], s[6], s[11]]
        for i in range(16):
            s[i] ^= rk[160 + i]
        return bytes(s)

    def decrypt_block(self, block: bytes) -> bytes:

        def mul(a, b):
            p = 0
            for _ in range(8):
                if b & 1:
                    p ^= a
                hi = a & 0x80
                a = (a << 1) & 0xFF
                if hi:
                    a ^= 0x1B
                b >>= 1
            return p

        s = list(block)
        rk = self._rk
        for i in range(16):
            s[i] ^= rk[160 + i]
        for rnd in range(9, 0, -1):
            s = [s[0], s[13], s[10], s[7], s[4], s[1], s[14], s[11],
                 s[8], s[5], s[2], s[15], s[12], s[9], s[6], s[3]]
            s = [self._SI[b] for b in s]
            off = rnd * 16
            for i in range(16):
                s[i] ^= rk[off + i]
            for c in range(4):
                i = c * 4
                a, b, c0, d = s[i], s[i + 1], s[i + 2], s[i + 3]
                s[i] = mul(a, 0x0E) ^ mul(b, 0x0B) ^ mul(c0, 0x0D) ^ mul(d, 0x09)
                s[i + 1] = mul(a, 0x09) ^ mul(b, 0x0E) ^ mul(c0, 0x0B) ^ mul(d, 0x0D)
                s[i + 2] = mul(a, 0x0D) ^ mul(b, 0x09) ^ mul(c0, 0x0E) ^ mul(d, 0x0B)
                s[i + 3] = mul(a, 0x0B) ^ mul(b, 0x0D) ^ mul(c0, 0x09) ^ mul(d, 0x0E)
        s = [s[0], s[13], s[10], s[7], s[4], s[1], s[14], s[11],
             s[8], s[5], s[2], s[15], s[12], s[9], s[6], s[3]]
        s = [self._SI[b] for b in s]
        for i in range(16):
            s[i] ^= rk[i]
        return bytes(s)



_PureAES128._SI = tuple({v: i for i, v in enumerate(_PureAES128._S)}[i] for i in range(256))


def _pure_ctr_decrypt(key: bytes, counter: bytes, data: bytes) -> bytes:
    if not data:
        return b""
    if len(counter) < 16:
        counter = counter.ljust(16, b"\0")
    else:
        counter = counter[:16]
    aes = _PureAES128(key)
    ctr = int.from_bytes(counter, "big")
    out = bytearray()
    for offset in range(0, len(data), 16):
        ks = aes.encrypt_block(ctr.to_bytes(16, "big"))
        ctr = (ctr + 1) & ((1 << 128) - 1)
        chunk = data[offset:offset + 16]
        out.extend(c ^ k for c, k in zip(chunk, ks))
    return bytes(out)


def _pure_cbc_decrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    if not data:
        return b""
    if len(data) % 16:
        data = data[: len(data) - (len(data) % 16)]
    aes = _PureAES128(key)
    prev = (iv[:16] if len(iv) >= 16 else iv).ljust(16, b"\0")
    out = bytearray()
    for i in range(0, len(data), 16):
        block = data[i:i + 16]
        dec = aes.decrypt_block(block)
        out.extend(d ^ p for d, p in zip(dec, prev))
        prev = block
    return bytes(out)


def _aes_ctr_decrypt(key: bytes, counter: bytes, data: bytes) -> bytes:
    if not data:
        return b""
    if AES_BACKEND == "cryptography":
        decryptor = Cipher(algorithms.AES(key), modes.CTR(counter)).decryptor()
        return decryptor.update(data) + decryptor.finalize()
    if AES_BACKEND == "pycryptodome":
        cipher = CryptoAES.new(
            key, CryptoAES.MODE_CTR, nonce=b"", initial_value=counter
        )
        return cipher.decrypt(data)
    return _pure_ctr_decrypt(key, counter, data)


def _aes_cbc_decrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    if not data:
        return b""
    if AES_BACKEND == "cryptography":
        decryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).decryptor()
        return decryptor.update(data) + decryptor.finalize()
    if AES_BACKEND == "pycryptodome":
        return CryptoAES.new(key, CryptoAES.MODE_CBC, iv).decrypt(data)
    return _pure_cbc_decrypt(key, iv, data)


SITE = "https://hongguoduanju.com"
_HG_REMOTE_CONFIG_URL = os.environ.get("HG_REMOTE_CONFIG_URL", "").strip()
_HG_REMOTE_CONFIG_TTL = 6 * 3600.0
_HG_REMOTE_CONFIG_MIN_GAP = 60.0
_HG_REMOTE_CONFIG_AT = 0.0
_HG_REMOTE_CONFIG_LOCK = threading.RLock()
_HG_REMOTE_CONFIG_STATUS = {
    "enabled": bool(_HG_REMOTE_CONFIG_URL), "ok": None,
    "t": 0, "error": "", "applied": [],
}
_DID_KEY = "device" + "_id"
EPISODE_PREFIX = "hg-episode-v1:"
_VIDEO_ID = re.compile(r"(?:\d+|v1_[A-Za-z0-9_-]{8,128})")


def _hg_valid_episode_id(value: Any) -> bool:
    return bool(_VIDEO_ID.fullmatch(str(value or "").strip()))


_HG_QUALITY_LINES = (
    ("1080", "超清"),
)
_QUALITY_LINE_NAME_TO_Q = {
    "超清": "1080", "流畅": "480", "1080": "1080", "480": "480",
}



def _split_episode_token(token: str) -> tuple[str, str]:
    body = str(token or "")
    if body.startswith(EPISODE_PREFIX):
        body = body[len(EPISODE_PREFIX):]
    if ":" in body:
        head, tail = body.split(":", 1)
        if head.isdigit():
            return head, tail
    return "1080", body


_HG_EPISODE_ALIAS_LOCK = threading.RLock()
_HG_WEB_TO_APP: dict[str, str] = {}
_HG_APP_TO_WEB: dict[str, str] = {}
_HG_EPISODE_ALIAS_MAX = 4096


def _hg_remember_episode_alias(web_vid: Any, app_vid: Any) -> None:
    web_id, app_id = str(web_vid or "").strip(), str(app_vid or "").strip()
    if not web_id.startswith("v1_") or not app_id.isdigit():
        return
    with _HG_EPISODE_ALIAS_LOCK:
        if web_id not in _HG_WEB_TO_APP:
            while len(_HG_WEB_TO_APP) >= _HG_EPISODE_ALIAS_MAX:
                old_web, old_app = next(iter(_HG_WEB_TO_APP.items()))
                _HG_WEB_TO_APP.pop(old_web, None)
                if _HG_APP_TO_WEB.get(old_app) == old_web:
                    _HG_APP_TO_WEB.pop(old_app, None)
        _HG_WEB_TO_APP[web_id] = app_id
        _HG_APP_TO_WEB[app_id] = web_id


def _hg_app_episode_id(value: Any) -> str:
    vid = str(value or "").strip()
    if vid.isdigit():
        return vid
    with _HG_EPISODE_ALIAS_LOCK:
        return _HG_WEB_TO_APP.get(vid, vid)


def _hg_web_episode_id(value: Any) -> str:
    vid = str(value or "").strip()
    if vid.startswith("v1_"):
        return vid
    with _HG_EPISODE_ALIAS_LOCK:
        return _HG_APP_TO_WEB.get(vid, vid)


_HG_STREAM_LOG_MAX = 60
_HG_STREAM_LOG: list = []
_HG_STREAM_LOG_LOCK = threading.Lock()


def _hg_redact(value: Any) -> str:
    text = str(value or "")
    text = re.sub(r"https?://[^\s\"']+", "<url>", text)
    text = re.sub(
        r"(?i)(device_id|install_id|iid|cookie|authorization|spade_a|content_key)"
        r"([\s]*[=:][\s]*|[\s]*[\"']?[\s]*:[\s]*)[^&\s,}\"']+",
        r"\1=<redacted>", text,
    )
    return text[:240]


def _hg_stream_log(vid: str, quality: str, chan: str, ms: float, mb: float,
                   ok: bool = True, err: str = "") -> None:
    try:
        with _HG_STREAM_LOG_LOCK:
            _HG_STREAM_LOG.append({
                "t": time.strftime("%m-%d %H:%M:%S"),
                "vid": str(vid)[:24], "q": str(quality or ""),
                "chan": str(chan or "")[:24],
                "ms": int(ms), "mb": round(float(mb or 0.0), 2),
                "ok": bool(ok), "err": _hg_redact(err)[:120],
            })
            del _HG_STREAM_LOG[:-_HG_STREAM_LOG_MAX]
    except Exception:
        pass


def _hg_stream_log_dump() -> list:
    with _HG_STREAM_LOG_LOCK:
        return list(_HG_STREAM_LOG)


def _hg_legacy_cache_purge() -> None:
    candidates = []
    for root in (
        "/data/user/0/com.fongmi.android.oktv/cache",
        "/data/data/com.fongmi.android.oktv/cache",
        "/data/user/0/com.fongmi.android.tv/cache",
        "/data/data/com.fongmi.android.tv/cache",
        "/sdcard/Android/data/com.fongmi.android.oktv/cache",
        "/sdcard/Android/data/com.fongmi.android.tv/cache",
        "/sdcard/Download",
    ):
        candidates.append(os.path.join(root, "hg_cenc_cache"))
    try:
        candidates.append(os.path.join(tempfile.gettempdir(), "hg_cenc_cache"))
    except Exception:
        pass
    for path in candidates:
        try:
            if not os.path.isdir(path):
                continue
            for name in os.listdir(path):
                if name.endswith((".mp4", ".tmp")):
                    try:
                        os.remove(os.path.join(path, name))
                    except Exception:
                        pass
        except Exception:
            pass


_DM_ENABLED = True
_DM_HOST = "api5-normal-lq.fqnovel.com"
_DM_WINDOW_MS = 30000
_DM_MAX_WINDOWS = 20
_DM_TTL = 1800
_DM_FAIL_TTL = 45
_DM_MIN_GAP = 0.28
_DM_PAGE_WORKERS = 2
_DM_RETRY_DELAY = 6.0
_DM_WAIT = 18
_DM_IN_PLAYER = "list"
_DM_PUSH_LOCAL = True
_DM_SID_MAP: dict[str, str] = {}
_DM_CACHE: dict[str, dict[str, Any]] = {}
_DM_EVENTS: dict[str, threading.Event] = {}
_DM_LOCKS = threading.Lock()
_DM_POST_LOCK = threading.Lock()
_DM_POST_LAST = 0.0
_DM_PUSHED: dict[str, float] = {}
_DM_STREAM_HIT: dict[str, float] = {}
_DM_HIT: dict[str, float] = {}
_DM_CACHE_MAX = 64
_DM_SID_MAP_MAX = 8192
_DM_LAST_ERR = ""
_DM_CONTEXT = threading.local()

_DM_AES_KEY = bytes.fromhex("d31e3718288a1027baab59f146a09a9c")
_DM_AES_IV = bytes.fromhex("ea180a0336ed352fcd24e4d50018ae54")
_DM_SIMON_KEY = bytes.fromhex("fc78e0a9657a0c748ce51559903ccf03510e51d3cff232d71343e88a321c5304")
_DM_M551 = bytes.fromhex("f2f7fcfff2f7fcff")
_DM_TAIL551 = bytes.fromhex("eafb2cfe8568519154")
_DM_PREFIX551 = bytes.fromhex("f281")

_DM_U32 = 0xFFFFFFFF


_DM_SM3_IV = (0x7380166F, 0x4914B2B9, 0x172442D7, 0xDA8A0600,
              0xA96F30BC, 0x163138AA, 0xE38DEE4D, 0xB0FB0E4E)


def _dm_rotl32(a: int, k: int) -> int:
    k &= 31
    if not k:
        return a & _DM_U32
    return ((a << k) | (a >> (32 - k))) & _DM_U32


def _dm_sm3_cf(v: list, bl: bytes, off: int) -> list:
    w = [((bl[off + i * 4] << 24) | (bl[off + i * 4 + 1] << 16) |
          (bl[off + i * 4 + 2] << 8) | bl[off + i * 4 + 3]) & _DM_U32 for i in range(16)]
    for j in range(16, 68):
        xj = (w[j - 16] ^ w[j - 9] ^ _dm_rotl32(w[j - 3], 15)) & _DM_U32
        w.append((xj ^ _dm_rotl32(xj, 15) ^ _dm_rotl32(xj, 23) ^
                  _dm_rotl32(w[j - 13], 7) ^ w[j - 6]) & _DM_U32)
    w1 = [(w[j] ^ w[j + 4]) & _DM_U32 for j in range(64)]
    a, b, c, d, e, f, g, h = v
    for j in range(64):
        t = 0x79CC4519 if j < 16 else 0x7A879D8A
        ss1 = _dm_rotl32((_dm_rotl32(a, 12) + e + _dm_rotl32(t, j % 32)) & _DM_U32, 7)
        ss2 = ss1 ^ _dm_rotl32(a, 12)
        if j < 16:
            ff = a ^ b ^ c
            gg = e ^ f ^ g
        else:
            ff = (a & b) | (a & c) | (b & c)
            gg = (e & f) | (~e & g)
        tt1 = (ff + d + ss2 + w1[j]) & _DM_U32
        tt2 = (gg + h + ss1 + w[j]) & _DM_U32
        d, c, b, a = c, _dm_rotl32(b, 9), a, tt1
        h, g, f, e = g, _dm_rotl32(f, 19), e, (tt2 ^ _dm_rotl32(tt2, 9) ^ _dm_rotl32(tt2, 17)) & _DM_U32
    return [(a ^ v[0]) & _DM_U32, (b ^ v[1]) & _DM_U32, (c ^ v[2]) & _DM_U32, (d ^ v[3]) & _DM_U32,
            (e ^ v[4]) & _DM_U32, (f ^ v[5]) & _DM_U32, (g ^ v[6]) & _DM_U32, (h ^ v[7]) & _DM_U32]


def _dm_sm3(data: bytes) -> bytes:
    orig = len(data)
    msg = bytearray(data)
    msg.append(0x80)
    reserve = (orig % 64) + 1
    end = 56
    if end < reserve:
        end += 64
    msg.extend(b"\0" * (end - reserve))
    msg.extend(struct.pack(">Q", orig * 8))
    v = list(_DM_SM3_IV)
    for i in range(len(msg) // 64):
        v = _dm_sm3_cf(v, msg, i * 64)
    return b"".join(struct.pack(">I", x) for x in v)


def _dm_sm3_prefix6(data: bytes) -> bytes:
    return _dm_sm3(data)[:6]


def _dm_u64le(b: bytes, off: int) -> tuple:
    lo = (b[off] | b[off + 1] << 8 | b[off + 2] << 16 | b[off + 3] << 24) & _DM_U32
    hi = (b[off + 4] | b[off + 5] << 8 | b[off + 6] << 16 | b[off + 7] << 24) & _DM_U32
    return (hi, lo)


def _dm_u64le_write(v: tuple, out: bytearray) -> None:
    for j in range(8):
        out.append(((v[1] >> (8 * j)) if j < 4 else (v[0] >> (8 * (j - 4)))) & 0xFF)


def _dm_x64(a: tuple, b: tuple) -> tuple:
    return (a[0] ^ b[0], a[1] ^ b[1])


def _dm_add64(a: tuple, b: tuple) -> tuple:
    lo = a[1] + b[1]
    hi = a[0] + b[0] + (1 if lo > _DM_U32 else 0)
    return (hi & _DM_U32, lo & _DM_U32)


def _dm_not64(a: tuple) -> tuple:
    return ((~a[0]) & _DM_U32, (~a[1]) & _DM_U32)


def _dm_rotl64(a: tuple, n: int) -> tuple:
    n = ((n % 64) + 64) % 64
    if n == 0:
        return (a[0], a[1])
    if n == 32:
        return (a[1], a[0])
    if n < 32:
        hi = ((a[0] << n) | (a[1] >> (32 - n))) & _DM_U32
        lo = ((a[1] << n) | (a[0] >> (32 - n))) & _DM_U32
    else:
        m = n - 32
        hi = ((a[1] << m) | (a[0] >> (32 - m))) & _DM_U32
        lo = ((a[0] << m) | (a[1] >> (32 - m))) & _DM_U32
    return (hi, lo)


def _dm_rotr64(a: tuple, n: int) -> tuple:
    return _dm_rotl64(a, (64 - (n % 64)) % 64)


_DM_SZ_HI = 0x3DC94C3A
_DM_SZ_LO = 0x046D678B


def _dm_simon_zbit(k: int) -> int:
    return (_DM_SZ_LO >> k) & 1 if k < 32 else (_DM_SZ_HI >> (k - 32)) & 1


def _dm_simon_expand(k: list) -> list:
    key = list(k)
    for i in range(4, 72):
        tmp = _dm_rotr64(key[i - 1], 3)
        tmp = _dm_x64(tmp, key[i - 3])
        tmp = _dm_x64(tmp, _dm_rotr64(tmp, 1))
        key.append(_dm_x64(_dm_x64(_dm_not64(key[i - 4]), tmp),
                           (0, (_dm_simon_zbit((i - 4) % 62) ^ 3) & _DM_U32)))
    return key


def _dm_simon_encrypt(pt: tuple, key: list) -> tuple:
    x, x1 = pt[0], pt[1]
    for i in range(72):
        t = x1
        r1 = _dm_rotl64(x1, 1)
        r8 = _dm_rotl64(x1, 8)
        f = (r1[0] & r8[0], r1[1] & r8[1])
        x1 = _dm_x64(_dm_x64(x, f), _dm_x64(_dm_rotl64(x1, 2), key[i]))
        x = t
    return (x, x1)


def _dm_aes_cbc_encrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    if not data:
        return b""
    if AES_BACKEND == "cryptography":
        enc = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
        return enc.update(data) + enc.finalize()
    if AES_BACKEND == "pycryptodome":
        return CryptoAES.new(key, CryptoAES.MODE_CBC, iv).encrypt(data)
    if len(data) % 16:
        data = data[:len(data) - (len(data) % 16)]
    aes = _PureAES128(key)
    prev = iv[:16].ljust(16, b"\0")
    out = bytearray()
    for i in range(0, len(data), 16):
        block = bytes(a ^ b for a, b in zip(data[i:i + 16], prev))
        enc = aes.encrypt_block(block)
        out.extend(enc)
        prev = enc
    return bytes(out)


def _dm_pkcs7(data: bytes) -> bytes:
    n = 16 - (len(data) % 16)
    return data + bytes([n]) * n


class _DmPbuf:

    def __init__(self) -> None:
        self._fields: list = []
        self._blobs: list = []

    def v(self, idx: int, val: int) -> "_DmPbuf":
        self._fields.append((idx, 0, int(val), 0))
        return self

    def _blob(self, idx: int, data: bytes) -> "_DmPbuf":
        self._blobs.append(data)
        self._fields.append((idx, 2, 0, len(self._blobs) - 1))
        return self

    def s(self, idx: int, text: Any) -> "_DmPbuf":
        return self._blob(idx, str(text).encode("utf-8"))

    def raw(self, idx: int, data: bytes) -> "_DmPbuf":
        return self._blob(idx, data)

    def pb(self, idx: int, sub: "_DmPbuf") -> "_DmPbuf":
        return self._blob(idx, sub.to_buf())

    def to_buf(self) -> bytes:
        out = bytearray()
        for idx, kind, val, ref in self._fields:
            _dm_varint(out, idx * 8 + (kind & 7))
            if kind == 0:
                _dm_varint(out, val)
            else:
                blob = self._blobs[ref]
                _dm_varint(out, len(blob))
                out.extend(blob)
        return bytes(out)


def _dm_varint(out: bytearray, value: int) -> None:
    value &= 0xFFFFFFFFFFFFFFFF
    while value >= 128:
        out.append((value % 128) | 128)
        value //= 128
    out.append(value % 128)


def _dm_simon_padded(pb: bytes) -> bytes:
    key = _dm_simon_expand([_dm_u64le(_DM_SIMON_KEY, 0), _dm_u64le(_DM_SIMON_KEY, 8),
                            _dm_u64le(_DM_SIMON_KEY, 16), _dm_u64le(_DM_SIMON_KEY, 24)])
    out = bytearray()
    for i in range(len(pb) // 16):
        off = i * 16
        ct = _dm_simon_encrypt((_dm_u64le(pb, off), _dm_u64le(pb, off + 8)), key)
        _dm_u64le_write(ct[0], out)
        _dm_u64le_write(ct[1], out)
    return bytes(out)


def _dm_argus_encrypt(bean: "_DmPbuf") -> str:
    pb = _dm_pkcs7(bean.to_buf())
    un = _DM_M551 + _dm_simon_padded(pb) + _DM_TAIL551
    buf = bytearray(un[:8])
    for i in range(8, len(un)):
        buf.append((un[i] ^ _DM_M551[i % 8]) & 0xFF)
    buf.reverse()
    body = _dm_pkcs7(bytes(buf) + b"ao")
    return base64.b64encode(_DM_PREFIX551 + _dm_aes_cbc_encrypt(_DM_AES_KEY, _DM_AES_IV, body)).decode()


def _dm_query_param(query: str, name: str) -> str:
    text = str(query or "")
    if text.startswith("?"):
        text = text[1:]
    if "#" in text:
        text = text.split("#", 1)[0]
    for part in text.split("&"):
        if not part:
            continue
        key = part.split("=")
        if key[0] == name:
            return "=".join(key[1:]) if len(key) > 1 else ""
    return ""


def _dm_argus_sign(query: str, stub_hex: str, ts: int, aid: int, license_id: int,
                   device_id: str, install_id: str = "", rand_field: int = 0) -> str:
    if not rand_field:
        rand_field = random.randint(1, 2147483647)
    body_hash = _dm_sm3_prefix6(bytes.fromhex(stub_hex)) if stub_hex else _dm_sm3_prefix6(b"\0" * 16)
    query_hash = _dm_sm3_prefix6(query.encode("utf-8")) if query else _dm_sm3_prefix6(b"\0" * 16)
    bean = _DmPbuf()
    bean.v(1, 1077940818).v(2, 2).v(3, rand_field)
    bean.s(4, aid).s(5, device_id).s(6, license_id)
    bean.s(7, _dm_query_param(query, "version_name"))
    bean.s(8, "v04.04.05-ov-android").v(9, 134744640).raw(10, b"\0" * 8).v(11, 0)
    bean.v(12, ts * 2)
    bean.raw(13, body_hash).raw(14, query_hash)
    bean.pb(15, _DmPbuf().v(1, 1).v(2, 1).v(3, 1).v(7, 0xC792ECCC))
    bean.s(16, install_id).s(20, "none").v(21, 738)
    bean.pb(23, _DmPbuf().s(1, "NX551J").v(2, 8196).v(4, 0x80E0D800))
    bean.v(25, 2)
    return _dm_argus_encrypt(bean)


def _dm_ladon_expand(md5hex: str) -> bytearray:
    ht = bytearray(288)
    for i in range(min(32, len(md5hex))):
        ht[i] = ord(md5hex[i])

    def load(off: int) -> tuple:
        lo = (ht[off] | ht[off + 1] << 8 | ht[off + 2] << 16 | ht[off + 3] << 24) & _DM_U32
        hi = (ht[off + 4] | ht[off + 5] << 8 | ht[off + 6] << 16 | ht[off + 7] << 24) & _DM_U32
        return (hi, lo)

    temp = [load(0), load(8), load(16), load(24)]
    b0, b8 = temp[0], temp[1]
    temp = [temp[2], temp[3]]
    for i in range(34):
        x9 = b0
        x8 = _dm_rotr64(b8, 8)
        x8 = _dm_add64(x8, x9)
        x8 = (x8[0], x8[1] ^ i)
        temp.append(x8)
        x8 = _dm_x64(x8, _dm_rotl64(x9, 3))
        for j in range(8):
            ht[(i + 1) * 8 + j] = ((x8[1] >> (8 * j)) if j < 4 else (x8[0] >> (8 * (j - 4)))) & 0xFF
        b0 = x8
        b8 = temp.pop(0)
    return ht


def _dm_ladon_block(ht: bytearray, src: bytearray, off: int) -> bytes:
    d0 = ((src[off + 4] | src[off + 5] << 8 | src[off + 6] << 16 | src[off + 7] << 24) & _DM_U32,
          (src[off] | src[off + 1] << 8 | src[off + 2] << 16 | src[off + 3] << 24) & _DM_U32)
    d1 = ((src[off + 12] | src[off + 13] << 8 | src[off + 14] << 16 | src[off + 15] << 24) & _DM_U32,
          (src[off + 8] | src[off + 9] << 8 | src[off + 10] << 16 | src[off + 11] << 24) & _DM_U32)
    for i in range(34):
        h0 = (ht[i * 8 + 4] | ht[i * 8 + 5] << 8 | ht[i * 8 + 6] << 16 | ht[i * 8 + 7] << 24) & _DM_U32
        h1 = (ht[i * 8] | ht[i * 8 + 1] << 8 | ht[i * 8 + 2] << 16 | ht[i * 8 + 3] << 24) & _DM_U32
        total = _dm_add64(d0, _dm_rotr64(d1, 8))
        d1 = (h0 ^ total[0], h1 ^ total[1])
        d0 = _dm_x64(d1, _dm_rotl64(d0, 3))
    out = bytearray()
    _dm_u64le_write(d0, out)
    _dm_u64le_write(d1, out)
    return bytes(out)


def _dm_ladon_encrypt_raw(md5hex: str, data: bytes) -> bytes:
    ht = _dm_ladon_expand(md5hex)
    pad = 16 - (len(data) % 16)
    src = bytearray(data) + bytes([pad]) * pad
    out = bytearray()
    for i in range(len(src) // 16):
        out.extend(_dm_ladon_block(ht, src, i * 16))
    return bytes(out)


def _dm_ladon_encrypt(ts: int, license_id: int, aid: int, rand4: bytes) -> str:
    data = ("%d-%d-%d" % (ts, license_id, aid)).encode("utf-8")
    keygen = rand4 + str(aid).encode("utf-8")
    enc = _dm_ladon_encrypt_raw(hashlib.md5(keygen).hexdigest(), data)
    return base64.b64encode(rand4 + enc).decode()


def _dm_sign_headers(query: str, body: bytes, device_id: str, install_id: str = "",
                     aid: int = 8662, license_id: int = 1611921764) -> dict:
    ts = int(time.time())
    stub = hashlib.md5(body).hexdigest() if body else ""
    headers = {
        "x-ss-req-ticket": str(ts * 1000),
        "x-khronos": str(ts),
        "x-ladon": _dm_ladon_encrypt(ts, license_id, aid, bytes(random.getrandbits(8) for _ in range(4))),
        "x-argus": _dm_argus_sign(query, stub, ts, aid, license_id, device_id, install_id),
    }
    if stub:
        headers["x-ss-stub"] = stub
    return headers


def _dm_query(device_id: str) -> str:
    return (
        "device_id=%s&ac=wifi&channel=xiaomi_8662_64&aid=8662"
        "&app_name=novelread&version_code=73932&version_name=7.3.9.32"
        "&device_platform=android&os=android&ssmix=a&device_type=23127PN0CC"
        "&device_brand=xiaomi&language=zh&os_api=34&os_version=14"
        "&manifest_version_code=73932&resolution=1200*2670&dpi=520"
        "&update_version_code=73932&host_abi=arm64-v8a&dragon_device_type=phone"
        "&pv_player=73932&compliance_status=0&need_personal_recommend=1"
        "&player_so_load=1&is_android_pad_screen=0"
    ) % device_id


def _dm_page(vid: str, series_id: str, start_ms: int, device_id: str,
             install_id: str = "") -> tuple[list, dict, dict]:
    payload = {
        "business_param": {
            "book_id": str(series_id),
            "playlet_item_duration": 0,
            "start_offset_time": int(start_ms),
        },
        "comment_source": 601,
        "comment_type": 20,
        "count": 90,
        "group_id": str(vid),
        "group_type": 30,
        "server_channel": 1000,
        "sort": 1,
    }
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    query = _dm_query(device_id)
    headers = {
        "content-type": "application/json; charset=utf-8",
        "User-Agent": "com.dragon.read",
        "accept": "application/json",
    }
    headers.update(_dm_sign_headers(query, body, device_id, install_id))
    url = "https://%s/novel/commentapi/comment/list/%s/v1/?%s" % (_DM_HOST, vid, query)
    sess = requests.Session()
    sess.trust_env = False
    global _DM_POST_LAST
    with _DM_POST_LOCK:
        _gap = _DM_MIN_GAP - (time.time() - _DM_POST_LAST)
        if _gap > 0:
            try:
                time.sleep(_gap)
            except Exception:
                pass
        _DM_POST_LAST = time.time()
    try:
        response = sess.post(url, data=body, headers=headers, timeout=20)
        data = _json_response(response)
    finally:
        try:
            sess.close()
        except Exception:
            pass
    if isinstance(data, Mapping) and data.get("code") not in (0, None):
        raise HongguoPluginError("弹幕接口 code=%s %s" % (data.get("code"), data.get("message") or ""))
    payload_data = (data or {}).get("data") if isinstance(data, Mapping) else None
    payload_data = payload_data if isinstance(payload_data, Mapping) else {}
    items = []
    for row in payload_data.get("data_list") or []:
        if not isinstance(row, Mapping):
            continue
        comment = row.get("comment") or {}
        if not isinstance(comment, Mapping):
            comment = {}
        common = comment.get("common") or {}
        if not isinstance(common, Mapping):
            common = {}
        content = common.get("content") or comment.get("content") or row.get("content") or {}
        if isinstance(content, Mapping):
            text = str(content.get("text") or "").strip()
        else:
            text = str(content or "").strip()
        if not text:
            continue
        expand = comment.get("expand") or row.get("expand") or {}
        if not isinstance(expand, Mapping):
            expand = {}
        offset = expand.get("offset_time")
        if offset is None:
            offset = expand.get("offset")
        try:
            offset_ms = int(offset or 0)
        except (TypeError, ValueError):
            offset_ms = 0
        stat = comment.get("stat") or row.get("stat") or {}
        if not isinstance(stat, Mapping):
            stat = {}
        items.append({
            "text": text,
            "ms": max(0, offset_ms),
            "like": _int(stat.get("digg_count")),
            "role": _int(expand.get("playlet_role_type")),
        })
    info = payload_data.get("common_list_info") or {}
    extra = payload_data.get("extra") or {}
    return items, info if isinstance(info, Mapping) else {}, extra if isinstance(extra, Mapping) else {}


def _dm_fetch(vid: str, series_id: str, device_id: str, install_id: str = "") -> list:
    global _DM_LAST_ERR
    _DM_CONTEXT.last_err = ""
    items: list = []
    seen: set = set()
    windows = [i * _DM_WINDOW_MS for i in range(_DM_MAX_WINDOWS)]
    stop = False
    try:
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=_DM_PAGE_WORKERS)
    except Exception:
        pool = None
    try:
        for base in range(0, len(windows), _DM_PAGE_WORKERS):
            if stop:
                break
            batch = windows[base:base + _DM_PAGE_WORKERS]
            if pool is None:
                results = []
                for start in batch:
                    try:
                        results.append(_dm_page(vid, series_id, start, device_id, install_id))
                    except Exception as exc:
                        _DM_CONTEXT.last_err = str(exc)
                        if not _DM_LAST_ERR:
                            _DM_LAST_ERR = str(exc)
                        results.append(([], {}, {}))
            else:
                futures = [pool.submit(_dm_page, vid, series_id, start, device_id, install_id)
                           for start in batch]
                results = []
                for future in futures:
                    try:
                        results.append(future.result(timeout=25))
                    except Exception as exc:
                        _DM_CONTEXT.last_err = str(exc)
                        if not _DM_LAST_ERR:
                            _DM_LAST_ERR = str(exc)
                        results.append(([], {}, {}))
            for start, (page, _info, extra) in zip(batch, results):
                if page:
                    for item in page:
                        key = (item["text"], item["ms"] // 500)
                        if key in seen:
                            continue
                        seen.add(key)
                        items.append(item)
                try:
                    next_ms = int(extra.get("next_query_danmaku_list_time") or 0)
                except (TypeError, ValueError):
                    next_ms = 0
                if not page and 0 < next_ms <= start:
                    stop = True
    finally:
        if pool is not None:
            try:
                pool.shutdown(wait=False)
            except Exception:
                pass
    items.sort(key=lambda x: x["ms"])
    return items


def _dm_rows(items: list) -> list:
    out = []
    for row in items or []:
        if not isinstance(row, Mapping):
            continue
        try:
            ms = int(row.get("ms") or 0)
        except (TypeError, ValueError):
            ms = 0
        text = str(row.get("text") or "").strip()
        if not text:
            continue
        out.append({"time": round(ms / 10.0) / 100.0, "type": 1,
                    "color": 16777215, "text": text})
    return out


def _dm_state(vid: str) -> dict:
    with _DM_LOCKS:
        return dict(_DM_CACHE.get(vid) or {})


def _dm_set_state(vid: str, items: list, error: str = "") -> None:
    with _DM_LOCKS:
        if vid not in _DM_CACHE and len(_DM_CACHE) >= _DM_CACHE_MAX:
            for old in sorted(_DM_CACHE, key=lambda key: float((_DM_CACHE.get(key) or {}).get("t") or 0)):
                event_old = _DM_EVENTS.get(old)
                if event_old is None or event_old.is_set():
                    _DM_CACHE.pop(old, None)
                    _DM_EVENTS.pop(old, None)
                    _DM_PUSHED.pop(old, None)
                    _DM_STREAM_HIT.pop(old, None)
                    _DM_HIT.pop(old, None)
                    break
        ttl = _DM_TTL if items and not error else _DM_FAIL_TTL
        _DM_CACHE[vid] = {"t": time.time(), "items": items, "error": error, "ttl": ttl}
        event = _DM_EVENTS.get(vid)
    if event is not None:
        event.set()


def _dm_get(vid: str, series_id: str = "", device_id: str = "", install_id: str = "",
            wait: float = 0, force: bool = False) -> dict:
    vid = str(vid or "")
    if not vid:
        return {"items": [], "error": "missing vid"}
    series_id = str(series_id or "")
    if not series_id:
        return {"items": [], "error": "no sid"}
    with _DM_LOCKS:
        state = dict(_DM_CACHE.get(vid) or {})
        _ttl = float(state.get("ttl") or _DM_TTL)
        _fresh = state and (time.time() - float(state.get("t") or 0)) < _ttl
        if _fresh and not force:
            return state
        event = _DM_EVENTS.get(vid)
        need_spawn = event is None or event.is_set()
        if need_spawn:
            event = threading.Event()
            _DM_EVENTS[vid] = event
    if need_spawn:

        def _worker():
            err = ""
            try:
                items = _dm_fetch(vid, series_id, device_id, install_id)
                if not items:
                    err = getattr(_DM_CONTEXT, "last_err", "") or "empty"
                    if "103001" in err or "参数错误" in err:
                        try:
                            time.sleep(_DM_RETRY_DELAY)
                        except Exception:
                            pass
                        items = _dm_fetch(vid, series_id, device_id, install_id)
                        if items:
                            err = ""
                        else:
                            err = getattr(_DM_CONTEXT, "last_err", "") or err
            except Exception as exc:
                items, err = [], str(exc)
            if not items and err:
                items = list(_dm_state(vid).get("items") or [])
            _dm_set_state(vid, items, err)
        threading.Thread(target=_worker, daemon=True).start()
    if wait > 0:
        try:
            event.wait(wait)
        except Exception:
            pass
    return _dm_state(vid)


def _dm_remember_series(vid: str, series_id: str) -> None:
    if not vid or not series_id:
        return
    with _DM_LOCKS:
        if str(vid) not in _DM_SID_MAP:
            while len(_DM_SID_MAP) >= _DM_SID_MAP_MAX:
                _DM_SID_MAP.pop(next(iter(_DM_SID_MAP)), None)
        _DM_SID_MAP[str(vid)] = str(series_id)


def _dm_series_of(vid: str) -> str:
    with _DM_LOCKS:
        return str(_DM_SID_MAP.get(str(vid or "")) or "")




def _dm_xml_escape(text: str) -> str:
    clean = re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F]", "", str(text))
    return (clean.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&apos;"))


def _dm_to_xml(chat_id: str, items: list) -> bytes:
    body = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        "<i><chatserver>hongguo</chatserver><chatid>%s</chatid><mission>0</mission>"
        "<maxlimit>99999</maxlimit><state>0</state><real_name>0</real_name><source>k-v</source>"
        % _dm_xml_escape(chat_id),
    ]
    for row in _dm_rows(items):
        body.append('<d p="%.2f,1,25,%d,0,0,0,0">%s</d>'
                    % (float(row["time"]), int(row["color"]), _dm_xml_escape(row["text"])))
    body.append("</i>")
    return "".join(body).encode("utf-8")


def _dm_to_json(items: list) -> bytes:
    return json.dumps(_dm_rows(items), ensure_ascii=False).encode("utf-8")


def _dm_push_local(url: str, vid: str) -> None:
    if not _DM_PUSH_LOCAL or not url or not vid:
        return
    now = time.time()
    if now - float(_DM_PUSHED.get(vid) or 0) < 240:
        return
    _DM_PUSHED[vid] = now

    def _run():
        try:
            from urllib.parse import quote as _quote
            for _i in range(8):
                time.sleep(4.0)
                if _DM_HIT.get(vid, 0) > time.time() - 30:
                    return
                _others = [t for k, t in list(_DM_STREAM_HIT.items()) if k != vid]
                if _others and max(_others) > time.time() - 4.0:
                    continue
                target = "http://127.0.0.1:9978/action?do=refresh&type=danmaku&path=" + _quote(url, safe="")
                with requests.Session() as session:
                    session.trust_env = False
                    session.get(target, timeout=3)
                return
        except Exception:
            pass
    try:
        threading.Thread(target=_run, daemon=True).start()
    except Exception:
        pass


_EPISODE_LOCKS: dict[str, threading.Lock] = {}
_EPISODE_GUARD = threading.RLock()


def _episode_lock(vid: str, quality: str) -> threading.Lock:
    key = "%s|%s" % (vid, quality)
    with _EPISODE_GUARD:
        if len(_EPISODE_LOCKS) >= 64:
            for old_key, old in list(_EPISODE_LOCKS.items()):
                if old_key != key and not old.locked():
                    _EPISODE_LOCKS.pop(old_key, None)
                    if len(_EPISODE_LOCKS) < 32:
                        break
        lock = _EPISODE_LOCKS.get(key)
        if lock is None:
            lock = _EPISODE_LOCKS[key] = threading.Lock()
        return lock


def _aes_is_fast() -> bool:
    return AES_BACKEND in ("cryptography", "pycryptodome")


def _http_get_bytes(url: str, headers: dict | None = None, timeout: int = 60) -> bytes:
    h = dict(headers or {})
    last_err: Exception | None = None
    for attempt in range(3):
        if attempt:
            try:
                time.sleep(0.6 * attempt)
            except Exception:
                pass
        try:
            r = requests.get(url, headers=h, timeout=timeout)
            r.raise_for_status()
            if r.content:
                return r.content
            last_err = RuntimeError("空响应")
        except Exception as err:
            last_err = err
    raise RuntimeError("整文件下载重试失败: %s" % last_err)


def _probe_content_length(url: str, headers: dict | None = None, timeout: int = 30) -> int:
    h = dict(headers or {})
    try:
        r = requests.head(url, headers=h, timeout=timeout, allow_redirects=True)
        if r.status_code < 400:
            cl = r.headers.get("Content-Length") or r.headers.get("content-length")
            if cl and str(cl).isdigit():
                return int(cl)
    except Exception:
        pass
    try:
        hh = dict(h)
        hh["Range"] = "bytes=0-0"
        r = requests.get(url, headers=hh, timeout=timeout)
        cr = r.headers.get("Content-Range") or r.headers.get("content-range") or ""
        if "/" in cr:
            total = cr.split("/")[-1].strip()
            if total.isdigit():
                return int(total)
        cl = r.headers.get("Content-Length") or "0"
        if str(cl).isdigit() and int(cl) > 1:
            return int(cl)
    except Exception:
        pass
    return 0


def _download_range(url: str, start: int, end: int, headers: dict | None, timeout: int) -> tuple[int, bytes]:
    h = dict(headers or {})
    h["Range"] = "bytes=%d-%d" % (start, end)
    last_err = None
    for attempt in range(3):
        try:
            r = requests.get(url, headers=h, timeout=timeout)
            if r.status_code not in (200, 206):
                raise RuntimeError("range http %s" % r.status_code)
            data = r.content
            if not data:
                raise RuntimeError("empty range body")
            return start, data
        except Exception as err:
            last_err = err
            try:
                time.sleep(0.25 * (attempt + 1))
            except Exception:
                pass
    raise RuntimeError("range %s-%s failed: %s" % (start, end, last_err))


def _multi_download_once(url: str, headers: dict | None = None, timeout: int = 90, workers: int = 4) -> bytes:
    headers = dict(headers or {})
    total = _probe_content_length(url, headers, timeout=min(30, timeout))
    if total <= 0 or total < 2 * 1024 * 1024:
        return _http_get_bytes(url, headers, timeout=timeout)

    workers = max(2, min(int(workers or 4), 6))
    chunk = max(1 * 1024 * 1024, min(2 * 1024 * 1024, total // workers))
    ranges = []
    start = 0
    while start < total:
        end = min(total - 1, start + chunk - 1)
        ranges.append((start, end))
        start = end + 1

    parts: dict[int, bytes] = {}
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            futs = [
                pool.submit(_download_range, url, s, e, headers, timeout)
                for s, e in ranges
            ]
            for fut in concurrent.futures.as_completed(futs):
                s, data = fut.result()
                parts[s] = data
    except Exception:
        return _http_get_bytes(url, headers, timeout=timeout)

    buf = bytearray()
    for s, e in ranges:
        piece = parts.get(s)
        if piece is None:
            return _http_get_bytes(url, headers, timeout=timeout)
        buf.extend(piece)
    if len(buf) < total * 0.95:
        return _http_get_bytes(url, headers, timeout=timeout)
    return bytes(buf)


def _multi_download(url: str, headers: dict | None = None, timeout: int = 90, workers: int = 4) -> bytes:
    headers = dict(headers or {})
    last_err: Exception | None = None
    for attempt in range(3):
        try:
            data = _multi_download_once(url, headers, timeout=timeout, workers=workers)
            if data:
                return data
            last_err = RuntimeError("空响应")
        except Exception as err:
            last_err = err
        try:
            time.sleep(0.8 * (attempt + 1))
        except Exception:
            pass
    raise RuntimeError("媒体下载重试失败: %s" % last_err)







UA = "Mozilla/5.0 (Linux; Android 12) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
APP_UA = "com.phoenix.read/74232 (Linux; U; Android 16; zh_CN; 25053RT47C; Build/BP2A.250605.031.A3; Cronet/TTNetVersion:04657795 2026-01-23 QuicVersion:c67e9834 2025-09-08)"
MEDIA_UA = "com.phoenix.read/74232"
_HIKER_UA = "com.phoenix.read/71332 (Linux; U; Android 16; zh_CN; 25053RT47C; Build/BP2A.250605.031.A3; Cronet/TTNetVersion:04657795 2026-01-23 QuicVersion:c67e9834 2025-09-08)"






_RANGE_FETCH_ATTEMPTS = 3

_RANGE_FETCH_BACKOFF_SECONDS = 0.8

class HongguoPluginError(RuntimeError):
    pass

def _text(value: Any) -> str:
    return str(value or "").strip()

def _first(*values: Any) -> str:
    for value in values:
        if isinstance(value, (list, tuple)):
            result = _first(*value)
        elif isinstance(value, Mapping):
            result = _first(
                value.get("url"),
                value.get("uri"),
                value.get("src"),
                value.get("download_url"),
                value.get("main_url"),
                value.get("backup_url"),
                value.get("backup_url_1"),
                value.get("play_addr"),
                value.get("url_list"),
            )
        else:
            result = _text(value)
        if result:
            return result
    return ""

def _json_response(response: requests.Response) -> Any:
    response.raise_for_status()
    try:
        return response.json()
    except ValueError as exc:
        raise HongguoPluginError("接口响应不是 JSON") from exc

def _media_urls(item: Mapping[str, Any]) -> list[str]:
    result: list[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, (list, tuple)):
            for child in value:
                walk(child)
        elif isinstance(value, Mapping):
            for key in ("url", "uri", "src", "download_url", "main_url",
                        "backup_url", "backup_url_1", "play_addr", "url_list"):
                walk(value.get(key))
        else:
            text = _text(value)
            if text and text not in result:
                result.append(text)

    for name in ("main_url", "backup_url", "backup_url_1", "play_addr", "url"):
        walk(item.get(name))
    return result


def _media_url(item: Mapping[str, Any]) -> str:
    urls = _media_urls(item)
    return urls[0] if urls else ""

_HG_CONFIG_HOST_RE = re.compile(r"(?=.{1,253}\Z)[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?")


def _hg_config_host(value: Any) -> str:
    host = str(value or "").strip().lower().rstrip(".")
    if not _HG_CONFIG_HOST_RE.fullmatch(host) or ".." in host:
        return ""
    labels = host.split(".")
    if len(labels) < 2 or any(not label or label.startswith("-") or label.endswith("-") for label in labels):
        return ""
    return host


def _hg_config_https_url(value: Any, allow_path: bool = True) -> str:
    text = str(value or "").strip()
    if len(text) > 512:
        return ""
    try:
        parsed = urlparse(text)
        host = _hg_config_host(parsed.hostname or "")
        if (parsed.scheme.lower() != "https" or not host or parsed.username or
                parsed.password or parsed.fragment or (parsed.port not in (None, 443))):
            return ""
        if not allow_path and (parsed.path not in ("", "/") or parsed.query):
            return ""
    except Exception:
        return ""
    return text


def _hg_apply_remote_config(payload: Mapping[str, Any]) -> list[str]:
    if int(payload.get("schema") or 0) != 1:
        raise HongguoPluginError("热修复配置 schema 必须为 1")
    global SITE, _WEB_MP4_BASE, _DM_HOST
    global _V5_VM_HOSTS, _V5_VM_HOST_GOOD
    global _V5_DETAIL_API, _V5_PRELOAD_API
    global _V5_PLAYER_API, _V5_REGISTER_URL
    global _V5_VM_UA, _V5_PLAYER_UA
    applied: list[str] = []
    site = _hg_config_https_url(payload.get("site_url"), allow_path=False)
    if site:
        SITE = site.rstrip("/")
        _WEB_MP4_BASE = SITE + "/video/public"
        applied.append("site_url")
    hosts = payload.get("video_model_hosts")
    if isinstance(hosts, list):
        clean = list(dict.fromkeys(filter(None, (_hg_config_host(v) for v in hosts[:6]))))
        if clean:
            _V5_VM_HOSTS = tuple(clean)
            _V5_VM_HOST_GOOD = None
            applied.append("video_model_hosts")
    for field, target in (
        ("detail_url", "detail"), ("preload_url", "preload"),
        ("player_url", "player"), ("register_url", "register"),
    ):
        url = _hg_config_https_url(payload.get(field))
        if not url:
            continue
        if target == "detail":
            _V5_DETAIL_API = url
        elif target == "preload":
            _V5_PRELOAD_API = url
        elif target == "player":
            _V5_PLAYER_API = url
        else:
            _V5_REGISTER_URL = url
        applied.append(field)
    dm_host = _hg_config_host(payload.get("dm_host"))
    if dm_host:
        _DM_HOST = dm_host
        applied.append("dm_host")
    version = payload.get("playback_version")
    if isinstance(version, Mapping):
        code = str(version.get("code") or "").strip()
        name = str(version.get("name") or "").strip()
        if re.fullmatch(r"\d{5,8}", code) and re.fullmatch(r"\d+(?:\.\d+){2,3}", name):
            for device in (_V5_VM_DEVICE, _V5_PRELOAD_DEVICE, _V5_PLAYER_DEVICE):
                device.update({"version_code": code, "version_name": name,
                               "update_version_code": code, "manifest_version_code": code})
            _V5_VM_UA = re.sub(r"com\.phoenix\.read/\d+",
                                     "com.phoenix.read/" + code, _V5_VM_UA)
            _V5_PLAYER_UA = re.sub(r"com\.phoenix\.read/\d+",
                                         "com.phoenix.read/" + code, _V5_PLAYER_UA)
            applied.append("playback_version")
    if not applied:
        raise HongguoPluginError("热修复配置没有可应用字段")
    with _V5_MODEL_GUARD:
        _V5_MODEL_CACHE.clear()
    return applied


def _hg_remote_config_refresh(force: bool = False) -> bool:
    global _HG_REMOTE_CONFIG_AT
    if not _HG_REMOTE_CONFIG_URL:
        return False
    if not _hg_config_https_url(_HG_REMOTE_CONFIG_URL):
        with _HG_REMOTE_CONFIG_LOCK:
            _HG_REMOTE_CONFIG_STATUS.update({"ok": False, "error": "配置地址必须是有效 HTTPS URL"})
        return False
    with _HG_REMOTE_CONFIG_LOCK:
        now = time.time()
        age = now - _HG_REMOTE_CONFIG_AT
        if _HG_REMOTE_CONFIG_AT and age < (_HG_REMOTE_CONFIG_MIN_GAP if force else _HG_REMOTE_CONFIG_TTL):
            return bool(_HG_REMOTE_CONFIG_STATUS.get("ok"))
        _HG_REMOTE_CONFIG_AT = now
    try:
        response = requests.get(
            _HG_REMOTE_CONFIG_URL, headers={"Accept": "application/json", "User-Agent": UA},
            timeout=(4, 8), allow_redirects=False,
        )
        if response.status_code != 200:
            raise HongguoPluginError("热修复配置 HTTP %d" % response.status_code)
        if len(response.content) > 65536:
            raise HongguoPluginError("热修复配置超过 64KB")
        payload = response.json()
        if not isinstance(payload, Mapping):
            raise HongguoPluginError("热修复配置不是对象")
        applied = _hg_apply_remote_config(payload)
        with _HG_REMOTE_CONFIG_LOCK:
            _HG_REMOTE_CONFIG_STATUS.update({
                "enabled": True, "ok": True, "t": int(time.time()),
                "error": "", "applied": applied,
            })
        return True
    except Exception as err:
        with _HG_REMOTE_CONFIG_LOCK:
            _HG_REMOTE_CONFIG_STATUS.update({
                "enabled": True, "ok": False, "t": int(time.time()),
                "error": _hg_redact(err)[:160],
            })
        return False


def _spade_value(item: Mapping[str, Any]) -> str:
    encrypt_info = item.get("encrypt_info")
    if not isinstance(encrypt_info, Mapping):
        encrypt_info = {}
    return _first(item.get("spade_a"), encrypt_info.get("spade_a"))

def derive_content_key(spade_b64: str) -> bytes:
    raw = _b64(spade_b64)
    if len(raw) < 3:
        raise HongguoPluginError("spade_a 太短")
    v8 = len(raw) - (raw[0] ^ raw[1] ^ raw[2]) + 47
    if v8 <= 0 or 1 + v8 > len(raw):
        v8 = len(raw) - 1
    if v8 < 33:
        raise HongguoPluginError("spade_a 长度异常")
    value = bytearray(raw[1 : 1 + v8])
    va, vb = 85, 246
    for index in range(v8):
        previous = va if index & 1 else vb
        if index & 1:
            va = value[index]
        else:
            vb = value[index]
        value[index] = (-21 - bin(index).count("1") + (previous ^ value[index])) & 0xFF
    try:
        return binascii.unhexlify(bytes(value[1:33]).decode("ascii"))
    except (ValueError, binascii.Error) as exc:
        raise HongguoPluginError("spade_a 密钥材料无效") from exc

def _find_box(data: memoryview, fourcc: bytes, start: int) -> tuple[int, int]:
    for index in range(max(4, start), len(data) - 4):
        if data[index : index + 4] != fourcc:
            continue
        size = struct.unpack(">I", data[index - 4 : index])[0]
        if size == 1 and index + 12 <= len(data):
            size = struct.unpack(">Q", data[index + 4 : index + 12])[0]
        if 8 <= size <= 5_000_000 and index - 4 + size <= len(data):
            return index - 4, size
    return -1, 0

def _box_body(data: memoryview, fourcc: bytes, start: int) -> memoryview | None:
    offset, size = _find_box(data, fourcc, start)
    return data[offset + 8 : offset + size] if offset >= 0 else None

def _parse_track(
    moov: memoryview,
    track_offset: int,
) -> tuple[list[int], list[int], list[int], list[int], int, int] | None:
    if track_offset < 0:
        return None
    stbl_offset, _ = _find_box(moov, b"stbl", track_offset + 8)
    if stbl_offset < 0:
        return None
    stsz = _box_body(moov, b"stsz", stbl_offset)
    stco = _box_body(moov, b"stco", stbl_offset)
    co64 = _box_body(moov, b"co64", stbl_offset)
    stsc = _box_body(moov, b"stsc", stbl_offset)
    saiz = _box_body(moov, b"saiz", stbl_offset)
    saio = _box_body(moov, b"saio", stbl_offset)
    if any(value is None for value in (stsz, stsc, saiz, saio)) or (
        stco is None and co64 is None
    ):
        return None
    assert stsz is not None and stsc is not None
    assert saiz is not None and saio is not None
    default_size = struct.unpack(">I", stsz[4:8])[0]
    sample_count = struct.unpack(">I", stsz[8:12])[0]
    sizes = (
        [default_size] * sample_count
        if default_size
        else [
            struct.unpack(">I", stsz[12 + index * 4 : 16 + index * 4])[0]
            for index in range(sample_count)
        ]
    )
    chunk_table = stco if stco is not None else co64
    assert chunk_table is not None
    chunk_count = struct.unpack(">I", chunk_table[4:8])[0]
    chunk_width = 4 if stco is not None else 8
    offsets = [
        int.from_bytes(
            chunk_table[
                8 + index * chunk_width : 8 + (index + 1) * chunk_width
            ],
            "big",
        )
        for index in range(chunk_count)
    ]
    entry_count = struct.unpack(">I", stsc[4:8])[0]
    entries = [
        (
            struct.unpack(">I", stsc[8 + index * 12 : 12 + index * 12])[0],
            struct.unpack(">I", stsc[12 + index * 12 : 16 + index * 12])[0],
        )
        for index in range(entry_count)
    ]
    chunk_samples = [0] * chunk_count
    for index, (first_chunk, samples_per_chunk) in enumerate(entries):
        end = entries[index + 1][0] - 1 if index + 1 < len(entries) else chunk_count
        for chunk in range(first_chunk - 1, min(end, chunk_count)):
            chunk_samples[chunk] = samples_per_chunk
    saiz_flags = int.from_bytes(saiz[1:4], "big")
    saiz_cursor = 12 if saiz_flags & 1 else 4
    if len(saiz) < saiz_cursor + 5:
        return None
    default_aux_size = saiz[saiz_cursor]
    aux_count = struct.unpack(">I", saiz[saiz_cursor + 1 : saiz_cursor + 5])[0]
    aux_sizes = (
        [default_aux_size] * aux_count
        if default_aux_size
        else [
            int(saiz[saiz_cursor + 5 + index])
            for index in range(aux_count)
            if saiz_cursor + 5 + index < len(saiz)
        ]
    )
    if len(aux_sizes) != aux_count:
        return None
    saio_flags = int.from_bytes(saio[1:4], "big")
    saio_cursor = 12 if saio_flags & 1 else 4
    offset_width = 8 if saio[0] == 1 else 4
    if len(saio) < saio_cursor + 4 + offset_width:
        return None
    entry_count = int.from_bytes(saio[saio_cursor : saio_cursor + 4], "big")
    if entry_count < 1:
        return None
    aux_offset = int.from_bytes(
        saio[saio_cursor + 4 : saio_cursor + 4 + offset_width],
        "big",
    )
    return sizes, offsets, chunk_samples, aux_sizes, aux_offset, sample_count

def _replace_sinf(data: bytearray) -> None:
    position = 0
    while True:
        position = data.find(b"sinf", position)
        if position < 0:
            return
        if position >= 4:
            size = struct.unpack(">I", data[position - 4 : position])[0]
            end = position - 4 + size
            if 8 <= size < 50_000 and end <= len(data):
                data[position : position + 4] = b"free"
                data[position + 4 : end] = b"\x00" * max(0, end - position - 4)
                position = end
                continue
        position += 4

def decrypt_mp4_cenc(data: bytes, content_key: bytes) -> bytes:
    if len(content_key) != 16:
        raise HongguoPluginError("CENC 密钥长度错误")
    result = bytearray(data)
    if len(result) < 16:
        raise HongguoPluginError("MP4 数据过短")
    moov_start, moov_size = _find_box(memoryview(result), b"moov", 0)
    if moov_start < 0 or moov_size < 8:
        raise HongguoPluginError("MP4 moov 越界")
    moov = memoryview(result)[moov_start : moov_start + moov_size]
    tracks: list[int] = []
    track_search = 0
    while True:
        track, track_size = _find_box(moov, b"trak", track_search)
        if track < 0:
            break
        tracks.append(track)
        track_search = track + max(track_size, 8)
    decrypted_samples = 0
    for track in tracks:
        parsed = _parse_track(moov, track)
        if parsed is None:
            continue
        sizes, offsets, chunk_counts, aux_sizes, aux_offset, sample_count = parsed
        aux_size = sum(max(size, 8) for size in aux_sizes)
        if not sample_count or aux_offset < 0 or aux_offset + aux_size > len(result):
            continue
        aux = result[aux_offset : aux_offset + aux_size]
        sample_index = 0
        aux_index = 0
        for chunk_index, chunk_offset in enumerate(offsets):
            current = chunk_offset
            for _ in range(chunk_counts[chunk_index]):
                if sample_index >= sample_count or sample_index >= len(sizes):
                    break
                size = sizes[sample_index]
                if current + size > len(result):
                    raise HongguoPluginError("MP4 样本越界")
                if sample_index >= len(aux_sizes):
                    raise HongguoPluginError("MP4 辅助信息数量不足")
                entry_size = max(aux_sizes[sample_index], 8)
                iv = bytes(aux[aux_index : aux_index + min(entry_size, 8)]).ljust(
                    8, b"\0"
                ) + b"\0" * 8
                result[current : current + size] = _aes_ctr_decrypt(
                    content_key, iv, bytes(result[current : current + size])
                )
                current += size
                sample_index += 1
                aux_index += entry_size
                decrypted_samples += 1
    if not decrypted_samples:
        raise HongguoPluginError("MP4 没有可解密的 CENC 样本")
    moov_buffer = bytearray(result[moov_start : moov_start + moov_size])
    _restore_cenc_codecs(moov_buffer)
    _replace_sinf(moov_buffer)
    result[moov_start : moov_start + moov_size] = moov_buffer
    return bytes(result)

MEDIA_HEADERS = {"User-Agent": MEDIA_UA}

_STREAM_PORT_RANGE = (9990, 10000)
PREFER_LOCAL_STREAM = True
_STREAM_CHUNK = 1 << 20
_STREAM_HEAD_PROBE = 1 << 16
_STREAM_TTL_SECONDS = 900
_STREAM_MAX_SESSIONS = 4
_STREAM_STATE: dict[str, Any] = {"port": 0, "server": None, "sessions": {}}
_STREAM_LOCK = threading.RLock()
_STREAM_BUILD_LOCKS: dict[str, threading.Lock] = {}
_STREAM_BUILD_GUARD = threading.RLock()


def _stream_build_lock(cache_key: str) -> threading.Lock:
    with _STREAM_BUILD_GUARD:
        if len(_STREAM_BUILD_LOCKS) >= 64:
            for key, old in list(_STREAM_BUILD_LOCKS.items()):
                if key != cache_key and not old.locked():
                    _STREAM_BUILD_LOCKS.pop(key, None)
                    if len(_STREAM_BUILD_LOCKS) < 32:
                        break
        lock = _STREAM_BUILD_LOCKS.get(cache_key)
        if lock is None:
            lock = _STREAM_BUILD_LOCKS[cache_key] = threading.Lock()
        return lock


def _toplevel_boxes(buf: bytes) -> list[tuple[int, int, bytes]]:
    boxes: list[tuple[int, int, bytes]] = []
    cursor = 0
    while cursor + 8 <= len(buf):
        size = struct.unpack(">I", buf[cursor : cursor + 4])[0]
        fourcc = bytes(buf[cursor + 4 : cursor + 8])
        if size == 1:
            if cursor + 16 > len(buf):
                break
            size = struct.unpack(">Q", buf[cursor + 8 : cursor + 16])[0]
        if size < 8:
            break
        boxes.append((cursor, size, fourcc))
        cursor += size
    return boxes


def _range_get(url: str, start: int, end: int, deadline: float | None = None) -> tuple[bytes, int]:
    headers = dict(MEDIA_HEADERS)
    headers["Range"] = "bytes=%d-%d" % (start, end)
    expected = end - start + 1
    last_error: Exception | None = None
    for attempt in range(_RANGE_FETCH_ATTEMPTS):
        timeout = 16.0
        if deadline is not None:
            remaining = deadline - time.time()
            if remaining <= 0:
                raise last_error or HongguoPluginError("媒体分片请求超时")
            timeout = min(timeout, max(2.0, remaining))
        if attempt:
            time.sleep(_RANGE_FETCH_BACKOFF_SECONDS * attempt)
        try:
            response = requests.get(url, headers=headers, timeout=timeout)
        except requests.RequestException as error:
            last_error = error
            continue
        if response.status_code not in (200, 206):
            last_error = HongguoPluginError(
                "媒体分片请求失败 %s" % response.status_code
            )
            continue
        body = response.content
        if not body or (response.status_code == 206 and len(body) < expected):
            last_error = HongguoPluginError(
                "媒体分片长度不足 %d/%d" % (len(body), expected)
            )
            continue
        total = 0
        content_range = response.headers.get("Content-Range") or ""
        if "/" in content_range:
            tail = content_range.rsplit("/", 1)[1].strip()
            if tail.isdigit():
                total = int(tail)
        if not total:
            length = response.headers.get("Content-Length") or ""
            total = int(length) if length.isdigit() else 0
        return body, total
    raise last_error or HongguoPluginError("媒体分片请求失败")


_WEB_MP4_BASE = "https://hongguoduanju.com/video/public"


def _hg_web_mp4_url(video_id: str, deadline: float | None = None) -> str:
    raw_id = str(video_id or "").strip()
    web_id = _hg_web_episode_id(raw_id)
    candidates = [web_id]
    if raw_id != web_id and _hg_valid_episode_id(raw_id):
        candidates.append(raw_id)
    timeout = 8.0
    if deadline is not None:
        remaining = deadline - time.time()
        if remaining <= 0:
            return ""
        timeout = min(timeout, max(2.0, remaining))
    for candidate in candidates:
        if not _hg_valid_episode_id(candidate):
            continue
        url = "%s/%s/360p.mp4" % (_WEB_MP4_BASE, quote(candidate, safe=""))
        try:
            probe = requests.get(
                url,
                headers={"User-Agent": MEDIA_UA, "Range": "bytes=0-0"},
                timeout=timeout,
            )
        except requests.RequestException:
            continue
        if probe.status_code in (200, 206) and probe.content:
            return url
    return ""


def _hg_web_model(video_id: str, deadline: float | None = None) -> dict[str, Any] | None:
    web_url = _hg_web_mp4_url(video_id, deadline)
    if not web_url:
        return None
    return {"video_list": [{"main_url": web_url, "definition": "360p"}]}


def _fetch_moov(url: str, deadline: float | None = None) -> tuple[int, int, bytes]:
    probe, total = _range_get(url, 0, _STREAM_HEAD_PROBE - 1, deadline=deadline)
    if not total:
        raise HongguoPluginError("媒体总长度未知")
    moov_start = 0
    moov_size = 0
    for offset, size, fourcc in _toplevel_boxes(probe):
        if fourcc == b"moov":
            moov_start = offset
            moov_size = size
            break
    if not moov_size:
        raise HongguoPluginError("未找到 moov 顶层盒")
    if moov_start + moov_size > total:
        raise HongguoPluginError("moov 越界")
    if moov_start + moov_size <= len(probe):
        return total, moov_start, bytes(probe[moov_start : moov_start + moov_size])
    moov, _ = _range_get(url, moov_start, moov_start + moov_size - 1, deadline=deadline)
    if len(moov) != moov_size:
        raise HongguoPluginError("moov 分片长度不符")
    return total, moov_start, moov


def _original_format_near(data: bytearray, entry_pos: int, default: bytes) -> bytes:
    blob = bytes(data[entry_pos : min(len(data), entry_pos + 800)])
    idx = 0
    while True:
        pos = blob.find(b"frma", idx)
        if pos < 0:
            return default
        if pos + 8 <= len(blob):
            fmt = bytes(blob[pos + 4 : pos + 8])
            if fmt not in (b"", b"\x00\x00\x00\x00", b"encv", b"enca") and all(32 <= c < 127 for c in fmt):
                return fmt
        idx = pos + 4


def _restore_cenc_codecs(data: bytearray) -> None:
    pos = 0
    while True:
        pos = data.find(b"encv", pos)
        if pos < 0:
            break
        data[pos : pos + 4] = _original_format_near(data, pos, b"avc1")
        pos += 4
    pos = 0
    while True:
        pos = data.find(b"enca", pos)
        if pos < 0:
            break
        data[pos : pos + 4] = _original_format_near(data, pos, b"mp4a")
        pos += 4


def _rewrite_moov(moov: bytes) -> bytes:
    result = bytearray(moov)
    _restore_cenc_codecs(result)
    _replace_sinf(result)
    return bytes(result)


_PLAYABLE_VIDEO_CODECS = {b"avc1", b"avc3", b"hvc1", b"hev1", b"av01", b"vp09", b"mp4v"}
_AUDIO_SAMPLE_CODECS = {b"mp4a", b"ac-3", b"ec-3", b"opus", b"alac", b"samr", b"dtsc", b"flac"}


def _moov_video_codecs(moov: bytes) -> set[bytes]:
    data = bytes(moov)
    codecs: set[bytes] = set()
    search = 0
    while True:
        pos = data.find(b"stsd", search)
        if pos < 4:
            break
        search = pos + 4
        box_size = struct.unpack(">I", data[pos - 4 : pos])[0]
        if box_size < 16 or pos - 4 + box_size > len(data):
            continue
        box_end = pos - 4 + box_size
        count = struct.unpack(">I", data[pos + 8 : pos + 12])[0]
        entry = pos + 12
        for _ in range(count):
            if entry + 8 > box_end:
                break
            entry_size = struct.unpack(">I", data[entry : entry + 4])[0]
            if entry_size < 8 or entry + entry_size > box_end:
                break
            fourcc = data[entry + 4 : entry + 8]
            if fourcc in (b"encv", b"enca"):
                fourcc = _original_format_near(
                    bytearray(data[entry : entry + entry_size]), 4, b""
                )
            if fourcc and fourcc not in _AUDIO_SAMPLE_CODECS:
                codecs.add(fourcc)
            entry += entry_size
    return codecs


def _moov_playable(moov: bytes) -> bool:
    codecs = _moov_video_codecs(moov)
    return bool(codecs) and all(codec in _PLAYABLE_VIDEO_CODECS for codec in codecs)


def _mp4_playable(data: bytes) -> bool:
    if not data or len(data) < 64:
        return False
    for offset, size, fourcc in _toplevel_boxes(data):
        if fourcc == b"moov":
            return _moov_playable(data[offset : offset + size])
    return False


def _sample_table(moov: bytes, moov_start: int) -> list[tuple[int, int, bytes]]:
    view = memoryview(moov)
    samples: list[tuple[int, int, bytes]] = []
    track_search = 0
    while True:
        track, track_size = _find_box(view, b"trak", track_search)
        if track < 0:
            break
        track_search = track + max(track_size, 8)
        parsed = _parse_track(view, track)
        if parsed is None:
            continue
        sizes, offsets, chunk_counts, aux_sizes, aux_offset, sample_count = parsed
        aux_length = sum(max(size, 8) for size in aux_sizes)
        aux_local = aux_offset - moov_start
        if aux_local < 0 or aux_local + aux_length > len(moov):
            raise HongguoPluginError("CENC 辅助信息不在 moov 内，无法流式解密")
        aux = moov[aux_local : aux_local + aux_length]
        sample_index = 0
        aux_index = 0
        for chunk_index, chunk_offset in enumerate(offsets):
            current = chunk_offset
            for _ in range(chunk_counts[chunk_index]):
                if sample_index >= sample_count or sample_index >= len(sizes):
                    break
                if sample_index >= len(aux_sizes):
                    raise HongguoPluginError("CENC 辅助信息数量不足")
                entry_size = max(aux_sizes[sample_index], 8)
                initial_vector = bytes(
                    aux[aux_index : aux_index + min(entry_size, 8)]
                ).ljust(8, b"\0") + b"\0" * 8
                samples.append((current, sizes[sample_index], initial_vector))
                current += sizes[sample_index]
                aux_index += entry_size
                sample_index += 1
    if not samples:
        raise HongguoPluginError("moov 中没有可解密的 CENC 样本")
    samples.sort()
    return samples


class _StreamSession:

    def __init__(
        self,
        url: str,
        content_key: bytes,
        total: int,
        moov_start: int,
        moov: bytes,
        encrypted: bool = True,
        urls: list[str] | None = None,
    ) -> None:
        if encrypted and len(content_key) != 16:
            raise HongguoPluginError("CENC 密钥长度错误")
        self.url = url
        self.urls = list(dict.fromkeys([url] + [u for u in (urls or []) if u]))
        self.encrypted = encrypted
        self.content_key = content_key
        self.total = total
        self.moov_start = moov_start
        self.moov_plain = _rewrite_moov(moov)
        self.moov_end = moov_start + len(moov)
        self.samples = _sample_table(moov, moov_start) if encrypted else []
        self.offsets = [item[0] for item in self.samples]
        self.created = time.time()

    def expired(self) -> bool:
        return time.time() - self.created > _STREAM_TTL_SECONDS

    def _patch(self, buffer: bytearray, base: int) -> None:
        end = base + len(buffer) - 1
        index = max(bisect.bisect_right(self.offsets, base) - 1, 0)
        while self.encrypted and index < len(self.samples):
            offset, size, initial_vector = self.samples[index]
            index += 1
            if offset > end:
                break
            if offset + size <= base:
                continue
            first = max(offset, base)
            last = min(offset + size - 1, end)
            skip = first - offset
            counter = (
                (int.from_bytes(initial_vector, "big") + skip // 16)
                & ((1 << 128) - 1)
            ).to_bytes(16, "big")
            padding = skip % 16
            plain = _aes_ctr_decrypt(
                self.content_key,
                counter,
                b"\0" * padding + bytes(buffer[first - base : last - base + 1]),
            )
            buffer[first - base : last - base + 1] = plain[padding:]
        if base < self.moov_end and end >= self.moov_start:
            first = max(base, self.moov_start)
            last = min(end, self.moov_end - 1)
            buffer[first - base : last - base + 1] = self.moov_plain[
                first - self.moov_start : last - self.moov_start + 1
            ]

    def read_range(self, start: int, end: int) -> bytes:
        candidates = [self.url] + [u for u in self.urls if u != self.url]
        last_error: BaseException | None = None
        for candidate in candidates:
            try:
                raw, _ = _range_get(candidate, start, end)
                if not raw:
                    raise HongguoPluginError("媒体分片为空")
                self.url = candidate
                buffer = bytearray(raw)
                self._patch(buffer, start)
                return bytes(buffer)
            except Exception as err:
                last_error = err
        raise HongguoPluginError("主备媒体分片均失败: %s" % last_error)

    def iter_range(self, start: int, end: int):
        cursor = start
        while cursor <= end:
            stop = min(cursor + _STREAM_CHUNK - 1, end)
            block = self.read_range(cursor, stop)
            yield block
            cursor += len(block)


def _stream_session_build(video_id: str, config: Mapping[str, Any], quality: str = "1080") -> "_StreamSession":
    quality = quality if quality in _QUALITY_LINE_NAME_TO_Q else "1080"
    cache_key = "%s|%s" % (video_id, quality)
    start_quality = _QUALITY_LINE_NAME_TO_Q.get(quality, "1080")
    try:
        start_quality = _hg_cap_quality(_dm_series_of(video_id) or video_id, start_quality)
    except Exception:
        pass
    with _STREAM_LOCK:
        sessions = _STREAM_STATE["sessions"]
        for key in [key for key, item in sessions.items() if item.expired()]:
            sessions.pop(key, None)
        session = sessions.get(cache_key)
    if session is not None:
        return session
    total = moov_start = 0
    moov = b""
    spade = ""
    url = ""
    media_urls: list[str] = []
    last_err: Exception | None = None
    deadline = time.time() + 14.0
    built = False
    for wanted in _quality_fallbacks(start_quality):
        if time.time() > deadline:
            break
        for attempt in range(2):
            if time.time() > deadline:
                break
            cfg = config
            if attempt:
                _hg_remote_config_refresh(force=True)
                try:
                    auto = _hg_device_reset()
                    cfg = {_DID_KEY: auto[_DID_KEY], "install_id": auto["install_id"]}
                except Exception:
                    pass
            try:
                model = _video_model(video_id, cfg, deadline=deadline, quality=wanted)
                _, item = _select_quality(_video_list_from_model(model), wanted)
                media_urls = _media_urls(item)
                spade = _spade_value(item)
                if not media_urls:
                    raise HongguoPluginError("播放模型缺少地址")
                key_seed = _key_seed_from_model(model)
                decrypted_urls = []
                for candidate in media_urls:
                    if key_seed:
                        try:
                            candidate = _decrypt_spade_url(candidate, key_seed)
                        except HongguoPluginError:
                            pass
                    if candidate not in decrypted_urls:
                        decrypted_urls.append(candidate)
                for candidate in decrypted_urls:
                    try:
                        total, moov_start, moov = _fetch_moov(candidate, deadline=deadline)
                        url = candidate
                        media_urls = [candidate] + [u for u in decrypted_urls if u != candidate]
                        built = True
                        break
                    except Exception as err:
                        last_err = err
                if built:
                    break
            except Exception as err:
                last_err = err
                _v5_preload_first_invalidate(video_id)
        if not built:
            _v5_preload_first_invalidate(video_id)
            continue
        if not _moov_playable(moov):
            last_err = HongguoPluginError(
                "%s 线路视频编码不支持: %s"
                % (wanted, b",".join(sorted(_moov_video_codecs(moov))))
            )
            built = False
            continue
        if wanted != quality:
            try:
                _hg_session_cap_set(_dm_series_of(video_id) or video_id, wanted)
            except Exception:
                pass
            try:
                print("[红果] 当前播放环境不支持 %s 档编码，后续集直接走 %s 档"
                      % (quality, wanted))
            except Exception:
                pass
        break
    if not built:
        raise HongguoPluginError("播放会话创建失败: %s" % last_err)
    encrypted = b"encv" in moov or b"enca" in moov
    if encrypted and not spade:
        raise HongguoPluginError("加密线路缺少密钥材料")
    session = _StreamSession(
        url,
        derive_content_key(spade) if encrypted else b"\0" * 16,
        total,
        moov_start,
        moov,
        encrypted=encrypted,
        urls=media_urls,
    )
    with _STREAM_LOCK:
        sessions = _STREAM_STATE["sessions"]
        while len(sessions) >= _STREAM_MAX_SESSIONS:
            sessions.pop(next(iter(sessions)), None)
        sessions[cache_key] = session
    return session


def _stream_session(video_id: str, config: Mapping[str, Any], quality: str = "1080") -> "_StreamSession":
    quality = quality if quality in _QUALITY_LINE_NAME_TO_Q else "1080"
    cache_key = "%s|%s" % (video_id, quality)
    with _STREAM_LOCK:
        session = _STREAM_STATE["sessions"].get(cache_key)
    if session is not None and not session.expired():
        return session
    lock = _stream_build_lock(cache_key)
    if not lock.acquire(timeout=6.0):
        return _stream_session_build(video_id, config, quality)
    try:
        with _STREAM_LOCK:
            session = _STREAM_STATE["sessions"].get(cache_key)
        if session is not None and not session.expired():
            return session
        return _stream_session_build(video_id, config, quality)
    finally:
        lock.release()


def _stream_session_drop(video_id: str, quality: str, session: _StreamSession) -> None:
    cache_key = "%s|%s" % (video_id, quality)
    with _STREAM_LOCK:
        if _STREAM_STATE["sessions"].get(cache_key) is session:
            _STREAM_STATE["sessions"].pop(cache_key, None)


def _prefetch_stream(video_id: str, quality: str, config: Mapping[str, Any]) -> None:

    def run() -> None:
        try:
            _stream_session(video_id, config, quality)
        except Exception:
            pass
    try:
        threading.Thread(target=run, daemon=True).start()
    except Exception:
        pass


_RANGE_UNSATISFIABLE = "unsatisfiable"

def _parse_range(value: str, total: int) -> Any:
    text = (value or "").strip().lower()
    if not text.startswith("bytes="):
        return None
    spec = text[6:].split(",")[0].strip()
    if "-" not in spec:
        return None
    left, right = spec.split("-", 1)
    if not left:
        if not right.isdigit():
            return None
        length = min(int(right), total)
        if not length:
            return _RANGE_UNSATISFIABLE
        return total - length, total - 1
    if not left.isdigit():
        return None
    start = int(left)
    end = int(right) if right.isdigit() else total - 1
    end = min(end, total - 1)
    if start >= total or start > end:
        return _RANGE_UNSATISFIABLE
    return start, end


class _StreamHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "hg-stream"

    def log_message(self, *args: Any) -> None:
        return None

    def _params(self) -> dict[str, str]:
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        video_id = (query.get("vid") or query.get("id") or [""])[0]
        if not video_id:
            video_id = parsed.path.rsplit("/", 1)[-1].split(".")[0]
        return {
            "vid": video_id if _hg_valid_episode_id(video_id) else "",
            "quality": (query.get("q") or ["2160"])[0],
            _DID_KEY: (query.get("did") or [""])[0],
            "install_id": (query.get("iid") or [""])[0],
        }

    def _fail(self, code: int, message: bytes) -> None:
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(message)))
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            self.wfile.write(message)
        except OSError:
            pass

    def do_HEAD(self) -> None:
        self._serve(body=False)

    def do_GET(self) -> None:
        self._serve(body=True)


    def _serve_health(self, body: bool) -> None:
        with _STREAM_LOCK:
            stream = {"port": int(_STREAM_STATE.get("port") or 0),
                      "sessions": len(_STREAM_STATE.get("sessions") or {})}
        with _V5_MODEL_GUARD:
            model = {"entries": len(_V5_MODEL_CACHE), **_V5_MODEL_STATS}
        with _V5_DETAIL_LOCK:
            details = len(_V5_DETAIL_CACHE)
        with _DM_LOCKS:
            danmaku = {"episodes": len(_DM_CACHE), "series_map": len(_DM_SID_MAP)}
        errors = [row for row in _hg_stream_log_dump() if not row.get("ok")][-10:]
        payload = {
            "ok": True, "time": int(time.time()), "stream": stream,
            "model_cache": model, "detail_cache_entries": details,
            "danmaku": danmaku, "recent_stream_errors": errors,
            "remote_config": dict(_HG_REMOTE_CONFIG_STATUS),
        }
        data = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        if body:
            try:
                self.wfile.write(data)
            except OSError:
                pass

    def _serve_danmaku(self, body: bool) -> None:
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)
        raw_vid = (query.get("vid") or query.get("id") or [""])[0]
        vid = _hg_app_episode_id(raw_vid)
        sid = (query.get("sid") or [""])[0]
        fmt = ((query.get("fmt") or ["xml"])[0] or "xml").lower()
        did = (query.get("did") or [""])[0]
        iid = (query.get("iid") or [""])[0]
        if not str(vid).isdigit():
            self._fail(400, b"missing vid")
            return
        if not sid:
            sid = _dm_series_of(raw_vid) or _dm_series_of(vid)
        try:
            _DM_HIT[vid] = time.time()
        except Exception:
            pass
        force = (query.get("force") or ["0"])[0] == "1"
        state = _dm_get(vid, sid, did, iid, wait=_DM_WAIT, force=force)
        items = state.get("items") or []
        if fmt == "json":
            data = _dm_to_json(items)
            ctype = "application/json; charset=utf-8"
        else:
            data = _dm_to_xml(vid, items)
            ctype = "application/xml; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Connection", "close")
        self.end_headers()
        if not body:
            return
        try:
            self.wfile.write(data)
        except OSError:
            pass

    def _serve(self, body: bool) -> None:
        route = urlparse(self.path).path
        if route.startswith("/hg_health"):
            self._serve_health(body)
            return
        if route.startswith("/hg_dm"):
            self._serve_danmaku(body)
            return
        if not route.endswith(".mp4"):
            self._fail(404, b"not found")
            return
        params = self._params()
        if not params["vid"]:
            self._fail(400, b"missing vid")
            return
        try:
            session = None
            started = time.time()
            for build_attempt in range(2):
                try:
                    session = _stream_session(
                        params["vid"],
                        {
                            _DID_KEY: params[_DID_KEY],
                            "install_id": params["install_id"],
                        },
                        params["quality"],
                    )
                    break
                except Exception:
                    session = None
                    if build_attempt == 0 and time.time() - started < 5.0:
                        time.sleep(0.25)
                        continue
                    break
            if session is None:
                raise HongguoPluginError("media session failed")
        except Exception:
            self._fail(502, b"media session failed")
            return
        raw_range = self.headers.get("Range") or ""
        requested = _parse_range(raw_range, session.total)
        if requested is _RANGE_UNSATISFIABLE:
            self.send_response(416)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Range", "bytes */%d" % session.total)
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()
            return
        start, end = requested if requested else (0, session.total - 1)
        self.send_response(206 if requested else 200)
        self.send_header("Content-Type", "video/mp4")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if requested:
            self.send_header(
                "Content-Range",
                "bytes %d-%d/%d" % (start, end, session.total),
            )
        self.end_headers()
        if not body:
            return
        try:
            for block in session.iter_range(start, end):
                self.wfile.write(block)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Exception:
            _stream_session_drop(params["vid"], params["quality"], session)
            self.close_connection = True


def _start_stream_server() -> int:
    with _STREAM_LOCK:
        if _STREAM_STATE["port"]:
            return int(_STREAM_STATE["port"])
        for port in range(_STREAM_PORT_RANGE[0], _STREAM_PORT_RANGE[1]):
            try:
                server = ThreadingHTTPServer(("127.0.0.1", port), _StreamHandler)
            except OSError:
                continue
            server.daemon_threads = True
            threading.Thread(target=server.serve_forever, daemon=True).start()
            _STREAM_STATE["port"] = port
            _STREAM_STATE["server"] = server
            return port
    return 0

def _b64(value: str) -> bytes:
    text = _text(value)
    text += "=" * (-len(text) % 4)
    try:
        return base64.b64decode(text)
    except (ValueError, binascii.Error):
        return base64.urlsafe_b64decode(text)


_HG_DEVICE_MEMO: dict[str, str] | None = None




def _hg_register_device() -> tuple[str, str] | None:
    import uuid as _uuid
    try:
        openudid = "".join(random.choice("0123456789abcdef") for _ in range(16))
        header = {
            "display_name": "红果免费短剧", "aid": 8662, "app_version": "7.1.3.32",
            "version_code": 71332, "manifest_version_code": 71332,
            "update_version_code": 71332, "channel": "update_64",
            "package": "com.phoenix.read", "app_language": "zh", "os": "Android",
            "os_version": "16", "os_api": 36, "device_model": "25053RT47C",
            "device_brand": "Redmi", "device_manufacturer": "Xiaomi",
            "cpu_abi": "arm64-v8a", "density_dpi": 520, "display_density": "xxhdpi",
            "resolution": "2772x1280", "language": "zh", "timezone": 8,
            "access": "wifi", "openudid": openudid,
            "clientudid": str(_uuid.uuid4()), "cdid": str(_uuid.uuid4()),
            "region": "CN", "tz_name": "Asia/Shanghai", "tz_offset": 28800,
            "sim_region": "cn", "device_platform": "android",
            "not_request_sender": 0, "is_system_app": 0, "sdk_flavor": "china",
            "rom": "OS2.0", "rom_version": "BP2A.250605.031.A3",
        }
        body = json.dumps({
            "magic_tag": "ss_app_log", "header": header,
            "_gen_time": int(time.time() * 1000),
        }).encode("utf-8")
        query = urlencode({"req_id": str(_uuid.uuid4()), "_rticket": int(time.time() * 1000)})
        resp = requests.post(
            "https://log.snssdk.com/service/2/device_register/?" + query,
            data=body,
            headers={
                "User-Agent": _HIKER_UA,
                "Accept": "application/json",
                "Content-Type": "application/json; charset=utf-8",
            },
            timeout=15,
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
        did = _text(data.get("device_id_str") or data.get("device_id"))
        iid = _text(data.get("install_id_str") or data.get("install_id"))
        if did.isdigit() and iid.isdigit() and did != "0" and iid != "0":
            return did, iid
    except Exception:
        pass
    return None


def _hg_device_load() -> dict[str, Any] | None:
    try:
        memo = _HG_DEVICE_MEMO
        if memo and memo.get("registered"):
            return memo
    except Exception:
        pass
    return None


def _hg_device_save(devid: str, install_id: str, registered: bool = False) -> None:
    return None


def _hg_random_device() -> dict[str, str]:
    return {
        _DID_KEY: str(random.randint(10**17, 10**18 - 1)),
        "install_id": str(random.randint(10**17, 10**18 - 1)),
        "registered": False,
    }


def _hg_device_creds() -> dict[str, str]:
    global _HG_DEVICE_MEMO
    if _HG_DEVICE_MEMO:
        return _HG_DEVICE_MEMO
    creds = _hg_device_load()
    if creds is not None and creds.get("registered"):
        _HG_DEVICE_MEMO = creds
        return creds
    pair = _hg_register_device()
    if pair is not None:
        creds = {_DID_KEY: pair[0], "install_id": pair[1], "registered": True}
    else:
        creds = _hg_random_device()
    _hg_device_save(creds[_DID_KEY], creds["install_id"], creds["registered"])
    _HG_DEVICE_MEMO = creds
    return creds


def _hg_device_reset() -> dict[str, str]:
    global _HG_DEVICE_MEMO
    _HG_DEVICE_MEMO = None
    pair = _hg_register_device()
    if pair is not None:
        creds = {_DID_KEY: pair[0], "install_id": pair[1], "registered": True}
    else:
        creds = _hg_random_device()
    _hg_device_save(creds[_DID_KEY], creds["install_id"], creds["registered"])
    _HG_DEVICE_MEMO = creds
    return creds


_v5_SBOX = (
    99,124,119,123,242,107,111,197,48,1,103,43,254,215,171,118,202,130,201,125,250,89,71,240,
    173,212,162,175,156,164,114,192,183,253,147,38,54,63,247,204,52,165,229,241,113,216,49,21,
    4,199,35,195,24,150,5,154,7,18,128,226,235,39,178,117,9,131,44,26,27,110,90,160,82,59,214,
    179,41,227,47,132,83,209,0,237,32,252,177,91,106,203,190,57,74,76,88,207,208,239,170,251,67,
    77,51,133,69,249,2,127,80,60,159,168,81,163,64,143,146,157,56,245,188,182,218,33,16,255,243,
    210,205,12,19,236,95,151,68,23,196,167,126,61,100,93,25,115,96,129,79,220,34,42,144,136,70,
    238,184,20,222,94,11,219,224,50,58,10,73,6,36,92,194,211,172,98,145,149,228,121,231,200,55,
    109,141,213,78,169,108,86,244,234,101,122,174,8,186,120,37,46,28,166,180,198,232,221,116,31,
    75,189,139,138,112,62,181,102,72,3,246,14,97,53,87,185,134,193,29,158,225,248,152,17,105,
    217,142,148,155,30,135,233,206,85,40,223,140,161,137,13,191,230,66,104,65,153,45,15,176,84,
    187,22)
_v5_RCON = (0x00, 0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36)
_v5__SHIFT = (0, 5, 10, 15, 4, 9, 14, 3, 8, 13, 2, 7, 12, 1, 6, 11)


def _v5__expand_key(key):
    w = list(key)
    for i in range(4, 44):
        t0, t1, t2, t3 = w[-4], w[-3], w[-2], w[-1]
        if i % 4 == 0:
            t0, t1, t2, t3 = _v5_SBOX[t1], _v5_SBOX[t2], _v5_SBOX[t3], _v5_SBOX[t0]
            t0 ^= _v5_RCON[i // 4]
        base = (i - 4) * 4
        w.extend((w[base] ^ t0, w[base + 1] ^ t1, w[base + 2] ^ t2, w[base + 3] ^ t3))
    return w


def _v5__xtime(a):
    return ((a << 1) ^ 0x1B) & 0xFF if a & 0x80 else (a << 1) & 0xFF


def _v5_encrypt_block(rk, block):
    s = list(block)
    for i in range(16):
        s[i] ^= rk[i]
    for rnd in range(1, 10):
        s = [_v5_SBOX[b] for b in s]
        s = [s[i] for i in _v5__SHIFT]
        for c in range(4):
            i = c * 4
            a, b, cc, d = s[i], s[i + 1], s[i + 2], s[i + 3]
            t = a ^ b ^ cc ^ d
            u = a
            a ^= t ^ _v5__xtime(a ^ b)
            b ^= t ^ _v5__xtime(b ^ cc)
            cc ^= t ^ _v5__xtime(cc ^ d)
            d ^= t ^ _v5__xtime(d ^ u)
            s[i], s[i + 1], s[i + 2], s[i + 3] = a, b, cc, d
        off = rnd * 16
        for i in range(16):
            s[i] ^= rk[off + i]
    s = [_v5_SBOX[b] for b in s]
    s = [s[i] for i in _v5__SHIFT]
    for i in range(16):
        s[i] ^= rk[160 + i]
    return bytes(s)


def _v5_std_aes_cbc_encrypt(key, iv, data):
    assert len(data) % 16 == 0 and len(key) == 16 and len(iv) == 16
    rk = _v5__expand_key(key)
    prev = iv
    out = bytearray()
    for at in range(0, len(data), 16):
        block = bytes(x ^ y for x, y in zip(data[at:at + 16], prev))
        prev = _v5_encrypt_block(rk, block)
        out.extend(prev)
    return bytes(out)



_v5_U32 = 0xFFFFFFFF
_v5_U64 = (1 << 64) - 1
_v5_M64 = _v5_U64


def _v5_u32(x):
    return int(x) & _v5_U32


def _v5_i32(x):
    x = int(x) & _v5_U32
    return x - (1 << 32) if x & 0x80000000 else x


def _v5_rotl(x, n):
    x = _v5_u32(x); k = n & 31
    return _v5_u32((x << k) | (x >> ((32 - k) & 31)))


def _v5_ror(x, n):
    x = _v5_u32(x); k = n & 31
    return _v5_u32((x >> k) | (x << ((32 - k) & 31)))


def _v5_rotl8(x):
    return ((x << 4) | (x >> 4)) & 0xFF


def _v5_rotl8_3(x):
    return ((x << 3) | (x >> 5)) & 0xFF


def _v5_le32(v):
    return struct.pack("<I", _v5_u32(v))


def _v5_be32(v):
    return struct.pack(">I", _v5_u32(v))


def _v5_read_be32(b, off):
    return _v5_i32(int.from_bytes(b[off:off + 4], "big"))


def _v5_put_be32(buf, off, v):
    buf[off:off + 4] = _v5_be32(v)


def _v5_rotr64(x, n):
    v = int(x) & _v5_M64
    k = n & 63
    if k == 0:
        return v
    return ((v >> k) | (v << (64 - k))) & _v5_M64


def _v5_xor_bytes(a, b):
    bl = len(b)
    return bytes(x ^ b[i % bl] for i, x in enumerate(a))


def _v5_md5(data):
    return hashlib.md5(data).digest()


def _v5__sm3_rotl(x, k):
    k &= 31
    x &= _v5_U32
    if k == 0:
        return x
    return ((x << k) | (x >> (32 - k))) & _v5_U32


class _v5__SM3Impl:
    _IV = [0x7380166F, 0x4914B2B9, 0x172442D7, 0xDA8A0600,
           0xA96F30BC, 0x163138AA, 0xE38DEE4D, 0xB0FB0E4E]

    def __init__(self, data: bytes):
        h = list(self._IV)
        n = len(data)
        bitlen = n * 8
        msg = bytearray(data)
        msg.append(0x80)
        while len(msg) % 64 != 56:
            msg.append(0)
        msg += bitlen.to_bytes(8, "big")
        for off in range(0, len(msg), 64):
            w = [int.from_bytes(msg[off + i * 4:off + i * 4 + 4], "big") for i in range(16)]
            for j in range(16, 68):
                x = w[j - 16] ^ w[j - 9] ^ _v5__sm3_rotl(w[j - 3], 15)
                w.append(_v5_u32(x ^ _v5__sm3_rotl(x, 15) ^ _v5__sm3_rotl(x, 23)
                             ^ _v5__sm3_rotl(w[j - 13], 7) ^ w[j - 6]))
            w1 = [w[j] ^ w[j + 4] for j in range(64)]
            a, b, c, d, e, f, g, hh = h
            for j in range(64):
                tj = 0x79CC4519 if j < 16 else 0x7A879D8A
                ss1 = _v5__sm3_rotl(_v5_u32(_v5__sm3_rotl(a, 12) + e + _v5__sm3_rotl(tj, j)), 7)
                ss2 = ss1 ^ _v5__sm3_rotl(a, 12)
                if j < 16:
                    ff = a ^ b ^ c
                    gg = e ^ f ^ g
                else:
                    ff = (a & b) | (a & c) | (b & c)
                    gg = (e & f) | ((~e & _v5_U32) & g)
                tt1 = _v5_u32(ff + d + ss2 + w1[j])
                tt2 = _v5_u32(gg + hh + ss1 + w[j])
                d, c, b, a = c, _v5__sm3_rotl(b, 9), a, tt1
                hh, g, f, e = g, _v5__sm3_rotl(f, 19), e, _v5_u32(tt2 ^ _v5__sm3_rotl(tt2, 9) ^ _v5__sm3_rotl(tt2, 17))
            h = [_v5_u32(x ^ y) for x, y in zip(h, [a, b, c, d, e, f, g, hh])]
        self._h = b"".join(x.to_bytes(4, "big") for x in h)

    def digest(self):
        return self._h


def _v5_sm3(data: bytes) -> bytes:
    try:
        return hashlib.new("sm3", data).digest()
    except Exception:
        return _v5__SM3Impl(data).digest()


def _v5_varint(value):
    n = int(value)
    out = bytearray()
    while n > 127:
        out.append((n & 127) | 128)
        n >>= 7
    out.append(n)
    return bytes(out)


def _v5_zigzag(value):
    value = int(value)
    return (-value * 2 - 1) if value < 0 else value * 2


def _v5_proto_field(tag, value, typ):
    if value is None:
        return b""
    if typ == "string" and value == "":
        return b""
    if typ in ("bytes", "message"):
        body = bytes(value)
        head = _v5_varint((tag << 3) | 2) + _v5_varint(len(body))
    elif typ == "string":
        body = str(value).encode("utf-8")
        head = _v5_varint((tag << 3) | 2) + _v5_varint(len(body))
    elif typ == "float":
        body = struct.pack("<f", float(value))
        head = _v5_varint((tag << 3) | 5)
    else:
        v = int(value)
        head = _v5_varint(tag << 3)
        body = _v5_varint(_v5_zigzag(v) if typ == "sint" else v)
    return head + body


def _v5_proto(fields):
    return b"".join(
        _v5_proto_field(f[0], f[1], str(f[2]) if len(f) > 2 else "string")
        for f in fields)


_v5_HASH_TABLE = [
    0xebb64faf, 0x07aadcc2, 0xcf3187bf, 0xe01138ff, 0x6d0bfcff, 0x5a30a3be, 0xb41ad638, 0x34180eb8,
    0xf233eb6f, 0xb1a584cc, 0xccc30dc7, 0x47d1db51, 0xd55653de, 0x70a84fa1, 0x57473c12, 0xf76f0288,
    0x2c077f0a, 0xda0dcad0, 0xfbb86f6c, 0xfdc4cf00, 0x688a020d, 0xe676c6a6, 0x8cd6338b, 0x1a3c8d0e,
    0xcce8b06b, 0x6ad0ed0b, 0xa0522717, 0xdc71ac83, 0x2285db71, 0xd5b4dda6, 0x736f8650, 0x6560306c,
    0x617ce2a6, 0xe423417e, 0x0a40e143, 0x544e4032, 0x88dffb2a, 0x716c1ae0, 0x4c467a88, 0x05b23bb3,
    0xe1d0b866, 0xbaa3dcb8, 0xae3374d3, 0xc3381a50, 0x1702f75b, 0xfe6da368, 0xf0b4cf48, 0x4e0ffbb8,
    0x72aad10d, 0x26c53a3d, 0xf2bce0f6, 0xb4557581, 0x4a257fdd, 0x8c3182a2, 0xab0b3b86, 0x3d5dfb14,
    0x4f103634, 0xd37b52d7, 0x444eff16, 0xeb0a33d1, 0x6ca86f6e, 0x0284ba7, 0x08387cfa, 0x5fb37586,
]


def _v5_get_iv(iv, data):
    value = _v5_i32(iv)
    for i, d0 in enumerate(data):
        d = d0 & 0xFF
        if (i & 1) == 0:
            value = _v5_i32((_v5_u32(value) >> 4) ^ _v5_u32(value) ^ (value << 6) ^ d)
        else:
            value = _v5_i32(~((_v5_u32(value) >> 7) ^ _v5_u32(value) ^ (d | (value << 12))))
    return value


def _v5_sum_md5(data):
    check = 0x20220420
    for i in range(12):
        temp = ((check >> 3) ^ check) if (i & 1) == 0 else ((check >> 5) ^ check)
        if (i & 1) == 0:
            check = (data[i] & 0xFF) ^ (check << 7)
        else:
            check = (data[i] & 0xFF) | (check << 11)
            check = ~check
        check = (check ^ temp) & _v5_U32
    return _v5_u32(_v5_u32(check | 4) ^ 0x1000000)


def _v5_hash_f13v5(query_sm3: bytes, body_md5: bytes, ts_bytes: bytes, khronos: int) -> bytes:
    iv_v1 = _v5_i32(0x9D4A97C2)
    count_v1 = (iv_v1 + khronos + 1) & 255
    count_v2 = _v5_i32(iv_v1 + khronos)
    tt = [_v5_ror(x, count_v1) for x in _v5_HASH_TABLE]
    n0 = (count_v2 + 2) & 7
    seed = [0xFA, 0x45, 0x61, 0xD7]
    pad = bytes(((s | (s << 8)) >> n0) & 255 for s in seed)
    data = query_sm3 + body_md5 + ts_bytes + pad + bytes.fromhex("00000000000001a0")

    di = [0] * ((len(data) // 4) + 112 + 16)
    di_len = 0
    for i in range(0, len(data) - 3, 4):
        di[di_len] = _v5_read_be32(data, i)
        di_len += 1
    di0 = di[0]
    for i in range(112):
        di1 = di[i + 1]
        di14 = di[i + 14]
        r1 = _v5_rotl(di1, 14) ^ _v5_rotl(di1, 25) ^ (_v5_u32(di1) >> 3)
        r2 = _v5_rotl(di14, 13) ^ _v5_rotl(di14, 15) ^ (_v5_u32(di14) >> 10)
        di[di_len] = _v5_i32(di0 + di[i + 9] + r1 + r2)
        di_len += 1
        di0 = di1

    init_raw = [0x7ABA4FC8, 0x67166507, 0x6403FA00, 0x340F512F,
                984304912, 3005047866, 2874125293, 2152413264]
    init = [_v5_ror(x, count_v2 & 31) for x in init_raw]
    chosen = [96, 1, 3, 4, 0, 6, 5, 2, 0, 7, 7]
    d = list(init)
    for i in range(chosen[0]):
        base = _v5_i32(iv_v1 + i)
        n0v = di[base & 127]
        n1 = ((d[chosen[3]] ^ d[chosen[4]]) & d[chosen[1]]) ^ d[chosen[3]]
        n2 = _v5_rotl(d[chosen[1]], 26) ^ _v5_rotl(d[chosen[1]], 21) ^ _v5_rotl(d[chosen[1]], 7)
        n4 = _v5_i32(n0v + n1 + n2 + tt[base & 63] + d[chosen[5]])
        n5 = _v5_rotl(d[chosen[2]], 30) ^ _v5_rotl(d[chosen[2]], 19) ^ _v5_rotl(d[chosen[2]], 10)
        n6 = (d[chosen[2]] & d[chosen[6]]) | ((d[chosen[2]] | d[chosen[6]]) & d[chosen[7]])
        n7 = _v5_i32(n5 + n6)
        old = d[chosen[9]]
        last = d[-1]
        for k in range(len(d) - 1, 0, -1):
            d[k] = d[k - 1]
        d[0] = last
        d[chosen[10]] = _v5_i32(n7 + n4)
        d[chosen[8]] = _v5_i32(old + n4)
    ret = bytearray(32)
    for i in range(8):
        _v5_put_be32(ret, i * 4, _v5_i32(d[i] + init[i]))
    for i in range(16):
        ret[i] ^= ret[i + 16]
    return bytes(ret[:16]) + _v5_le32(_v5_u32(_v5_sum_md5(bytes(ret[:16])) | 0x20))


_v5_V5_SBOX_HEX = (
    '53290fe9e51f316f90f74a7e034d367784ab49237cd0135cdc632c322fd3be0e'
    '2624a417ecd9151a7ff64f60730a87f9445ec6ada2f865d22b696c4188f24c0d'
    'f37b75510b939f6bc2fe6883e68bc8c722181ba0bdb08c9871b50c9a16b46ee'
    'a8eed20ba4b8a14e0fcf1468dbbef05a93e5a9d7dcf06898635c1fd99f5de287a'
    '80c594daaab19b6279fbd75070cb52eb2555c456e39e7839853874e2f0013ac0'
    'b64742d8ca10e4b79c955de8b843ce4ed464a6a72ed508091c92e7b3eedd1e1d'
    'd12afac321618fa3d65f9167c982f43d66a53c6a1997585b346dbf9672ff37cd'
    'bc073b2dae11453304df00815476b2a13fccdb30b957a8acafe1274002485912'
    '38922563e36406d37a24100b7902a028044e218453c2a399199c9d13dc40c55b'
    'a67e502273850ebdc1a2e2188b8f2d9e3cb909b8c46a2a9f4a6dd93007eafa65'
    'b7b3a881aa908cc74f0ad76bbbb58617c37012ca05a469fd44e62eecf1e4272c'
    'e860c0ae5eadf99b20d8f0234174006f3f110d7657d01645d4eff8f71471cbfe'
    '1cb2f52648727bf3c9de55153e031b4d61757db63dbf7782eeafe9018a889136'
    '2fb14759ac32bab03b349aeb5a377c5156be4c8dfbe13a684bda39cf836697c8'
    '94545fe0f2491acea9fc6252f4ff1e0fe72bd2df6e67a7f635e5bcc6d1a5dd95'
    '1d89960887a18eb40c785cdb1f80ed42299333ab98cdd67f316cd54346585dcc'
    'd759fb722789b08807cc0fda293f7e5e1819bb0353517020b31d3d00374952be'
    'a2c421e862040a9ec892a05b266b7a0d0cc316f483b81af39715657ffe32ad8d'
    'e0c13077646035236ee5363e5f900e9a7cf850a81cd9960b6df73317226f99ea'
    'a6fff15cec34acb98246639b918ab2851466a7cdfc4ad1b52c2ae95a58d3734e'
    '47ddd5b7560193f644ef9c408b7dee39b4d6aabf4de761e3252d4c7ba3843187'
    '745d55e6a5db05d42b45caed43c0c5d0b64bfa9d94a4a9d8f2f0e1a108dcfd28'
    '8fd2bc1fc7bd675412138169cb09249875ba3b68cfb11180afae104fc9789571'
    'c6dfce02413886796ae21e3c488cc21b9f423a066c2eabf98e2fdeeb5776e4f5'
    'd09a515ba58cbbab3e37b09fd4f6d9244df80512e84cd7956be301cf64f1429d'
    '58577cc241f3a2c655144f81aaf95a4e108da894b38970561ae9002619fbbac9'
    '1fa922ed202bfc62cb08e0de2a7f3631435f8b47c8a3c563b4db4071ce74c46d'
    'a6fa696a9e282d1e825d663b93bfd56c48dce1884bb10fccea063929f746443f'
    'd830a4232e53da21a1f2d1bdfebc3a02c10a1b8ad31d04fd616590d272ac737e'
    '98eb33af60528716bee78ec0ee8699031177277d9cff32542c67caf5f4459168'
    '1335ae0e178f3409a7803db83892dde5b9b7f0c750e24aef077badd678a09b85'
    '0b84ec1597e4963cb5e675df1c0d6fb618496ecd76c35c798325590c2fb27a5e')
_v5_V5_SBOX = bytes.fromhex(_v5_V5_SBOX_HEX)


def _v5__aes_src(data, idx):
    return (data[idx] & 0xFF) if idx < len(data) else 0


def _v5__aes_put(out, idx, value):
    if 0 <= idx < len(out):
        out[idx] = value & 0xFF


def _v5__aes_xt(x):
    return ((x << 1) ^ (0x1B if (x & 128) else 0)) & 0xFF


def _v5__aes_mix(rows):
    for i in range(4):
        t = rows[0][i] ^ rows[1][i] ^ rows[2][i] ^ rows[3][i]
        u = rows[0][i]
        rows[0][i] ^= t ^ _v5__aes_xt(rows[0][i] ^ rows[1][i])
        rows[1][i] ^= t ^ _v5__aes_xt(rows[1][i] ^ rows[2][i])
        rows[2][i] ^= t ^ _v5__aes_xt(rows[2][i] ^ rows[3][i])
        rows[3][i] ^= t ^ _v5__aes_xt(rows[3][i] ^ u)


class _v5_AesV3:
    CON2_TABLE = [[2, 0, 3, 1], [1, 3, 2, 0], [3, 2, 1, 0], [2, 3, 1, 0]]
    ORDER_TABLE = [
        [0, 9, 14, 15, 4, 13, 2, 7, 8, 1, 6, 3, 12, 5, 10, 11],
        [0, 9, 14, 11, 4, 13, 2, 3, 8, 1, 6, 15, 12, 5, 10, 7],
        [0, 9, 14, 3, 4, 13, 2, 15, 8, 1, 6, 11, 12, 5, 10, 7],
        [0, 9, 14, 15, 4, 13, 2, 3, 8, 1, 6, 11, 12, 5, 10, 7],
    ]
    WIRE = [6, 5, 3, 4, 2, 7, 1, 0]
    COMPACT = [1, 7, 3, 6, 2, 0, 4, 5]
    INIT = [0xBBB5DE72, 0xD4638D5B, 0x92A5F73B, 0x89F8A1C9]

    def __init__(self, key: bytes, khronos: int):
        self.word_size = khronos & 3
        ws = self.word_size
        self.box = _v5_V5_SBOX[ws * 256:(ws + 1) * 256]
        self.con2 = self.CON2_TABLE[ws]
        self.order = self.ORDER_TABLE[ws]
        init = self.INIT[ws]
        initial = _v5_le32(init) * 4
        mk = _v5_xor_bytes(initial, key)
        expanded = bytearray(mk + bytes(32))
        rounds = 8
        for i in range(4, 12):
            at = 4 * (i - 1)
            a = expanded[at] & 0xFF
            b = expanded[at + 1] & 0xFF
            c = expanded[at + 2] & 0xFF
            d = expanded[at + 3] & 0xFF
            if (i & 3) == 0:
                t = ((init >> (rounds & 24)) ^ self.box[b]) & 255
                b = self.box[c]
                c = self.box[d]
                d = self.box[a]
                a = t
            rounds += 2
            expanded[at + 4] = a ^ (expanded[at - 12] & 0xFF)
            expanded[at + 5] = b ^ (expanded[at - 11] & 0xFF)
            expanded[at + 6] = c ^ (expanded[at - 10] & 0xFF)
            expanded[at + 7] = d ^ (expanded[at - 9] & 0xFF)
        self.keys = [[expanded[i * 4 + j] & 0xFF for j in range(4)] for i in range(12)]

    def _add(self, rows, key):
        for i in range(4):
            for j in range(4):
                rows[i][j] ^= key[i][j]

    def _add_con(self, rows, ks):
        for i in range(4):
            for j in range(4):
                rows[i][j] ^= ks[i][self.con2[j]]

    def _sub(self, rows):
        for i in range(4):
            for j in range(4):
                rows[i][j] = self.box[rows[i][j]] & 0xFF
        old = [r[:] for r in rows]
        for i in range(4):
            rows[i] = old[self.con2[i]]

    def _shift(self, rows):
        flat = bytes(rows[i][j] & 0xFF for i in range(4) for j in range(4))
        for i in range(16):
            rows[i // 4][i % 4] = flat[self.order[i]] & 0xFF

    def _shift_con(self, rows):
        old = [r[:] for r in rows]
        for i in range(4):
            for j in range(4):
                rows[i][j] = old[i][self.con2[j]]

    def _sub_keys(self, frm):
        return [self.keys[frm + i][:4] for i in range(4)]

    def _block(self, value):
        rows = [[value[i * 4 + j] & 0xFF for j in range(4)] for i in range(4)]
        self._add_con(rows, self._sub_keys(0))
        for i in range(1, 3):
            self._sub(rows)
            self._shift(rows)
            if i == 1:
                self._shift_con(rows)
                _v5__aes_mix(rows)
            self._add_con(rows, self._sub_keys(i * 4))
        self._add(rows, self._sub_keys(4))
        return bytes(rows[i][j] & 0xFF for i in range(4) for j in range(4))

    def encrypt(self, data: bytes, iv: bytes) -> bytes:
        wire, compact = self.WIRE, self.COMPACT
        plaintext = bytearray(32)
        for i in range(31):
            at = i * 8
            acc = 0
            for j in range(8):
                acc |= (((_v5__aes_src(data, at + j) >> wire[j]) & 1) << compact[j])
            plaintext[i] = acc & 0xFF
        plaintext[31] = 1
        blocks = []
        previous = bytes(iv)
        for i in range(0, len(plaintext), 16):
            value = self._block(_v5_xor_bytes(bytes(plaintext[i:i + 16]), previous))
            blocks.append(value)
            previous = value
        key = b"".join(blocks)
        out = bytearray(data)
        for i in range(31):
            at = i * 8
            k = key[i] & 0xFF
            for j in range(8):
                bit = wire[j]
                mask = (1 << bit) & 0xFF
                _v5__aes_put(out, at + j,
                         (_v5__aes_src(out, at + j) & ((~mask) & 0xFF))
                         | (((k >> compact[j]) & 1) << bit))
        return bytes([key[-1]]) + bytes(out)


def _v5_xmxor(data: bytes, key: bytes) -> bytes:
    n = len(data)
    encoded = bytearray(n)
    for i in range(n):
        at = (i * 4) & 28
        d0 = key[at] & 0xFF
        d1 = key[at + 1] & 0xFF
        d2 = _v5_rotl8(data[i] & 0xFF) + d0
        d2 = (~d2) ^ d1
        d2 = _v5_rotl8_3(d2 & 0xFF)
        d2 = (d2 + d1) & 255
        d2 = (d2 ^ d0) & 255
        encoded[n - i - 1] = (~d2) & 255
    last = (encoded[-1] ^ encoded[-2]) & 255
    first = encoded[0] & 0xFF
    encoded[0] = ((~last) + first) & 255
    encoded[1] = ((encoded[0] ^ encoded[-1] ^ 254) + encoded[1]) & 255
    encoded[2] = (encoded[2] + (((last - first) ^ _v5_rotl8_3(encoded[1] & 0xFF)) ^ 2)) & 255
    for i in range(n - 4):
        temp = _v5_rotl8_3(encoded[i + 2] & 0xFF) ^ encoded[i + 1] ^ (i + 3)
        encoded[i + 3] = ((~temp) + encoded[i + 3]) & 255
    encoded[-1] = (encoded[-1] ^ encoded[-2]) & 255
    total = sum(encoded[i + 1] & 0xFF for i in range(n - 1))
    encoded[0] = ((encoded[0] ^ encoded[1]) + total) & 255
    return bytes(encoded)


def _v5_key_hash(sign_key: bytes, random: int):
    h = _v5_sm3(sign_key + _v5_le32(random) + sign_key)
    d1 = (random >> 16) & 255
    d2 = (((d1 << 11) | (random >> 24)) ^ (d1 >> 5) ^ d1)
    d2 = ~d2
    return h, _v5_le32(d2)


_v5_V5_MAGIC = bytes.fromhex("2d4b4fca49750d433fb5ae2c226dcc56")
_v5_V5_LICENSE = "646637794"
_v5_V5_SIGN_KEY = bytes.fromhex("b23c2a470a20d105dc3f8c4438f8272ed46d6c89ffdcdedd5108698d26e9489d")

_v5_PROCESS_NONCE = base64.urlsafe_b64encode(os.urandom(18)).decode().rstrip("=")
_v5_PROCESS_STARTED = int(time.time() * 1000)


def _v5_rnd_int32():
    return int.from_bytes(os.urandom(4), "big")


def _v5_medusa_v5(url: str, body: bytes | None, khronos: int, who: dict) -> str:
    body_md5 = _v5_md5(body) if body else bytes(16)
    qpos = url.find("?")
    query = url[qpos + 1:] if qpos >= 0 else ""
    query_bytes = query.encode("utf-8")
    query_sm3 = _v5_sm3(query_bytes)
    ts = _v5_le32(khronos)
    f13 = _v5_hash_f13v5(query_sm3, body_md5, ts, khronos)

    version = who["version_name"]
    device_info = _v5_proto([
        [1, 1, "sint"], [2, 2, "sint"], [3, "8662"], [4, who["device_id"]],
        [5, _v5_PROCESS_NONCE], [6, "!noperm!"], [12, "Asia/Shanghai,8"], [13, "zh_CN"],
        [22, who["os_version"]], [25, _v5_PROCESS_STARTED, "sint"],
        [30, who["device_type"]], [31, "HONOR"], [32, who["device_type"]], [34, "HONOR"],
    ])
    env = _v5_proto([
        [6, "v04.10.03.04-bugfix"], [8, who["channel"]],
        [12, device_info, "message"], [14, version],
    ])
    message = _v5_proto([
        [1, _v5_V5_MAGIC, "bytes"], [2, 5, "sint"], [3, _v5_rnd_int32(), "sint"],
        [4, "8662"], [5, who["device_id"]], [6, _v5_V5_LICENSE],
        [7, version], [8, "v04.10.03-ml-android"], [9, 0x040A0300, "sint"],
        [10, bytes(8), "bytes"], [12, khronos, "sint"], [13, f13, "bytes"],
        [14, query_sm3[:6], "bytes"],
        [15, _v5_proto([[1, 1, "sint"], [2, 1, "sint"], [3, 1, "sint"], [5, 1, "sint"]]), "message"],
        [17, khronos, "sint"], [20, "none"], [21, 312, "sint"], [23, env, "message"],
        [24, '{"cmr":16777216,"cmr2":16777216,"un_h":11,"vpn":0,"kd":0,"dyn":"","do":1,"tk":true}'],
    ])

    nonce = _v5_rnd_int32()
    hash_, seed = _v5_key_hash(_v5_V5_SIGN_KEY, nonce)
    transformed = bytearray(_v5_xmxor(message, hash_))
    transformed = bytearray(8) + transformed
    transformed.reverse()
    for i in range(len(transformed)):
        transformed[i] = (transformed[i] ^ seed[(~i) & 3]) & 0xFF
    check = (((query_sm3[0] & 63) << 14) | 0x18000001 | ((f13[0] & 63) << 8)) & _v5_U32
    xm_rand = _v5_rnd_int32()
    packed = (bytes([0xCA]) + _v5_le32(xm_rand) + _v5_le32(check) + bytes(transformed)
              + bytes([(nonce >> 16) & 255, (nonce >> 24) & 255]))
    encrypted = _v5_AesV3(_v5_md5(_v5_V5_SIGN_KEY[:16]), khronos).encrypt(
        packed, _v5_md5(_v5_V5_SIGN_KEY[16:32]))
    prefix = bytearray(_v5_le32(5) + _v5_V5_MAGIC)
    ts_le = _v5_le32(khronos)
    for i in range(len(prefix)):
        prefix[i] ^= ts_le[i & 3]
    return base64.b64encode(
        bytes(prefix) + bytes([nonce & 255, (nonce >> 8) & 255, 0, 1]) + encrypted
    ).decode("ascii")


def _v5_helios_v5(khronos: int) -> str:
    random = _v5_rnd_int32()
    digest = _v5_md5(_v5_le32(random) + b"8662")
    hex_ascii = digest.hex().encode("ascii")
    words = [int.from_bytes(hex_ascii[i * 8:i * 8 + 8], "little") for i in range(4)]
    queue = deque([words[2], words[3]])
    b0 = words[0]
    b8 = words[1]
    table = [0] * 35
    table[0] = words[0]
    for i in range(34):
        x8 = (_v5_rotr64(b8, 8) + b0) & _v5_M64
        x8 ^= i
        queue.append(x8)
        x8 ^= _v5_rotr64(b0, 61)
        table[i + 1] = x8
        b0 = x8
        b8 = queue.popleft()
    text = ("%d-%s-8662" % (khronos, _v5_V5_LICENSE)).encode("utf-8")
    pad_len = ((len(text) + 1 + 15) // 16) * 16
    pad = bytearray([(16 - (len(text) % 16)) & 0xFF]) * pad_len
    pad[:len(text)] = text
    output = []
    for at in range(0, len(pad), 16):
        a = int.from_bytes(pad[at:at + 8], "little")
        b = int.from_bytes(pad[at + 8:at + 16], "little")
        for i in range(34):
            b = table[i] ^ ((a + _v5_rotr64(b, 8)) & _v5_M64)
            a = b ^ _v5_rotr64(a, 61)
        output.append(a.to_bytes(8, "little") + b.to_bytes(8, "little"))
    return base64.b64encode(_v5_le32(random) + b"".join(output)).decode("ascii")


def _v5_branch_v5(query_str: str, body: bytes | None, khronos: int) -> int:
    body_md5 = _v5_md5(body) if body else bytes(16)
    q = _v5_sm3(query_str.encode("utf-8"))
    iv = _v5_get_iv(_v5_get_iv(_v5_get_iv(0x20230928, q), body_md5), _v5_le32(khronos))
    return 0 if (iv & 15) == 12 else 1


def _v5_encode_v5_query(values: dict) -> str:
    parts = []
    for k, v in values.items():
        parts.append(quote(str(k), safe="*-._~") + "=" + quote(str(v), safe="*-._~"))
    return "&".join(parts)


def _v5_sign_playback_v5(base: str, values: dict, body: bytes | None, now_ms: int):
    ts = now_ms // 1000
    for offset in range(1024):
        ticket = now_ms + offset
        qv = dict(values)
        qv["_rticket"] = str(ticket)
        query = _v5_encode_v5_query(qv)
        if _v5_branch_v5(query, body, ts) != 0:
            continue
        url = base + "?" + query
        headers = {
            "x-khronos": str(ts),
            "x-helios": _v5_helios_v5(ts),
            "x-medusa": _v5_medusa_v5(url, body, ts, values),
        }
        if body:
            headers["Content-Type"] = "application/json; charset=utf-8"
            headers["x-ss-stub"] = _v5_md5(body).hex().upper()
        return url, headers
    raise RuntimeError("无法生成播放签名")



_v5_KDF_SALT = bytes.fromhex(
    "4dd4c2e6b83162090e52b3c7a6733ba41cb2462b829ab58a196b39db57177524"
    "f49baf7f08e8d68d26a72e37c1a95a2f1f05a51892aef2949732b62a38aadd58")

_v5_REGISTER_URL = ("https://log5-applog-lf.fqnovel.com/service/2/device_register/"
                "?tt_data=a&cronet_version=8d40f833_2026-03-03&ttnet_version=4.2.243.31-douyin"
                "&use_store_region_cookie=1")
_v5_REGISTER_UA = ("com.phoenix.read/72232 (Linux; U; Android 16; zh_CN; 25053RT47C; "
               "Build/BP2A.250605.031.A3)")


def _v5__pkcs7(data: bytes) -> bytes:
    n = 16 - (len(data) % 16)
    return data + bytes([n]) * n


def _v5__aes_cbc_encrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    data = _v5__pkcs7(data)
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        enc = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
        return enc.update(data) + enc.finalize()
    except Exception:
        pass
    try:
        from Crypto.Cipher import AES
        return AES.new(key, AES.MODE_CBC, iv).encrypt(data)
    except Exception:
        pass
    return _v5_std_aes_cbc_encrypt(key, iv, data)


def _v5__seal(compressed: bytes, random: bytes) -> bytes:
    derived = hashlib.sha512(
        hashlib.sha512(random).digest() + _v5_KDF_SALT).digest()
    plaintext = hashlib.sha512(compressed).digest() + compressed
    return bytes.fromhex("746305100000") + random + _v5__aes_cbc_encrypt(derived[:16], derived[16:32], plaintext)


def _v5_build_body(now: int, cdid: str, random: bytes | None = None) -> bytes:
    header = {
        "display_name": "红果免费短剧", "update_version_code": 73932, "manifest_version_code": 73932,
        "app_version_minor": "7.3.9.32", "aid": 8662, "channel": "update_64", "package": "com.phoenix.read",
        "app_version": "7.3.9.32", "version_code": 73932, "sdk_version": "3.7.0-rc.34-fanqie-xiaoshuo",
        "sdk_target_version": 29, "git_hash": "3a88f4e", "os": "Android", "os_version": "16", "os_api": 36,
        "device_model": "25053RT47C", "device_brand": "Redmi", "device_manufacturer": "Redmi",
        "cpu_abi": "arm64-v8a", "release_build": "b5e187f", "density_dpi": 520, "display_density": "mdpi",
        "resolution": "1280x2772", "language": "zh", "timezone": 8, "access": "wifi", "not_request_sender": 0,
        "carrier": "CHINA MOBILE", "mcc_mnc": "46000", "rom": "eng.root.20231116.160340",
        "rom_version": "W528JS release-keys", "cdid": cdid,
        "sig_hash": "56a962410c494bbaf0b58dba20cae56f", "openudid": os.urandom(8).hex(),
        "clientudid": str(uuid.uuid4()), "ipv6_list": [], "region": "CN", "tz_name": "Asia/Shanghai",
        "tz_offset": 28800, "sim_region": "cn", "sim_serial_number": [], "oaid_may_support": False,
        "req_id": str(uuid.uuid4()), "device_platform": "android",
        "custom": {"account_region_src": "fallback", "account_region": "cn", "host_bit": 64,
                   "dragon_device_type": "phone"},
        "pre_installed_channel": "",
        "apk_first_install_time": now, "is_system_app": 0, "sdk_flavor": "china", "guest_mode": 0,
    }
    payload = {"magic_tag": "ss_app_log", "header": header, "_gen_time": now}
    compressed = gzip.compress(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
        mtime=0)
    random = random if random is not None else os.urandom(32)
    return _v5__seal(compressed, random)


def _v5_build_headers(body: bytes, now: int) -> dict:
    return {
        "User-Agent": _v5_REGISTER_UA,
        "Accept": "application/json",
        "Content-Type": "application/octet-stream;tt-data=a",
        "log-encode-type": "gzip",
        "x-ss-dp": "8662",
        "x-ss-req-ticket": str(now),
        "x-vc-bdturing-sdk-version": "4.0.3.cn",
        "lc": "101",
        "sdk-version": "2",
        "passport-sdk-version": "5051452",
        "x-neptune": "-8|50:51:59:30:40:47:49:39",
        "x-ss-stub": hashlib.md5(body).hexdigest().upper(),
    }


def _v5_response_id(response: dict, name: str) -> str:
    value = response.get(name + "_str")
    if value in (None, ""):
        value = response.get(name)
    if isinstance(value, bool):
        return ""
    if isinstance(value, int):
        return str(value) if value > 0 else ""
    if isinstance(value, str):
        return value if value.isdigit() and any(c != "0" for c in value) and len(value) <= 30 else ""
    return ""


def _v5_parse_response(resp_bytes: bytes, status: int) -> dict:
    if status != 200:
        raise RuntimeError("HTTP %d" % status)
    try:
        j = json.loads(resp_bytes.decode("utf-8"))
    except Exception:
        raise RuntimeError("无效的注册响应(JSON)")
    did = _v5_response_id(j, "device_id")
    iid = _v5_response_id(j, "install_id")
    code = int(j.get("code", j.get("Code", 0)) or 0)
    if not did or not iid or code != 0:
        raise RuntimeError("无效的注册响应")
    return {"device_id": did, "iid": iid, "cdid": j.get("cdid", "")}





_V5_PLAYER_API = ("https://api5-normal-sinfonlinea.fqnovel.com"
                  "/novel/player/multi_video_model/player/v1")
_V5_PLAYER_UA = ("com.phoenix.read/74332 (Linux; U; Android 16; zh_CN; "
                 "25053RT47C; Build/BP2A.250605.031.A3; Cronet/TTNetVersion:04657795 2026-01-23 "
                 "QuicVersion:c67e9834 2025-09-08)")
_V5_PLAYER_DEVICE = {
    "aid": "8662", "app_name": "novelread", "version_code": "74332",
    "version_name": "7.4.3.32", "channel": "update_64",
    "device_platform": "android", "device_type": "25053RT47C", "os_version": "16",
    "update_version_code": "74332", "ac": "wifi", "os": "android", "ssmix": "a",
    "device_brand": "Redmi", "language": "zh", "os_api": "36",
    "manifest_version_code": "74332", "resolution": "1280*2772", "dpi": "520",
    "host_abi": "arm64-v8a", "dragon_device_type": "phone",
    "compliance_status": "0", "need_personal_recommend": "1",
    "player_so_load": "1", "is_android_pad_screen": "0",
}


def _v5_register_identity() -> dict:
    last_err: BaseException | None = None
    for attempt in range(2):
        now = int(time.time() * 1000)
        cdid = str(uuid.uuid4())
        body = _v5_build_body(now, cdid)
        headers = _v5_build_headers(body, now)
        try:
            resp = requests.post(
                _v5_REGISTER_URL, data=body, headers=headers, timeout=10
            )
            if resp.status_code == 429 or resp.status_code >= 500:
                raise HongguoPluginError("设备注册 HTTP %d" % resp.status_code)
            return _v5_parse_response(resp.content, resp.status_code)
        except (requests.RequestException, HongguoPluginError, RuntimeError) as err:
            last_err = err
            if attempt == 0:
                time.sleep(0.35)
    raise HongguoPluginError("匿名设备注册失败: %s" % last_err)


_V5_DETAIL_API = ("https://api5-normal-sinfonlineb.fqnovel.com"
                        "/reading/bookapi/video_tab/video_detail/v1/")
_V5_DETAIL_UA = ("com.phoenix.read/73932 (Linux; U; Android 16; zh_CN; "
                       "25053RT47C; Build/BP2A.250605.031.A3)")
_V5_DETAIL_CACHE: dict[str, dict[str, Any]] = {}
_V5_DETAIL_LOCK = threading.RLock()
_V5_DETAIL_IDENT: dict[str, Any] | None = None
_V5_DETAIL_IDENT_AT = 0.0
_V5_DETAIL_TTL = 600.0
_V5_DETAIL_STALE_TTL = 24 * 3600.0
_V5_DETAIL_CACHE_MAX = 32


def _v5_detail_identity(force: bool = False) -> dict:
    global _V5_DETAIL_IDENT, _V5_DETAIL_IDENT_AT
    with _V5_DETAIL_LOCK:
        if (not force and _V5_DETAIL_IDENT and
                time.time() - _V5_DETAIL_IDENT_AT < 6 * 3600):
            return dict(_V5_DETAIL_IDENT)
        ident = _v5_register_identity()
        _V5_DETAIL_IDENT = dict(ident)
        _V5_DETAIL_IDENT_AT = time.time()
        return dict(ident)


def _v5_identity_invalidate(identity: Mapping[str, Any] | None) -> None:
    global _V5_DETAIL_IDENT, _V5_DETAIL_IDENT_AT
    if not identity:
        return
    with _V5_DETAIL_LOCK:
        current = _V5_DETAIL_IDENT or {}
        if (str(current.get("device_id") or "") ==
                str(identity.get("device_id") or "")):
            _V5_DETAIL_IDENT = None
            _V5_DETAIL_IDENT_AT = 0.0


def _v5_video_detail_network(series_id: str) -> dict:
    sid = str(series_id or "").strip()
    if not sid.isdigit():
        raise HongguoPluginError("剧集编号无效")
    with _V5_DETAIL_LOCK:
        cached = _V5_DETAIL_CACHE.get(sid)
        if cached and time.time() - float(cached.get("t") or 0) < _V5_DETAIL_TTL:
            return {"title": cached.get("title") or "",
                    "list": list(cached.get("list") or [])}

    ident = _v5_detail_identity()
    values = {
        "aid": "8662", "app_name": "novelread",
        "version_code": "73932", "version_name": "7.3.9.32",
        "update_version_code": "73932", "manifest_version_code": "73932",
        "os": "android", "ssmix": "a", "channel": "update_64",
        "device_platform": "android", "device_type": "25053RT47C",
        "device_brand": "Redmi", "os_version": "16", "os_api": "36",
        "ac": "wifi", "language": "zh", "host_abi": "arm64-v8a",
        "device_id": str(ident.get("device_id") or ""),
        "iid": str(ident.get("iid") or ""),
        "video_series_id": sid, "vs_id_type": "1", "source": "7",
    }
    query = _v5_encode_v5_query(values)
    url = _V5_DETAIL_API + "?" + query
    ts = int(time.time())
    headers = {
        "User-Agent": _V5_DETAIL_UA,
        "Accept": "application/json",
        "X-Khronos": str(ts),
        "X-SS-STUB": hashlib.md5(b"").hexdigest().upper(),
        "X-Helios": _v5_helios_v5(ts),
        "X-Medusa": _v5_medusa_v5(url, None, ts, values),
    }
    resp = None
    last_error: BaseException | None = None
    for attempt in range(2):
        try:
            resp = requests.get(url, headers=headers, timeout=12, allow_redirects=False)
        except requests.RequestException as err:
            last_error = err
            resp = None
        else:
            if resp.status_code != 429 and resp.status_code < 500:
                break
            last_error = HongguoPluginError("App 详情 HTTP %d" % resp.status_code)
        if attempt == 0:
            time.sleep(0.4)
    if resp is None:
        raise HongguoPluginError("App 详情请求失败: %s" % last_error)
    if resp.status_code != 200:
        raise HongguoPluginError("App 详情 HTTP %d" % resp.status_code)
    if not resp.content:
        raise HongguoPluginError("App 详情空响应")
    try:
        payload = resp.json()
    except ValueError as exc:
        raise HongguoPluginError("App 详情不是 JSON") from exc
    code = int(payload.get("code", payload.get("Code", 0)) or 0)
    video_data = ((payload.get("data") or {}).get("video_data") or {})
    if code != 0 or not isinstance(video_data, Mapping):
        raise HongguoPluginError("App 详情未返回 video_data（code=%s）" % code)

    rows = []
    for pos, item in enumerate(video_data.get("video_list") or [], 1):
        if not isinstance(item, Mapping):
            continue
        vid = _text(item.get("vid"))
        if not vid.isdigit():
            continue
        try:
            idx = int(item.get("vid_index") or item.get("idx") or pos)
        except (TypeError, ValueError):
            idx = pos
        rows.append({"vid": vid, "title": str(item.get("title") or ""), "idx": idx})
    rows.sort(key=lambda row: row["idx"])
    if not rows:
        raise HongguoPluginError("App 详情没有可用分集")
    result = {"title": str(video_data.get("series_title") or ""), "list": rows}
    with _V5_DETAIL_LOCK:
        while len(_V5_DETAIL_CACHE) >= _V5_DETAIL_CACHE_MAX:
            oldest = min(_V5_DETAIL_CACHE,
                         key=lambda key: float((_V5_DETAIL_CACHE.get(key) or {}).get("t") or 0))
            _V5_DETAIL_CACHE.pop(oldest, None)
        _V5_DETAIL_CACHE[sid] = {
            "t": time.time(), "title": result["title"], "list": list(rows),
        }
    return result


def _v5_video_detail(series_id: str) -> dict:
    sid = str(series_id or "").strip()
    try:
        return _v5_video_detail_network(sid)
    except Exception:
        with _V5_DETAIL_LOCK:
            cached = _V5_DETAIL_CACHE.get(sid)
            if cached and time.time() - float(cached.get("t") or 0) < _V5_DETAIL_STALE_TTL:
                return {"title": cached.get("title") or "",
                        "list": list(cached.get("list") or [])}
        raise


def _hg_resolve_episodes(series_id: str, web_vids: Any) -> list[str]:
    sid = str(series_id or "").strip()
    web = [str(v or "").strip() for v in (web_vids or [])]
    web = [v for v in web if _hg_valid_episode_id(v)]
    try:
        detail = _v5_video_detail(sid)
        app = [str(row.get("vid") or "") for row in detail.get("list") or []
               if str(row.get("vid") or "").isdigit()]
    except Exception:
        app = []
    if not app:
        for vid in web:
            _dm_remember_series(vid, sid)
        return web

    for index, app_vid in enumerate(app):
        _dm_remember_series(app_vid, sid)
        if index < len(web):
            _hg_remember_episode_alias(web[index], app_vid)
            _dm_remember_series(web[index], sid)
    return app


def _v5_request_timeout(deadline: float | None, default: float = 8.0) -> float:
    if deadline is None:
        return default
    remaining = deadline - time.time()
    if remaining <= 0:
        raise HongguoPluginError("签名请求已超过总时限")
    return min(default, remaining)


def _v5_request_model(video_id: str, deadline: float | None = None,
                            batch_ids=None) -> dict:
    vid = _text(video_id)
    if not vid.isdigit():
        raise HongguoPluginError("分集编号无效")
    batch = [str(v) for v in (batch_ids or []) if str(v).isdigit()]
    if batch and vid not in batch:
        batch.insert(0, vid)
    batch = list(dict.fromkeys(batch))[:20]
    identity = _v5_detail_identity()
    payload = {
        "biz_param": {
            "detail_page_version": 0, "device_level": 4,
            "disable_digg_stat": False, "disable_video_relate_book": False,
            "need_all_video_definition": True, "need_mp4_align": False,
            "use_os_player": False, "use_server_dns": True,
            "use_server_dns_scene": "cold_start_stage", "video_platform": 1024,
        },
        "dr_scene": "player",
        "mixed_video_id_map": {"1004": batch if batch else [vid]},
    }
    try:
        body = gzip.compress(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
            mtime=0)
    except TypeError:
        body = gzip.compress(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    values = dict(_V5_PLAYER_DEVICE)
    values.update({"iid": identity["iid"], "cdid": identity["cdid"],
                   "device_id": identity["device_id"]})
    url, sign_headers = _v5_sign_playback_v5(_V5_PLAYER_API, values, body, int(time.time() * 1000))
    headers = {
        "User-Agent": _V5_PLAYER_UA,
        "Accept": "application/json",
        "Content-Encoding": "gzip",
        "sdk-version": "2",
        "x-tt-request-tag": "t=0;n=0",
    }
    headers.update(sign_headers)
    resp = requests.post(
        url, data=body, headers=headers,
        timeout=_v5_request_timeout(deadline), allow_redirects=False
    )
    if resp.status_code != 200:
        raise HongguoPluginError("App 接口 HTTP %d" % resp.status_code)
    text = resp.text
    if not text.strip():
        raise HongguoPluginError("App 接口未返回 data")
    try:
        j = json.loads(text)
    except Exception as exc:
        raise HongguoPluginError("接口响应不是 JSON") from exc
    code = int(j.get("Code", j.get("code", 0)) or 0)
    data = j.get("data")
    if code != 0 or not isinstance(data, Mapping) or not data:
        raise HongguoPluginError("播放接口未返回 data（code=%s）" % code)
    if batch:
        return {"__batch__": dict(data)}
    entries = data.get("1004")
    if not isinstance(entries, Mapping):
        entries = data
    entry = entries.get(vid)
    if not isinstance(entry, Mapping):
        for value in entries.values():
            if isinstance(value, Mapping) and value.get("video_model") is not None:
                entry = value
                break
    if isinstance(entry, Mapping) and entry.get("video_model") is not None:
        raw = entry.get("video_model")
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except ValueError as exc:
                raise HongguoPluginError("video_model JSON 无效") from exc
        if not isinstance(raw, Mapping):
            raise HongguoPluginError("video_model 为空")
        return {"video_model": dict(raw)}
    if data.get("video_model") is not None:
        return {"video_model": dict(data["video_model"])}
    raise HongguoPluginError("播放接口未返回所选分集")


_V5_PRELOAD_API = "https://reading.snssdk.com/novel/player/multi_video_model/preload/v1"
_V5_PRELOAD_UA = "okhttp/4.12.0"
_V5_PRELOAD_DEVICE = {
    "aid": "8662", "app_name": "novelread",
    "version_code": "74532", "version_name": "7.4.5.32",
    "update_version_code": "74532", "manifest_version_code": "74532",
    "os": "android", "ssmix": "a", "channel": "update_64",
    "device_platform": "android", "device_type": "25053RT47C",
    "device_brand": "Redmi", "os_version": "16", "os_api": "36",
    "ac": "wifi", "language": "zh", "host_abi": "arm64-v8a",
}


def _v5_preload_model(video_id: str, identity: Mapping[str, Any] | None = None,
                            deadline: float | None = None) -> dict:
    vid = _text(video_id)
    if not vid.isdigit():
        raise HongguoPluginError("分集编号无效")
    if identity is None:
        identity = _v5_detail_identity()
    payload = {
        "biz_param": {
            "detail_page_version": 0, "device_level": 2,
            "disable_digg_stat": False, "disable_video_relate_book": False,
            "need_all_video_definition": True, "need_mp4_align": False,
            "use_os_player": False, "use_server_dns": False, "video_platform": 1024,
        },
        "mixed_video_id_map": {"1004": [vid]},
        "dr_scene": "preload",
    }
    try:
        body = gzip.compress(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
            mtime=0)
    except TypeError:
        body = gzip.compress(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    values = dict(_V5_PRELOAD_DEVICE)
    values.update({"iid": identity["iid"], "cdid": identity["cdid"],
                   "device_id": identity["device_id"]})
    url, sign_headers = _v5_sign_playback_v5(_V5_PRELOAD_API, values, body, int(time.time() * 1000))
    headers = {
        "User-Agent": _V5_PRELOAD_UA,
        "Accept": "application/json",
        "Content-Encoding": "gzip",
    }
    headers.update(sign_headers)
    resp = requests.post(
        url, data=body, headers=headers,
        timeout=_v5_request_timeout(deadline), allow_redirects=False
    )
    if resp.status_code != 200:
        raise HongguoPluginError("preload 接口 HTTP %d" % resp.status_code)
    text = resp.text
    if not text.strip():
        raise HongguoPluginError("preload 接口未返回 data（HTTP 200 空响应）")
    try:
        j = json.loads(text)
    except Exception as exc:
        raise HongguoPluginError("preload 响应不是 JSON") from exc
    code = int(j.get("Code", j.get("code", 0)) or 0)
    data = j.get("data")
    if code != 0 or not isinstance(data, Mapping) or not data:
        raise HongguoPluginError("preload 播放接口未返回 data（code=%s）" % code)
    rows = data.get("video_model_data")
    if not isinstance(rows, Mapping):
        rows = data
    entry = rows.get(vid)
    if not isinstance(entry, Mapping):
        entry = next((v for v in rows.values()
                      if isinstance(v, Mapping) and v.get("video_model") is not None), None)
    if not isinstance(entry, Mapping) or entry.get("video_model") is None:
        raise HongguoPluginError("preload 播放接口未返回所选分集")
    raw = entry.get("video_model")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError as exc:
            raise HongguoPluginError("preload video_model JSON 无效") from exc
    if not isinstance(raw, Mapping):
        raise HongguoPluginError("preload video_model 为空")
    return {"video_model": dict(raw)}


_V5_VM_HOSTS = (
    "api5-normal-sinfonlinea.fqnovel.com",
    "api5-normal-sinfonlineb.fqnovel.com",
    "api5-normal-sinfonlinec.fqnovel.com",
)
_V5_VM_HOST_GOOD: str | None = None
_V5_VM_UA = ("com.phoenix.read/74532 (Linux; U; Android 16; zh_CN_#Hans; "
                   "25053RT47C; Build/BP2A;tt-ok/3.12.13.20)")
_V5_VM_DEVICE = {
    "aid": "8662", "app_name": "novelread",
    "version_code": "74532", "version_name": "7.4.5.32",
    "update_version_code": "74532", "manifest_version_code": "74532",
    "os": "android", "ssmix": "a", "channel": "update_64",
    "device_platform": "android", "device_type": "25053RT47C",
    "device_brand": "Redmi", "os_version": "16", "os_api": "36",
    "ac": "wifi", "language": "zh", "host_abi": "arm64-v8a",
}


def _v5_vm_model(video_id: str, identity: Mapping[str, Any] | None = None,
                       deadline: float | None = None) -> dict:
    vid = _text(video_id)
    if not vid.isdigit():
        raise HongguoPluginError("分集编号无效")
    if identity is None:
        identity = _v5_detail_identity()
    payload = {
        "biz_param": {
            "detail_page_version": 0, "device_level": 1,
            "disable_digg_stat": False, "disable_video_relate_book": True,
            "dr_scene": "player", "need_all_video_definition": True,
            "need_mp4_align": False, "use_os_player": False,
            "use_server_dns": False, "video_platform": 1024,
        },
        "mixed_video_id_map": {"1004": [vid]},
        "video_id": vid,
    }
    try:
        body = gzip.compress(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
            mtime=0)
    except TypeError:
        body = gzip.compress(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    values = dict(_V5_VM_DEVICE)
    values.update({"iid": identity["iid"], "cdid": identity["cdid"],
                   "device_id": identity["device_id"]})
    global _V5_VM_HOST_GOOD
    hosts = []
    if _V5_VM_HOST_GOOD:
        hosts.append(_V5_VM_HOST_GOOD)
    hosts += [h for h in _V5_VM_HOSTS if h != _V5_VM_HOST_GOOD]
    text = ""
    last_err: BaseException | None = None
    for host in hosts:
        api = "https://%s/novel/player/video_model/v1/" % host
        url, sign_headers = _v5_sign_playback_v5(
            api, values, body, int(time.time() * 1000))
        headers = {
            "User-Agent": _V5_VM_UA,
            "Accept": "application/json",
            "Content-Encoding": "gzip",
        }
        headers.update(sign_headers)
        try:
            resp = requests.post(
                url, data=body, headers=headers,
                timeout=_v5_request_timeout(deadline), allow_redirects=False
            )
        except requests.RequestException as err:
            last_err = HongguoPluginError("video_model 域名 %s 请求异常: %s" % (host, err))
            continue
        if resp.status_code != 200:
            last_err = HongguoPluginError("video_model 域名 %s HTTP %d"
                                          % (host, resp.status_code))
            continue
        text = resp.text
        if not text.strip():
            last_err = HongguoPluginError(
                "video_model 域名 %s 空响应" % host)
            continue
        _V5_VM_HOST_GOOD = host
        break
    if not text.strip():
        raise last_err or HongguoPluginError("video_model 接口全部域名失败")
    try:
        j = json.loads(text)
    except Exception as exc:
        raise HongguoPluginError("video_model 响应不是 JSON") from exc
    code = int(j.get("Code", j.get("code", 0)) or 0)
    data = j.get("data")
    if code != 0 or not isinstance(data, Mapping) or not data:
        raise HongguoPluginError("video_model 接口未返回 data（code=%s）" % code)
    raw = data.get("video_model")
    if raw is None:
        entry = data.get(vid)
        if entry is None:
            bucket = data.get("1004")
            if isinstance(bucket, Mapping):
                entry = bucket.get(vid) or next(
                    (v for v in bucket.values() if isinstance(v, Mapping)), None)
        if isinstance(entry, Mapping):
            raw = entry.get("video_model")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError as exc:
            raise HongguoPluginError("video_model JSON 无效") from exc
    if not isinstance(raw, Mapping) or not raw:
        raise HongguoPluginError("video_model 为空")
    return {"video_model": dict(raw)}


def _v5_player_entry(video_id: str, identity=None, deadline: float | None = None) -> dict:
    return _v5_request_model(video_id, deadline=deadline)


def _v5_preload_first_network(video_id: str, deadline: float | None = None):
    import time as _t
    try:
        identity = _v5_detail_identity()
    except Exception:
        identity = None
    for _i in range(3):
        if deadline is not None and _t.time() > deadline:
            break
        if _i > 0 and identity is not None:
            try:
                _v5_identity_invalidate(identity)
                identity = _v5_detail_identity(force=True)
            except Exception:
                pass
        for _fn in (_v5_player_entry, _v5_vm_model, _v5_preload_model):
            try:
                entry = _fn(video_id, identity, deadline=deadline)
                raw = entry.get("video_model")
                if isinstance(raw, str):
                    raw = json.loads(raw)
                if isinstance(raw, Mapping) and raw:
                    return dict(raw)
            except Exception:
                continue
    return None


_V5_MODEL_CACHE: dict[str, dict[str, Any]] = {}
_V5_MODEL_LOCKS: dict[str, threading.Lock] = {}
_V5_MODEL_GUARD = threading.RLock()
_V5_MODEL_TTL = 120.0
_V5_MODEL_CACHE_MAX = 32
_V5_MODEL_STATS = {"hits": 0, "network": 0, "stored": 0}


def _v5_preload_first(video_id: str, deadline: float | None = None):
    vid = str(video_id or "").strip()
    if not vid.isdigit():
        return _v5_preload_first_network(video_id, deadline)
    now = time.time()
    with _V5_MODEL_GUARD:
        cached = _V5_MODEL_CACHE.get(vid)
        if cached and now - float(cached.get("t") or 0) < _V5_MODEL_TTL:
            _V5_MODEL_STATS["hits"] += 1
            return dict(cached.get("model") or {})
        lock = _V5_MODEL_LOCKS.get(vid)
        if lock is None:
            if len(_V5_MODEL_LOCKS) >= 64:
                for key, old in list(_V5_MODEL_LOCKS.items()):
                    if not old.locked():
                        _V5_MODEL_LOCKS.pop(key, None)
                        if len(_V5_MODEL_LOCKS) < 32:
                            break
            lock = _V5_MODEL_LOCKS[vid] = threading.Lock()
    if not lock.acquire(timeout=6.0):
        return _v5_preload_first_network(video_id, deadline)
    try:
        with _V5_MODEL_GUARD:
            cached = _V5_MODEL_CACHE.get(vid)
            if cached and time.time() - float(cached.get("t") or 0) < _V5_MODEL_TTL:
                _V5_MODEL_STATS["hits"] += 1
                return dict(cached.get("model") or {})
            _V5_MODEL_STATS["network"] += 1
        model = _v5_preload_first_network(video_id, deadline)
        if isinstance(model, Mapping) and model:
            with _V5_MODEL_GUARD:
                if vid not in _V5_MODEL_CACHE:
                    while len(_V5_MODEL_CACHE) >= _V5_MODEL_CACHE_MAX:
                        oldest = min(_V5_MODEL_CACHE,
                                     key=lambda key: float((_V5_MODEL_CACHE.get(key) or {}).get("t") or 0))
                        _V5_MODEL_CACHE.pop(oldest, None)
                _V5_MODEL_CACHE[vid] = {"t": time.time(), "model": dict(model)}
                _V5_MODEL_STATS["stored"] += 1
        return model
    finally:
        lock.release()


def _v5_preload_first_invalidate(video_id: str) -> None:
    vid = _hg_app_episode_id(video_id)
    with _V5_MODEL_GUARD:
        _V5_MODEL_CACHE.pop(str(vid or ""), None)


def _v5_batch_warm(vids, deadline: float | None = None) -> int:
    todo = [str(v) for v in (vids or []) if str(v).isdigit()]
    todo = list(dict.fromkeys(todo))[:20]
    if len(todo) < 2:
        return 0
    try:
        got = _v5_request_model(todo[0], deadline=deadline, batch_ids=todo)
    except Exception:
        return 0
    root = got.get("__batch__") if isinstance(got, Mapping) else None
    if not isinstance(root, Mapping):
        return 0
    bucket = root.get("1004") if isinstance(root.get("1004"), Mapping) else root
    stored = 0
    for vid in todo:
        entry = bucket.get(vid) if isinstance(bucket, Mapping) else None
        if not isinstance(entry, Mapping):
            continue
        raw = entry.get("video_model")
        if isinstance(raw, str):
            try:
                raw = json.loads(raw)
            except ValueError:
                continue
        if not isinstance(raw, Mapping) or not raw:
            continue
        with _V5_MODEL_GUARD:
            if vid not in _V5_MODEL_CACHE:
                while len(_V5_MODEL_CACHE) >= _V5_MODEL_CACHE_MAX:
                    oldest = min(_V5_MODEL_CACHE,
                                 key=lambda key: float((_V5_MODEL_CACHE.get(key) or {}).get("t") or 0))
                    _V5_MODEL_CACHE.pop(oldest, None)
            _V5_MODEL_CACHE[vid] = {"t": time.time(), "model": dict(raw)}
        stored += 1
    return stored


def _video_model(video_id: str, config: Mapping[str, Any], deadline: float | None = None,
                 quality: str = "1080") -> dict[str, Any]:
    quality = _quality(quality)
    original_id = str(video_id or "").strip()
    video_id = _hg_app_episode_id(original_id)
    if not video_id.isdigit():
        if quality == "360":
            fallback = _hg_web_model(original_id, deadline)
            if fallback is not None:
                return fallback
        raise HongguoPluginError("官网分集令牌暂无 App 数字映射")
    last_err: BaseException | None = None
    try:
        model = _v5_preload_first(video_id, deadline)
        if isinstance(model, Mapping) and model:
            return dict(model)
    except Exception as err:
        last_err = err
    if quality == "360":
        fallback = _hg_web_model(original_id, deadline)
        if fallback is not None:
            return fallback
    raise HongguoPluginError("App 播放模型获取失败: %s" % (last_err or "空响应"))


def _video_list_from_model(model: Mapping[str, Any]) -> Any:
    for key in ("video_list", "dynamic_video_list"):
        if model.get(key) is not None:
            return model[key]
    dynamic = model.get("dynamic_video")
    if isinstance(dynamic, Mapping):
        for key in ("dynamic_video_list", "video_list", "list"):
            if dynamic.get(key) is not None:
                return dynamic[key]
    video_info = model.get("video_info")
    if isinstance(video_info, Mapping):
        data = video_info.get("data")
        if isinstance(data, Mapping):
            return _video_list_from_model(data)
    data = model.get("data")
    if isinstance(data, Mapping):
        return _video_list_from_model(data)
    return None


_QUALITY_ORDER = ("2160", "1440", "1080", "720", "576", "540", "480", "360")

_HG_SESSION_Q: dict[str, tuple] = {}
_HG_SESSION_LOCK = threading.Lock()
_HG_SESSION_TTL = 1800.0
_HG_VID_QUEUE: dict[str, list] = {}
_HG_QUEUE_LOCK = threading.Lock()


def _hg_session_cap(sid: str) -> str:
    with _HG_SESSION_LOCK:
        item = _HG_SESSION_Q.get(str(sid) or "")
        if not item:
            return ""
        q, ts = item
        if time.time() - ts > _HG_SESSION_TTL:
            _HG_SESSION_Q.pop(str(sid), None)
            return ""
        return str(q)


def _hg_session_cap_set(sid: str, q: str) -> None:
    if not sid or q not in _QUALITY_ORDER:
        return
    with _HG_SESSION_LOCK:
        old = _HG_SESSION_Q.get(str(sid))
        old_q = old[0] if old else None
        if old_q is None or _QUALITY_ORDER.index(q) > _QUALITY_ORDER.index(old_q):
            _HG_SESSION_Q[str(sid)] = (q, time.time())


def _quality_fallbacks(q: str) -> list:
    try:
        start = _QUALITY_ORDER.index(q)
    except ValueError:
        start = 0
    return list(_QUALITY_ORDER[start:]) + list(_QUALITY_ORDER[:start])


def _hg_cap_quality(sid: str, q: str) -> str:
    cap = _hg_session_cap(sid)
    if cap and cap in _QUALITY_ORDER and q in _QUALITY_ORDER:
        if _QUALITY_ORDER.index(cap) > _QUALITY_ORDER.index(q):
            return cap
    return q


def _hg_vid_queue_set(vids) -> None:
    vs = [str(v) for v in (vids or []) if str(v).isdigit()]
    with _HG_QUEUE_LOCK:
        for i, v in enumerate(vs):
            _HG_VID_QUEUE[v] = vs[i + 1:i + 6]


def _hg_vid_queue_next(vid, n: int = 5) -> list:
    with _HG_QUEUE_LOCK:
        return list(_HG_VID_QUEUE.get(str(vid) or "", []))[:n]

def _int(value: Any) -> int:
    match = re.search(r"\d+", _text(value))
    return int(match.group()) if match else 0

def _quality(value: Any) -> str:
    text = _text(value).lower()
    match = re.search(r"(2160|1440|1080|720|576|540|480|360)", text)
    return match.group(1) if match else "1080"

_QTYPE_TO_Q = {"0": "2160", "2": "1440", "1": "1080",
               "10": "720", "20": "540", "30": "480", "40": "360"}

def _select_quality(video_list: Any, wanted: str = "1080") -> tuple[str, dict[str, Any]]:

    def rows_from(value: Any, hinted_quality: str = "") -> list[tuple[str, dict[str, Any]]]:
        if isinstance(value, list):
            result: list[tuple[str, dict[str, Any]]] = []
            for item in value:
                result.extend(rows_from(item, hinted_quality))
            return result
        if not isinstance(value, Mapping):
            return []
        if any(
            key in value
            for key in (
                "main_url",
                "backup_url",
                "backup_url_1",
                "play_addr",
                "spade_a",
                "encrypt_info",
            )
        ):
            return [(hinted_quality, dict(value))]
        result = []
        for key, item in value.items():
            if key in {"dynamic_video", "video_info", "data"} and isinstance(item, Mapping):
                result.extend(rows_from(item, hinted_quality))
                continue
            if key in {"video_list", "dynamic_video_list", "list"}:
                result.extend(rows_from(item, _quality(key)))
                continue
            if isinstance(item, (Mapping, list)):
                result.extend(rows_from(item, _quality(key)))
        return result

    candidates = rows_from(video_list)
    rows: dict[str, dict[str, Any]] = {}
    for hinted_quality, item in candidates:
        quality_type = item.get("quality_type")
        quality_hint = (_QTYPE_TO_Q.get(str(quality_type), "")
                        if quality_type is not None else "")
        definition = _quality(
            item.get("definition")
            or item.get("vheight")
            or (item.get("video_meta") or {}).get("definition")
            or quality_hint
            or hinted_quality
        )
        rows[definition] = item
    if not rows:
        raise HongguoPluginError("播放模型没有清晰度")
    requested = _quality(wanted)
    for definition in _quality_fallbacks(requested):
        if definition in rows:
            return definition, rows[definition]
    raise HongguoPluginError("播放模型没有可用清晰度")

def _fallback_api_value(value: Any) -> str:
    if isinstance(value, Mapping):
        return _first(
            value.get("fallback_api"),
            value.get("url"),
            value.get("api"),
            value.get("data"),
        )
    if isinstance(value, (list, tuple)):
        for item in value:
            result = _fallback_api_value(item)
            if result:
                return result
        return ""
    text = _text(value)
    if text.startswith("{"):
        try:
            decoded = json.loads(text)
        except ValueError:
            decoded = {}
        if decoded:
            return _fallback_api_value(decoded)
    return text if len(text) > 10 else ""

def _decrypt_spade_url(value: str, key_seed: bytes) -> str:
    raw = _b64(value)
    if len(raw) < 20 or raw[0] != 0xA8 or raw[2:4] != b"\x01\x00":
        raise HongguoPluginError("spade URL 头无效")
    cipher_data = raw[4 : len(raw) - (len(raw) - 4) % 16]
    if not cipher_data:
        raise HongguoPluginError("spade URL 密文为空")
    constants = bytes.fromhex(
        "4dd4c2e6b83162090e52b3c7a6733ba4"
        "1cb2462b829ab58a196b39db57177524"
        "f49baf7f08e8d68d26a72e37c1a95a2f"
        "1f05a51892aef2949732b62a38aadd58"
    )
    first = hashlib.sha512(key_seed).digest()
    second = hashlib.sha512(first + constants).digest()
    plaintext = _aes_cbc_decrypt(second[:16], second[16:32], cipher_data)
    if plaintext:
        padding = plaintext[-1]
        if 1 <= padding <= 16 and padding <= len(plaintext):
            plaintext = plaintext[:-padding]
    return plaintext.rstrip(b"\0").decode("utf-8", errors="replace")

def _key_seed_from_model(model: Mapping[str, Any]) -> bytes:
    value = _text(model.get("key_seed"))
    if value:
        return _b64(value)
    for key in ("dynamic_video", "video_info", "data"):
        nested = model.get(key)
        if isinstance(nested, Mapping):
            result = _key_seed_from_model(nested)
            if result:
                return result
    return b""



def _page(url, timeout=30, attempts=3):
    last_err = None
    for attempt in range(max(1, attempts)):
        try:
            r = requests.get(
                url,
                headers={
                    "User-Agent": UA,
                    "Accept-Language": "zh-CN,zh;q=0.9",
                    "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
                    "Cache-Control": "no-cache",
                },
                timeout=timeout,
            )
            r.raise_for_status()
            r.encoding = r.encoding or "utf-8"
            if not r.text or "_ROUTER_DATA" not in r.text:
                raise RuntimeError("empty or invalid page")
            return r.text
        except Exception as err:
            last_err = err
            if attempt + 1 < max(1, attempts):
                try:
                    time.sleep(0.6 * (attempt + 1))
                except Exception:
                    pass
    raise RuntimeError("page fetch failed: %s" % last_err)

def _data(url, timeout=30, attempts=3):
    html = _page(url, timeout=timeout, attempts=attempts)
    m = re.search(r"(?:window\.)?_ROUTER_DATA\s*=\s*", html)
    if not m:
        return {}
    try:
        return json.JSONDecoder().raw_decode(html[m.end():])[0]
    except (ValueError, TypeError):
        return {}

def _item(x):
    x = x or {}
    vd = x.get("video_data") if isinstance(x.get("video_data"), dict) else x
    sid = str(
        vd.get("series_id")
        or x.get("series_id")
        or x.get("keyword")
        or vd.get("keyword")
        or ""
    )
    name = str(
        vd.get("series_title")
        or vd.get("series_name")
        or x.get("series_name")
        or x.get("name")
        or "未命名"
    )
    count = vd.get("episode_cnt") or x.get("episode_cnt") or 0
    pic = str(vd.get("series_cover") or x.get("series_cover") or "")
    intro = str(vd.get("series_intro") or x.get("series_intro") or "")
    return {
        "vod_id": sid,
        "vod_name": name,
        "vod_pic": pic,
        "vod_remarks": ("全%s集" % count) if count else "",
        "vod_content": intro,
    }

def _cat_item(x):
    return _item(x)

def _filter_group(key, name, values):
    return {"key": key, "name": name, "value": [{"n": n, "v": v} for n, v in values]}


_CATEGORY_TYPE = {
    "all": "real-drama",
    "comic": "comic-drama",
    "ai_comic": "ai-drama",
}
_SELECTOR_FALLBACK = {
    "real-drama": [
        ("爱情", "romance"), ("年代", "period"), ("逆袭", "comeback"), ("传奇", "legend"),
        ("成长", "growth"), ("家庭", "family"), ("家族", "clan"), ("萌宝", "cute-kids"),
        ("悬疑", "suspense"), ("惊悚", "thriller"), ("恐怖", "horror"), ("志怪", "supernatural"),
        ("古装", "costume"), ("玄幻", "fantasy"), ("奇幻", "wonder"), ("都市", "urban"),
        ("青春", "youth"), ("喜剧", "comedy"), ("科幻", "sci-fi"), ("灾难", "disaster"),
        ("动作冒险", "action-adventure"), ("战争", "war"), ("综艺", "variety"), ("剧情", "drama"),
    ],
    "comic-drama": [
        ("脑洞", "creative"), ("玄幻", "fantasy"), ("剧情", "drama"), ("末世", "apocalypse"),
        ("豪门", "wealthy-family"), ("奇幻", "wonder"), ("科幻", "sci-fi"), ("冒险", "adventure"),
    ],
    "ai-drama": [
        ("脑洞", "creative"), ("玄幻", "fantasy"), ("剧情", "drama"), ("末世", "apocalypse"),
        ("豪门", "wealthy-family"), ("奇幻", "wonder"), ("科幻", "sci-fi"), ("冒险", "adventure"),
    ],
}
_SELECTOR_TTL = 6 * 3600
_HOME_TTL = 10 * 60
_UI_CACHE_MEM: dict[str, Any] = {}




def _ui_cache_get(name: str, ttl: float):
    entry = _ui_cache_entry(name)
    if not entry or not entry[1]:
        return None
    if time.time() - entry[0] >= ttl:
        return None
    return entry[1]


def _ui_cache_entry(name: str):
    hit = _UI_CACHE_MEM.get(name)
    if hit:
        return hit
    return None


def _ui_cache_put(name: str, value: Any) -> None:
    _UI_CACHE_MEM[name] = (time.time(), value)


_HOME_REFRESHING = False
_SEL_REFRESHING: set[str] = set()
_REFRESH_LOCK = threading.RLock()


def _fetch_home_list() -> list:
    out = []
    try:
        data = _data(SITE + "/", timeout=5, attempts=1)
        page = (data.get("loaderData") or {}).get("page") or {}
        seen = set()
        for sec in (page.get("homeSections") or []):
            for v in (sec.get("video_list") or []):
                it = _item(v)
                vid = str(it.get("vod_id") or "")
                if vid and vid not in seen:
                    seen.add(vid)
                    out.append(it)
    except Exception:
        out = []
    return out


def _refresh_home_async() -> None:
    global _HOME_REFRESHING
    with _REFRESH_LOCK:
        if _HOME_REFRESHING:
            return
        _HOME_REFRESHING = True

    def run() -> None:
        global _HOME_REFRESHING
        try:
            out = _fetch_home_list()
            if out:
                _ui_cache_put("home_list", out)
        except Exception:
            pass
        finally:
            with _REFRESH_LOCK:
                _HOME_REFRESHING = False

    try:
        threading.Thread(target=run, daemon=True).start()
    except Exception:
        with _REFRESH_LOCK:
            _HOME_REFRESHING = False


def _home_page_list() -> list:
    entry = _ui_cache_entry("home_list")
    if entry and entry[1]:
        if time.time() - entry[0] >= _HOME_TTL:
            _refresh_home_async()
        return entry[1]
    out = _fetch_home_list()
    if out:
        _ui_cache_put("home_list", out)
        return out
    return []


def _refresh_selector_async(content_type: str) -> None:
    with _REFRESH_LOCK:
        if content_type in _SEL_REFRESHING:
            return
        _SEL_REFRESHING.add(content_type)

    def run() -> None:
        try:
            items = _fetch_selector_items(content_type)
            if items:
                _ui_cache_put("sel_" + content_type, items)
        except Exception:
            pass
        finally:
            with _REFRESH_LOCK:
                _SEL_REFRESHING.discard(content_type)

    try:
        threading.Thread(target=run, daemon=True).start()
    except Exception:
        with _REFRESH_LOCK:
            _SEL_REFRESHING.discard(content_type)


def _fetch_selector_items(content_type: str) -> list:
    items = []
    try:
        data = _data(SITE + "/category/" + content_type, timeout=8, attempts=1)
        page = (data.get("loaderData") or {}).get("category_$") or {}
        for row in (page.get("selectorList") or []):
            for it in (row.get("items") or []):
                name = str(it.get("show_name") or "").strip()
                sid = str(it.get("selector_item_id") or "").strip()
                if name and sid and all(sid != v for _, v in items):
                    items.append((name, sid))
    except Exception:
        items = []
    return items


def _selector_items(content_type: str) -> list:
    cached = _ui_cache_get("sel_" + content_type, _SELECTOR_TTL)
    if cached:
        return cached
    fallback = list(_SELECTOR_FALLBACK.get(content_type) or [])
    stale = (_ui_cache_entry("sel_" + content_type) or (0, []))[1] or []
    _refresh_selector_async(content_type)
    return stale or fallback


_ENRICH_TTL = 600
_ENRICH_CACHE: dict[str, tuple[float, dict | None]] = {}
_ENRICH_LOCK = threading.RLock()
_SEARCH_TTL = 300
_SEARCH_CACHE: dict[str, tuple[float, list]] = {}
_SEARCH_LOCK = threading.RLock()
_ENRICH_SESSION = None
_ENRICH_SESSION_LOCK = threading.RLock()


def _enrich_session():
    global _ENRICH_SESSION
    with _ENRICH_SESSION_LOCK:
        if _ENRICH_SESSION is None:
            session = requests.Session()
            try:
                session.mount("https://", requests.adapters.HTTPAdapter(
                    pool_connections=8, pool_maxsize=8))
            except Exception:
                pass
            session.headers.update({
                "User-Agent": UA,
                "Accept": "text/html",
                "Accept-Language": "zh-CN,zh;q=0.9",
            })
            _ENRICH_SESSION = session
        return _ENRICH_SESSION


def _detail_card(series_id: str) -> dict | None:
    key = str(series_id or "")
    if not key:
        return None
    with _ENRICH_LOCK:
        hit = _ENRICH_CACHE.get(key)
    if hit and time.time() - hit[0] < _ENRICH_TTL:
        return hit[1]
    url = SITE + "/detail?series_id=" + quote(key, safe="")
    html = ""
    definite_miss = False
    for attempt in range(2):
        try:
            resp = _enrich_session().get(url, timeout=(3, 4))
            if resp.status_code == 200:
                html = resp.text or ""
            else:
                definite_miss = True
            break
        except Exception:
            definite_miss = False
            if attempt == 0:
                try:
                    time.sleep(0.2)
                except Exception:
                    pass
    card = None
    if html and "_ROUTER_DATA" in html:
        try:
            match = re.search(r"(?:window\.)?_ROUTER_DATA\s*=\s*", html)
            data = json.JSONDecoder().raw_decode(html[match.end():])[0] if match else {}
            s = ((data.get("loaderData") or {}).get("detail_page") or {}).get("seriesDetail") or {}
            cover = str(s.get("series_cover") or "")
            if cover:
                card = {
                    "series_id": key,
                    "series_title": str(s.get("series_name") or ""),
                    "series_cover": cover,
                    "series_intro": str(s.get("series_intro") or ""),
                    "episode_cnt": s.get("episode_cnt") or len(s.get("vid_list") or []),
                }
        except Exception:
            card = None
    if card or definite_miss:
        with _ENRICH_LOCK:
            _ENRICH_CACHE[key] = (time.time(), card)
    return card


def _suggest_rows(key: str, count: int = 20) -> list:
    query_text = str(key)
    with _SEARCH_LOCK:
        hit = _SEARCH_CACHE.get(query_text)
    if hit and time.time() - hit[0] < _SEARCH_TTL:
        return hit[1]
    url = ("%s/incent_resource/suggestion?app_id=8662&web_id=1234567890123456789"
           "&query=%s&count=%d" % (SITE, quote(str(key), safe=""), count))
    for attempt in range(2):
        try:
            resp = requests.get(url, headers={"User-Agent": APP_UA}, timeout=6)
            data = json.loads(resp.text or "{}")
            rows = []
            seen_sid = set()
            for sug in data.get("suggest_list") or []:
                if not isinstance(sug, Mapping):
                    continue
                vd = sug.get("video_data") if isinstance(sug.get("video_data"), dict) else {}
                sid = str(vd.get("series_id") or "")
                if not sid:
                    kw = str(sug.get("keyword") or "")
                    if kw.isdigit() and len(kw) >= 10:
                        sid = kw
                    else:
                        continue
                if sid in seen_sid:
                    continue
                seen_sid.add(sid)
                rows.append({
                    "series_id": sid,
                    "series_title": str(vd.get("series_title") or sug.get("name") or ""),
                    "series_cover": str(vd.get("series_cover") or ""),
                    "series_intro": str(vd.get("series_intro") or ""),
                    "episode_cnt": vd.get("episode_cnt") or 0,
                })
            if rows:
                filled = _fill_search_cards(rows)
                with _SEARCH_LOCK:
                    if len(_SEARCH_CACHE) > 30:
                        _SEARCH_CACHE.pop(next(iter(_SEARCH_CACHE)), None)
                    _SEARCH_CACHE[query_text] = (time.time(), filled)
                return filled
        except Exception:
            pass
        try:
            time.sleep(0.4 * (attempt + 1))
        except Exception:
            pass
    return []


def _fill_search_cards(rows: list) -> list:
    missing = [r for r in rows if not r.get("series_cover")]
    if not missing:
        return rows
    cards = {}
    pool = None
    try:
        pool = concurrent.futures.ThreadPoolExecutor(max_workers=4)
        futs = {str(r.get("series_id") or ""): pool.submit(_detail_card, r.get("series_id"))
                for r in missing}
        deadline = time.time() + 6.0
        for sid, fut in futs.items():
            try:
                cards[sid] = fut.result(timeout=max(0.1, deadline - time.time()))
            except Exception:
                cards[sid] = None
    except Exception:
        cards = {}
    finally:
        if pool is not None:
            try:
                pool.shutdown(wait=False, cancel_futures=True)
            except Exception:
                pass
    filled = []
    for row in rows:
        sid = str(row.get("series_id") or "")
        if not row.get("series_cover"):
            card = cards.get(sid)
            if not card:
                continue
            for field, value in card.items():
                if value and not row.get(field):
                    row[field] = value
        filled.append(row)
    return filled


def _search_loader(key: str) -> dict:
    rows = _suggest_rows(key)
    if rows:
        return {"searchList": rows, "totalCount": len(rows)}
    last = {}
    try:
        data = _data(SITE + "/search/" + quote(str(key), safe=""), timeout=10, attempts=1)
        page = (data.get("loaderData") or {}).get("search_(keyword)/page") or {}
        if page.get("searchList"):
            return page
        last = page or last
    except Exception:
        pass
    return last


def _category_loader(page: int, q: dict, path: str = "/category") -> dict:
    page = max(1, int(page or 1))
    q = dict(q or {})
    if page > 1:
        q["page"] = str(page)
    query = urlencode(q)
    url = SITE + path + (("?" + query) if query else "")
    last = {}
    for attempt in range(2):
        try:
            data = _data(url, timeout=6, attempts=1)
            p = (data.get("loaderData") or {}).get("category_$") or (data.get("loaderData") or {}).get("category_page") or {}
            rows = p.get("recommendList") or []
            if rows or page > 1:
                return p
            last = p or last
        except Exception:
            pass
        try:
            time.sleep(0.5 * (attempt + 1))
        except Exception:
            pass
    return last


_RANK_TYPE = {
    "all": ("hot-drama", "热播总榜"),
    "real": ("hot-real-drama", "真人剧热播榜"),
    "comic": ("hot-comic-drama", "漫剧热播榜"),
    "ai": ("hot-ai-drama", "AI剧热播榜"),
}


def _rank_payload(text: str) -> dict:
    text = text or ""
    pos = text.find("_ROUTER_DATA")
    if pos >= 0:
        start = text.find("{", pos)
        if start >= 0:
            try:
                data, _ = json.JSONDecoder().raw_decode(text[start:])
            except (ValueError, TypeError):
                data = None
            if isinstance(data, dict):
                for value in (data.get("loaderData") or {}).values():
                    content = value.get("content") if isinstance(value, dict) else None
                    if isinstance(content, dict) and content.get("rankList"):
                        return content
    for tag in re.findall(r"<script[^>]*modern-run-router-data-fn[^>]*>", text):
        m = re.search(r"data-fn-args=([\"'])(.*?)\1", tag, re.S)
        if not m:
            continue
        try:
            args = json.loads(_html_unescape(m.group(2)))
        except (ValueError, TypeError):
            continue
        if isinstance(args, list) and len(args) >= 3 and isinstance(args[2], dict):
            return args[2]
    return {}


def _rank_loader(rank_key: str, page: int) -> dict:
    path = (_RANK_TYPE.get(rank_key) or _RANK_TYPE["all"])[0]
    page = max(1, int(page or 1))
    cache_name = "rank_%s_%d" % (rank_key, page)
    fresh = _ui_cache_get(cache_name, 10 * 60)
    if isinstance(fresh, dict) and fresh.get("rankList"):
        return fresh
    last = {}
    for attempt in range(3):
        q = {"_r": "%d%d" % (int(time.time() * 1000), random.randint(100, 999))}
        if page > 1:
            q["page"] = str(page)
        try:
            resp = requests.get(SITE + "/rank/" + path + "?" + urlencode(q),
                                headers={"User-Agent": UA, "Cache-Control": "no-cache",
                                         "Accept-Language": "zh-CN,zh;q=0.9"},
                                timeout=6)
            p = _rank_payload(resp.text)
            if p.get("rankList"):
                _ui_cache_put(cache_name, p)
                return p
            last = p or last
        except Exception:
            pass
        try:
            time.sleep(0.5 * (attempt + 1))
        except Exception:
            pass
    stale = (_ui_cache_entry(cache_name) or (0, {}))[1]
    if isinstance(stale, dict) and stale.get("rankList"):
        return stale
    return last


def _rank_item(x):
    x = x or {}
    rank = x.get("rank")
    heat = str(x.get("heatText") or "").strip()
    tags = [str(t) for t in (x.get("tags") or []) if t]
    intro = str(x.get("description") or "")
    if tags:
        intro = "【" + " / ".join(tags) + "】" + intro
    remarks = ("No.%s" % rank) if rank else ""
    if heat:
        remarks = (remarks + " · " + heat) if remarks else heat
    return {
        "vod_id": str(x.get("seriesId") or x.get("id") or ""),
        "vod_name": str(x.get("title") or "未命名"),
        "vod_pic": str(x.get("cover") or ""),
        "vod_remarks": remarks,
        "vod_content": intro,
    }


_HG_SEASON_RE = re.compile(r"第\s*([0-9]{1,3}|[一二三四五六七八九十]{1,3})\s*[季部]")
_HG_TAIL_RE = re.compile(r"(?:[\s·\-—_：:.、]+)?(?<![0-9])([0-9]{1,3}|[一二三四五六七八九十]{1,3})\s*$")
_HG_MAIN_TAIL_RE = re.compile(r"(?:[\s·\-—_]*)(?:[（(]\s*([0-9]{1,2})\s*[)）]|(?<![0-9])([0-9]{1,2}))\s*$")
_HG_TAIL_SEASON_RE = re.compile(r"(?<![0-9一二三四五六七八九十])([0-9]{1,3}|[一二三四五六七八九十]{1,3})\s*季\s*$")
_HG_CN = "零一二三四五六七八九十"
_HG_SEASON_CACHE: dict[str, tuple[float, list]] = {}


def _hg_cn(n: int) -> str:
    try:
        n = int(n)
    except Exception:
        return str(n)
    if n <= 10:
        return _HG_CN[n]
    if n < 20:
        return "十" + _HG_CN[n % 10]
    if n < 100:
        return _HG_CN[n // 10] + "十" + (_HG_CN[n % 10] if n % 10 else "")
    return str(n)


def _hg_num(t: Any) -> int:
    t = str(t or "")
    if t.isdigit():
        return int(t)
    if t == "十":
        return 10
    if t.startswith("十"):
        return 10 + (_HG_CN.index(t[1]) if len(t) > 1 and t[1] in _HG_CN else 0)
    if "十" in t:
        a, _, b = t.partition("十")
        return _HG_CN.index(a) * 10 + (_HG_CN.index(b) if b and b in _HG_CN else 0)
    return _HG_CN.index(t) if t in _HG_CN else 0


def _hg_split_title(name: str) -> tuple[str, str]:
    raw = str(name or "").strip()
    for sep in ("：", ":"):
        i = raw.find(sep)
        if 0 < i < len(raw) - 1:
            return raw[:i].strip(), raw[i + 1:].strip()
    return raw, ""


def _hg_season_no(name: str) -> int:
    m = _HG_SEASON_RE.search(name or "")
    if m:
        return _hg_num(m.group(1))
    ts = _HG_TAIL_SEASON_RE.search(name or "")
    if ts and len(str(name or "").strip()) - len(ts.group(0)) >= 4:
        n = _hg_num(ts.group(1))
        return n if 0 < n <= 99 else 0
    t = _HG_TAIL_RE.search(name or "")
    if t:
        n = _hg_num(t.group(1))
        return n if 0 < n <= 99 else 0
    main, sub = _hg_split_title(name or "")
    if sub:
        mm = _HG_MAIN_TAIL_RE.search(main)
        if mm:
            n = int(mm.group(1) or mm.group(2) or 0)
            return n if 0 < n <= 99 else 0
    return 0


_SHELL_CALL_BUDGET = 32.0
_SHELL_BUDGET_LOG: list = []


def _hg_safe_page(pg):
    try:
        return max(1, int(pg))
    except (TypeError, ValueError):
        return 1


def _hg_home_fallback():
    out = []
    try:
        entry = _ui_cache_entry("home_list")
        if entry and entry[1]:
            out = entry[1][:40]
    except Exception:
        out = []
    return {
        "class": [
            {"type_id": "rank", "type_name": "榜单"},
            {"type_id": "all", "type_name": "真人"},
            {"type_id": "comic", "type_name": "漫剧"},
            {"type_id": "ai_comic", "type_name": "AI剧"},
        ],
        "filters": {},
        "list": out,
    }


def _hg_empty_page(pg, single_page=True):
    page = _hg_safe_page(pg)
    return {"page": page, "pagecount": 1 if single_page else page,
            "limit": 0, "total": 0, "list": []}


def _hg_detail_fallback():
    return {"list": []}


def _shell_call(obj, impl_name, args, kwargs, fallback):
    fn = getattr(obj, impl_name)
    box: dict = {}

    def _run():
        try:
            box["value"] = fn(*args, **kwargs)
        except BaseException as exc:
            box["error"] = exc

    th = threading.Thread(target=_run, name="hgw-" + impl_name, daemon=True)
    th.start()
    th.join(_SHELL_CALL_BUDGET)
    if th.is_alive():
        try:
            _SHELL_BUDGET_LOG.append((impl_name, round(_SHELL_CALL_BUDGET, 1), time.time()))
            del _SHELL_BUDGET_LOG[:-20]
        except Exception:
            pass
        try:
            return fallback() if callable(fallback) else fallback
        except Exception:
            return {}
    if "error" in box:
        raise box["error"]
    return box.get("value")



class Spider(_BaseSpider):

    def homeContent(self, filter):
        return _shell_call(self, "_hg_home_impl", (filter,), {}, _hg_home_fallback)

    def categoryContent(self, tid, pg, filter, extend):
        return _shell_call(self, "_hg_cat_impl", (tid, pg, filter, extend), {},
                           lambda: _hg_empty_page(pg))

    def searchContent(self, key, quick=False, pg="1"):
        return _shell_call(self, "_hg_search_impl", (key, quick, pg), {},
                           lambda: _hg_empty_page(pg, True))

    def detailContent(self, ids):
        return _shell_call(self, "_hg_detail_impl", (ids,), {}, _hg_detail_fallback)

    def __init__(self):
        creds = _hg_device_creds()
        self.devid = creds[_DID_KEY]
        self.install_id = creds["install_id"]

    def getName(self):
        return "红果短剧"

    def isVideoFormat(self, url):
        u = str(url or "").lower()
        return (".mp4" in u) or ("video_mp4" in u) or ("m3u8" in u) or ("mime_type=video" in u) or ("qznovelvod" in u)

    def manualVideoCheck(self):
        return False

    def getDependence(self):
        return []

    def download(self, path, url):
        return ""

    def liveContent(self):
        return {}

    def isVPAYard(self, flag):
        return False

    def action(self, action):
        return ""

    def init(self, extend=""):
        try:
            _hg_remote_config_refresh()
        except Exception:
            pass
        try:
            _hg_legacy_cache_purge()
        except Exception:
            pass
        return None

    def destroy(self):
        try:
            _hg_legacy_cache_purge()
        except Exception:
            pass

    def _hg_home_impl(self, filter):
        class_list = [
            {"type_id": "rank", "type_name": "榜单"},
            {"type_id": "all", "type_name": "真人"},
            {"type_id": "comic", "type_name": "漫剧"},
            {"type_id": "ai_comic", "type_name": "AI剧"},
        ]
        results = {}
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                futures = {"home": pool.submit(_home_page_list)}
                for ct in _CATEGORY_TYPE.values():
                    futures[ct] = pool.submit(_selector_items, ct)
                for name, future in futures.items():
                    try:
                        results[name] = future.result()
                    except Exception:
                        results[name] = None
        except Exception:
            results = {}
        filter_dict = {}
        for c in class_list:
            tid = c["type_id"]
            if tid == "rank":
                filter_dict[tid] = [_filter_group(
                    "rank", "榜单",
                    [(label, key) for key, (_, label) in _RANK_TYPE.items()])]
                continue
            ct = _CATEGORY_TYPE.get(tid, "real-drama")
            filter_dict[tid] = [_filter_group("cat", "类型",
                                              [("全部", "")] + (results.get(ct)
                                                                or _SELECTOR_FALLBACK.get(ct, [])))]
        home_list = results.get("home") or []
        return {"class": class_list, "filters": filter_dict, "list": home_list[:40]}

    def homeVideoContent(self):
        try:
            return {"list": _home_page_list()[:60]}
        except Exception:
            return {"list": []}

    def _hg_cat_impl(self, tid, pg, filter, extend):
        try:
            page = max(1, int(pg))
        except (TypeError, ValueError):
            page = 1
        if isinstance(extend, str) and extend:
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        sel = ""
        if isinstance(extend, dict):
            sel = str(extend.get("cat") or "").strip()
        if tid == "rank":
            rk = ""
            if isinstance(extend, dict):
                rk = str(extend.get("rank") or "").strip()
            p = _rank_loader(rk or "all", page)
            rows = p.get("rankList") or []
            if not rows:
                return {"page": page, "pagecount": page, "limit": 0, "total": 0, "list": []}
            pg = p.get("pagination") or {}
            total_pages = int(pg.get("totalPages") or 0)
            return {
                "page": page,
                "pagecount": total_pages if total_pages >= page else page + 1,
                "limit": len(rows),
                "total": total_pages * len(rows) if total_pages else len(rows),
                "list": [_rank_item(x) for x in rows],
            }
        base = "/category/" + _CATEGORY_TYPE.get(tid, "real-drama")
        for path in ([base + "/" + sel] if sel and sel not in ("all", "0") else []) + [base]:
            try:
                p = _category_loader(page, {}, path=path)
                rows = p.get("recommendList") or []
                if rows:
                    page_data = p.get("pagination") or {}
                    return {
                        "page": page,
                        "pagecount": int(page_data.get("totalPages") or 1),
                        "limit": len(rows),
                        "total": int(page_data.get("total") or len(rows)),
                        "list": [_cat_item(x) for x in rows],
                    }
            except Exception:
                pass
        return {"page": page, "pagecount": page, "limit": 0, "total": 0, "list": []}

    def _hg_search_impl(self, key, quick=False, pg="1"):
        try:
            page = max(1, int(pg))
        except (TypeError, ValueError):
            page = 1
        key = str(key or "").strip() or "短剧"
        p = _search_loader(key)
        rows = p.get("searchList") or []
        return {
            "page": page,
            "pagecount": 1,
            "limit": len(rows),
            "total": int(p.get("totalCount") or len(rows) or 0),
            "list": [_item(x) for x in rows],
        }


    def _hg_detail_impl(self, ids):
        sid = str(ids[0] if isinstance(ids, (list, tuple)) else ids)
        sid = sid.replace("hg-series-v1:", "")
        s = {}
        _ck = "detail:" + sid
        _hit = _HG_SEASON_CACHE.get(_ck)
        if (_hit and time.time() - float(_hit[0] or 0) < 900
                and isinstance(_hit[1], Mapping) and _hit[1].get("vid_list")):
            s = dict(_hit[1])
        if not s:
            try:
                p = ((_data(SITE + "/detail?series_id=" + quote(sid, safe=""),
                            timeout=8, attempts=1).get("loaderData") or {}).get("detail_page") or {})
            except Exception:
                p = {}
            s = p.get("seriesDetail") or {}
            if s:
                _HG_SEASON_CACHE[_ck] = (time.time(), dict(s))
        web_vids = s.get("vid_list") or []
        vids = _hg_resolve_episodes(sid, web_vids)
        try:
            _hg_vid_queue_set(vids)
        except Exception:
            pass
        actors = [str(x.get("nickname")) for x in (s.get("celebrities") or [])
                  if isinstance(x, dict) and x.get("nickname")]
        play_from = []
        play_url = []
        detail_name = str(s.get("series_name") or "")
        detail_remarks = str(s.get("episode_right_text") or "")
        try:
            _no = _hg_season_no(detail_name) if detail_name else 0
        except Exception:
            _no = 0
        if _no and "季" not in detail_remarks and "部" not in detail_remarks:
            detail_remarks = ("第%s季" % _hg_cn(_no)) + (" · " + detail_remarks if detail_remarks else "")
        content = str(s.get("series_intro") or "")
        if not vids:
            content = (content + "\n\n[提示] 这一季在站点详情里没取到集数，换一季或稍后重试。").strip()
        for q, line_name in _HG_QUALITY_LINES:
            eps = "#".join(
                "第%d集%s%s%s:%s" % (i + 1, "$", EPISODE_PREFIX, q, str(v))
                for i, v in enumerate(vids)
            )
            play_from.append(line_name)
            play_url.append(eps)
        return {"list": [{"vod_id": sid, "vod_name": detail_name or "红果短剧", "vod_pic": str(s.get("series_cover") or ""), "vod_year": "", "vod_area": "", "vod_director": "", "vod_actor": ",".join(actors), "vod_content": content, "vod_remarks": detail_remarks, "vod_play_from": "$$$".join(play_from), "vod_play_url": "$$$".join(play_url)}]}

    def _danmaku_payload(self, port: int, vid: str) -> dict:
        if not _DM_ENABLED or not port:
            return {}
        try:
            sid = _dm_series_of(vid)
        except Exception:
            sid = ""
        if not sid:
            return {}
        query = urlencode({
            "vid": vid,
            "sid": sid,
            "fmt": "xml",
            "did": self.devid or "",
            "iid": self.install_id or "",
        })
        url = "http://127.0.0.1:%d/hg_dm?%s" % (port, query)
        try:
            _dm_push_local(url, vid)
        except Exception:
            pass
        label = "红果弹幕"
        if _DM_IN_PLAYER == "url":
            return {"danmaku": url}
        if _DM_IN_PLAYER == "list":
            return {"danmaku": [{"name": label, "url": url}]}
        return {}

    def playerContent(self, flag, id, vipFlags=None):
        token_q, vid = _split_episode_token(id)
        q = token_q if token_q in _QUALITY_LINE_NAME_TO_Q else "1080"
        if not _hg_valid_episode_id(vid):
            return {
                "parse": 1,
                "jx": 0,
                "playUrl": "",
                "url": SITE + "/",
                "header": {"User-Agent": UA},
            }
        try:
            q = _hg_cap_quality(_dm_series_of(vid) or vid, q)
        except Exception:
            pass

        def _warm_follow():
            follow = _hg_vid_queue_next(vid, 5)
            if not follow:
                return
            try:
                _v5_batch_warm(follow, deadline=time.time() + 12.0)
            except Exception:
                pass
        try:
            threading.Thread(target=_warm_follow, daemon=True,
                             name="hg-batch-warm").start()
        except Exception:
            pass
        if q == "360" and not _hg_app_episode_id(vid).isdigit():
            direct = _hg_web_mp4_url(vid)
            if direct:
                result = {
                    "parse": 0,
                    "jx": 0,
                    "playUrl": "",
                    "url": direct,
                    "header": {"User-Agent": MEDIA_UA},
                }
                try:
                    port = _start_stream_server()
                    result.update(self._danmaku_payload(port, vid))
                except Exception:
                    pass
                return result
        proxy = ""
        try:
            if hasattr(self, "getProxyUrl"):
                proxy = (self.getProxyUrl() or "").strip()
        except Exception:
            proxy = ""

        params = {
            "vid": vid,
            "q": q,
            "did": self.devid or "",
            "iid": self.install_id or "",
        }

        def _stream_result():
            port = 0
            try:
                port = _start_stream_server()
            except Exception:
                port = 0
            if not port:
                return None
            _prefetch_stream(vid, q, {_DID_KEY: params["did"],
                                      "install_id": params["iid"]})
            result = {
                "parse": 0,
                "jx": 0,
                "playUrl": "",
                "url": "http://127.0.0.1:%d/hg.mp4?%s" % (port, urlencode(params)),
                "header": {"User-Agent": UA},
            }
            try:
                result.update(self._danmaku_payload(port, vid))
            except Exception:
                pass
            return result

        def _proxy_result():
            if not proxy:
                return None
            sep = "&" if "?" in proxy else "?"

            def _prefetch_proxy():

                def run():
                    try:
                        self.localProxy(dict(params, hg="cenc"))
                    except Exception:
                        pass
                try:
                    threading.Thread(target=run, daemon=True).start()
                except Exception:
                    pass
            _prefetch_proxy()
            result = {
                "parse": 0,
                "jx": 0,
                "playUrl": "",
                "url": proxy + sep + urlencode(dict(params, hg="cenc")),
                "header": {
                    "User-Agent": MEDIA_UA,
                },
            }
            try:
                port = _start_stream_server()
                result.update(self._danmaku_payload(port, vid))
            except Exception:
                pass
            return result

        builders = (_stream_result, _proxy_result) if (
            PREFER_LOCAL_STREAM and _aes_is_fast()
        ) else (_proxy_result, _stream_result)
        for build in builders:
            result = build()
            if result:
                return result
        return {
            "parse": 1,
            "jx": 0,
            "playUrl": "",
            "url": SITE + "/",
            "header": {"User-Agent": UA},
        }


    def proxy(self, param):
        return self.localProxy(param)

    def localProxy(self, param):
        param = param or {}
        vid = str(
            param.get("vid")
            or param.get("id")
            or param.get("mediaId")
            or ""
        ).strip()
        q = str(param.get("q") or param.get("quality") or "").strip()
        if not vid or not _hg_valid_episode_id(vid):
            return self._local_proxy_impl(param)
        with _episode_lock(vid, q):
            return self._local_proxy_impl(param)

    def _local_proxy_impl(self, param):
        import traceback
        param = param or {}
        vid = str(
            param.get("vid")
            or param.get("id")
            or param.get("mediaId")
            or ""
        ).strip()
        if not vid or not _hg_valid_episode_id(vid):
            for _key, value in param.items():
                text = str(value or "").strip()
                if _hg_valid_episode_id(text) and (text.startswith("v1_") or len(text) >= 10):
                    vid = text
                    break
        if not _hg_valid_episode_id(vid):
            return [400, "text/plain; charset=utf-8", b"missing vid"]

        try:
            cfg = {
                _DID_KEY: str(param.get("did") or self.devid or ""),
                "install_id": str(param.get("iid") or self.install_id or ""),
            }
            user_q = str(param.get("q") or param.get("quality") or "").strip()
            requested = _quality(user_q) if user_q else "2160"
            try:
                requested = _hg_cap_quality(_dm_series_of(vid) or vid, requested)
            except Exception:
                pass
            quals = _quality_fallbacks(requested)

            _t0 = time.time()
            last_err = None
            for round_index in range(2):
                if round_index:
                    try:
                        auto = _hg_device_reset()
                        cfg = {
                            _DID_KEY: auto[_DID_KEY],
                            "install_id": auto["install_id"],
                        }
                    except Exception:
                        pass
                try:
                    model = _video_model(vid, cfg, quality=requested)
                    rows = _video_list_from_model(model)
                except Exception as model_err:
                    last_err = "video_model round=%d err=%s" % (round_index, model_err)
                    continue
                if not rows:
                    last_err = "empty video list round=%d" % round_index
                    continue

                for wanted in quals:
                    try:
                        _, item = _select_quality(rows, wanted)
                        url = _media_url(item)
                        spade = _spade_value(item)
                        if not url:
                            last_err = "missing url q=%s" % wanted
                            continue
                        try:
                            key_seed = _key_seed_from_model(model)
                            if key_seed:
                                url = _decrypt_spade_url(url, key_seed)
                        except Exception:
                            pass

                        try:
                            _, _, probe_moov = _fetch_moov(url)
                        except Exception as probe_err:
                            last_err = "moov probe failed q=%s err=%s" % (wanted, probe_err)
                            continue
                        if not _moov_playable(probe_moov):
                            last_err = "undecodable codec q=%s %s" % (
                                wanted, b",".join(sorted(_moov_video_codecs(probe_moov)))
                            )
                            continue

                        dl_timeout = 150 if _aes_is_fast() else 90
                        media_headers = {"User-Agent": MEDIA_UA}
                        try:
                            body = _multi_download(
                                url,
                                headers=media_headers,
                                timeout=dl_timeout,
                                workers=4 if _aes_is_fast() else 3,
                            )
                        except Exception as dl_err:
                            last_err = "download failed q=%s err=%s" % (wanted, dl_err)
                            continue
                        if not body:
                            last_err = "empty body q=%s" % wanted
                            continue

                        if (not _aes_is_fast()) and wanted in ("2160", "1080", "4k") and len(body) > 45 * 1024 * 1024:
                            last_err = "skip large %s without native AES size=%s" % (wanted, len(body))
                            continue

                        encrypted = b"encv" in body or b"enca" in body
                        if encrypted and not spade:
                            last_err = "encrypted without spade q=%s" % wanted
                            continue
                        plain = decrypt_mp4_cenc(body, derive_content_key(spade)) if encrypted else body
                        if len(plain) < 64 or (b"ftyp" not in plain[:64] and b"moov" not in plain[:4096]):
                            last_err = "bad mp4 after decrypt q=%s" % wanted
                            continue
                        if not _mp4_playable(plain):
                            last_err = "undecodable codec after decrypt q=%s" % wanted
                            continue
                        try:
                            _hg_stream_log(vid, wanted, _V5_VM_HOST_GOOD,
                                           (time.time() - _t0) * 1000,
                                           len(plain) / 1048576.0, True)
                        except Exception:
                            pass
                        if wanted != requested:
                            try:
                                _hg_session_cap_set(_dm_series_of(vid) or vid, wanted)
                            except Exception:
                                pass
                        return [200, "video/mp4", plain]
                    except Exception as one_err:
                        last_err = "%s q=%s" % (one_err, wanted)
                        continue

            msg = "hg localProxy failed: %s" % last_err
            try:
                _hg_stream_log(vid, user_q or "-", "-", (time.time() - _t0) * 1000,
                               0.0, False, str(last_err))
            except Exception:
                pass
            return [500, "text/plain; charset=utf-8", msg.encode("utf-8")]
        except Exception as exc:
            msg = "hg localProxy failed: %s\n%s" % (exc, traceback.format_exc())
            return [500, "text/plain; charset=utf-8", msg.encode("utf-8")]

