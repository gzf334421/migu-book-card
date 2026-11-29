package com.gzf.migubook

import org.json.JSONArray
import org.json.JSONObject

internal fun JSONObject.intOf(key: String, fallback: Int = 0): Int {
    return when (val value = opt(key)) {
        is Number -> value.toInt()
        is String -> value.toIntOrNull() ?: fallback
        else -> fallback
    }
}

internal fun JSONObject.longOf(key: String, fallback: Long = 0L): Long {
    return when (val value = opt(key)) {
        is Number -> value.toLong()
        is String -> value.toLongOrNull() ?: fallback
        else -> fallback
    }
}

data class Card(
    var id: String = "",
    var name: String = "",
    var issued: String = "",
    var effective: String = "",
    var expires: String = "",
    var remainingDays: Int = 0,
    var points: Int = 0,
    var delayButton: String = "",
    var isDelay: String = "",
    var visible: String = "",
    var delayCopy: String = "",
    var eligible: Boolean = false
) {
    fun toJson(): JSONObject = JSONObject().apply {
        put("id", id)
        put("name", name)
        put("issued", issued)
        put("effective", effective)
        put("expires", expires)
        put("remaining_days", remainingDays)
        put("points", points)
        put("delay_button", delayButton)
        put("is_delay", isDelay)
        put("visible", visible)
        put("delay_copy", delayCopy)
        put("eligible", eligible)
    }

    companion object {
        fun from(o: JSONObject): Card = Card(
            id = o.optString("id"),
            name = o.optString("name", "兑书卡"),
            issued = o.optString("issued"),
            effective = o.optString("effective"),
            expires = o.optString("expires"),
            remainingDays = o.intOf("remaining_days"),
            points = o.intOf("points"),
            delayButton = o.optString("delay_button"),
            isDelay = o.optString("is_delay"),
            visible = o.optString("visible"),
            delayCopy = o.optString("delay_copy"),
            eligible = o.optBoolean("eligible", false)
        )
    }
}

data class Account(
    var id: String = "",
    var phone: String = "",
    var userId: String = "",
    var msisdn: String = "",
    var random: String = "",
    var serverTs: Long = 0L,
    var loginWall: Long = 0L,
    var oriToken: String = "",
    var localToken: String = "",
    var cltkRaw: String = "",
    var identityId: String = "",
    var passId: String = "",
    var nick: String = "",
    var oaid: String = "",
    var tptoken: String = "",
    var loginAt: Long = 0L,
    var status: String = "active",
    var verified: Boolean = false,
    var lastError: String = "",
    var lastCheck: Long = 0L,
    var lastRenew: Long = 0L,
    var createdAt: Long = 0L,
    var updatedAt: Long = 0L,
    var nextExpiry: String = "",
    var eligibleCount: Int = 0,
    var cards: MutableList<Card> = mutableListOf()
) {
    val maskedPhone: String
        get() = if (phone.length == 11) phone.take(3) + "****" + phone.takeLast(4) else phone

    fun toJson(): JSONObject = JSONObject().apply {
        put("id", id)
        put("phone", phone)
        put("user_id", userId)
        put("msisdn", msisdn)
        put("random", random)
        put("server_ts", serverTs)
        put("login_wall", loginWall)
        put("ori_token", oriToken)
        put("local_token", localToken)
        put("cltk_raw", cltkRaw)
        put("identity_id", identityId)
        put("pass_id", passId)
        put("nick", nick)
        put("oaid", oaid)
        put("tptoken", tptoken)
        put("login_at", loginAt)
        put("status", status)
        put("verified", verified)
        put("last_error", lastError)
        put("last_check", lastCheck)
        put("last_renew", lastRenew)
        put("created_at", createdAt)
        put("updated_at", updatedAt)
        put("next_expiry", nextExpiry)
        put("eligible_count", eligibleCount)
        val arr = JSONArray()
        cards.forEach { arr.put(it.toJson()) }
        put("cards", arr)
    }

    companion object {
        fun from(o: JSONObject): Account {
            val account = Account(
                id = o.optString("id"),
                phone = o.optString("phone"),
                userId = o.optString("user_id"),
                msisdn = o.optString("msisdn"),
                random = o.optString("random"),
                serverTs = o.longOf("server_ts"),
                loginWall = o.longOf("login_wall"),
                oriToken = o.optString("ori_token"),
                localToken = o.optString("local_token"),
                cltkRaw = o.optString("cltk_raw"),
                identityId = o.optString("identity_id"),
                passId = o.optString("pass_id"),
                nick = o.optString("nick"),
                oaid = o.optString("oaid"),
                tptoken = o.optString("tptoken"),
                loginAt = o.longOf("login_at"),
                status = o.optString("status", "active"),
                verified = o.optBoolean("verified", false),
                lastError = o.optString("last_error"),
                lastCheck = o.longOf("last_check"),
                lastRenew = o.longOf("last_renew"),
                createdAt = o.longOf("created_at"),
                updatedAt = o.longOf("updated_at"),
                nextExpiry = o.optString("next_expiry"),
                eligibleCount = o.intOf("eligible_count")
            )
            val arr = o.optJSONArray("cards")
            if (arr != null) {
                for (i in 0 until arr.length()) {
                    val node = arr.optJSONObject(i)
                    if (node != null) account.cards.add(Card.from(node))
                }
            }
            return account
        }
    }
}

data class Settings(
    var autoEnabled: Boolean = false,
    var intervalMinutes: Int = 360,
    var lastRun: Long = 0L,
    var lastResult: String = ""
)

class MiguException(
    message: String,
    val code: String = "MIGU_BOOK_ERROR"
) : Exception(message)