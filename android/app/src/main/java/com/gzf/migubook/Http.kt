package com.gzf.migubook

import java.net.HttpURLConnection
import java.net.URL
import java.util.zip.GZIPInputStream
import java.io.ByteArrayInputStream

class HttpResult(
    val status: Int,
    val headers: Map<String, List<String>>,
    val body: ByteArray
) {
    fun header(name: String): String {
        for ((key, values) in headers) {
            if (key.equals(name, ignoreCase = true)) return values.firstOrNull().orEmpty()
        }
        return ""
    }

    /** 书香部分接口省略 Content-Encoding，直接返回 gzip 字节，按魔数判断。 */
    fun text(): String {
        var raw = body
        if (raw.size >= 2 && raw[0] == 0x1f.toByte() && raw[1] == 0x8b.toByte()) {
            raw = try {
                GZIPInputStream(ByteArrayInputStream(raw)).use { it.readBytes() }
            } catch (_: Exception) {
                raw
            }
        }
        return String(raw, Charsets.UTF_8)
    }
}

/**
 * HttpURLConnection 默认不带 cookie，而 passport 的发码和验码是同一条会话，
 * Python 版靠 requests.Session 自动维持，这里要手动补上。
 */
object CookieJar {

    private val store = HashMap<String, LinkedHashMap<String, String>>()

    @Synchronized
    fun headerFor(host: String): String {
        val items = store[host] ?: return ""
        if (items.isEmpty()) return ""
        return items.entries.joinToString("; ") { "${it.key}=${it.value}" }
    }

    @Synchronized
    fun save(host: String, raw: String) {
        val head = raw.substringBefore(';')
        val index = head.indexOf('=')
        if (index <= 0) return
        val name = head.substring(0, index).trim()
        val value = head.substring(index + 1).trim()
        if (name.isEmpty()) return
        val lower = raw.lowercase()
        val expired = lower.contains("max-age=0") ||
                Regex("max-age=-\\d").containsMatchIn(lower)
        val items = store.getOrPut(host) { LinkedHashMap() }
        if (expired || value.isEmpty()) {
            items.remove(name)
        } else {
            items[name] = value
        }
    }

    @Synchronized
    fun clear() {
        store.clear()
    }
}

/** 登录链路诊断，只在界面日志区输出，便于真机定位。 */
object Diag {

    var sink: ((String) -> Unit)? = null

    fun log(message: String) {
        sink?.invoke("[diag] $message")
    }

    fun mask(value: String, keep: Int = 6): String {
        if (value.isEmpty()) return "<empty>"
        if (value.length <= keep * 2) return value.take(keep) + "…(len=" + value.length + ")"
        return value.take(keep) + "…" + value.takeLast(4) + "(len=" + value.length + ")"
    }

    fun brief(body: String, limit: Int = 200): String {
        val flat = body.replace(Regex("\\s+"), " ").trim()
        return if (flat.length <= limit) flat else flat.take(limit) + "…"
    }
}

object Http {

    fun request(
        method: String,
        url: String,
        body: ByteArray? = null,
        headers: Map<String, String> = emptyMap(),
        timeoutMs: Int = 25000,
        followRedirects: Boolean = true
    ): HttpResult {
        var connection: HttpURLConnection? = null
        val host = try {
            URL(url).host
        } catch (_: Exception) {
            ""
        }
        try {
            connection = (URL(url).openConnection() as HttpURLConnection).apply {
                requestMethod = method
                connectTimeout = timeoutMs
                readTimeout = timeoutMs
                instanceFollowRedirects = followRedirects
                useCaches = false
            }
            var hasCookie = false
            for ((key, value) in headers) {
                if (key.equals("Cookie", ignoreCase = true)) hasCookie = true
                try {
                    connection.setRequestProperty(key, value)
                } catch (_: Exception) {
                    // 个别头名被系统拒绝时忽略，不影响主流程
                }
            }
            if (!hasCookie && host.isNotEmpty()) {
                val cookie = CookieJar.headerFor(host)
                if (cookie.isNotEmpty()) {
                    try {
                        connection.setRequestProperty("Cookie", cookie)
                    } catch (_: Exception) {
                    }
                }
            }
            // 默认 Accept 是 text/html, image/gif...，书香网关按 requests 的 */* 更稳
            if (headers.keys.none { it.equals("Accept", ignoreCase = true) }) {
                try {
                    connection.setRequestProperty("Accept", "*/*")
                } catch (_: Exception) {
                }
            }
            if (body != null) {
                connection.doOutput = true
                connection.setFixedLengthStreamingMode(body.size)
                connection.outputStream.use { it.write(body) }
            }
            val status = connection.responseCode
            val stream = if (status >= 400) connection.errorStream else connection.inputStream
            val bytes = try {
                stream?.use { it.readBytes() } ?: ByteArray(0)
            } catch (_: Exception) {
                ByteArray(0)
            }
            val fields = connection.headerFields ?: emptyMap()
            if (host.isNotEmpty()) {
                for ((name, values) in fields) {
                    if (name != null && name.equals("Set-Cookie", ignoreCase = true)) {
                        values?.forEach { CookieJar.save(host, it) }
                    }
                }
            }
            return HttpResult(status, fields, bytes)
        } finally {
            connection?.disconnect()
        }
    }
}