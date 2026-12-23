package io.github.marcobm1.huo

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.util.Log
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import androidx.work.Constraints
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import io.github.marcobm1.huo.core.Links
import io.github.marcobm1.huo.core.Notice
import java.util.concurrent.TimeUnit

/** Android's side of the notices: the channels, showing one, and who asks for them. */
object Notices {
    const val ASKS = "asks"
    const val ANSWERS = "answers"
    const val UPDATES = "updates"
    const val CONNECTION = "connection"
    private const val ONE = 1               // the number is the same for all: the tag tells them apart
    private const val WORK = "feed"

    /** The page that is in front of him now, or "" when the app is not. */
    @Volatile var viewing = ""

    fun channels(context: Context) {
        fun channel(id: String, name: Int, about: Int, importance: Int) =
            NotificationChannel(id, context.getString(name), importance).apply { description = context.getString(about) }
        manager(context).createNotificationChannels(listOf(
            channel(ASKS, R.string.channel_asks, R.string.channel_asks_about, NotificationManager.IMPORTANCE_HIGH),
            channel(ANSWERS, R.string.channel_answers, R.string.channel_answers_about, NotificationManager.IMPORTANCE_DEFAULT),
            channel(UPDATES, R.string.channel_updates, R.string.channel_updates_about, NotificationManager.IMPORTANCE_LOW),
            channel(CONNECTION, R.string.channel_connection, R.string.channel_connection_about, NotificationManager.IMPORTANCE_LOW)
                .apply { setShowBadge(false) },
        ))
    }

    private fun manager(context: Context) = context.getSystemService(NotificationManager::class.java)

    fun allowed(context: Context): Boolean = NotificationManagerCompat.from(context).areNotificationsEnabled()

    // ------------------------------------------------------------------ who asks

    /** Puts to work what he chose, and stops the rest. Call it from the screen, at start or after a boot. */
    fun apply(context: Context) {
        val store = Store(context)
        val works = WorkManager.getInstance(context)
        if (store.address == null || store.notices == Store.Notices.OFF) {
            works.cancelUniqueWork(WORK)
            FeedService.stop(context)
            return
        }
        // Also with "at once": if the phone's maker kills the service, a notice still comes within the quarter.
        works.enqueueUniquePeriodicWork(WORK, ExistingPeriodicWorkPolicy.KEEP,
            PeriodicWorkRequestBuilder<FeedWorker>(15, TimeUnit.MINUTES)
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()).build())
        if (store.notices == Store.Notices.NOW && store.stopped.isEmpty()) FeedService.start(context) else FeedService.stop(context)
    }

    /** A page has loaded with somebody signed in: whoever stopped because nobody was goes on. */
    fun signedIn(context: Context) {
        val store = Store(context)
        if (store.stopped.isNotEmpty()) {
            store.stopped = ""
            cancel(context, SIGNED_OUT)
        }
        apply(context)
    }

    /** Huo says that nobody is signed in here ("out") or that this phone only looks ("looks"). */
    fun stopped(context: Context, why: String) {
        val store = Store(context)
        val before = store.stopped
        store.stopped = why
        if (why == "out" && before != "out") {
            // Without this he would only find out by the notices that do not come.
            post(context, SIGNED_OUT, builder(context, ANSWERS, SIGNED_OUT, Links.START)
                .setContentTitle(context.getString(R.string.signed_out)).setContentText(context.getString(R.string.signed_out_about))
                .setSilent(true).build())
        }
    }

    private const val SIGNED_OUT = "app-signed-out"

    // ------------------------------------------------------------------ showing

    fun show(context: Context, notices: List<Notice>, waiting: Int) {
        val store = Store(context)
        store.waiting = waiting
        for (notice in notices) if (notice.wanted(store.everyAnswer, viewing)) show(context, notice, waiting)
    }

    private fun show(context: Context, notice: Notice, waiting: Int) {
        val channel = when (notice.channel) {
            Notice.Channel.ASKS -> ASKS
            Notice.Channel.ANSWERS -> ANSWERS
            Notice.Channel.UPDATES -> UPDATES
        }
        val built = builder(context, channel, notice.key, notice.link)
            .setContentTitle(notice.title.ifBlank { context.getString(R.string.app_name) })
            .setContentText(notice.body)
            .setStyle(NotificationCompat.BigTextStyle().bigText(notice.body))
            .setNumber(waiting)
            .setSilent(notice.silent)
            .setOnlyAlertOnce(!notice.again)
        if (notice.at > 0) built.setWhen((notice.at * 1000).toLong()).setShowWhen(true)
        post(context, notice.key, built.build())
    }

    /** The app's own notice of a new version of itself. */
    fun update(context: Context, version: String, notes: String) {
        val open = PendingIntent.getActivity(context, 0, Intent(context, OptionsActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        post(context, "app-update", NotificationCompat.Builder(context, UPDATES).setSmallIcon(R.drawable.ic_notice)
            .setColor(context.getColor(R.color.accent)).setContentTitle(context.getString(R.string.update_title, version))
            .setContentText(notes.ifBlank { context.getString(R.string.update_text) })
            .setStyle(NotificationCompat.BigTextStyle().bigText(notes.ifBlank { context.getString(R.string.update_text) }))
            .setContentIntent(open).setAutoCancel(true).build())
    }

    /** The quiet notice that Android asks for while the app keeps its question to Huo open. */
    fun connection(context: Context): Notification = NotificationCompat.Builder(context, CONNECTION)
        .setSmallIcon(R.drawable.ic_notice).setColor(context.getColor(R.color.accent))
        .setContentTitle(context.getString(R.string.connection_title)).setContentText(context.getString(R.string.connection_text))
        .setContentIntent(PendingIntent.getActivity(context, 0, Intent(context, OptionsActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT))
        .setOngoing(true).setSilent(true).setShowWhen(false).setCategory(NotificationCompat.CATEGORY_SERVICE)
        .setForegroundServiceBehavior(NotificationCompat.FOREGROUND_SERVICE_DEFERRED).build()

    private fun builder(context: Context, channel: String, key: String, link: String): NotificationCompat.Builder {
        val open = Intent(context, MainActivity::class.java).setAction(Intent.ACTION_VIEW)
            .setData(Uri.fromParts("huo-notice", key, null))        // one per subject, or they would share the link
            .putExtra(MainActivity.LINK, link)
        return NotificationCompat.Builder(context, channel).setSmallIcon(R.drawable.ic_notice).setColor(context.getColor(R.color.accent))
            .setContentIntent(PendingIntent.getActivity(context, 0, open, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT))
            .setAutoCancel(true).setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
            .addExtras(android.os.Bundle().apply { putString(MainActivity.LINK, link) })
    }

    private fun post(context: Context, key: String, notice: Notification) {
        if (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            Log.i(TAG, "a notice is not shown: Android has not been told that Huo may")
            return
        }
        NotificationManagerCompat.from(context).notify(key, ONE, notice)
    }

    fun cancel(context: Context, key: String) = NotificationManagerCompat.from(context).cancel(key, ONE)

    /** He has [link] in front of him: what a notice said of it, he now sees. */
    fun seen(context: Context, link: String) {
        for (shown in manager(context).activeNotifications) {
            val its = shown.notification.extras.getString(MainActivity.LINK) ?: continue
            if (shown.tag != null && shown.tag != SIGNED_OUT && Links.same(its, link)) NotificationManagerCompat.from(context).cancel(shown.tag, shown.id)
        }
    }

    fun forget(context: Context) = manager(context).activeNotifications.filter { it.tag != null }.forEach { manager(context).cancel(it.tag, it.id) }
}
