#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
咪咕书香 (com.migu.book.zhongxin) 书卡助手  v1.1.0
==================================================
链路与算法全部来自 7.71.0 APK 脱壳后的真实代码（ijiami 壳 → /proc/pid/mem dump dex → jadx），
并用 2026-11-28 的 ProxyPin 抓包离线验证（25/25 条 cltk 解密一致、加密响应全部解开）。

  ① passport.migu.cn 短信登录 → passport 票据 token
     ⚠ 发码 /authn/dynamicpassword 的 msisdn 与 dynamicPassword 都要 RSA 密文的 **hex**（小写），
       Base64 会被判 4007/4005；提交成功返回 result.token = "STnid..."
  ② POST /migu-cportal/book/pcenter/loginNew  (XML, 无 cltk)  →  oriToken / random / timestamp / userId
  ③ localToken = AES-256-GCM(oriToken, key=LOCAL_TOKEN_PROD)          [LoginResp.genLocalToken]
     每次请求：serverTms = timestamp + 本机流逝毫秒                       [LoginManager.getCltkWithTms]
              cltk     = AES-256-GCM(localToken, key=(serverTms+random+userId)[:32])
              头：cltk / x-timestamp=serverTms / x-random=random / x-user-id
  ④ 请求信封 {"aesKey": RSA(reqPublicKey, 随机16), "encrypt": AES-128-ECB(随机16, json)}   [EncryptReq]
     响应信封 data.aesKey = RSA(respPrivateKey 可解的 AES key), data.encrypt = AES-128-ECB  [EncryptResp]
  ⑤ 延期：POST /v1/cportal/book/bookbuy/updateCardTime  {"exchangeCardId": 卡ID, "delayTime": 卡的 delayTime}
     可延期条件：delayButtonType=="1" 且 isDelay!="1"

用法：
  python migu_book.py login 138xxxxxxxx              # 1. 发短信验证码
  python migu_book.py login 138xxxxxxxx 123456       # 2. 提交验证码 → loginNew → 保存会话
  python migu_book.py token <passport票据>           # 已有票据直接换会话
  python migu_book.py cards                          # 兑书卡列表（自动解密，标出可延期）
  python migu_book.py renew                          # 给所有可延期的卡延期
  python migu_book.py renew --card 2000xxx [--delay "2027-02-06 23:59:59"]
  python migu_book.py pull [adb路径]                 # 已 root 设备：直接读 App 登录态，免短信
  python migu_book.py status | expire | balance
  python migu_book.py raw /v1/cportal/xxx '{"a":1}' [--enc]
  python migu_book.py keytest                        # AES/GCM/RSA 自检（含抓包真实向量）

会话保存在同目录 session.json；密钥内置，可用 app_keys.json 覆盖：
  {"req_public": "...", "resp_private": "...", "local_token_key": "..."}
