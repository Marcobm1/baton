package io.github.marcobm1.huo

import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.ConnectivityManager
import android.net.Network
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.os.SystemClock
import android.util.Log
import androidx.core.app.ServiceCompat
import androidx.work.Worker
import androidx.work.WorkerParameters
import io.github.marcobm1.huo.core.Feed
import io.github.marcobm1.huo.core.FeedLoop
import io.github.marcobm1.huo.core.Turn
import java.util.concurrent.Semaphore
import java.util.concurrent.TimeUnit

/** "Every 15 minutes": one question that does not wait. */
class FeedWorker(context: Context, given: WorkerParameters) : Worker(context, given) {
    override fun doWork(): Result {
        if (!FeedService.alive()) once(applicationContext)
        return Result.success()             // a PC that sleeps is not a failure: the next quarter asks again
    }

    companion object {
        fun once(context: Context) {
            val store = Store(context)
            val address = store.address ?: return
            if (store.notices == Store.Notices.OFF || store.stopped.isNotEmpty() || !Notices.allowed(context)) return
            val feed = Feed(store.position)
            store.asked = System.currentTimeMillis()
            fun ask() = feed.took(Asker(address, store.agent).get(feed.path(0), 0))
            var turn = ask()
            if (turn is Turn.Failed) {              // a radio that has just woken often misses the first one
                Thread.sleep(turn.pause)
                turn = ask()
            }
            when (turn) {
                is Turn.News -> took(context, store, feed, turn)
                is Turn.Failed -> Log.i(TAG, "feed: Huo did not answer; asked again in 15 minutes")
                Turn.SignedOut -> Notices.stopped(context, "out")
                Turn.OnlyLooks -> Notices.stopped(context, "looks")
            }
        }

        /** Shown first and kept after: if the app dies in between, a notice comes twice and not never. */
        fun took(context: Context, store: Store, feed: Feed, turn: Turn.News) {
            Notices.show(context, turn.notices, turn.waiting)
            store.position = feed.position
            store.answered = System.currentTimeMillis()
        }
    }
}

/** "At once": keeps one question to Huo open, which Huo answers when there is something. */
class FeedService : Service() {
    @Volatile private var goes = false
    private var asker: Asker? = null
    private val wake = Semaphore(0)
    private val power by lazy {
        getSystemService(PowerManager::class.java).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "huo:feed").apply { setReferenceCounted(false) }
    }

    private val network = object : ConnectivityManager.NetworkCallback() {
        private var before: Network? = null

        /** Another network (home to street, Tailscale on): the open question belongs to the one that is gone. */
        override fun onAvailable(network: Network) {
            if (before != null && before != network) asker?.drop()
            before = network
            wake.release()
        }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        try {
            ServiceCompat.startForeground(this, NUMBER, Notices.connection(this),
                if (Build.VERSION.SDK_INT >= 34) ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE else 0)
        } catch (error: IllegalStateException) {
            // Android would not let it start from behind: the question of every 15 minutes goes on.
            Log.w(TAG, "the service may not start now: ${error.javaClass.simpleName}")
            stopSelf()
            return START_NOT_STICKY
        }
        if (!goes) {
            goes = true
            beat = SystemClock.elapsedRealtime()
            getSystemService(ConnectivityManager::class.java).registerDefaultNetworkCallback(network)
            Thread(::listen, "huo-feed").start()
        }
        return START_STICKY
    }

    private fun listen() {
        val store = Store(this)
        val address = store.address ?: return stopSelf()
        val feed = Feed(store.position)
        val asks = Asker(address, store.agent).also { asker = it }
        val loop = FeedLoop(feed, { path, wait ->
            beat = SystemClock.elapsedRealtime()
            store.asked = System.currentTimeMillis()
            asks.get(path, wait)
        }, SystemClock::elapsedRealtime, pause = { millis ->
            if (power.isHeld) power.release()
            wake.drainPermits()
            if (wake.tryAcquire(millis, TimeUnit.MILLISECONDS)) feed.fresh()
        }, news = { turn ->
            // The processor may sleep again as soon as this returns: a few seconds to show it and ask again.
            power.acquire(5_000)
            FeedWorker.took(this, store, feed, turn)
        })
        try {
            when (loop.run { goes && store.address == address }) {
                FeedLoop.End.STOPPED -> Unit
                FeedLoop.End.SIGNED_OUT -> Notices.stopped(this, "out")
                FeedLoop.End.ONLY_LOOKS -> Notices.stopped(this, "looks")
            }
        } finally {
            Work.screen { if (goes) stopSelf() }
        }
    }

    override fun onDestroy() {
        if (goes) getSystemService(ConnectivityManager::class.java).unregisterNetworkCallback(network)
        goes = false
        beat = 0
        asker?.drop()
        wake.release()
        if (power.isHeld) power.release()
        super.onDestroy()
    }

    companion object {
        private const val NUMBER = 7
        private const val LONGEST = 3 * 60_000L       // the longest question, its patience and the longest pause

        @Volatile private var beat = 0L

        /** Whether it asked not long ago. If the phone put it to sleep, the worker asks instead. */
        fun alive(): Boolean = beat != 0L && SystemClock.elapsedRealtime() - beat < LONGEST

        fun start(context: Context) {
            try {
                context.startForegroundService(Intent(context, FeedService::class.java))
            } catch (error: IllegalStateException) {
                Log.w(TAG, "the service may not start now: ${error.javaClass.simpleName}")
            }
        }

        fun stop(context: Context) { context.stopService(Intent(context, FeedService::class.java)) }
    }
}

/** After the phone starts, and after the app is updated. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == Intent.ACTION_BOOT_COMPLETED || intent.action == Intent.ACTION_MY_PACKAGE_REPLACED) Notices.apply(context)
    }
}
