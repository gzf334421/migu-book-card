package com.gzf.migubook

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.os.Build

object AutoRenewJob {

    private const val JOB_ID = 7101
    private const val MIN_INTERVAL_MS = 15 * 60 * 1000L

    fun schedule(context: Context, minutes: Int) {
        val scheduler = context.getSystemService(Context.JOB_SCHEDULER_SERVICE) as JobScheduler
        val interval = (minutes * 60_000L).coerceAtLeast(MIN_INTERVAL_MS)
        val component = ComponentName(context, RenewJobService::class.java)
        val info = JobInfo.Builder(JOB_ID, component)
            .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
            .setPeriodic(interval)
            .setPersisted(true)
            .build()
        scheduler.schedule(info)
    }

    fun cancel(context: Context) {
        val scheduler = context.getSystemService(Context.JOB_SCHEDULER_SERVICE) as JobScheduler
        scheduler.cancel(JOB_ID)
    }
}

/**
 * 定期检查并按需续期。JobScheduler 周期任务最小 15 分钟，
 * Doze 下会被推迟，书卡是天级粒度，这个精度够用。
 */
class RenewJobService : JobService() {

    override fun onStartJob(params: JobParameters?): Boolean {
        val appContext = applicationContext
        Thread {
            var ok = true
            var message: String
            try {
                val result = MiguService(appContext).checkAll(auto = true)
                val renewed = result.rows.sumOf { it.renewed }
                val failed = result.rows.sumOf { it.failed }
                message = if (renewed > 0 || failed > 0) {
                    "自动续期：成功 $renewed 张，失败 $failed 张"
                } else {
                    "自动检查完成，暂无可续期书卡"
                }
            } catch (exc: Exception) {
                ok = false
                message = "自动续期失败：" + (exc.message ?: "未知错误")
            }
            Notifier.show(appContext, message)
            jobFinished(params, !ok)
        }.start()
        return true
    }

    override fun onStopJob(params: JobParameters?): Boolean = true
}

object Notifier {

    private const val CHANNEL_ID = "migu_book_auto"
    private const val NOTIFICATION_ID = 7102

    fun show(context: Context, message: String) {
        val manager = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(
                CHANNEL_ID, "自动续期", NotificationManager.IMPORTANCE_DEFAULT
            )
            channel.description = "书香书卡自动续期结果"
            manager.createNotificationChannel(channel)
        }
        val intent = Intent(context, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP
        }
        val pending = PendingIntent.getActivity(
            context, 0, intent, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )
        val notification = Notification.Builder(context, CHANNEL_ID)
            .setSmallIcon(android.R.drawable.stat_notify_sync)
            .setContentTitle("咪咕书香")
            .setContentText(message)
            .setStyle(Notification.BigTextStyle().bigText(message))
            .setContentIntent(pending)
            .setAutoCancel(true)
            .build()
        try {
            manager.notify(NOTIFICATION_ID, notification)
        } catch (_: SecurityException) {
            // 用户没给通知权限时静默跳过
        }
    }
}