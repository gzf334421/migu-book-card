"""咪咕书香（com.migu.book.zhongxin）账号、兑书卡与续期。

本模块只实现书香自己的登录态，不复用咪咕音乐/云盘令牌：
书香 loginNew 需要 passport 签发的 ST 票据，云盘 querySpecToken 的票据不通用。
登录态保存在 MIGU_BOOK_DATA_DIR/migu-book/accounts.json，文件权限尽量收紧。
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import json
import os
import random
import re
import socket
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote

import requests
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from runtime_paths import DATA_DIR

SHANGHAI = timezone(timedelta(hours=8))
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
GCM_IV = b"03ae11a7b62b"
RANDOM_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789"

# 书香 7.71.0 App 常量；不是用户账号信息。
DEFAULT_KEYS = {
    "req_public": (
        "MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQDic8in0fRdsCohyFV2bGwiHXCYs5KmNapz8Jfp7UEj5zF9rDVFSWFnlSZP"
        "iwDaaEf9KmCWAhCZSwNCZDmiA531/DGGm9T7S88mHz996l3NLJG0BFpeRvlQAIpgdNfcc6b3teRLuTAa5N4s7aFOINvKIFNe"
        "xOeAEvSAV3GXvaZhrwIDAQAB"
    ),
    "resp_private": (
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


class MiguBookError(Exception):
    def __init__(self, message, code="MIGU_BOOK_ERROR", status=502):
        super().__init__(message)
        self.code, self.status = code, status


def _b64d(value):
    return base64.b64decode(value)


def _b64e(value):
    return base64.b64encode(value).decode()


def _load_keys():
    keys = dict(DEFAULT_KEYS)
    override = DATA_DIR / "migu-book" / "app_keys.json"
    try:
        if override.is_file():
            raw = json.loads(override.read_text("utf-8"))
            for name in DEFAULT_KEYS:
                if isinstance(raw.get(name), str) and raw[name].strip():
                    keys[name] = raw[name].strip()
    except Exception:
        pass
    return keys


KEYS = _load_keys()
_REQ_PUBLIC = None
_RESP_PRIVATE = None
_PASSPORT_LOCK = threading.Lock()


def _req_public():
    global _REQ_PUBLIC
    if _REQ_PUBLIC is None:
        _REQ_PUBLIC = serialization.load_der_public_key(_b64d(KEYS["req_public"]))
    return _REQ_PUBLIC


def _resp_private():
    global _RESP_PRIVATE
    if _RESP_PRIVATE is None:
        _RESP_PRIVATE = serialization.load_der_private_key(_b64d(KEYS["resp_private"]), password=None)
    return _RESP_PRIVATE


def _random_str(n=16):
    return "".join(random.choice(RANDOM_CHARS) for _ in range(n))


def _aes_ecb_encrypt(key: bytes, plain: bytes) -> bytes:
    pad = 16 - len(plain) % 16
    plain += bytes([pad]) * pad
    enc = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    return enc.update(plain) + enc.finalize()


def _aes_ecb_decrypt(key: bytes, cipher: bytes) -> bytes:
    dec = Cipher(algorithms.AES(key), modes.ECB()).decryptor()
    plain = dec.update(cipher) + dec.finalize()
    if not plain:
        return plain
    pad = plain[-1]
    if 1 <= pad <= 16 and plain.endswith(bytes([pad]) * pad):
        plain = plain[:-pad]
    return plain


def _gcm_encrypt(key: str, plain: bytes) -> str:
    return _b64e(AESGCM(key.encode()).encrypt(GCM_IV, plain, None))


def _gcm_decrypt(key: str, b64_text: str) -> bytes:
    return AESGCM(key.encode()).decrypt(GCM_IV, _b64d(b64_text), None)


def _encrypt_body(obj) -> dict:
    key = _random_str(16)
    body = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()
    return {
        "aesKey": _b64e(_req_public().encrypt(key.encode(), padding.PKCS1v15())),
        "encrypt": _b64e(_aes_ecb_encrypt(key.encode(), body)),
    }


def _decrypt_body(node):
    if not isinstance(node, dict) or "encrypt" not in node:
        return node
    try:
        key = _resp_private().decrypt(_b64d(node["aesKey"]), padding.PKCS1v15()).decode()
        return json.loads(_aes_ecb_decrypt(key.encode(), _b64d(node["encrypt"])).decode("utf-8"))
    except Exception as exc:
        raise MiguBookError("书香响应解密失败", "DECRYPT_FAILED") from exc


def _client_hash(user_id: str) -> str:
    return _b64e(hashlib.md5((CLIENT_VERSION + (user_id or "") + KEYS["app_client"]).encode()).digest())


def _local_ip():
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.connect(("223.5.5.5", 80))
        ip = sock.getsockname()[0]
        sock.close()
        return ip
    except Exception:
        return ""


def _encrypt_ip():
    ip = _local_ip()
    if not ip:
        return ""
    key = _random_str(16)
    return _b64e(_aes_ecb_encrypt(key.encode(), json.dumps(ip).encode())) + "," + _b64e(
        _req_public().encrypt(key.encode(), padding.PKCS1v15()))


def _msisdn_enc(msisdn):
    return _b64e(_aes_ecb_encrypt(KEYS["encrypt_key"].encode(), (msisdn or "").encode())) if msisdn else ""

def _tptoken(oaid=""):
    return _b64e(_aes_ecb_encrypt(KEYS["encrypt_key"].encode(), (oaid or uuid.uuid4().hex).encode()))


def _server_tms(session):
    return int(session.get("server_ts") or 0) + int((time.time() - float(session.get("login_wall") or time.time())) * 1000)


def _cltk(session):
    seed = (str(_server_tms(session)) + str(session.get("random") or "") + str(session.get("user_id") or ""))[:32]
    if len(seed) < 32:
        return session.get("cltk_raw") or "", 0
    return _gcm_encrypt(seed, (session.get("local_token") or "").encode()), _server_tms(session)


def _headers(session=None, *, login=False, action="", ctype="application/json; charset=UTF-8"):
    session = session or {}
    uid = "00001" if login or not session.get("user_id") else str(session["user_id"])
    tptoken = session.get("tptoken") or _tptoken(session.get("oaid") or "")
    headers = {
        "x-cmread-msisdn": "" if login else _msisdn_enc(session.get("msisdn")),
        "tokenId": "",
        "magazineVersion": "3.0",
        "feeType": "4",
        "x-cmread-login-type": "4" if login else "3",
        "CpID": "1",
        "ClientHash": _client_hash(uid),
        "Client-Agent": CLIENT_AGENT,
        "User-Agent": CLIENT_AGENT,
        "X-Channel-Code": CHANNEL,
        "APIVersion": "1.0.0",
        "encoding-type": "gzip",
        "Accept-Encoding": "gzip",
        "miguVersionFlag": "1",
        "terminalUniqueId": "-1",
        "IP": _encrypt_ip(),
        "x-tokenid": "-1",
        "x-tptoken": tptoken,
        "brand": BRAND,
        "model": MODEL,
        "osVersion": OS_VER,
        "appVersion": APP_VER,
        "x-api-version": "1",
        "x-user-id": uid,
        "Dev-Resolution": RESOLUTION,
        "x-request-id": uuid.uuid4().hex[:16],
        "Content-Type": ctype,
    }
    headers["zx-client-token"] = headers["x-tptoken"]
    if login:
        headers["cltk"] = ""
    elif session.get("local_token") and session.get("user_id") and session.get("random"):
        cltk, tms = _cltk(session)
        headers["cltk"] = cltk
        if tms:
            headers["x-timestamp"] = str(tms)
            headers["x-random"] = str(session.get("random"))
    if action:
        headers["Action"] = action
    return headers


def _passport_public_key():
    # Passport 的发码和验码必须各取一次当前公钥；不要跨请求缓存，
    # 否则公钥轮换后会出现“验证码错误”（4005）的假失败。
    with _PASSPORT_LOCK:
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "X-Requested-With": "XMLHttpRequest",
            "Referer": PASSPORT + "/login?sourceid=" + SOURCE_ID,
        }
        data = None
        for method in ("post", "get"):
            try:
                response = requests.request(method, PASSPORT + "/password/publickey", headers=headers,
                                            data=b"" if method == "post" else None, timeout=20)
                data = _response_json(response)
                break
            except Exception:
                continue
        if not isinstance(data, dict):
            raise MiguBookError("书香登录公钥获取失败，请稍后重试。", "PASSPORT_KEY")
        result = data.get("result") or data.get("data") or data
        modulus = result.get("modulus") or result.get("publicKeyModulus")
        exponent = result.get("publicExponent") or result.get("publicKeyExponent") or "10001"
        if not modulus:
            raise MiguBookError("书香登录公钥格式异常。", "PASSPORT_KEY")
        key = rsa.RSAPublicNumbers(int(str(exponent), 16), int(str(modulus), 16)).public_key()
        return key


def _pick_token(text):
    if not text:
        return ""
    # 与 App/抓包链路一致：优先从 Location 或响应原文里找 token=...，
    # 避免把 result 里的普通提示文字误当成票据。
    for pattern in (
        r"[?&]token=([0-9A-Za-z%+=/_\.\-]{24,})",
        r"[?&](?:authToken|ticket|st|tk)=([0-9A-Za-z%+=/_\.\-]{24,})",
        r'"(?:token|accessToken|authToken|ticket)"\s*:\s*"([^"]{16,})"',
    ):
        match = re.search(pattern, text)
        if match:
            return unquote(match.group(1))
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            for node in (data.get("result"), data.get("data"), data):
                if isinstance(node, str) and re.fullmatch(r"[0-9A-Za-z%+=/_-]{24,}", node.strip()):
                    return unquote(node.strip())
                if isinstance(node, dict):
                    for name in ("token", "accessToken", "authToken", "ticket"):
                        value = node.get(name)
                        if isinstance(value, str) and len(value) >= 16:
                            return unquote(value)
    except Exception:
        pass
    return ""


def _parse_login(text):
    return dict(re.findall(r"<(\w+)>([^<]*)</\1>", text))


def _response_text(response):
    """书香部分接口会省略 Content-Encoding，直接返回 gzip 字节。"""
    raw = response.content or b""
    if raw[:2] == b"\x1f\x8b":
        try:
            raw = gzip.decompress(raw)
        except Exception:
            pass
    return raw.decode("utf-8", "replace")


def _response_json(response):
    return json.loads(_response_text(response))


def _log_login_new_failure(response, token):
    """记录 loginNew 的失败响应，脱敏后写到 stderr，便于定位票据问题。"""
    body = _response_text(response)
    safe = re.sub(r"(?is)<(oriToken|token|cltk|localToken)>.*?</\1>", r"<\1>[redacted]</\1>", body)
    safe = re.sub(r'(?i)("(?:oriToken|token|cltk|localToken)"\s*:\s*")[^"]+', r"\1[redacted]", safe)
    safe = re.sub(r"(?i)\b(token|oriToken|cltk|localToken)=([^&\s]{8,})", r"\1=[redacted]", safe)
    headers = {key: value for key, value in response.headers.items()
               if key.lower() in ("result-code", "content-type", "content-encoding", "content-length")}
    print(
        "[migu-login] loginNew rejected "
        "http=%s headers=%s body_len=%s token_sha256=%s body=%r"
        % (response.status_code, headers, len(body),
           hashlib.sha256(token.encode("utf-8", "ignore")).hexdigest()[:12], safe[:700]),
        file=sys.stderr, flush=True,
    )


class MiguBookClient:
    """The minimal 书香 client needed by the workbench."""

    def __init__(self, timeout=25):
        self.timeout = timeout
        self.http = requests.Session()

    def send_sms(self, phone):
        phone = str(phone or "").strip()
        if not re.fullmatch(r"1\d{10}", phone):
            raise MiguBookError("请输入 11 位手机号。", "INVALID_PHONE", 400)
        try:
            key = _passport_public_key()
            encrypted = key.encrypt(phone.encode(), padding.PKCS1v15()).hex()
        except MiguBookError:
            encrypted = ""
        except Exception:
            encrypted = ""
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "X-Requested-With": "XMLHttpRequest",
            "Referer": PASSPORT + "/login?sourceid=" + SOURCE_ID,
        }
        last_message = ""
        for value in (encrypted, phone):
            if not value:
                continue
            params = {"sourceID": SOURCE_ID, "msisdn": value, "appType": APP_TYPE, "logintype": "1"}
            try:
                response = self.http.get(PASSPORT + "/login/dynamicpassword", params=params, headers=headers,
                                         timeout=self.timeout)
                data = _response_json(response)
            except Exception as exc:
                last_message = "书香验证码发送请求失败，请检查网络。"
                continue
            status = str(data.get("status") or "")
            message = str(data.get("message") or data.get("result") or "")
            if status == "2000":
                return {"message": "验证码已发送，请查看手机短信。", "retry_after": 60}
            if status == "4010":
                raise MiguBookError("验证码发送太频繁，请稍后再试。", "SMS_TOO_SOON", 429)
            if status == "4007":
                last_message = "手机号格式未被书香接受，请确认号码。"
                continue
            last_message = message or "书香验证码发送失败。"
        raise MiguBookError(last_message or "书香验证码发送失败。", "SMS_FAILED", 502)

    def login_with_code(self, phone, code):
        phone = str(phone or "").strip()
        code = str(code or "").strip()
        if not re.fullmatch(r"1\d{10}", phone):
            raise MiguBookError("请输入 11 位手机号。", "INVALID_PHONE", 400)
        if not re.fullmatch(r"\d{4,8}", code):
            raise MiguBookError("请输入短信验证码。", "INVALID_CODE", 400)
        key = _passport_public_key()
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                          "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "Content-Type": "application/x-www-form-urlencoded",
            "X-Requested-With": "XMLHttpRequest",
            "Referer": PASSPORT + "/login?sourceid=" + SOURCE_ID,
        }

        def submit(phone_value, code_value):
            form = {
                "msisdn": phone_value, "dynamicPassword": code_value, "sourceID": SOURCE_ID,
                "appType": APP_TYPE, "relayState": "", "callbackURL": "",
            }
            return self.http.post(PASSPORT + "/authn/dynamicpassword", data=form, headers=headers,
                                 timeout=self.timeout, allow_redirects=False)

        try:
            response = submit(key.encrypt(phone.encode(), padding.PKCS1v15()).hex(),
                              key.encrypt(code.encode(), padding.PKCS1v15()).hex())
            text = _response_text(response)
            token = _pick_token(text) or _pick_token(response.headers.get("Location") or "")
            last_payload = {}
            if not token:
                try:
                    last_payload = _response_json(response)
                except Exception:
                    last_payload = {}
                if str(last_payload.get("status") or "") == "4005":
                    response = submit(phone, code)
                    text = _response_text(response)
                    token = _pick_token(text) or _pick_token(response.headers.get("Location") or "")
                    try:
                        last_payload = _response_json(response)
                    except Exception:
                        last_payload = {}
        except MiguBookError:
            raise
        except Exception as exc:
            raise MiguBookError("书香验证码提交失败，请检查网络。", "NETWORK") from exc
        if not token:
            status = str(last_payload.get("status") or "")
            message = str(last_payload.get("message") or "")
            if status == "4005":
                raise MiguBookError("短信验证码错误或已失效，请重新获取验证码。", "LOGIN_CODE_INVALID", 401)
            if status == "4007":
                raise MiguBookError("书香未接受这个手机号，请确认号码。", "INVALID_PHONE", 400)
            if message:
                raise MiguBookError("书香登录失败：%s" % message, "LOGIN_FAILED", 502)
            raise MiguBookError("书香未返回登录票据，请重新获取验证码。", "LOGIN_TOKEN_MISSING", 401)
        print("[migu-login] passport token accepted prefix=%s len=%s sha256=%s"
              % (token[:6], len(token), hashlib.sha256(token.encode()).hexdigest()[:12]),
              file=sys.stderr, flush=True)
        session = self.login_with_token(token, phone=phone)
        return session

    def login_with_token(self, token, *, phone=""):
        token = str(token or "").strip()
        if not token:
            raise MiguBookError("书香登录票据为空。", "LOGIN_TOKEN_MISSING", 400)
        xml = ('<?xml version="1.0" encoding="UTF-8"?><Request><token>%s</token><type>0</type></Request>'
               % token.replace("&", "&amp;").replace("<", "&lt;"))
        device = {"oaid": uuid.uuid4().hex}
        device["tptoken"] = _tptoken(device["oaid"])
        headers = _headers(device, login=True, action="loginNew", ctype="application/xml; charset=UTF-8")
        try:
            response = self.http.post(PORTAL + "/migu-cportal/book/pcenter/loginNew", data=xml.encode(),
                                     headers=headers, timeout=self.timeout, allow_redirects=False)
        except Exception as exc:
            raise MiguBookError("书香登录连接失败，请检查网络。", "NETWORK") from exc
        result_code = response.headers.get("result-code") or response.headers.get("Result-Code") or ""
        text = _response_text(response)
        if "<Response" not in text:
            _log_login_new_failure(response, token)
            if result_code == "23013022":
                message = "书香登录票据无效或已被使用，请重新获取验证码。"
            elif result_code in ("23013018", "23913016"):
                message = "书香登录票据已失效，请重新获取验证码。"
            else:
                message = "书香登录被拒绝（%s）。" % (result_code or response.status_code)
            raise MiguBookError(message, "LOGIN_REJECTED", 401)
        fields = _parse_login(text)
        user_id = fields.get("userId") or ""
        ori_token = fields.get("oriToken") or ""
        if not user_id or not ori_token:
            raise MiguBookError("书香登录返回缺少会话字段。", "LOGIN_BAD_RESPONSE")
        try:
            local_token = _gcm_decrypt(KEYS["local_token_key"], ori_token).decode()
        except Exception as exc:
            raise MiguBookError("书香登录态解密失败，App 密钥可能已更新。", "LOCAL_TOKEN") from exc
        session = {
            "user_id": user_id,
            "msisdn": fields.get("msisdn") or phone,
            "random": fields.get("random") or "",
            "server_ts": int(fields.get("timestamp") or 0),
            "login_wall": time.time(),
            "ori_token": ori_token,
            "local_token": local_token,
            "cltk_raw": fields.get("cltk") or "",
            "identity_id": fields.get("Identityid") or "",
            "pass_id": fields.get("passid") or "",
            "nick": fields.get("nickName") or "",
            "phone": phone or fields.get("msisdn") or "",
            "oaid": device["oaid"],
            "tptoken": device["tptoken"],
            "login_at": int(time.time()),
            "status": "active",
            "verified": False,
            "last_error": "",
        }
        return session

    def verify(self, session):
        payload = self.cportal(session, "/v1/cportal/entityCard/queryUserEntityCardNoUseAndToExpireNum",
                               {"userId": session.get("user_id")}, quiet=True)
        code = payload.get("code")
        if code not in (0, 200, "0", "200"):
            raise MiguBookError(payload.get("msg") or payload.get("message") or "书香会话校验失败。",
                                "SESSION_INVALID", 401)
        session["verified"] = True
        session["status"] = "active"
        session["last_error"] = ""
        return payload

    def cards(self, session):
        payload = self.cportal(session, "/v1/cportal/book/bookbuy/getExchangeCardListForCmbsNew",
                               {"status": 1, "pageIndex": 1, "count": 50}, quiet=True)
        data = payload.get("data")
        if not isinstance(data, dict) or not isinstance(data.get("exchangeCardList"), list):
            raise MiguBookError(payload.get("msg") or "书香未返回书卡列表。", "CARDS_BAD_RESPONSE")
        return [self._safe_card(item) for item in data["exchangeCardList"]]

    @staticmethod
    def _issued_time(card, effective):
        value = str(card.get("createTime") or "")[:10]
        if value:
            return value
        try:
            return (datetime.strptime(str(effective)[:10], "%Y-%m-%d")
                    - timedelta(days=190)).strftime("%Y-%m-%d")
        except (TypeError, ValueError):
            return ""

    @staticmethod
    def _safe_card(card):
        if not isinstance(card, dict):
            return {}
        effective = str(card.get("exchangeCardEffectiveTime") or card.get("effectiveTime") or "")
        return {
            "id": str(card.get("exchangeCardId") or ""),
            "name": str(card.get("cardName") or card.get("exchangeCardName") or "兑书卡"),
            # createTime 是兑书卡下发/真正开始可用的时间；effective 只是“本轮有效期”的起点。
            # 旧缓存没有 createTime 时，用首期 10 天 + 首次延期 180 天倒推，
            # 该关系已与上游 3 张卡（下发日 + 190 天 = effective）逐条核对。
            "issued": MiguBookClient._issued_time(card, effective),
            "effective": effective,
            "expires": str(card.get("delayTime") or ""),
            "remaining_days": card.get("dayRemain"),
            "points": card.get("cardPointBalance"),
            "delay_button": str(card.get("delayButtonType") or ""),
            "is_delay": str(card.get("isDelay") or ""),
            "visible": str(card.get("isVisible") or ""),
            "delay_copy": str(card.get("delayCopyWriting") or ""),
        }

    @staticmethod
    def eligible(card):
        return (str(card.get("delay_button")) == "1" and str(card.get("is_delay")) != "1"
                and str(card.get("visible")) == "1" and bool(card.get("id")))

    def renew(self, session, card):
        if not self.eligible(card):
            raise MiguBookError(card.get("delay_copy") or "这张书卡当前不可续期。",
                                "CARD_NOT_ELIGIBLE", 409)
        card_id, delay_time = str(card.get("id") or ""), str(card.get("expires") or "")
        if not card_id or not delay_time:
            raise MiguBookError("书卡缺少续期参数。", "CARD_INVALID", 400)
        payload = self.cportal(session, "/v1/cportal/book/bookbuy/updateCardTime",
                               {"exchangeCardId": card_id, "delayTime": delay_time}, encrypt=True)
        code = payload.get("code")
        if code not in (0, 200, "0", "200"):
            raise MiguBookError(payload.get("msg") or payload.get("message") or "书香续期失败。",
                                "RENEW_FAILED")
        return payload

    def cportal(self, session, path, data=None, *, encrypt=False, quiet=False):
        method = "POST" if data is not None else "GET"
        body = None
        if data is not None:
            payload = _encrypt_body(data) if encrypt else data
            body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
        try:
            response = self.http.request(method, PORTAL + path, data=body,
                                        headers=_headers(session, ctype="application/json; charset=UTF-8"),
                                        timeout=self.timeout, allow_redirects=False)
        except Exception as exc:
            raise MiguBookError("书香连接失败，请检查网络。", "NETWORK") from exc
        if response.status_code in (401, 403):
            raise MiguBookError("书香登录态已失效，请重新登录。", "SESSION_EXPIRED", 401)
        try:
            payload = json.loads(_response_text(response))
        except Exception as exc:
            raise MiguBookError("书香返回了非 JSON 响应。", "BAD_RESPONSE") from exc
        if isinstance(payload.get("data"), dict) and "encrypt" in payload["data"]:
            payload["data"] = _decrypt_body(payload["data"])
        elif "encrypt" in payload and "aesKey" in payload:
            payload = _decrypt_body(payload)
        message = str(payload.get("msg") or payload.get("message") or "")
        if any(word in message for word in ("未登录", "登录失效", "登录已过期", "token失效", "令牌")):
            raise MiguBookError("书香登录态已失效，请重新登录。", "SESSION_EXPIRED", 401)
        return payload


class MiguBookStore:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else DATA_DIR / "migu-book" / "accounts.json"
        self.lock = threading.RLock()
        self.data = self._load()

    def _load(self):
        if not self.path.is_file():
            return {"accounts": {}, "settings": {"auto_enabled": False, "interval_minutes": 360,
                                                 "last_run": 0, "last_result": ""}}
        try:
            data = json.loads(self.path.read_text("utf-8"))
        except Exception as exc:
            raise MiguBookError("书香本地账号文件损坏，请备份后删除。", "STORE_CORRUPT") from exc
        if not isinstance(data, dict):
            raise MiguBookError("书香本地账号文件格式异常。", "STORE_CORRUPT")
        if not isinstance(data.get("accounts"), dict):
            data["accounts"] = {}
        if not isinstance(data.get("settings"), dict):
            data["settings"] = {}
        data["settings"].setdefault("auto_enabled", False)
        data["settings"].setdefault("interval_minutes", 360)
        data["settings"].setdefault("last_run", 0)
        data["settings"].setdefault("last_result", "")
        return data

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), "utf-8")
        os.replace(tmp, self.path)
        try:
            os.chmod(self.path, 0o600)
        except Exception:
            pass

    def accounts(self):
        with self.lock:
            return [self.public(account) for account in self.data["accounts"].values()]

    def get(self, account_id):
        with self.lock:
            account = self.data["accounts"].get(str(account_id))
            if account is None:
                raise MiguBookError("书香账号不存在，请刷新列表。", "ACCOUNT_MISSING", 404)
            return account

    def upsert(self, phone, session):
        with self.lock:
            existing = next((item for item in self.data["accounts"].values()
                             if item.get("phone") == phone), None)
            account_id = existing.get("id") if existing else "mb_" + hashlib.sha256(phone.encode()).hexdigest()[:16]
            now = int(time.time())
            account = dict(session)
            account.update({"id": account_id, "phone": phone, "created_at": (existing or {}).get("created_at", now),
                            "updated_at": now, "last_check": 0, "last_renew": 0, "cards": [],
                            "next_expiry": "", "eligible_count": 0})
            self.data["accounts"][account_id] = account
            self._save()
            return account

    def update(self, account_id, **fields):
        with self.lock:
            account = self.get(account_id)
            account.update(fields)
            account["updated_at"] = int(time.time())
            self._save()
            return account

    def delete(self, account_id):
        with self.lock:
            self.data["accounts"].pop(str(account_id), None)
            self._save()

    def settings(self):
        with self.lock:
            return dict(self.data["settings"])

    def update_settings(self, payload):
        with self.lock:
            current = self.data["settings"]
            if "auto_enabled" in payload:
                was_enabled = bool(current.get("auto_enabled"))
                current["auto_enabled"] = bool(payload["auto_enabled"])
                if current["auto_enabled"] and not was_enabled:
                    current["last_run"] = 0
            if "interval_minutes" in payload:
                try:
                    value = int(payload["interval_minutes"])
                except (TypeError, ValueError):
                    raise MiguBookError("检查间隔必须是整数分钟。", "BAD_SETTING", 400)
                if value < 30 or value > 7 * 24 * 60:
                    raise MiguBookError("检查间隔需在 30 分钟到 7 天之间。", "BAD_SETTING", 400)
                current["interval_minutes"] = value
            if "last_run" in payload:
                current["last_run"] = int(payload["last_run"] or 0)
            if "last_result" in payload:
                current["last_result"] = str(payload["last_result"] or "")[:260]
            self._save()
            return dict(current)

    def public(self, account):
        cards = account.get("cards") if isinstance(account.get("cards"), list) else []
        expires = sorted(str(card.get("expires") or "") for card in cards if card.get("expires"))
        phone = str(account.get("phone") or "")
        return {
            "id": account.get("id"),
            "phone": phone,
            "phone_masked": (phone[:3] + "****" + phone[-4:]) if len(phone) == 11 else phone,
            "nick": account.get("nick") or "",
            "status": account.get("status") or "active",
            "verified": bool(account.get("verified")),
            "last_error": account.get("last_error") or "",
            "last_check": account.get("last_check") or 0,
            "last_renew": account.get("last_renew") or 0,
            "cards_count": len(cards),
            "eligible_count": sum(1 for card in cards if card.get("eligible")),
            "next_expiry": expires[0] if expires else "",
            "created_at": account.get("created_at") or 0,
        }


class MiguBookService:
    def __init__(self, store=None):
        self.store = store or MiguBookStore()
        self.client = MiguBookClient()
        self.lock = threading.RLock()
        self.stop_event = threading.Event()
        self.thread = None
        self.sms_at = {}

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        self.thread = threading.Thread(target=self._loop, name="migu-book-auto", daemon=True)
        self.thread.start()

    def stop(self, wait=True):
        self.stop_event.set()
        if self.thread and wait:
            self.thread.join(timeout=3)

    def _loop(self):
        while not self.stop_event.wait(20):
            try:
                settings = self.store.settings()
                interval = max(30, int(settings.get("interval_minutes") or 360))
                if not settings.get("auto_enabled"):
                    continue
                if time.time() - float(settings.get("last_run") or 0) < interval * 60:
                    continue
                self.check_all(auto=True)
            except Exception:
                continue

    def send_code(self, phone):
        now = time.time()
        last = self.sms_at.get(str(phone), 0)
        if now - last < 60:
            raise MiguBookError("验证码已发送，请 60 秒后再试。", "SMS_TOO_SOON", 429)
        result = self.client.send_sms(phone)
        self.sms_at[str(phone)] = now
        return result

    def login(self, phone, code):
        with self.lock:
            session = self.client.login_with_code(phone, code)
            account = self.store.upsert(str(phone), session)
            verified, warning = False, ""
            try:
                self.client.verify(account)
                account["verified"] = True
                account["status"] = "active"
                verified = True
            except MiguBookError as exc:
                warning = str(exc)
                account["last_error"] = warning
            self.store.update(account["id"], verified=verified, status=account.get("status") or "active",
                              last_error=warning)
            return self.store.get(account["id"]), warning

    def cards(self, account_id, *, quiet=False):
        with self.lock:
            account = self.store.get(account_id)
            try:
                cards = self.client.cards(account)
            except MiguBookError as exc:
                self.store.update(account_id, status="expired" if exc.code == "SESSION_EXPIRED" else "error",
                                  last_error=str(exc))
                # 登录态失效时不要清空界面：保留上次同步的书卡，并补上“下发时间”。
                cached = account.get("cards") or []
                if cached:
                    cached = [dict(card) for card in cached]
                    for card in cached:
                        card["issued"] = card.get("issued") or self.client._issued_time(
                            card, card.get("effective"))
                        card["eligible"] = self.client.eligible(card)
                    stale = self.store.get(account_id)
                    stale["cards"] = cached
                    return stale
                raise
            for card in cards:
                card["eligible"] = self.client.eligible(card)
            expires = sorted(str(card.get("expires") or "") for card in cards if card.get("expires"))
            self.store.update(account_id, cards=cards, last_check=int(time.time()), status="active",
                              last_error="", next_expiry=expires[0] if expires else "",
                              eligible_count=sum(1 for card in cards if card["eligible"]))
            return self.store.get(account_id)

    def renew_account(self, account_id, card_ids=None, *, refresh=True):
        with self.lock:
            account = self.cards(account_id) if refresh else self.store.get(account_id)
            cards = account.get("cards") or []
            wanted = {str(item) for item in card_ids} if card_ids else None
            targets = [card for card in cards if self.client.eligible(card)
                       and (wanted is None or str(card.get("id")) in wanted)]
            results = []
            for card in targets:
                try:
                    payload = self.client.renew(account, card)
                    results.append({"id": card.get("id"), "ok": True,
                                    "message": payload.get("msg") or "续期成功"})
                except MiguBookError as exc:
                    results.append({"id": card.get("id"), "ok": False, "message": str(exc)})
                time.sleep(0.8)
            refreshed = self.cards(account_id) if targets else account
            if targets:
                self.store.update(account_id, last_renew=int(time.time()))
            return {"account": self.store.public(refreshed), "results": results,
                    "renewed": sum(1 for item in results if item.get("ok")),
                    "failed": sum(1 for item in results if not item.get("ok")),
                    "message": ("已续期 %d 张书卡" % sum(1 for item in results if item.get("ok")))
                    if targets else "当前没有可续期的书卡。"}

    def renew_all(self, account_ids=None):
        with self.lock:
            accounts = self.store.accounts()
            wanted = {str(item) for item in account_ids} if account_ids else None
            rows = []
            for account in accounts:
                if wanted and str(account["id"]) not in wanted:
                    continue
                try:
                    row = self.renew_account(account["id"])
                    rows.append({"id": account["id"], "phone": account["phone"],
                                 "renewed": row["renewed"], "failed": row["failed"],
                                 "message": row["message"], "ok": True})
                except MiguBookError as exc:
                    rows.append({"id": account["id"], "phone": account["phone"], "ok": False,
                                 "message": str(exc), "renewed": 0, "failed": 0})
            return {"accounts": rows,
                    "renewed": sum(item.get("renewed", 0) for item in rows),
                    "failed": sum(item.get("failed", 0) for item in rows),
                    "message": "全部账号续期完成" if rows else "还没有书香账号。"}

    def check_all(self, auto=False):
        with self.lock:
            rows = []
            for account in self.store.accounts():
                try:
                    updated = self.cards(account["id"])
                    row = {"id": account["id"], "phone": account["phone"], "ok": True,
                           "cards": updated.get("cards_count", 0),
                           "eligible": updated.get("eligible_count", 0), "message": ""}
                    if auto and self.store.settings().get("auto_enabled") and updated.get("eligible_count"):
                        result = self.renew_account(account["id"], refresh=False)
                        row.update({"renewed": result["renewed"], "failed": result["failed"],
                                    "message": result["message"]})
                    rows.append(row)
                except MiguBookError as exc:
                    rows.append({"id": account["id"], "phone": account["phone"], "ok": False,
                                 "message": str(exc), "cards": 0, "eligible": 0})
            result = {"accounts": rows, "at": int(time.time()),
                      "message": "自动检查完成" if auto else "检查完成"}
            self.store.update_settings({"last_run": int(time.time()), "last_result": result["message"]})
            return result


