package com.gzf.migubook

import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.security.PublicKey
import java.time.LocalDate

/**
 * 书香接口客户端，对照 migu_book.py 的 MiguBookClient。
 * 全部方法都是阻塞调用，必须在工作线程执行。
 */
class MiguClient {

    // ---------- passport ----------

    /** 每次都重新取公钥：公钥轮换后缓存会产生 4005 假失败。 */
    fun passportPublicKey(): PublicKey {
        val headers = mapOf(
            "User-Agent" to MiguCrypto.UA_BROWSER,
            "X-Requested-With" to "XMLHttpRequest",
            "Referer" to "${MiguCrypto.PASSPORT}/login?sourceid=${MiguCrypto.SOURCE_ID}"
        )
        var root: JSONObject? = null
        try {
            val res = Http.request(
                "POST", "${MiguCrypto.PASSPORT}/password/publickey",
                ByteArray(0), headers
            )
            root = JSONObject(res.text())
        } catch (_: Exception) {
        }
        if (root == null) {
            try {
                val res = Http.request(
                    "GET", "${MiguCrypto.PASSPORT}/password/publickey",
                    null, headers
                )
                root = JSONObject(res.text())
            } catch (_: Exception) {
            }
        }
        val data = root ?: throw MiguException("书香登录公钥获取失败，请稍后重试。", "PASSPORT_KEY")

        val result = data.optJSONObject("result") ?: data.optJSONObject("data") ?: data
        val modulus = result.optString("modulus").ifEmpty { result.optString("publicKeyModulus") }
        val exponent = result.optString("publicExponent")
            .ifEmpty { result.optString("publicKeyExponent") }
            .ifEmpty { "10001" }
        if (modulus.isEmpty()) throw MiguException("书香登录公钥格式异常。", "PASSPORT_KEY")
        return MiguCrypto.buildPassportKey(modulus, exponent)
    }

    fun sendSms(phone: String): String {
        if (!Regex("1\\d{10}").matches(phone)) {
            throw MiguException("请输入 11 位手机号。", "INVALID_PHONE")
        }
        var encrypted = ""
        try {
            encrypted = MiguCrypto.rsaHex(phone.toByteArray(Charsets.UTF_8))
        } catch (_: Exception) {
            encrypted = ""
        }
        val headers = mapOf(
            "User-Agent" to MiguCrypto.UA_BROWSER,
            "X-Requested-With" to "XMLHttpRequest",
            "Referer" to "${MiguCrypto.PASSPORT}/login?sourceid=${MiguCrypto.SOURCE_ID}"
        )
        var lastMessage = ""
        for (value in listOf(encrypted, phone)) {
            if (value.isEmpty()) continue
            val query = "sourceID=${MiguCrypto.SOURCE_ID}" +
                    "&msisdn=${java.net.URLEncoder.encode(value, "UTF-8")}" +
                    "&appType=${MiguCrypto.APP_TYPE}&logintype=1"
            val data = try {
                val res = Http.request(
                    "GET", "${MiguCrypto.PASSPORT}/login/dynamicpassword?$query",
                    null, headers
                )
                JSONObject(res.text())
            } catch (exc: Exception) {
                lastMessage = "书香验证码发送请求失败，请检查网络。"
                continue
            }
            val status = data.optString("status")
            val message = data.optString("message").ifEmpty { data.optString("result") }
            when (status) {
                "2000" -> return "验证码已发送，请查看手机短信。"
                "4010" -> throw MiguException("验证码发送太频繁，请稍后再试。", "SMS_TOO_SOON")
                "4007" -> {
                    lastMessage = "手机号格式未被书香接受，请确认号码。"
                    continue
                }
            }
            lastMessage = message.ifEmpty { "书香验证码发送失败。" }
        }
        throw MiguException(lastMessage.ifEmpty { "书香验证码发送失败。" }, "SMS_FAILED")
    }

