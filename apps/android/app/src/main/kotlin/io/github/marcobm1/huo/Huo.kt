package io.github.marcobm1.huo

import android.app.Application
import android.os.Handler
import android.os.Looper
import android.util.Log
import java.util.concurrent.ExecutorService
import java.util.concurrent.Executors

const val TAG = "Huo"

class Huo : Application() {
    override fun onCreate() {
        super.onCreate()
        Notices.channels(this)
        Updater.start(this)
    }
}

/** Work that must not hold the screen, and the way back to it. */
object Work {
    private val threads: ExecutorService = Executors.newCachedThreadPool()
    private val main = Handler(Looper.getMainLooper())

    fun aside(what: String, run: () -> Unit) = threads.execute {
        try {
            run()
        } catch (error: Exception) {
            Log.e(TAG, "$what failed: ${error.javaClass.simpleName}", error)
        }
    }

    fun screen(run: () -> Unit) {
        if (Looper.myLooper() == Looper.getMainLooper()) run() else main.post(run)
    }

    fun later(millis: Long, run: Runnable) = main.postDelayed(run, millis)

    fun drop(run: Runnable) = main.removeCallbacks(run)
}
