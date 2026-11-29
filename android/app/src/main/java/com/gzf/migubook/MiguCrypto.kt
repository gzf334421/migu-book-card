package com.gzf.migubook

import android.util.Base64
import java.math.BigInteger
import java.net.Inet4Address
import java.net.NetworkInterface
import java.security.KeyFactory
import java.security.MessageDigest
import java.security.PrivateKey
import java.security.PublicKey
import java.security.SecureRandom
import java.security.spec.PKCS8EncodedKeySpec
import java.security.spec.RSAPublicKeySpec
import java.security.spec.X509EncodedKeySpec
import javax.crypto.Cipher
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

/**
 * 书香 7.71.0 的协议常量与加解密。
 * 与 Python 版 migu_book.py 逐函数对齐，常量是 App 内置值，不是账号信息。
 */
object MiguCrypto {

    const val PASSPORT = "https://passport.migu.cn"
    const val PORTAL = "https://cmigucitic.cmread.com:8511"
    const val SOURCE_ID = "204015"
    const val APP_TYPE = "2"
    const val CHANNEL = "M10201VK"
    const val APP_VER = "7.71.0"
    const val CLIENT_VERSION = "CMREADBC_Android_WH_Zhongxin_V7.71.0_261029"
    const val RESOLUTION = "1440*3031"
    const val CLIENT_AGENT = CLIENT_VERSION + "/" + RESOLUTION + "/xxxxxxxx"
    const val BRAND = "Xiaomi"
    const val MODEL = "25019PNF3C"
    const val OS_VER = "Android16"

    const val UA_BROWSER = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 " +
            "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"

    private const val GCM_IV_TEXT = "03ae11a7b62b"
    private const val RANDOM_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789"

    const val LOCAL_TOKEN_KEY = "800d035aa0a5424780a61fc269eb8c01"
    const val ENCRYPT_KEY = "9d2358eaa2b5aefa"
    const val APP_CLIENT = "d1Ae70rMc4"

    private val GCM_IV = GCM_IV_TEXT.toByteArray(Charsets.UTF_8)

    private const val REQ_PUBLIC_B64 =
        "MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQDic8in0fRdsCohyFV2bGwiHXCYs5KmNapz8Jfp7UEj5zF9rDVFSWFnlSZP" +
        "iwDaaEf9KmCWAhCZSwNCZDmiA531/DGGm9T7S88mHz996l3NLJG0BFpeRvlQAIpgdNfcc6b3teRLuTAa5N4s7aFOINvKIFNe" +
        "xOeAEvSAV3GXvaZhrwIDAQAB"

    private const val RESP_PRIVATE_B64 =
        "MIICdwIBADANBgkqhkiG9w0BAQEFAASCAmEwggJdAgEAAoGBALYxM/kIfwnt7ntODj4svkjKJT2yf+Rz8ZzIh+7QYuqRUnkb" +
        "sj2JX/Fgh1kevLSJbrge0v87tkTsF7xQGFB9r69WC7TFB66bGOjPyO54csOEcg3/kbmLdo8GHFdoRWt35eEjVXqWY/mwItYX" +
        "bA3AQkjncL2ePrGVacurPAnT5ciFAgMBAAECgYB7bno3jXoD0B5xi0A6/zUrO0hftD7RF3vpLDJrqOJa6Hlnc0weRKOrdCo+" +
        "RoSyCynns3pfUKT7rLen7NuMLJqImj7IlKOgxYYMWklX0M9CIdqbP+waSzvX5XMj+OuP08GSwMn9mvUT6Yr7OMHFyixedO7l" +
        "72Hg2pLjNJ5VpXGoAQJBAORFc82GiY6PJDuzKzYaToqM2RsD0uuTw4HFF662yWSmLtXzvPWmJSGxtqZFZSSefLBKopwKlmPR" +
        "gyNvp27mp6UCQQDMUtR1W8BZWE9S7A12tDsgqPuLHpX0K0mGrP070e1Dw/Ldf6PEy/OPpcV5eJZF7M/ORfZNWBVPXupMMc16" +
        "Q8dhAkEAnS5xsfjM6VwJQA58V7G/mUmpCSAV8V77BXV4fDai8Go539sIp0GzWcMsGMu5/IAhLacG11m2+p6+pPzyFrw+fQJB" +
        "AJPeWf248gJ246lqRfAjTSs8wBaVgwZbEXIS3Y2eRmylca0VQ6sXwuOxn7FiMLbYRCfPAApHddykH0IXRNJ4HOECQES2EHVq" +
        "kVuMeEbolW+ANfJFH87kugyKsxAxsVawIYNHolhRb4sXWlIIGdAhS/axszEFYYN96+YtD10qQL3YNpg="

    private val random = SecureRandom()