    fun loginWithCode(phone: String, code: String): Account {
        if (!Regex("1\\d{10}").matches(phone)) {
            throw MiguException("请输入 11 位手机号。", "INVALID_PHONE")
        }
        if (!Regex("\\d{4,8}").matches(code)) {
            throw MiguException("请输入短信验证码。", "INVALID_CODE")
        }
        val key = passportPublicKey()
        val headers = mapOf(
            "User-Agent" to MiguCrypto.UA_BROWSER,
            "Content-Type" to "application/x-www-form-urlencoded",
            "X-Requested-With" to "XMLHttpRequest",
            "Referer" to "${MiguCrypto.PASSPORT}/login?sourceid=${MiguCrypto.SOURCE_ID}"
        )

        fun submit(phoneValue: String, codeValue: String): HttpResult {
            val form = "msisdn=${java.net.URLEncoder.encode(phoneValue, "UTF-8")}" +
                    "&dynamicPassword=${java.net.URLEncoder.encode(codeValue, "UTF-8")}" +
                    "&sourceID=${MiguCrypto.SOURCE_ID}" +
                    "&appType=${MiguCrypto.APP_TYPE}" +
                    "&relayState=&callbackURL="
            return Http.request(
                "POST", "${MiguCrypto.PASSPORT}/authn/dynamicpassword",
                form.toByteArray(Charsets.UTF_8), headers, followRedirects = false
            )
        }

        var response = try {
            submit(
                MiguCrypto.rsaEncryptHex(key, phone.toByteArray(Charsets.UTF_8)),
                MiguCrypto.rsaEncryptHex(key, code.toByteArray(Charsets.UTF_8))
            )
        } catch (exc: MiguException) {
            throw exc
        } catch (exc: Exception) {
            throw MiguException("书香验证码提交失败，请检查网络。", "NETWORK")
        }

        var text = response.text()
        var token = pickToken(text).ifEmpty { pickToken(response.header("Location")) }
        Diag.log(
            "passport http=${response.status} loc=${Diag.mask(response.header("Location"), 16)} tok=${Diag.mask(token)}"
        )
        var payload = JSONObject()
        if (token.isEmpty()) {
            payload = try {
                JSONObject(text)
            } catch (_: Exception) {
                JSONObject()
            }
            if (payload.optString("status") == "4005") {
                response = submit(phone, code)
                text = response.text()
                token = pickToken(text).ifEmpty { pickToken(response.header("Location")) }
                payload = try {
                    JSONObject(text)
                } catch (_: Exception) {
                    JSONObject()
                }
            }
        }
        if (token.isEmpty()) {
            when (payload.optString("status")) {
                "4005" -> throw MiguException("短信验证码错误或已失效，请重新获取验证码。", "LOGIN_CODE_INVALID")
                "4007" -> throw MiguException("书香未接受这个手机号，请确认号码。", "INVALID_PHONE")
            }
            val message = payload.optString("message")
            if (message.isNotEmpty()) throw MiguException("书香登录失败：$message", "LOGIN_FAILED")
            throw MiguException("书香未返回登录票据，请重新获取验证码。", "LOGIN_TOKEN_MISSING")
        }
        return loginWithToken(token, phone)
    }

    fun loginWithToken(token: String, phone: String = ""): Account {
        if (token.isEmpty()) throw MiguException("书香登录票据为空。", "LOGIN_TOKEN_MISSING")
        val xml = "<?xml version=\"1.0\" encoding=\"UTF-8\"?><Request><token>" +
                token.replace("&", "&amp;").replace("<", "&lt;") +
                "</token><type>0</type></Request>"
        val oaid = MiguCrypto.fullUuid()
        val tp = MiguCrypto.tptoken(oaid)
        val device = Account(oaid = oaid, tptoken = tp)
        val headers = MiguCrypto.headers(
            device, login = true, action = "loginNew",
            contentType = "application/xml; charset=UTF-8"
        )
        val response = try {
            Diag.log(
                "loginNew hdr=" + headers.keys.joinToString(",") +
                        " ip=" + (if (headers["IP"].isNullOrEmpty()) "empty" else "set") +
                        " ct=" + headers["Content-Type"]
            )
            Http.request(
                "POST", "${MiguCrypto.PORTAL}/migu-cportal/book/pcenter/loginNew",
                xml.toByteArray(Charsets.UTF_8), headers, followRedirects = false
            )
        } catch (exc: Exception) {
            throw MiguException("书香登录连接失败，请检查网络。", "NETWORK")
        }
        val resultCode = response.header("result-code")
        val text = response.text()
        Diag.log("loginNew http=${response.status} result-code=${resultCode.ifEmpty { "-" }}")
        if (!text.contains("<Response")) Diag.log("loginNew body=${Diag.brief(text)}")
        if (!text.contains("<Response")) {
            val message = when (resultCode) {
                "23013022" -> "书香登录票据无效或已被使用，请重新获取验证码。"
                "23013018", "23913016" -> "书香登录票据已失效，请重新获取验证码。"
                else -> "书香登录被拒绝（${resultCode.ifEmpty { response.status.toString() }}）。"
            }
            throw MiguException(message, "LOGIN_REJECTED")
        }
        val fields = parseLoginXml(text)
        val userId = fields["userId"].orEmpty()
        val oriToken = fields["oriToken"].orEmpty()
        if (userId.isEmpty() || oriToken.isEmpty()) {
            throw MiguException("书香登录返回缺少会话字段。", "LOGIN_BAD_RESPONSE")
        }
        val localToken = try {
            MiguCrypto.decryptLocalToken(oriToken)
        } catch (exc: Exception) {
            throw MiguException("书香登录态解密失败，App 密钥可能已更新。", "LOCAL_TOKEN")
        }
        val msisdn = fields["msisdn"].orEmpty().ifEmpty { phone }
        return Account(
            phone = phone.ifEmpty { msisdn },
            userId = userId,
            msisdn = msisdn,
            random = fields["random"].orEmpty(),
            serverTs = fields["timestamp"]?.toLongOrNull() ?: 0L,
            loginWall = System.currentTimeMillis(),
            oriToken = oriToken,
            localToken = localToken,
            cltkRaw = fields["cltk"].orEmpty(),
            identityId = fields["Identityid"].orEmpty(),
            passId = fields["passid"].orEmpty(),
            nick = fields["nickName"].orEmpty(),
            oaid = oaid,
            tptoken = tp,
            loginAt = System.currentTimeMillis() / 1000
        )
    }

