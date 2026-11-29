package com.gzf.migubook

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.LayoutInflater
import android.view.View
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.Spinner
import android.widget.Switch
import android.widget.TextView
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.Executors

class MainActivity : Activity() {

    private val executor = Executors.newSingleThreadExecutor()
    private val main = Handler(Looper.getMainLooper())
    private lateinit var service: MiguService

    private lateinit var phoneInput: EditText
    private lateinit var codeInput: EditText
    private lateinit var sendCodeBtn: Button
    private lateinit var loginBtn: Button
    private lateinit var loginHint: TextView
    private lateinit var accountList: LinearLayout
    private lateinit var emptyAccounts: TextView
    private lateinit var accountHeader: LinearLayout
    private lateinit var accountBody: LinearLayout
    private lateinit var accountArrow: TextView
    private lateinit var accountTitle: TextView
    private lateinit var cardList: LinearLayout
    private lateinit var emptyCards: TextView
    private lateinit var cardHeader: LinearLayout
    private lateinit var cardBody: LinearLayout
    private lateinit var cardArrow: TextView
    private lateinit var cardTitle: TextView
    private lateinit var autoSwitch: Switch
    private lateinit var intervalSpinner: Spinner
    private lateinit var autoHint: TextView
    private lateinit var checkAllBtn: Button
    private lateinit var renewAllBtn: Button
    private lateinit var logText: TextView

    private var accounts: List<Account> = emptyList()
    private var selectedId: String? = null
    private var suppressSwitchCallback = false
    private var accountExpanded = false
    private var cardExpanded = false
    private var smsSending = false