    val reqPublic: PublicKey by lazy {
        KeyFactory.getInstance("RSA").generatePublic(X509EncodedKeySpec(b64d(REQ_PUBLIC_B64)))
    }

    val respPrivate: PrivateKey by lazy {
        KeyFactory.getInstance("RSA").generatePrivate(PKCS8EncodedKeySpec(b64d(RESP_PRIVATE_B64)))
    }

    fun b64d(value: String): ByteArray = Base64.decode(value, Base64.NO_WRAP)

    fun b64e(value: ByteArray): String = Base64.encodeToString(value, Base64.NO_WRAP)

    fun ByteArray.toHex(): String {
        val sb = StringBuilder(size * 2)
        for (b in this) {
            val v = b.toInt() and 0xFF
            sb.append(HEX[v ushr 4]).append(HEX[v and 0x0F])
        }
        return sb.toString()
    }

    private val HEX = "0123456789abcdef".toCharArray()

    fun randomStr(n: Int = 16): String {
        val sb = StringBuilder(n)
        repeat(n) { sb.append(RANDOM_CHARS[random.nextInt(RANDOM_CHARS.length)]) }
        return sb.toString()
    }

    fun shortUuid(): String = java.util.UUID.randomUUID().toString().replace("-", "").take(16)

    fun fullUuid(): String = java.util.UUID.randomUUID().toString().replace("-", "")

    // ---------- AES ----------

    fun aesEcbEncrypt(key: ByteArray, plain: ByteArray): ByteArray {
        val cipher = Cipher.getInstance("AES/ECB/PKCS5Padding")
        cipher.init(Cipher.ENCRYPT_MODE, SecretKeySpec(key, "AES"))
        return cipher.doFinal(plain)
    }

    fun aesEcbDecrypt(key: ByteArray, encrypted: ByteArray): ByteArray {
        val cipher = Cipher.getInstance("AES/ECB/PKCS5Padding")
        cipher.init(Cipher.DECRYPT_MODE, SecretKeySpec(key, "AES"))
        return cipher.doFinal(encrypted)
    }