    // ---------- cportal ----------

    fun verify(account: Account): JSONObject {
        val payload = cportal(
            account,
            "/v1/cportal/entityCard/queryUserEntityCardNoUseAndToExpireNum",
            JSONObject().put("userId", account.userId)
        )
        if (!isOkCode(payload.opt("code"))) {
            val message = payload.optString("msg").ifEmpty { payload.optString("message") }
            throw MiguException(message.ifEmpty { "书香会话校验失败。" }, "SESSION_INVALID")
        }
        return payload
    }

    fun cards(account: Account): List<Card> {
        val payload = cportal(
            account,
            "/v1/cportal/book/bookbuy/getExchangeCardListForCmbsNew",
            JSONObject().put("status", 1).put("pageIndex", 1).put("count", 50)
        )
        val data = payload.optJSONObject("data")
            ?: throw MiguException(
                payload.optString("msg").ifEmpty { "书香未返回书卡列表。" },
                "CARDS_BAD_RESPONSE"
            )
        val list = data.optJSONArray("exchangeCardList")
            ?: throw MiguException(
                payload.optString("msg").ifEmpty { "书香未返回书卡列表。" },
                "CARDS_BAD_RESPONSE"
            )
        val result = ArrayList<Card>()
        for (i in 0 until list.length()) {
            val node = list.optJSONObject(i) ?: continue
            result.add(safeCard(node))
        }
        return result
    }

    fun renew(account: Account, card: Card): JSONObject {
        if (!eligible(card)) {
            throw MiguException(card.delayCopy.ifEmpty { "这张书卡当前不可续期。" }, "CARD_NOT_ELIGIBLE")
        }
        if (card.id.isEmpty() || card.expires.isEmpty()) {
            throw MiguException("书卡缺少续期参数。", "CARD_INVALID")
        }
        val payload = cportal(
            account,
            "/v1/cportal/book/bookbuy/updateCardTime",
            JSONObject().put("exchangeCardId", card.id).put("delayTime", card.expires),
            encrypt = true
        )
        if (!isOkCode(payload.opt("code"))) {
            val message = payload.optString("msg").ifEmpty { payload.optString("message") }
            throw MiguException(message.ifEmpty { "书香续期失败。" }, "RENEW_FAILED")
        }
        return payload
    }

    fun cportal(
        account: Account,
        path: String,
        data: JSONObject? = null,
        encrypt: Boolean = false
    ): JSONObject {
        val method = if (data != null) "POST" else "GET"
        val body = data?.let {
            val text = if (encrypt) MiguCrypto.encryptBody(it.toString()) else it.toString()
            text.toByteArray(Charsets.UTF_8)
        }
        val response = try {
            Http.request(
                method, "${MiguCrypto.PORTAL}$path", body,
                MiguCrypto.headers(account), followRedirects = false
            )
        } catch (exc: Exception) {
            throw MiguException("书香连接失败，请检查网络。", "NETWORK")
        }
        if (response.status == 401 || response.status == 403) {
            throw MiguException("书香登录态已失效，请重新登录。", "SESSION_EXPIRED")
        }
        val text = response.text()
        var payload = try {
            JSONObject(text)
        } catch (exc: Exception) {
            throw MiguException("书香返回了非 JSON 响应。", "BAD_RESPONSE")
        }
        val dataNode = payload.optJSONObject("data")
        if (dataNode != null && dataNode.has("encrypt")) {
            val plain = MiguCrypto.decryptBody(dataNode.optString("aesKey"), dataNode.optString("encrypt"))
            payload.put("data", JSONObject(plain))
        } else if (payload.has("encrypt") && payload.has("aesKey")) {
            val plain = MiguCrypto.decryptBody(payload.optString("aesKey"), payload.optString("encrypt"))
            payload = JSONObject(plain)
        }
        val message = payload.optString("msg").ifEmpty { payload.optString("message") }
        for (word in listOf("未登录", "登录失效", "登录已过期", "token失效", "令牌")) {
            if (message.contains(word)) {
                throw MiguException("书香登录态已失效，请重新登录。", "SESSION_EXPIRED")
            }
        }
        return payload
    }

