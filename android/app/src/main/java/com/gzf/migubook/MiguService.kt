package com.gzf.migubook

import android.content.Context

data class LoginResult(val account: Account, val warning: String)

data class RenewRow(val id: String, val ok: Boolean, val message: String)

data class RenewResult(
    val account: Account,
    val results: List<RenewRow>,
    val renewed: Int,
    val failed: Int,
    val message: String
)

data class AllRow(
    val id: String,
    val phone: String,
    val ok: Boolean,
    val renewed: Int,
    val failed: Int,
    val message: String
)

data class AllResult(
    val rows: List<AllRow>,
    val renewed: Int,
    val failed: Int,
    val message: String
)

data class CheckRow(
    val id: String,
    val phone: String,
    val ok: Boolean,
    val cards: Int,
    val eligible: Int,
    val renewed: Int,
    val failed: Int,
    val message: String
)

data class CheckResult(val rows: List<CheckRow>, val at: Long, val message: String)

/**
 * 业务层，对照 migu_book.py 的 MiguBookService。
 * 所有方法阻塞，调用方负责放在工作线程。
 */
class MiguService(context: Context) {

    private val store = MiguStore(context.applicationContext)
    private val client = MiguClient()
    private val lock = Any()

    fun store(): MiguStore = store

    fun sendCode(phone: String): String = synchronized(lock) {
        client.sendSms(phone)
    }

    fun login(phone: String, code: String): LoginResult = synchronized(lock) {
        val session = client.loginWithCode(phone, code)
        var account = store.upsert(phone, session)
        var warning = ""
        try {
            client.verify(account)
            account.verified = true
            account.status = "active"
            account.lastError = ""
        } catch (exc: MiguException) {
            warning = exc.message.orEmpty()
            account.lastError = warning
        }
        account = store.update(account)
        LoginResult(account, warning)
    }

    fun logout(accountId: String) = synchronized(lock) {
        store.delete(accountId)
    }

    fun refreshCards(accountId: String): Account = synchronized(lock) {
        val account = store.get(accountId)
            ?: throw MiguException("书香账号不存在，请刷新列表。", "ACCOUNT_MISSING")
        val cards = try {
            client.cards(account)
        } catch (exc: MiguException) {
            account.status = if (exc.code == "SESSION_EXPIRED") "expired" else "error"
            account.lastError = exc.message.orEmpty()
            val cached = account.cards
            if (cached.isNotEmpty()) {
                // 登录态失效时保留上次同步的书卡，补算下发时间，不清空界面
                for (card in cached) {
                    if (card.issued.isEmpty()) card.issued = client.issuedTimeFromEffective(card.effective)
                    card.eligible = client.eligible(card)
                }
                store.update(account)
                return account
            }
            store.update(account)
            throw exc
        }
        for (card in cards) card.eligible = client.eligible(card)
        val expires = cards.map { it.expires }.filter { it.isNotEmpty() }.sorted()
        account.cards = cards.toMutableList()
        account.lastCheck = System.currentTimeMillis() / 1000
        account.status = "active"
        account.lastError = ""
        account.nextExpiry = expires.firstOrNull().orEmpty()
        account.eligibleCount = cards.count { it.eligible }
        store.update(account)
        account
    }

    fun renewAccount(
        accountId: String,
        cardIds: List<String>? = null,
        refresh: Boolean = true
    ): RenewResult = synchronized(lock) {
        val account = if (refresh) {
            refreshCards(accountId)
        } else {
            store.get(accountId) ?: throw MiguException("书香账号不存在，请刷新列表。", "ACCOUNT_MISSING")
        }
        val wanted = cardIds?.toSet()
        val targets = account.cards.filter { client.eligible(it) && (wanted == null || it.id in wanted) }
        val results = ArrayList<RenewRow>()
        for (card in targets) {
            try {
                val payload = client.renew(account, card)
                results.add(RenewRow(card.id, true, payload.optString("msg").ifEmpty { "续期成功" }))
            } catch (exc: MiguException) {
                results.add(RenewRow(card.id, false, exc.message.orEmpty()))
            }
            try {
                Thread.sleep(800)
            } catch (_: InterruptedException) {
            }
        }
        val refreshed = if (targets.isNotEmpty()) refreshCards(accountId) else account
        if (targets.isNotEmpty()) {
            refreshed.lastRenew = System.currentTimeMillis() / 1000
            store.update(refreshed)
        }
        val okCount = results.count { it.ok }
        RenewResult(
            account = refreshed,
            results = results,
            renewed = okCount,
            failed = results.size - okCount,
            message = if (targets.isNotEmpty()) "已续期 $okCount 张书卡" else "当前没有可续期的书卡。"
        )
    }

    fun renewAll(): AllResult = synchronized(lock) {
        val rows = ArrayList<AllRow>()
        for (account in store.accounts()) {
            try {
                val result = renewAccount(account.id)
                rows.add(
                    AllRow(account.id, account.phone, true, result.renewed, result.failed, result.message)
                )
            } catch (exc: MiguException) {
                rows.add(AllRow(account.id, account.phone, false, 0, 0, exc.message.orEmpty()))
            }
        }
        AllResult(
            rows = rows,
            renewed = rows.sumOf { it.renewed },
            failed = rows.sumOf { it.failed },
            message = if (rows.isEmpty()) "还没有书香账号。" else "全部账号续期完成"
        )
    }

    fun checkAll(auto: Boolean = false): CheckResult = synchronized(lock) {
        val rows = ArrayList<CheckRow>()
        val autoEnabled = store.settings().autoEnabled
        for (account in store.accounts()) {
            try {
                val updated = refreshCards(account.id)
                var renewed = 0
                var failed = 0
                var message = ""
                if (auto && autoEnabled && updated.eligibleCount > 0) {
                    val result = renewAccount(account.id, refresh = false)
                    renewed = result.renewed
                    failed = result.failed
                    message = result.message
                }
                rows.add(
                    CheckRow(
                        account.id, account.phone, true,
                        updated.cards.size, updated.eligibleCount,
                        renewed, failed, message
                    )
                )
            } catch (exc: MiguException) {
                rows.add(CheckRow(account.id, account.phone, false, 0, 0, 0, 0, exc.message.orEmpty()))
            }
        }
        val message = if (auto) "自动检查完成" else "检查完成"
        val settings = store.settings()
        settings.lastRun = System.currentTimeMillis() / 1000
        settings.lastResult = message
        store.saveSettings(settings)
        CheckResult(rows, System.currentTimeMillis() / 1000, message)
    }
}