    private val intervalMinutes = intArrayOf(60, 180, 360, 720, 1440)
    private val intervalLabels = arrayOf("1 小时", "3 小时", "6 小时", "12 小时", "24 小时")

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        service = MiguService(this)
        bindViews()
        Diag.sink = { message -> main.post { log(message) } }
        setupSpinner()
        setupFold()
        setupListeners()
        requestNotificationPermission()
        reload()
    }

    private fun bindViews() {
        phoneInput = findViewById(R.id.phoneInput)
        codeInput = findViewById(R.id.codeInput)
        sendCodeBtn = findViewById(R.id.sendCodeBtn)
        loginBtn = findViewById(R.id.loginBtn)
        loginHint = findViewById(R.id.loginHint)
        accountList = findViewById(R.id.accountList)
        emptyAccounts = findViewById(R.id.emptyAccounts)
        accountHeader = findViewById(R.id.accountHeader)
        accountBody = findViewById(R.id.accountBody)
        accountArrow = findViewById(R.id.accountArrow)
        accountTitle = findViewById(R.id.accountTitle)
        cardList = findViewById(R.id.cardList)
        emptyCards = findViewById(R.id.emptyCards)
        cardHeader = findViewById(R.id.cardHeader)
        cardBody = findViewById(R.id.cardBody)
        cardArrow = findViewById(R.id.cardArrow)
        cardTitle = findViewById(R.id.cardTitle)
        autoSwitch = findViewById(R.id.autoSwitch)
        intervalSpinner = findViewById(R.id.intervalSpinner)
        autoHint = findViewById(R.id.autoHint)
        checkAllBtn = findViewById(R.id.checkAllBtn)
        renewAllBtn = findViewById(R.id.renewAllBtn)
        logText = findViewById(R.id.logText)
        findViewById<TextView>(R.id.subtitleText).text =
            "兑书卡管理 · v" + BuildConfig.VERSION_NAME
    }

    private fun setupSpinner() {
        val adapter = ArrayAdapter(this, android.R.layout.simple_spinner_dropdown_item, intervalLabels)
        intervalSpinner.adapter = adapter
    }

    private fun setupFold() {
        accountHeader.setOnClickListener {
            accountExpanded = !accountExpanded
            applyFold()
        }
        cardHeader.setOnClickListener {
            cardExpanded = !cardExpanded
            applyFold()
        }
        applyFold()
    }

    private fun applyFold() {
        accountBody.visibility = if (accountExpanded) View.VISIBLE else View.GONE
        accountArrow.text = if (accountExpanded) "▼" else "▶"
        cardBody.visibility = if (cardExpanded) View.VISIBLE else View.GONE
        cardArrow.text = if (cardExpanded) "▼" else "▶"
    }

    private fun setupListeners() {
        sendCodeBtn.setOnClickListener {
            val phone = phoneInput.text.toString().trim()
            if (!phone.matches(Regex("1\\d{10}"))) {
                toastLog("请输入 11 位手机号")
                return@setOnClickListener
            }
            if (smsSending) return@setOnClickListener
            smsSending = true
            setBusy(true)
            log("正在发送验证码…")
            executor.execute {
                try {
                    val message = service.sendCode(phone)
                    main.post {
                        smsSending = false
                        setBusy(false)
                        log(message)
                        toastLog("验证码已发送，建议 60 秒后再获取")
                    }
                } catch (exc: Exception) {
                    main.post {
                        smsSending = false
                        setBusy(false)
                        log("发送失败：" + (exc.message ?: "未知错误"))
                    }
                }
            }
        }

        loginBtn.setOnClickListener {
            val phone = phoneInput.text.toString().trim()
            val code = codeInput.text.toString().trim()
            if (!phone.matches(Regex("1\\d{10}"))) {
                toastLog("请输入 11 位手机号")
                return@setOnClickListener
            }
            if (!code.matches(Regex("\\d{4,8}"))) {
                toastLog("请输入短信验证码")
                return@setOnClickListener
            }
            setBusy(true)
            log("正在登录…")
            executor.execute {
                try {
                    val result = service.login(phone, code)
                    var account = result.account
                    var cardError = ""
                    try {
                        account = service.refreshCards(account.id)
                    } catch (exc: MiguException) {
                        cardError = exc.message.orEmpty()
                    }
                    val finalAccount = account
                    main.post {
                        setBusy(false)
                        selectedId = finalAccount.id
                        codeInput.setText("")
                        if (result.warning.isNotEmpty()) {
                            log("登录成功，但会话校验异常：" + result.warning)
                        } else {
                            log("登录成功：" + finalAccount.maskedPhone)
                        }
                        if (cardError.isNotEmpty()) log("查卡失败：$cardError")
                        accountExpanded = true
                        cardExpanded = true
                        applyFold()
                        reload()
                    }
                } catch (exc: Exception) {
                    main.post {
                        setBusy(false)
                        log("登录失败：" + (exc.message ?: "未知错误"))
                    }
                }
            }
        }

        checkAllBtn.setOnClickListener {
            setBusy(true)
            log("正在检查全部账号…")
            executor.execute {
                try {
                    val result = service.checkAll(auto = false)
                    main.post {
                        setBusy(false)
                        log(result.message)
                        for (row in result.rows) {
                            val name = maskPhone(row.phone)
                            log(
                                if (row.ok) "$name：${row.cards} 张卡，${row.eligible} 张可续期"
                                else "$name：失败 ${row.message}"
                            )
                        }
                        reload()
                    }
                } catch (exc: Exception) {
                    main.post {
                        setBusy(false)
                        log("检查失败：" + (exc.message ?: "未知错误"))
                    }
                }
            }
        }

        renewAllBtn.setOnClickListener {
            setBusy(true)
            log("正在续期全部可续期书卡…")
            executor.execute {
                try {
                    val result = service.renewAll()
                    main.post {
                        setBusy(false)
                        log(result.message + "，成功 ${result.renewed} 张，失败 ${result.failed} 张")
                        for (row in result.rows) {
                            if (!row.ok || row.message.isNotEmpty()) {
                                log(maskPhone(row.phone) + "：" + row.message)
                            }
                        }
                        reload()
                    }
                } catch (exc: Exception) {
                    main.post {
                        setBusy(false)
                        log("续期失败：" + (exc.message ?: "未知错误"))
                    }
                }
            }
        }

        autoSwitch.setOnCheckedChangeListener { _, checked ->
            if (suppressSwitchCallback) return@setOnCheckedChangeListener
            val minutes = intervalMinutes[intervalSpinner.selectedItemPosition.coerceIn(0, intervalMinutes.size - 1)]
            executor.execute {
                val settings = service.store().settings()
                settings.autoEnabled = checked
                settings.intervalMinutes = minutes
                service.store().saveSettings(settings)
                if (checked) {
                    AutoRenewJob.schedule(this, minutes)
                } else {
                    AutoRenewJob.cancel(this)
                }
                main.post { renderAutoHint(checked, minutes) }
            }
            log(if (checked) "已开启自动续期，每 $minutes 分钟检查一次" else "已关闭自动续期")
        }

        intervalSpinner.setOnItemSelectedListener(object : android.widget.AdapterView.OnItemSelectedListener {
            override fun onItemSelected(parent: android.widget.AdapterView<*>?, view: View?, position: Int, id: Long) {
                val minutes = intervalMinutes[position.coerceIn(0, intervalMinutes.size - 1)]
                executor.execute {
                    val settings = service.store().settings()
                    if (settings.intervalMinutes == minutes) return@execute
                    settings.intervalMinutes = minutes
                    service.store().saveSettings(settings)
                    if (settings.autoEnabled) AutoRenewJob.schedule(this@MainActivity, minutes)
                    main.post { renderAutoHint(settings.autoEnabled, minutes) }
                }
            }

            override fun onNothingSelected(parent: android.widget.AdapterView<*>?) = Unit
        })
    }

    private fun requestNotificationPermission() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1001)
        }
    }

    private fun reload() {
        executor.execute {
            val list = service.store().accounts()
            val settings = service.store().settings()
            main.post {
                accounts = list
                if (selectedId == null || list.none { it.id == selectedId }) {
                    selectedId = list.firstOrNull()?.id
                }
                renderAccounts()
                renderCards()
                renderSettings(settings)
            }
        }
    }

    private fun renderAccounts() {
        accountList.removeAllViews()
        accountTitle.text = if (accounts.isEmpty()) "账号" else "账号 · ${accounts.size}"
        emptyAccounts.visibility = if (accounts.isEmpty()) View.VISIBLE else View.GONE
        val inflater = LayoutInflater.from(this)
        for (account in accounts) {
            val view = inflater.inflate(R.layout.item_account, accountList, false)
            view.findViewById<TextView>(R.id.accPhone).text = account.maskedPhone +
                    if (account.nick.isNotEmpty()) "（${account.nick}）" else ""
            val stateText = when (account.status) {
                "expired" -> "登录态失效"
                "error" -> "异常"
                else -> "正常"
            }
            view.findViewById<TextView>(R.id.accMeta).text =
                "$stateText · ${account.cards.size} 张卡 · ${account.eligibleCount} 张可续期 · ${account.nextExpiry}"
            if (account.lastError.isNotEmpty()) {
                view.findViewById<TextView>(R.id.accMeta).text =
                    view.findViewById<TextView>(R.id.accMeta).text.toString() + "\n" + account.lastError
            }
            view.setBackgroundResource(
                if (account.id == selectedId) R.drawable.card_bg_selected else R.drawable.card_bg
            )
            view.setOnClickListener {
                selectedId = account.id
                if (!cardExpanded) {
                    cardExpanded = true
                    applyFold()
                }
                renderAccounts()
                renderCards()
            }
            view.findViewById<Button>(R.id.accRefresh).setOnClickListener {
                selectedId = account.id
                if (!cardExpanded) {
                    cardExpanded = true
                    applyFold()
                }
                refreshOne(account)
            }
            view.findViewById<Button>(R.id.accDelete).setOnClickListener {
                confirmDelete(account)
            }
            accountList.addView(view)
        }
    }

    private fun refreshOne(account: Account) {
        setBusy(true)
        log("正在刷新 " + account.maskedPhone + " …")
        executor.execute {
            try {
                val updated = service.refreshCards(account.id)
                main.post {
                    setBusy(false)
                    log(
                        account.maskedPhone + "：${updated.cards.size} 张卡，" +
                                "${updated.eligibleCount} 张可续期"
                    )
                    renderAccounts()
                    renderCards()
                }
            } catch (exc: Exception) {
                main.post {
                    setBusy(false)
                    log("刷新失败：" + (exc.message ?: "未知错误"))
                    renderAccounts()
                    renderCards()
                }
            }
        }
    }

    private fun confirmDelete(account: Account) {
        AlertDialog.Builder(this)
            .setTitle("删除账号")
            .setMessage("确定移除 " + account.maskedPhone + "？本地保存的登录态会一起删除。")
            .setNegativeButton("取消", null)
            .setPositiveButton("删除") { _, _ ->
                executor.execute {
                    service.logout(account.id)
                    main.post {
                        log("已删除 " + account.maskedPhone)
                        if (selectedId == account.id) selectedId = null
                        reload()
                    }
                }
            }
            .show()
    }

    private fun renderCards() {
        cardList.removeAllViews()
        val account = accounts.firstOrNull { it.id == selectedId }
        cardTitle.text = when {
            account == null -> "书卡"
            account.cards.isEmpty() -> "书卡"
            else -> "书卡 · " + account.cards.size +
                    if (account.eligibleCount > 0) "（${account.eligibleCount} 张可续期）" else ""
        }
        if (account == null) {
            emptyCards.visibility = View.VISIBLE
            emptyCards.text = "选中一个账号后显示书卡。"
            return
        }
        if (account.cards.isEmpty()) {
            emptyCards.visibility = View.VISIBLE
            emptyCards.text = "这个账号还没有同步到书卡，点账号上的刷新试试。"
            return
        }
        emptyCards.visibility = View.GONE
        val inflater = LayoutInflater.from(this)
        for (card in account.cards) {
            val view = inflater.inflate(R.layout.item_card, cardList, false)
            view.findViewById<TextView>(R.id.cardName).text = card.name

            val dates = ArrayList<String>()
            if (card.effective.isNotEmpty()) dates.add("有效期至 " + card.effective)
            if (card.expires.isNotEmpty()) dates.add("预计续期可至 " + card.expires)
            if (card.issued.isNotEmpty()) dates.add("下发 " + card.issued)
            view.findViewById<TextView>(R.id.cardDates).text = dates.joinToString("\n")

            val state = view.findViewById<TextView>(R.id.cardState)
            when {
                card.eligible -> {
                    state.text = "可续期"
                    state.setTextColor(getColor(R.color.ok))
                }
                card.isDelay == "1" -> {
                    state.text = "本周期已续期"
                    state.setTextColor(getColor(R.color.text_weak))
                }
                else -> {
                    state.text = "不可续期"
                    state.setTextColor(getColor(R.color.text_weak))
                }
            }

            val days = ArrayList<String>()
            if (card.remainingDays > 0) days.add("剩余 ${card.remainingDays} 天")
            if (card.points > 0) days.add("权益点 ${card.points}")
            view.findViewById<TextView>(R.id.cardDays).text = days.joinToString(" · ")

            val renewBtn = view.findViewById<Button>(R.id.cardRenew)
            renewBtn.isEnabled = card.eligible
            renewBtn.text = if (card.eligible) "续期" else "已续"
            renewBtn.setOnClickListener {
                renewOne(account, card)
            }
            cardList.addView(view)
        }
    }

    private fun renewOne(account: Account, card: Card) {
        setBusy(true)
        log("正在续期 " + card.name + " …")
        executor.execute {
            try {
                val result = service.renewAccount(account.id, listOf(card.id))
                main.post {
                    setBusy(false)
                    log(result.message)
                    for (row in result.results) {
                        log((if (row.ok) "成功：" else "失败：") + row.message)
                    }
                    renderAccounts()
                    renderCards()
                }
            } catch (exc: Exception) {
                main.post {
                    setBusy(false)
                    log("续期失败：" + (exc.message ?: "未知错误"))
                }
            }
        }
    }

    private fun renderSettings(settings: Settings) {
        suppressSwitchCallback = true
        autoSwitch.isChecked = settings.autoEnabled
        val index = intervalMinutes.indexOf(settings.intervalMinutes).takeIf { it >= 0 } ?: 2
        intervalSpinner.setSelection(index, false)
        suppressSwitchCallback = false
        renderAutoHint(settings.autoEnabled, settings.intervalMinutes)
    }

    private fun renderAutoHint(enabled: Boolean, minutes: Int) {
        val last = service.store().settings().lastRun
        val lastText = if (last > 0) {
            SimpleDateFormat("MM-dd HH:mm", Locale.getDefault()).format(Date(last * 1000))
        } else {
            "尚未运行"
        }
        autoHint.text = if (enabled) {
            "每 $minutes 分钟检查一次，可续期就自动续。上次运行：$lastText"
        } else {
            "关闭时不后台运行。上次运行：$lastText"
        }
    }

    private fun setBusy(busy: Boolean) {
        loginBtn.isEnabled = !busy
        checkAllBtn.isEnabled = !busy
        renewAllBtn.isEnabled = !busy
    }

    private fun log(message: String) {
        val line = "[" + SimpleDateFormat("HH:mm:ss", Locale.getDefault()).format(Date()) + "] " + message
        val current = logText.text?.toString().orEmpty()
        logText.text = if (current.isEmpty() || current == "就绪") line else current + "\n" + line
    }

    private fun toastLog(message: String) {
        android.widget.Toast.makeText(this, message, android.widget.Toast.LENGTH_SHORT).show()
    }

    private fun maskPhone(phone: String): String =
        if (phone.length == 11) phone.take(3) + "****" + phone.takeLast(4) else phone

    override fun onResume() {
        super.onResume()
        reload()
    }
}