"""
import os
import re
import sys
import json
import time
import uuid
import gzip
import random
import socket
import base64
import hashlib
import urllib.parse
import urllib.request
import urllib.error
from http.cookiejar import CookieJar, LWPCookieJar

__version__ = "1.1.0"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SESSION_FILE = os.path.join(BASE_DIR, "session.json")
APPKEY_FILE = os.path.join(BASE_DIR, "app_keys.json")
PP_COOKIE = os.path.join(BASE_DIR, "pp_cookie.txt")

# ---------------- 常量（抓包 + APK） ----------------
PASSPORT = "https://passport.migu.cn"
PORTAL = "https://cmigucitic.cmread.com:8511"
SOURCE_ID = "204015"
APP_TYPE = "2"
CHANNEL = "M10201VK"
APP_VER = "7.71.0"
CLIENT_VERSION = "CMREADBC_Android_WH_Zhongxin_V7.71.0_261029"
RESOLUTION = "1440*3031"
CLIENT_AGENT = CLIENT_VERSION + "/" + RESOLUTION + "/xxxxxxxx"
BRAND, MODEL, OS_VER = "Xiaomi", "25019PNF3C", "Android16"
UA_PC = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
         "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

# ---- 密钥：7.71.0 APK 内置常量（App 级，全用户通用，不含任何账号信息） ----
# 需要替换时用同目录 app_keys.json 覆盖对应字段即可
KEY_FIELDS = ("req_public", "resp_private", "local_token_key", "encrypt_key", "app_client")

DEFAULT_KEYS = {
    "req_public":         (
            "MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQDic8in0fRdsCohyFV2bGwiHXCYs5KmNapz8Jfp7UEj5zF9rDVFSWFnlSZP"
            "iwDaaEf9KmCWAhCZSwNCZDmiA531/DGGm9T7S88mHz996l3NLJG0BFpeRvlQAIpgdNfcc6b3teRLuTAa5N4s7aFOINvKIFNe"
            "xOeAEvSAV3GXvaZhrwIDAQAB"
        ),
    "resp_private":         (
            "MIICdwIBADANBgkqhkiG9w0BAQEFAASCAmEwggJdAgEAAoGBALYxM/kIfwnt7ntODj4svkjKJT2yf+Rz8ZzIh+7QYuqRUnkb"
            "sj2JX/Fgh1kevLSJbrge0v87tkTsF7xQGFB9r69WC7TFB66bGOjPyO54csOEcg3/kbmLdo8GHFdoRWt35eEjVXqWY/mwItYX"
            "bA3AQkjncL2ePrGVacurPAnT5ciFAgMBAAECgYB7bno3jXoD0B5xi0A6/zUrO0hftD7RF3vpLDJrqOJa6Hlnc0weRKOrdCo+"
            "RoSyCynns3pfUKT7rLen7NuMLJqImj7IlKOgxYYMWklX0M9CIdqbP+waSzvX5XMj+OuP08GSwMn9mvUT6Yr7OMHFyixedO7l"
            "72Hg2pLjNJ5VpXGoAQJBAORFc82GiY6PJDuzKzYaToqM2RsD0uuTw4HFF662yWSmLtXzvPWmJSGxtqZFZSSefLBKopwKlmPR"
            "gyNvp27mp6UCQQDMUtR1W8BZWE9S7A12tDsgqPuLHpX0K0mGrP070e1Dw/Ldf6PEy/OPpcV5eJZF7M/ORfZNWBVPXupMMc16"
            "Q8dhAkEAnS5xsfjM6VwJQA58V7G/mUmpCSAV8V77BXV4fDai8Go539sIp0GzWcMsGMu5/IAhLacG11m2+p6+pPzyFrw+fQJB"
            "AJPeWf248gJ246lqRfAjTSs8wBaVgwZbEXIS3Y2eRmylca0VQ6sXwuOxn7FiMLbYRCfPAApHddykH0IXRNJ4HOECQES2EHVq"
            "kVuMeEbolW+ANfJFH87kugyKsxAxsVawIYNHolhRb4sXWlIIGdAhS/axszEFYYN96+YtD10qQL3YNpg="
        ),
    "local_token_key": "800d035aa0a5424780a61fc269eb8c01",
    "encrypt_key": "9d2358eaa2b5aefa",
    "app_client": "d1Ae70rMc4",
}
GCM_IV = b"03ae11a7b62b"                                # AESCipher.GCM_IV (12 字节固定 IV)
RANDOM_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789"   # EncryptUtils.CHAR_LIST


def load_keys():
    k = dict(DEFAULT_KEYS)
    if os.path.exists(APPKEY_FILE):
        try:
            over = json.load(open(APPKEY_FILE, encoding="utf-8"))
            picked = {f: v for f, v in over.items() if f in KEY_FIELDS and str(v or "").strip()}
            k.update(picked)
            print("[*] app_keys.json 覆盖了 %d 个字段" % len(picked))
        except Exception as ex:
            print("[!] app_keys.json 读取失败，改用内置密钥：%s" % ex)
    return k


KEYS = load_keys()
REQ_PUB = KEYS["req_public"]            # FormaEnv reqPublicKey(): 请求信封 aesKey / IP 头
RESP_PRIV = KEYS["resp_private"]        # respPrivateKey(): 解服务器加密响应
LOCAL_TOKEN_KEY = KEYS["local_token_key"]   # assets/misc LOCAL_TOKEN_PROD
ENCRYPT_KEY = KEYS["encrypt_key"]           # x-cmread-msisdn / x-tptoken 的 AES-128 key
APP_CLIENT = KEYS["app_client"]             # assets/misc APP_CLIENT，参与 ClientHash


def b64d(s):
    return base64.b64decode(s)


def b64e(b):
    return base64.b64encode(b).decode()


# ============================================================
#  纯标准库 AES（128/192/256，ECB/PKCS7）+ GCM
# ============================================================
def _gmul(a, b):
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


def _build_tables():
    inv = [0] * 256
    for i in range(1, 256):
        for j in range(1, 256):
            if _gmul(i, j) == 1:
                inv[i] = j
                break

    def rotl(x, n):
        return ((x << n) | (x >> (8 - n))) & 0xFF

    sbox = [0] * 256
    for i in range(256):
        x = inv[i]
        sbox[i] = (x ^ rotl(x, 1) ^ rotl(x, 2) ^ rotl(x, 3) ^ rotl(x, 4) ^ 0x63) & 0xFF
    inv_sbox = [0] * 256
    for i, v in enumerate(sbox):
        inv_sbox[v] = i
    return sbox, inv_sbox


SBOX, INV_SBOX = _build_tables()
RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36]


class AES:
    """AES-ECB + PKCS7，支持 16/24/32 字节 key（Java: AES/ECB/PKCS5Padding）"""

    def __init__(self, key):
        key = key.encode("utf-8") if isinstance(key, str) else key
        if len(key) not in (16, 24, 32):
            raise ValueError("AES key must be 16/24/32 bytes, got %d" % len(key))
        self.nk = len(key) // 4
        self.nr = self.nk + 6
        self.rk = self._expand(key)

    def _expand(self, key):
        nk, nr = self.nk, self.nr
        w = [list(key[i * 4:i * 4 + 4]) for i in range(nk)]
        for i in range(nk, 4 * (nr + 1)):
            t = list(w[i - 1])
            if i % nk == 0:
                t = t[1:] + t[:1]
                t = [SBOX[b] for b in t]
                t[0] ^= RCON[i // nk - 1]
            elif nk > 6 and i % nk == 4:
                t = [SBOX[b] for b in t]
            w.append([w[i - nk][j] ^ t[j] for j in range(4)])
        return w

    def _add_key(self, s, rnd):
        for c in range(4):
            for r in range(4):
                s[c * 4 + r] ^= self.rk[rnd * 4 + c][r]

    @staticmethod
    def _shift_rows(s):
        for r in range(1, 4):
            row = [s[c * 4 + r] for c in range(4)]
            row = row[r:] + row[:r]
            for c in range(4):
                s[c * 4 + r] = row[c]

    @staticmethod
    def _inv_shift_rows(s):
        for r in range(1, 4):
            row = [s[c * 4 + r] for c in range(4)]
            row = row[-r:] + row[:-r]
            for c in range(4):
                s[c * 4 + r] = row[c]

    @staticmethod
    def _mix(s):
        for c in range(4):
            a = s[c * 4:c * 4 + 4]
            s[c * 4 + 0] = _gmul(a[0], 2) ^ _gmul(a[1], 3) ^ a[2] ^ a[3]
            s[c * 4 + 1] = a[0] ^ _gmul(a[1], 2) ^ _gmul(a[2], 3) ^ a[3]
            s[c * 4 + 2] = a[0] ^ a[1] ^ _gmul(a[2], 2) ^ _gmul(a[3], 3)
            s[c * 4 + 3] = _gmul(a[0], 3) ^ a[1] ^ a[2] ^ _gmul(a[3], 2)

    @staticmethod
    def _inv_mix(s):
        for c in range(4):
            a = s[c * 4:c * 4 + 4]
            s[c * 4 + 0] = _gmul(a[0], 14) ^ _gmul(a[1], 11) ^ _gmul(a[2], 13) ^ _gmul(a[3], 9)
            s[c * 4 + 1] = _gmul(a[0], 9) ^ _gmul(a[1], 14) ^ _gmul(a[2], 11) ^ _gmul(a[3], 13)
            s[c * 4 + 2] = _gmul(a[0], 13) ^ _gmul(a[1], 9) ^ _gmul(a[2], 14) ^ _gmul(a[3], 11)
            s[c * 4 + 3] = _gmul(a[0], 11) ^ _gmul(a[1], 13) ^ _gmul(a[2], 9) ^ _gmul(a[3], 14)

    def encrypt_block(self, blk):
        s = list(blk)
        self._add_key(s, 0)
        for r in range(1, self.nr):
            s = [SBOX[b] for b in s]
            self._shift_rows(s)
            self._mix(s)
            self._add_key(s, r)
        s = [SBOX[b] for b in s]
        self._shift_rows(s)
        self._add_key(s, self.nr)
        return bytes(s)

    def decrypt_block(self, blk):
        s = list(blk)
        self._add_key(s, self.nr)
        for r in range(self.nr - 1, 0, -1):
            self._inv_shift_rows(s)
            s = [INV_SBOX[b] for b in s]
            self._add_key(s, r)
            self._inv_mix(s)
        self._inv_shift_rows(s)
        s = [INV_SBOX[b] for b in s]
        self._add_key(s, 0)
        return bytes(s)

    def encrypt(self, data):
        if isinstance(data, str):
            data = data.encode("utf-8")
        pad = 16 - len(data) % 16
        data += bytes([pad]) * pad
        out = b""
        for i in range(0, len(data), 16):
            out += self.encrypt_block(data[i:i + 16])
        return out

    def decrypt(self, data):
        if len(data) % 16:
            raise ValueError("ciphertext not multiple of 16")
        out = b""
        for i in range(0, len(data), 16):
            out += self.decrypt_block(data[i:i + 16])
        if not out:
            return b""
        pad = out[-1]
        if 1 <= pad <= 16:
            out = out[:-pad]
        return out


AES128ECB = AES  # 兼容旧名


def _gf_mul(x, y):
    """GF(2^128) 乘法（NIST SP 800-38D Algorithm 1，bit0=MSB）"""
    r = 0xE1 << 120
    z, v = 0, x
    for i in range(128):
        if (y >> (127 - i)) & 1:
            z ^= v
        v = (v >> 1) ^ r if v & 1 else v >> 1
    return z


class AESGCM:
    """AES-GCM（Java: AES/GCM/NoPadding，GCMParameterSpec(128, IV)），无 AAD，输出 ct||tag"""

    def __init__(self, key, iv=GCM_IV):
        self.aes = AES(key)
        self.iv = iv if isinstance(iv, bytes) else iv.encode()
        if len(self.iv) != 12:
            raise ValueError("only 12-byte IV supported")
        self.h = int.from_bytes(self.aes.encrypt_block(b"\x00" * 16), "big")
        self.j0 = self.iv + b"\x00\x00\x00\x01"

    def _mul(self, blk_int):
        return _gf_mul(self.h, blk_int)

    def _ghash(self, data):
        y = 0
        for i in range(0, len(data), 16):
            blk = data[i:i + 16].ljust(16, b"\x00")
            y = self._mul(y ^ int.from_bytes(blk, "big"))
        return y

    def _tag(self, ct):
        y = self._ghash(ct)
        lenblk = (0 << 64) | (len(ct) * 8)
        y = self._mul(y ^ lenblk)
        return (int.from_bytes(self.aes.encrypt_block(self.j0), "big") ^ y).to_bytes(16, "big")

    def _ctr(self, data):
        out, ctr = b"", self.j0
        for i in range(0, len(data), 16):
            ctr = ctr[:12] + ((int.from_bytes(ctr[12:], "big") + 1) & 0xFFFFFFFF).to_bytes(4, "big")
            ks = self.aes.encrypt_block(ctr)
            out += bytes(a ^ b for a, b in zip(data[i:i + 16], ks))
        return out

    def encrypt(self, pt):
        if isinstance(pt, str):
            pt = pt.encode("utf-8")
        ct = self._ctr(pt)
        return ct + self._tag(ct)

    def decrypt(self, ct_tag):
        if len(ct_tag) < 16:
            raise ValueError("GCM data too short")
        ct, tag = ct_tag[:-16], ct_tag[-16:]
        if self._tag(ct) != tag:
            raise ValueError("GCM MAC check failed")
        return self._ctr(ct)


def gcm_encrypt(key, pt, iv=GCM_IV):
    return b64e(AESGCM(key, iv).encrypt(pt))


def gcm_decrypt(key, b64, iv=GCM_IV):
    return AESGCM(key, iv).decrypt(b64d(b64))


# ============================================================
#  最小 DER / RSA(PKCS#1 v1.5)   —— Java: RSA/None/PKCS1Padding
# ============================================================
def _der_read(buf, pos=0):
    tag = buf[pos]
    ln = buf[pos + 1]
    pos += 2
    if ln & 0x80:
        n = ln & 0x7F
        ln = int.from_bytes(buf[pos:pos + n], "big")
        pos += n
    return tag, buf[pos:pos + ln], pos + ln


class RSAKey:
    def __init__(self, n, e, d=None, p=None, q=None, dp=None, dq=None, qi=None):
        self.n, self.e, self.d = n, e, d
        self.p, self.q, self.dp, self.dq, self.qi = p, q, dp, dq, qi
        self.k = (n.bit_length() + 7) // 8

    @classmethod
    def from_der(cls, der):
        tag, body, _ = _der_read(der, 0)
        assert tag == 0x30, "not a SEQUENCE"
        pos, elems = 0, []
        while pos < len(body):
            t, v, pos = _der_read(body, pos)
            elems.append((t, v))
        if len(elems) == 2 and elems[1][0] == 0x03:          # SubjectPublicKeyInfo
            inner = elems[1][1]
            return cls.from_der(inner[1:] if inner[:1] == b"\x00" else inner)
        if len(elems) >= 3 and elems[2][0] == 0x04:          # PKCS#8 PrivateKeyInfo
            return cls.from_der(elems[2][1])
        ints = [int.from_bytes(v, "big") for t, v in elems if t == 0x02]
        if len(ints) == 2:
            return cls(ints[0], ints[1])
        if len(ints) >= 9:
            _, n, e, d, p, q, dp, dq, qi = ints[:9]
            return cls(n, e, d, p, q, dp, dq, qi)
        raise ValueError("unknown DER structure")

    @classmethod
    def from_base64(cls, text):
        raw = b64d(text)
        der = raw if raw[:1] == b"\x30" else b64d(raw.decode("ascii"))
        return cls.from_der(der)

    def encrypt(self, msg):
        if isinstance(msg, str):
            msg = msg.encode("utf-8")
        if len(msg) > self.k - 11:
            raise ValueError("message too long")
        ps = bytes(random.randint(1, 255) for _ in range(self.k - 3 - len(msg)))
        em = b"\x00\x02" + ps + b"\x00" + msg
        c = pow(int.from_bytes(em, "big"), self.e, self.n)
        return c.to_bytes(self.k, "big")

    def decrypt(self, ct):
        if self.d is None:
            raise ValueError("no private key")
        c = int.from_bytes(ct.rjust(self.k, b"\x00"), "big")
        if self.p and self.q:
            m1 = pow(c, self.dp, self.p)
            m2 = pow(c, self.dq, self.q)
            h = (self.qi * (m1 - m2)) % self.p
            m = m2 + h * self.q
        else:
            m = pow(c, self.d, self.n)
        em = m.to_bytes(self.k, "big")
        if em[0] != 0 or em[1] != 2:
            raise ValueError("bad PKCS#1 block")
        sep = em.find(b"\x00", 2)
        if sep < 0:
            raise ValueError("bad padding")
        return em[sep + 1:]


# ============================================================
#  报文加解密
# ============================================================
RSA_REQ = RSAKey.from_base64(KEYS["req_public"])
RSA_RESP = RSAKey.from_base64(KEYS["resp_private"])


def random_str(n=16):
    return "".join(random.choice(RANDOM_CHARS) for _ in range(n))


def encrypt_body(obj):
    """EncryptReq: aesKey=RSA(reqPublicKey, rnd16); encrypt=AES-ECB(rnd16, gson(json))"""
    key = random_str(16)
    ct = AES(key).encrypt(json.dumps(obj, ensure_ascii=False, separators=(",", ":")))
    return {"aesKey": b64e(RSA_REQ.encrypt(key)), "encrypt": b64e(ct)}


def decrypt_body(node):
    """EncryptResp: aesKey=RSA 解出 AES key; encrypt=AES-ECB"""
    if not isinstance(node, dict) or "encrypt" not in node:
        return node
    try:
        key = RSA_RESP.decrypt(b64d(node["aesKey"])).decode()
        return json.loads(AES(key).decrypt(b64d(node["encrypt"])).decode("utf-8", "replace"))
    except Exception as ex:
        return {"_encrypted": True, "_err": "响应解密失败: %s" % ex, "_head": str(node.get("encrypt", ""))[:60]}


def client_hash(user_id):
    """DeviceUtils.clientHash = Base64(MD5(clientVersion + userId + APP_CLIENT))"""
    return b64e(hashlib.md5((CLIENT_VERSION + (user_id or "") + APP_CLIENT).encode()).digest())


def aes_ecb_b64(text, key=ENCRYPT_KEY):
    return b64e(AES(key[:16]).encrypt(text))


def local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("223.5.5.5", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return ""


def encrypt_ip():
    """NetUtils.getEncryptIp: AES-ECB(rnd16, '"ip"') + ',' + RSA(reqPublicKey, rnd16)"""
    ip = local_ip()
    if not ip:
        return ""
    key = random_str(16)
    return b64e(AES(key).encrypt(json.dumps(ip))) + "," + b64e(RSA_REQ.encrypt(key))


# ============================================================
#  会话
# ============================================================
class Session:
    FIELDS = ("user_id", "msisdn", "random", "server_ts", "login_wall",
              "ori_token", "local_token", "cltk_raw", "identity_id", "pass_id",
              "nick", "login_at", "oaid", "tptoken")

    def __init__(self, **kw):
        for f in self.FIELDS:
            setattr(self, f, kw.get(f))
        self.cookies = kw.get("cookies") or {}
        if self.user_id and self.ori_token and not self.local_token:
            self.gen_local_token()

    @classmethod
    def load(cls):
        if not os.path.exists(SESSION_FILE):
            return cls()
        try:
            return cls(**json.load(open(SESSION_FILE, encoding="utf-8")))
        except Exception:
            return cls()

    def save(self):
        data = {f: getattr(self, f) for f in self.FIELDS}
        data["cookies"] = self.cookies
        json.dump(data, open(SESSION_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        print("[+] 会话已写入 %s" % SESSION_FILE)

    @property
    def logged_in(self):
        return bool(self.user_id and (self.local_token or self.cltk_raw))

    def gen_local_token(self):
        """LoginResp.genLocalToken: AES-GCM 解 oriToken"""
        self.local_token = gcm_decrypt(KEYS["local_token_key"], self.ori_token).decode()
        return self.local_token

    def server_tms(self):
        """AppConfigs.getServerTms: timestamp + 流逝毫秒（用墙钟近似 elapsedRealtime）"""
        return int(self.server_ts) + int((time.time() - float(self.login_wall)) * 1000)

    def cltk_with_tms(self):
        """LoginManager.getCltkWithTms -> (cltk, tms)"""
        if not self.local_token:
            return self.cltk_raw or "", 0
        tms = self.server_tms()
        seed = str(tms) + str(self.random) + self.user_id
        if len(seed) < 32:
            return self.cltk_raw or "", 0
        return gcm_encrypt(seed[:32].encode(), self.local_token), tms

    def msisdn_enc(self):
        return aes_ecb_b64(self.msisdn or "") if self.msisdn else ""

    def ensure_device(self):
        if not self.oaid:
            self.oaid = uuid.uuid4().hex
        if not self.tptoken:
            self.tptoken = aes_ecb_b64(self.oaid)
        return self.tptoken


# ============================================================
#  HTTP
# ============================================================
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Http:
    def __init__(self):
        self.jar = LWPCookieJar(PP_COOKIE)
        try:
            if os.path.exists(PP_COOKIE):
                self.jar.load(ignore_discard=True, ignore_expires=True)
        except Exception:
            pass
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar), NoRedirect())

    def save_cookies(self):
        try:
            self.jar.save(ignore_discard=True, ignore_expires=True)
        except Exception:
            pass

    def open(self, req, timeout=25):
        try:
            r = self.opener.open(req, timeout=timeout)
            body, code, headers = r.read(), r.status, r.headers
        except urllib.error.HTTPError as ex:
            body, code, headers = ex.read(), ex.code, ex.headers
        if body[:2] == b"\x1f\x8b":
            try:
                body = gzip.decompress(body)
            except Exception:
                pass
        return code, body, headers

    # ---- passport（网页短信登录，拿票据） ----
    def passport_pubkey(self):
        url = PASSPORT + "/password/publickey"
        for method in ("POST", "GET"):
            req = urllib.request.Request(url, data=b"" if method == "POST" else None, method=method,
                                         headers={"User-Agent": UA_PC, "X-Requested-With": "XMLHttpRequest",
                                                  "Referer": PASSPORT + "/login?sourceid=" + SOURCE_ID})
            code, body, _ = self.open(req)
            try:
                js = json.loads(body.decode("utf-8", "replace"))
            except Exception:
                continue
            res = js.get("result") or js.get("data") or js
            n = res.get("modulus") or res.get("publicKeyModulus")
            e = res.get("publicExponent") or res.get("publicKeyExponent") or "10001"
            if n:
                return RSAKey(int(n, 16), int(str(e), 16))
        raise RuntimeError("拿不到 passport 公钥")

    def send_sms(self, msisdn):
        """GET /login/dynamicpassword
        注意：password/publickey 的 RSA 密文要 **hex**（小写）传，base64 会被判 4007 手机号错误。
        """
        enc = None
        try:
            enc = self.passport_pubkey().encrypt(msisdn).hex()
        except Exception as ex:
            print("[x] 取 passport 公钥失败：%s" % ex)
        for name, val in (("RSA-hex", enc), ("plain", msisdn)):
            if not val:
                continue
            qs = urllib.parse.urlencode({"sourceID": SOURCE_ID, "msisdn": val,
                                         "appType": APP_TYPE, "logintype": "1"})
            req = urllib.request.Request(PASSPORT + "/login/dynamicpassword?" + qs, headers={
                "User-Agent": UA_PC, "X-Requested-With": "XMLHttpRequest",
                "Referer": PASSPORT + "/login?sourceid=" + SOURCE_ID})
            code, body, _ = self.open(req)
            text = body.decode("utf-8", "replace")
            try:
                js = json.loads(text)
            except Exception:
                js = {}
            st = js.get("status")
            print("[<] %s HTTP %s  %s" % (name, code, text[:200]))
            if st == 2000:
                print("[+] 验证码已下发（%s）" % name)
                return body
            if st == 4010:
                print("[!] 发送过于频繁，等一会儿；或直接用手机上刚收到的码")
                return body
        return body

    def submit_sms(self, msisdn, code_sms, callback="", app_type=APP_TYPE):
        """POST /authn/dynamicpassword：先用明文，4005 再试 RSA 密文 / appType=0"""

        def _post(phone_val, code_val, app_t):
            form = {"msisdn": phone_val, "dynamicPassword": code_val, "sourceID": SOURCE_ID,
                    "appType": app_t, "relayState": "", "callbackURL": callback}
            req = urllib.request.Request(
                PASSPORT + "/authn/dynamicpassword", data=urllib.parse.urlencode(form).encode(),
                method="POST",
                headers={"User-Agent": UA_PC, "Content-Type": "application/x-www-form-urlencoded",
                         "X-Requested-With": "XMLHttpRequest",
                         "Referer": PASSPORT + "/login?sourceid=" + SOURCE_ID})
            st, body, headers = self.open(req)
            text = body.decode("utf-8", "replace")
            print("[<] HTTP %s  Location=%s\n[<] %s" % (st, (headers.get("Location") or "-")[:200], text[:300]))
            try:
                js = json.loads(text)
            except Exception:
                js = None
            return js, text, headers

        # 页面真实行为：msisdn / dynamicPassword 都是 RSA 密文的 **hex**
        js = text = None
        headers = {}
        try:
            key = self.passport_pubkey()
            enc_p = key.encrypt(msisdn).hex()
            enc_c = key.encrypt(code_sms).hex()
            js, text, headers = _post(enc_p, enc_c, app_type)
        except Exception as ex:
            print("[x] RSA 提交失败：%s" % ex)
        if not isinstance(js, dict) or str(js.get("status")) == "4005":
            print("[*] 再试明文…")
            js, text, headers = _post(msisdn, code_sms, app_type)

        loc = headers.get("Location") or ""
        if isinstance(js, dict) and js.get("status") not in (None, 2000):
            print("[!] 登录失败：%s %s" % (js.get("status"), js.get("message")))
            return None
        return self._pick_token(loc + " " + text)

    @staticmethod
    def _pick_token(blob):
        for pat in (r"[?&]token=([0-9A-Za-z%+=/_-]{24,})",
                    r"[?&](?:authToken|ticket|st|tk)=([0-9A-Za-z%+=/_-]{24,})",
                    r'"(?:token|accessToken|authToken|ticket)"\s*:\s*"([^"]{16,})"'):
            m = re.search(pat, blob)
            if m:
                return urllib.parse.unquote(m.group(1))
        return None

    # ---- cportal 请求头（复刻 CM_ClientManager.addPostRequestHeaders） ----
    def headers(self, sess=None, action=None, ctype="application/json; charset=UTF-8", login=False):
        sess = sess or Session()
        uid = "00001" if login or not sess.user_id else sess.user_id
        h = {
            "x-cmread-msisdn": "" if login else sess.msisdn_enc(),
            "tokenId": "",
            "magazineVersion": "3.0",
            "feeType": "4",
            "x-cmread-login-type": "4" if login else "3",
            "CpID": "1",
            "ClientHash": client_hash(uid),
            "Client-Agent": CLIENT_AGENT,
            "User-Agent": CLIENT_AGENT,
            "X-Channel-Code": CHANNEL,
            "APIVersion": "1.0.0",
            "encoding-type": "gzip",
            "Accept-Encoding": "gzip",
            "miguVersionFlag": "1",
            "terminalUniqueId": "-1",
            "IP": encrypt_ip(),
            "x-tokenid": "-1",
            "x-tptoken": sess.ensure_device(),
            "zx-client-token": sess.tptoken,
            "brand": BRAND, "model": MODEL, "osVersion": OS_VER, "appVersion": APP_VER,
            "x-api-version": "1",
            "x-user-id": uid,
            "Dev-Resolution": RESOLUTION,
            "x-request-id": uuid.uuid4().hex[:16],
            "Content-Type": ctype,
        }
        if login:
            h["cltk"] = ""
        elif sess.logged_in:
            cltk, tms = sess.cltk_with_tms()
            h["cltk"] = cltk
            if tms:
                h["x-timestamp"] = str(tms)
            if cltk:
                h["x-random"] = str(sess.random)
        if action:
            h["Action"] = action
        return h

    # ---- loginNew ----
    def login_new(self, token):
        """POST /migu-cportal/book/pcenter/loginNew  XML -> 会话"""
        xml = ('<?xml version="1.0" encoding="UTF-8"?><Request><token>%s</token><type>0</type></Request>' % token)
        req = urllib.request.Request(
            PORTAL + "/migu-cportal/book/pcenter/loginNew", data=xml.encode(), method="POST",
            headers=self.headers(login=True, action="loginNew", ctype="application/xml; charset=UTF-8"))
        code, body, headers = self.open(req)
        text = body.decode("utf-8", "replace")
        rc = headers.get("result-code")
        if "<Response" not in text:
            print("[!] loginNew 被拒：HTTP %s  result-code=%s  body=%r" % (code, rc, text[:300]))
            print("    %s" % LOGIN_RC.get(str(rc), "未知错误码，把 result-code 发我"))
            return None
        f = dict(re.findall(r"<(\w+)>([^<]*)</\1>", text))
        now = time.time()
        sess = Session(
            user_id=f.get("userId"), msisdn=f.get("msisdn"), random=f.get("random"),
            server_ts=int(f.get("timestamp") or 0), login_wall=now,
            ori_token=f.get("oriToken"), cltk_raw=f.get("cltk"),
            identity_id=f.get("Identityid"), pass_id=f.get("passid"), nick=f.get("nickName"),
            login_at=int(now))
        sess.cookies = {c.name: c.value for c in self.jar}
        try:
            sess.gen_local_token()
        except Exception as ex:
            print("[!] oriToken 解密失败：%s" % ex)
        # 用 expire 接口验证 cltk 是否被服务端接受
        js = self.cportal("/v1/cportal/entityCard/queryUserEntityCardNoUseAndToExpireNum",
                          {"userId": sess.user_id}, sess=sess, quiet=True)
        if (js or {}).get("code") in (200, 0):
            print("[+] loginNew 成功且 cltk 校验通过：userId=%s msisdn=%s 未使用卡=%s 即将过期=%s"
                  % (sess.user_id, sess.msisdn, js.get("data", {}).get("availableCardNum"),
                     js.get("data", {}).get("expireCardNum")))
        else:
            print("[!] loginNew 返回了会话，但业务接口校验失败：%s" % json.dumps(js, ensure_ascii=False)[:300])
        return sess

    # ---- 通用业务请求 ----
    def cportal(self, path, data=None, method=None, sess=None, encrypt=False,
                action=None, quiet=False, raw_body=None, ctype="application/json; charset=UTF-8"):
        sess = sess or Session.load()
        body = None
        if raw_body is not None:
            body = raw_body
        elif data is not None:
            payload = encrypt_body(data) if encrypt else data
            body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
        method = method or ("POST" if body is not None else "GET")
        url = path if path.startswith("http") else PORTAL + path
        if method == "GET" and data is not None:
            url += "?" + urllib.parse.urlencode(data)
        req = urllib.request.Request(url, data=body if method == "POST" else None,
                                     headers=self.headers(sess, action, ctype), method=method)
        code, rbody, _ = self.open(req)
        text = rbody.decode("utf-8", "replace")
        try:
            js = json.loads(text)
        except Exception:
            js = {"_raw": text[:800]}
        if isinstance(js, dict) and isinstance(js.get("data"), dict) and "encrypt" in js["data"]:
            js["data"] = decrypt_body(js["data"])
        elif isinstance(js, dict) and "encrypt" in js and "aesKey" in js:
            js = decrypt_body(js)
        if not quiet:
            print("[%s] %s -> HTTP %s\n    %s" % (method, path, code, json.dumps(js, ensure_ascii=False)[:1600]))
        return js


# ============================================================
#  错误码
# ============================================================
ERR_HINT = {
    "token为空": "没带 cltk（先 login 走到 loginNew）",
    "token解密失败": "cltk 与 x-timestamp/x-random/x-user-id 不匹配，或 localToken 不对",
    "令牌有效期超过限制时间": "x-timestamp 与服务器时间偏差过大（本机时钟/会话过期），重新 login",
}
LOGIN_RC = {"0": "成功", "23013022": "passport token 无效或已被使用（一次性票据，必须刚签发就换）",
            "23013018": "token 已过期，重新走短信登录"}


# ============================================================
#  命令
# ============================================================
def _need_login():
    sess = Session.load()
    if not sess.logged_in:
        print("[!] 还没有会话，先 login")
        return None
    return sess


def cmd_login(args):
    if not args:
        print("用法: python migu_book.py login <手机号> [验证码]")
        return
    http_ = Http()
    phone = args[0]
    if len(args) >= 2:
        token = http_.submit_sms(phone, args[1])
        if not token:
            print("[!] 没从 passport 响应里找到 token，看上面的原始返回。")
            return
        print("[+] passport token = %s" % token[:24] + "...")
        sess = http_.login_new(token)
        if sess and sess.logged_in:
            sess.save()
            print("[+] 接下来：python migu_book.py cards / renew")
    else:
        http_.send_sms(phone)
        http_.save_cookies()
        print("[*] 收到验证码后立刻：python migu_book.py login %s 123456" % phone)


def cmd_login_token(args):
    if not args:
        print("用法: python migu_book.py token <passport票据hex>")
        return
    sess = Http().login_new(args[0].strip())
    if sess and sess.logged_in:
        sess.save()


def cmd_status(args):
    sess = _need_login()
    if not sess:
        return
    cltk, tms = sess.cltk_with_tms()
    print("[*] userId=%s msisdn=%s nick=%s 登录时间=%s" % (
        sess.user_id, sess.msisdn, sess.nick, time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(sess.login_at or 0))))
    print("[*] localToken=%s... random=%s serverTms=%s" % ((sess.local_token or "")[:8], sess.random, tms))
    Http().cportal("/v1/cportal/entityCard/queryUserEntityCardNoUseAndToExpireNum", {"userId": sess.user_id}, sess=sess)


def _fetch_cards(sess, http_):
    js = http_.cportal("/v1/cportal/book/bookbuy/getExchangeCardListForCmbsNew",
                       {"status": 1, "pageIndex": 1, "count": 50}, sess=sess, quiet=True)
    data = (js or {}).get("data")
    if not isinstance(data, dict) or "exchangeCardList" not in data:
        print("[!] 卡列表获取失败：%s" % json.dumps(js, ensure_ascii=False)[:400])
        return None
    return data


def _eligible(card):
    return str(card.get("delayButtonType")) == "1" and str(card.get("isDelay")) != "1" and str(card.get("isVisible")) == "1"


def cmd_cards(args):
    sess = _need_login()
    if not sess:
        return
    data = _fetch_cards(sess, Http())
    if not data:
        return
    print("[*] 可用卡点：%s" % data.get("availableCardPointValue"))
    print("%-4s %-20s %-12s %-21s %5s %-5s %-6s %s" % ("#", "exchangeCardId", "生效日", "有效期至", "剩余天", "点数", "可延期", "提示"))
    for i, c in enumerate(data["exchangeCardList"]):
        flag = "是" if _eligible(c) else "否"
        print("%-4s %-20s %-12s %-21s %5s %-5s %-6s %s" % (
            i + 1, c.get("exchangeCardId"), (c.get("exchangeCardEffectiveTime") or "")[:10],
            c.get("delayTime"), c.get("dayRemain"), c.get("cardPointBalance"), flag,
            c.get("delayCopyWriting") or ("已延期" if str(c.get("isDelay")) == "1" else "")))


def cmd_renew(args):
    sess = _need_login()
    if not sess:
        return
    http_ = Http()
    card_id = delay_override = None
    for i, a in enumerate(args):
        if a == "--card" and i + 1 < len(args):
            card_id = args[i + 1]
        if a == "--delay" and i + 1 < len(args):
            delay_override = args[i + 1]
    data = _fetch_cards(sess, http_)
    if not data:
        return
    cards = data["exchangeCardList"]
    if card_id:
        targets = [c for c in cards if str(c.get("exchangeCardId")) == card_id]
    else:
        targets = [c for c in cards if _eligible(c)]
    if not targets:
        print("[!] 没有可延期的卡（delayButtonType!=1 或 isDelay==1 或不可见）。用 cards 查看状态。")
        return
    for c in targets:
        payload = {"exchangeCardId": str(c.get("exchangeCardId")), "delayTime": delay_override or c.get("delayTime")}
        print("\n>>> 延期 %s  有效期至 %s" % (payload["exchangeCardId"], payload["delayTime"]))
        js = http_.cportal("/v1/cportal/book/bookbuy/updateCardTime", payload, sess=sess, encrypt=True)
        code = (js or {}).get("code")
        if code in (200, 0):
            print("[✓] %s" % js.get("msg"))
        else:
            print("[!] code=%s msg=%s" % (code, (js or {}).get("msg")))
            hint = ERR_HINT.get(str((js or {}).get("msg")))
            if hint:
                print("    %s" % hint)


def cmd_expire(args):
    sess = _need_login()
    if sess:
        Http().cportal("/v1/cportal/entityCard/queryUserEntityCardNoUseAndToExpireNum", {"userId": sess.user_id}, sess=sess)


def cmd_balance(args):
    sess = _need_login()
    if not sess:
        return
    data = _fetch_cards(sess, Http())
    if data:
        print("[*] 可用卡点：%s" % data.get("availableCardPointValue"))


def cmd_raw(args):
    if not args:
        print("用法: python migu_book.py raw <path> [json] [--enc]")
        return
    path = args[0]
    data = json.loads(args[1]) if len(args) > 1 and not args[1].startswith("--") else None
    Http().cportal(path, data, encrypt="--enc" in args)


def _server_now_ms():
    """服务器当前毫秒时间：取 cmigucitic 的 Date 响应头（cltk 的 x-timestamp 要跟服务器对齐）"""
    import ssl
    import email.utils
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    for url in (PORTAL + "/v1/cportal/book/bookbuy/updateCardTime", PORTAL + "/"):
        try:
            req = urllib.request.Request(url, method="GET", headers={"User-Agent": UA_PC})
            try:
                with urllib.request.urlopen(req, timeout=10, context=ctx) as r:
                    d = r.headers.get("Date")
            except urllib.error.HTTPError as e:
                d = e.headers.get("Date")
            if d:
                return int(email.utils.parsedate_to_datetime(d).timestamp() * 1000)
        except Exception:
            continue
    return int(time.time() * 1000)


def cmd_pull(args):
    """从已 root 的设备读 App 当前登录态：shared_prefs/CMReader.xml 的 zx_user_info
    加密方式 LoginManager.encode() -> AesEncryptReader.encrypt(json, "zhongxin_001")
    -> AES-128-ECB, key = MD5("zhongxin_001")（SHA1PRNG 派生后的实际结果）
    """
    import subprocess
    adb = args[0] if args else "adb"
    pkg = "com.migu.book.zhongxin"
    path = "/data/data/%s/shared_prefs/CMReader.xml" % pkg
    try:
        out = subprocess.check_output([adb, "shell", "su -c 'cat %s'" % path],
                                      stderr=subprocess.STDOUT, timeout=30)
    except Exception as e:
        print("[!] 读设备失败：%s" % e)
        print("    确认：adb 可用 / 设备已 root / su 已授权 / App 至少成功登录过一次")
        return
    txt = out.decode("utf-8", "ignore")
    m = re.search(r'name="zx_user_info">([^<]+)<', txt)
    if not m:
        print("[!] prefs 里没有 zx_user_info，App 里先登录一次")
        return
    try:
        pt = AES(hashlib.md5(b"zhongxin_001").digest()).decrypt(b64d(m.group(1)))
        u = json.loads(pt.decode("utf-8"))
    except Exception as e:
        print("[!] 解密 zx_user_info 失败：%s（App 可能换过存储密钥）" % e)
        return
    info = u.get("userInfo") or {}
    sess = Session(
        user_id=info.get("userId"), msisdn=u.get("msisdn"), random=u.get("random"),
        server_ts=_server_now_ms(), login_wall=time.time(),
        ori_token=u.get("oriToken"), local_token=u.get("localToken"), cltk_raw=u.get("cltk"),
        identity_id=u.get("Identityid"), pass_id=u.get("passid"),
        nick=info.get("nickName"), login_at=u.get("timestamp"), oaid=None, tptoken=None,
    )
    print("[+] 账号 %s（%s）userId=%s random=%s" % (sess.msisdn, sess.nick, sess.user_id, sess.random))
    print("[+] localToken=%s..." % (sess.local_token or "")[:10])
    sess.save()
    # 立刻打一发，验证 cltk 是否被服务端接受
    Http().cportal("/v1/cportal/entityCard/queryUserEntityCardNoUseAndToExpireNum",
                   {"userId": sess.user_id}, sess=sess, quiet=False)


def cmd_keytest(args):
    ok = True

    def check(name, cond):
        nonlocal ok
        ok &= bool(cond)
        print("[%s] %s" % ("OK" if cond else "FAIL", name))

    a = AES(bytes.fromhex("000102030405060708090a0b0c0d0e0f"))
    pt = bytes.fromhex("00112233445566778899aabbccddeeff")
    check("AES-128 FIPS-197 向量", a.encrypt_block(pt) == bytes.fromhex("69c4e0d86a7b0430d8cdb78070b4c55a"))
    a256 = AES(bytes.fromhex("603deb1015ca71be2b73aef0857d77811f352c073b6108d72d9810a30914dff4"))
    check("AES-256 FIPS-197 向量", a256.encrypt_block(bytes.fromhex("6bc1bee22e409f96e93d7e117393172a"))
          == bytes.fromhex("f3eed1bdb5d2a03c064b5a7e3db181f8"))
    # GCM NIST 向量 TC14 / TC15
    g = AESGCM(bytes(32), bytes(12))
    check("GCM TC14", g.encrypt(bytes(16)).hex() == "cea7403d4d606b6e074ec5d3baf39d18d0d1c8a799996bf0265b98b5d48ab919")
    k = bytes.fromhex("feffe9928665731c6d6a8f9467308308feffe9928665731c6d6a8f9467308308")
    p = bytes.fromhex("d9313225f88406e5a55909c5aff5269a86a7a9531534f7da2e4c303d8a318a721c3c0c95956809532fcf0e2449a6b525b16aedf5aa0de657ba637b391aafd255")
    c = bytes.fromhex("522dc1f099567d07f47f37a32a84427d643a8cdcbfe5c0c97598a2bd2555d1aa8cb08e48590dbb3da7b08b1056828838c5f61e6393ba7a0abcc9f662898015ad")
    check("GCM TC15", AESGCM(k, bytes.fromhex("cafebabefacedbaddecaf888")).encrypt(p) == c + bytes.fromhex("b094dac5d93471bdec1a502270e3cc6c"))
    # 以下向量全部由脚本自己造，不含任何真实账号数据
    fake_token = "cloud" + "0123456789abcdef0123456789abcdef"
    blob = gcm_encrypt(KEYS["local_token_key"], fake_token.encode())
    check("localToken GCM 加解密往返", gcm_decrypt(KEYS["local_token_key"], blob).decode() == fake_token)
    seed = ("1795863345322" + "2947" + "0123456789abcdef0123456789abcdef")[:32].encode()
    cltk = gcm_encrypt(seed, fake_token.encode())
    check("cltk 派生 key 解密", gcm_decrypt(seed, cltk).decode() == fake_token)
    check("cltk 重加密一致", gcm_encrypt(seed, gcm_decrypt(seed, cltk)) == cltk)
    check("AES-128 ECB (FIPS-197 C.1)", AES(bytes.fromhex("2b7e151628aed2a6abf7158809cf4f3c"))
          .encrypt_block(bytes.fromhex("6bc1bee22e409f96e93d7e117393172a"))
          == bytes.fromhex("3ad77bb40d7a3660a89ecaf32466ef97"))
    check("ClientHash (抓包, uid=00001)", client_hash("00001") == "If8FatvT1JeoCKXUsxxmNQ==")
    body = encrypt_body({"hello": "world"})
    check("请求信封 aesKey=RSA1024(128B)、encrypt 对齐", len(b64d(body["aesKey"])) == 128 and len(b64d(body["encrypt"])) % 16 == 0)
    print("\n结论：%s" % ("全部通过" if ok else "有失败项"))
    return ok


def main():
    argv = sys.argv[1:]
    if not argv:
        print(__doc__)
        return
    if argv[0] in ("-V", "--version", "version"):
        print("migu_book %s" % __version__)
        return
    cmd, args = argv[0].lower(), argv[1:]
    table = {"login": cmd_login, "token": cmd_login_token, "status": cmd_status, "cards": cmd_cards,
             "expire": cmd_expire, "balance": cmd_balance, "renew": cmd_renew,
             "raw": cmd_raw, "keytest": cmd_keytest, "pull": cmd_pull}
    fn = table.get(cmd)
    if not fn:
        print(__doc__)
        return
    fn(args)


if __name__ == "__main__":
    main()

