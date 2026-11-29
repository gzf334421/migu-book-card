package com.gzf.migubook

import android.content.Context
import org.json.JSONObject
import java.security.MessageDigest

class MiguStore(context: Context) {

    private val prefs = context.applicationContext
        .getSharedPreferences("migu_book", Context.MODE_PRIVATE)
    private val lock = Any()

    private fun emptyRoot(): JSONObject = JSONObject().apply {
        put("accounts", JSONObject())
        put("settings", JSONObject().apply {
            put("auto_enabled", false)
            put("interval_minutes", 360)
            put("last_run", 0L)
            put("last_result", "")
        })
    }

    private fun readRoot(): JSONObject {
        val raw = prefs.getString("data", null) ?: return emptyRoot()
        return try {
            val root = JSONObject(raw)
            if (!root.has("accounts") || root.optJSONObject("accounts") == null) {
                root.put("accounts", JSONObject())
            }
            if (!root.has("settings") || root.optJSONObject("settings") == null) {
                root.put("settings", emptyRoot().optJSONObject("settings"))
            }
            root
        } catch (_: Exception) {
            emptyRoot()
        }
    }

    private fun writeRoot(root: JSONObject) {
        prefs.edit().putString("data", root.toString()).commit()
    }

    fun accounts(): List<Account> = synchronized(lock) {
        val nodes = readRoot().optJSONObject("accounts") ?: JSONObject()
        val list = ArrayList<Account>()
        for (key in nodes.keys()) {
            val node = nodes.optJSONObject(key) ?: continue
            list.add(Account.from(node))
        }
        list.sortBy { it.createdAt }
        list
    }

    fun get(id: String): Account? = synchronized(lock) {
        val nodes = readRoot().optJSONObject("accounts") ?: return null
        nodes.optJSONObject(id)?.let { Account.from(it) }
    }

    fun find(phone: String): Account? = synchronized(lock) {
        accounts().firstOrNull { it.phone == phone }
    }

    fun upsert(phone: String, session: Account): Account = synchronized(lock) {
        val root = readRoot()
        val nodes = root.optJSONObject("accounts") ?: JSONObject().also { root.put("accounts", it) }
        var existing: Account? = null
        for (key in nodes.keys()) {
            val node = nodes.optJSONObject(key) ?: continue
            if (node.optString("phone") == phone) {
                existing = Account.from(node)
                break
            }
        }
        val now = System.currentTimeMillis() / 1000
        val accountId = existing?.id ?: ("mb_" + sha256Hex(phone).take(16))
        val account = session.copy(
            id = accountId,
            phone = phone,
            createdAt = existing?.createdAt ?: now,
            updatedAt = now,
            lastCheck = 0L,
            lastRenew = 0L,
            nextExpiry = "",
            eligibleCount = 0,
            cards = mutableListOf()
        )
        nodes.put(accountId, account.toJson())
        writeRoot(root)
        account
    }

    fun update(account: Account): Account = synchronized(lock) {
        val root = readRoot()
        val nodes = root.optJSONObject("accounts") ?: JSONObject().also { root.put("accounts", it) }
        val now = System.currentTimeMillis() / 1000
        account.updatedAt = now
        nodes.put(account.id, account.toJson())
        writeRoot(root)
        account
    }

    fun delete(id: String) = synchronized(lock) {
        val root = readRoot()
        val nodes = root.optJSONObject("accounts") ?: return
        nodes.remove(id)
        writeRoot(root)
    }

    fun settings(): Settings = synchronized(lock) {
        val node = readRoot().optJSONObject("settings") ?: JSONObject()
        Settings(
            autoEnabled = node.optBoolean("auto_enabled", false),
            intervalMinutes = node.intOf("interval_minutes", 360),
            lastRun = node.longOf("last_run"),
            lastResult = node.optString("last_result")
        )
    }

    fun saveSettings(settings: Settings) = synchronized(lock) {
        val root = readRoot()
        val node = JSONObject().apply {
            put("auto_enabled", settings.autoEnabled)
            put("interval_minutes", settings.intervalMinutes)
            put("last_run", settings.lastRun)
            put("last_result", settings.lastResult.take(260))
        }
        root.put("settings", node)
        writeRoot(root)
    }

    private fun sha256Hex(value: String): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(value.toByteArray(Charsets.UTF_8))
        val sb = StringBuilder(digest.size * 2)
        for (b in digest) {
            val v = b.toInt() and 0xFF
            sb.append("0123456789abcdef"[v ushr 4]).append("0123456789abcdef"[v and 0x0F])
        }
        return sb.toString()
    }
}