    fun gcmEncrypt(key: ByteArray, plain: ByteArray): ByteArray {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, SecretKeySpec(key, "AES"), GCMParameterSpec(128, GCM_IV))
        return cipher.doFinal(plain)
    }

    fun gcmDecrypt(key: ByteArray, encrypted: ByteArray): ByteArray {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, SecretKeySpec(key, "AES"), GCMParameterSpec(128, GCM_IV))
        return cipher.doFinal(encrypted)
    }

    // ---------- RSA ----------

    fun rsaEncrypt(key: PublicKey, data: ByteArray): ByteArray {
        val cipher = Cipher.getInstance("RSA/ECB/PKCS1Padding")
        cipher.init(Cipher.ENCRYPT_MODE, key)
        return cipher.doFinal(data)
    }

    fun rsaDecrypt(key: PrivateKey, data: ByteArray): ByteArray {
        val cipher = Cipher.getInstance("RSA/ECB/PKCS1Padding")
        cipher.init(Cipher.DECRYPT_MODE, key)
        return cipher.doFinal(data)
    }

    /** 书香要求小写 hex，Base64 会 4007，明文会 4005。 */
    fun rsaHex(data: ByteArray): String = rsaEncrypt(reqPublic, data).toHex()

    fun rsaEncryptHex(key: PublicKey, data: ByteArray): String =
        rsaEncrypt(key, data).toHex()

    /** passport 每次请求重新取公钥，轮换后缓存会出现 4005 假失败。 */
    fun buildPassportKey(modulusHex: String, exponentHex: String): PublicKey {
        val spec = RSAPublicKeySpec(
            BigInteger(modulusHex, 16),
            BigInteger(exponentHex, 16)
        )
        return KeyFactory.getInstance("RSA").generatePublic(spec)
    }

    // ---------- 信封 ----------

    fun encryptBody(json: String): String {
        val key = randomStr(16).toByteArray(Charsets.UTF_8)
        val aesKey = b64e(rsaEncrypt(reqPublic, key))
        val payload = b64e(aesEcbEncrypt(key, json.toByteArray(Charsets.UTF_8)))
        return "{\"aesKey\":\"$aesKey\",\"encrypt\":\"$payload\"}"
    }

    fun decryptBody(aesKeyB64: String, payloadB64: String): String {
        val key = rsaDecrypt(respPrivate, b64d(aesKeyB64)).toString(Charsets.UTF_8)
        return aesEcbDecrypt(key.toByteArray(Charsets.UTF_8), b64d(payloadB64))
            .toString(Charsets.UTF_8)
    }

    fun decryptLocalToken(oriToken: String): String =
        gcmDecrypt(LOCAL_TOKEN_KEY.toByteArray(Charsets.UTF_8), b64d(oriToken))
            .toString(Charsets.UTF_8)

    fun cltk(seedSource: String, localToken: String): String {
        val seed = seedSource.take(32)
        return b64e(gcmEncrypt(seed.toByteArray(Charsets.UTF_8), localToken.toByteArray(Charsets.UTF_8)))
    }

    fun msisdnEnc(msisdn: String): String =
        if (msisdn.isEmpty()) "" else b64e(aesEcbEncrypt(ENCRYPT_KEY.toByteArray(Charsets.UTF_8), msisdn.toByteArray(Charsets.UTF_8)))

    fun tptoken(oaid: String): String =
        b64e(aesEcbEncrypt(ENCRYPT_KEY.toByteArray(Charsets.UTF_8), oaid.toByteArray(Charsets.UTF_8)))

    fun clientHash(uid: String): String {
        val digest = MessageDigest.getInstance("MD5")
        return b64e(digest.digest((CLIENT_VERSION + uid + APP_CLIENT).toByteArray(Charsets.UTF_8)))
    }

    /** 取本机非回环 IPv4，书香网关会看这个头。 */
    fun localIp(): String {
        return try {
            for (nif in NetworkInterface.getNetworkInterfaces()) {
                if (!nif.isUp || nif.isLoopback) continue
                for (addr in nif.inetAddresses) {
                    if (!addr.isLoopbackAddress && addr is Inet4Address) {
                        val value = addr.hostAddress.orEmpty()
                        if (value.isNotEmpty() && value != "0.0.0.0") return value
                    }
                }
            }
            ""
        } catch (_: Exception) {
            ""
        }
    }

    /** 与 Python 的 _encrypt_ip 一致：AES 密文 + 逗号 + RSA 加密的 AES key。 */
    fun encryptIp(): String {
        val ip = localIp()
        if (ip.isEmpty()) return ""
        val key = randomStr(16)
        val payload = "\"" + ip + "\""
        val aes = b64e(aesEcbEncrypt(key.toByteArray(Charsets.UTF_8), payload.toByteArray(Charsets.UTF_8)))
        val wrapped = b64e(rsaEncrypt(reqPublic, key.toByteArray(Charsets.UTF_8)))
        return aes + "," + wrapped
    }

    // ---------- 请求头 ----------

    fun headers(
        account: Account? = null,
        login: Boolean = false,
        action: String = "",
        contentType: String = "application/json; charset=UTF-8"
    ): LinkedHashMap<String, String> {
        val userId = account?.userId.orEmpty()
        val uid = if (login || userId.isEmpty()) "00001" else userId
        val tp = account?.tptoken?.takeIf { it.isNotEmpty() }
            ?: tptoken(account?.oaid?.takeIf { it.isNotEmpty() } ?: fullUuid())

        val h = LinkedHashMap<String, String>()
        h["x-cmread-msisdn"] = if (login) "" else msisdnEnc(account?.msisdn.orEmpty())
        h["tokenId"] = ""
        h["magazineVersion"] = "3.0"
        h["feeType"] = "4"
        h["x-cmread-login-type"] = if (login) "4" else "3"
        h["CpID"] = "1"
        h["ClientHash"] = clientHash(uid)
        h["Client-Agent"] = CLIENT_AGENT
        h["User-Agent"] = CLIENT_AGENT
        h["X-Channel-Code"] = CHANNEL
        h["APIVersion"] = "1.0.0"
        h["encoding-type"] = "gzip"
        h["Accept-Encoding"] = "gzip"
        h["miguVersionFlag"] = "1"
        h["terminalUniqueId"] = "-1"
        h["IP"] = encryptIp()
        h["x-tokenid"] = "-1"
        h["x-tptoken"] = tp
        h["brand"] = BRAND
        h["model"] = MODEL
        h["osVersion"] = OS_VER
        h["appVersion"] = APP_VER
        h["x-api-version"] = "1"
        h["x-user-id"] = uid
        h["Dev-Resolution"] = RESOLUTION
        h["x-request-id"] = shortUuid()
        h["Content-Type"] = contentType
        h["zx-client-token"] = tp

        if (login) {
            h["cltk"] = ""
        } else if (account != null && account.localToken.isNotEmpty() &&
            account.userId.isNotEmpty() && account.random.isNotEmpty()
        ) {
            val tms = serverTms(account)
            val seed = tms.toString() + account.random + account.userId
            if (seed.length >= 32) {
                h["cltk"] = cltk(seed, account.localToken)
                h["x-timestamp"] = tms.toString()
                h["x-random"] = account.random
            } else if (account.cltkRaw.isNotEmpty()) {
                h["cltk"] = account.cltkRaw
            }
        }
        if (action.isNotEmpty()) h["Action"] = action
        return h
    }

    fun serverTms(account: Account): Long {
        val wall = if (account.loginWall > 0) account.loginWall else System.currentTimeMillis()
        return account.serverTs + (System.currentTimeMillis() - wall)
    }
}