    // ---------- 解析 ----------

    fun safeCard(node: JSONObject): Card {
        val effective = node.optString("exchangeCardEffectiveTime")
            .ifEmpty { node.optString("effectiveTime") }
        return Card(
            id = node.optString("exchangeCardId"),
            name = node.optString("cardName").ifEmpty { node.optString("exchangeCardName") }
                .ifEmpty { "兑书卡" },
            issued = issuedTime(node, effective),
            effective = effective,
            expires = node.optString("delayTime"),
            remainingDays = node.intOf("dayRemain"),
            points = node.intOf("cardPointBalance"),
            delayButton = node.optString("delayButtonType"),
            isDelay = node.optString("isDelay"),
            visible = node.optString("isVisible"),
            delayCopy = node.optString("delayCopyWriting")
        )
    }

    /**
     * createTime 是下发时间；没有时用首期 10 天 + 首次延期 180 天倒推，
     * 该关系已与上游 3 张卡逐条核对（下发日 + 190 天 = effective）。
     */
    fun issuedTime(card: JSONObject, effective: String): String {
        val value = card.optString("createTime").take(10)
        if (value.isNotEmpty()) return value
        return issuedTimeFromEffective(effective)
    }

    fun issuedTimeFromEffective(effective: String): String {
        return try {
            LocalDate.parse(effective.take(10)).minusDays(190).toString()
        } catch (_: Exception) {
            ""
        }
    }

    fun eligible(card: Card): Boolean =
        card.delayButton == "1" && card.isDelay != "1" && card.visible == "1" && card.id.isNotEmpty()

    private fun isOkCode(code: Any?): Boolean =
        code == 0 || code == 200 || code == "0" || code == "200"

    private fun parseLoginXml(text: String): Map<String, String> {
        val map = HashMap<String, String>()
        Regex("<(\\w+)>([^<]*)</\\1>").findAll(text).forEach { match ->
            map[match.groupValues[1]] = match.groupValues[2]
        }
        return map
    }

    private fun pickToken(text: String): String {
        if (text.isEmpty()) return ""
        val patterns = listOf(
            Regex("[?&]token=([0-9A-Za-z%+=/_.-]{24,})"),
            Regex("[?&](?:authToken|ticket|st|tk)=([0-9A-Za-z%+=/_.-]{24,})"),
            Regex("\"(?:token|accessToken|authToken|ticket)\"\\s*:\\s*\"([^\"]{16,})\"")
        )
        for (pattern in patterns) {
            val match = pattern.find(text)
            if (match != null) return percentDecode(match.groupValues[1])
        }
        try {
            val data = JSONObject(text)
            for (name in listOf("result", "data")) {
                val node = data.opt(name)
                if (node is String && Regex("[0-9A-Za-z%+=/_-]{24,}").matches(node.trim())) {
                    return percentDecode(node.trim())
                }
                if (node is JSONObject) {
                    for (field in listOf("token", "accessToken", "authToken", "ticket")) {
                        val value = node.optString(field)
                        if (value.length >= 16) return percentDecode(value)
                    }
                }
            }
        } catch (_: Exception) {
        }
        return ""
    }

    /** 只解 %XX，不把 + 当空格，与 Python 的 unquote 一致。 */
    private fun percentDecode(value: String): String {
        if (!value.contains('%')) return value
        val out = ByteArrayOutputStream()
        var i = 0
        while (i < value.length) {
            val ch = value[i]
            if (ch == '%' && i + 2 < value.length) {
                val code = value.substring(i + 1, i + 3).toIntOrNull(16)
                if (code != null) {
                    out.write(code)
                    i += 3
                    continue
                }
            }
            out.write(ch.toString().toByteArray(Charsets.UTF_8))
            i++
        }
        return String(out.toByteArray(), Charsets.UTF_8)
    }
}