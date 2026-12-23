package io.github.marcobm1.huo

import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInstaller
import android.content.pm.PackageManager
import android.os.Build
import android.util.Log
import androidx.annotation.VisibleForTesting
import androidx.core.content.IntentCompat
import androidx.core.content.pm.PackageInfoCompat
import androidx.work.Constraints
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.Worker
import androidx.work.WorkerParameters
import io.github.marcobm1.huo.core.Release
import io.github.marcobm1.huo.core.UpdateState
import io.github.marcobm1.huo.core.UpdateState.State
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.util.concurrent.CopyOnWriteArraySet
import java.util.concurrent.TimeUnit

/** New versions of the app itself: the release `android` of the repository (docs/apps.md). Huo's own updates are not here. */
object Updater {
    /** Where the release is, and whether this copy looks at it. A test gives others. */
    @VisibleForTesting var base = "https://github.com/Marcobm1/baton/releases/download/android/"
    @VisibleForTesting var on = BuildConfig.UPDATES

    @Volatile var state = UpdateState(if (BuildConfig.UPDATES) State.CURRENT else State.OFF)
        private set
    @Volatile private var release: Release? = null
    private val heard = CopyOnWriteArraySet<() -> Unit>()

    /** [run] is called on the screen's thread each time something changes. */
    fun listen(run: () -> Unit) { heard.add(run) }
    fun unlisten(run: () -> Unit) { heard.remove(run) }

    /** As when the app starts. */
    @VisibleForTesting fun forget() {
        release = null
        on = BuildConfig.UPDATES
        now(if (on) State.CURRENT else State.OFF)
    }

    private fun now(state: State, percent: Int = 0, error: String = "") {
        this.state = UpdateState(state, release?.version.orEmpty(), percent, error)
        Work.screen { heard.forEach { it() } }
    }

    /** At start, and once a day while the app is closed. */
    fun start(context: Context) {
        if (!on) return
        WorkManager.getInstance(context).enqueueUniquePeriodicWork("update", ExistingPeriodicWorkPolicy.KEEP,
            PeriodicWorkRequestBuilder<UpdateWorker>(1, TimeUnit.DAYS)
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()).build())
        check(context, asked = false)
    }

    /** [asked]: he pressed it, so he is told when there is no answer. By itself, that is no news. */
    fun check(context: Context, asked: Boolean = true) {
        if (on && !busy()) Work.aside("looking for a new version") { look(context.applicationContext, asked) }
    }

    private fun busy() = state.state in setOf(State.CHECKING, State.DOWNLOADING, State.INSTALLING)

    @Synchronized
    fun look(context: Context, asked: Boolean) {
        if (!on || busy()) return
        val before = state
        now(State.CHECKING)
        try {
            val text = open(base + "latest.json").run {
                try {
                    if (responseCode != 200) throw IOException("HTTP $responseCode")
                    inputStream.bufferedReader().use { it.readText().take(20_000) }
                } finally {
                    disconnect()
                }
            }
            val found = Release.read(text) ?: throw IOException("latest.json is not what it should be")
            if (!found.newerThan(BuildConfig.VERSION_CODE.toLong())) {
                release = null
                folder(context).listFiles()?.forEach { it.delete() }
                return now(State.CURRENT)
            }
            release = found
            now(if (wrong(File(folder(context), found.apk), found) == null) State.READY else State.AVAILABLE)
            val store = Store(context)
            if (store.told != found.code) {                 // once for each version
                store.told = found.code
                Notices.update(context, found.version, found.notes)
            }
        } catch (error: IOException) {
            Log.w(TAG, "no news of a new version: ${error.message}")
            if (asked) now(State.FAILED, error = context.getString(R.string.update_no_answer)) else now(before.state, before.percent, before.error)
        }
    }

    fun download(context: Context) {
        val wanted = release ?: return
        if (!on || busy()) return
        now(State.DOWNLOADING)
        Work.aside("the download of the app") {
            try {
                fetch(context, wanted)
                now(State.READY)
            } catch (error: IOException) {
                Log.w(TAG, "the download failed: ${error.message}")
                now(State.FAILED, error = context.getString(R.string.update_not_whole))
            }
        }
    }

    private fun fetch(context: Context, wanted: Release) {
        folder(context).listFiles()?.forEach { it.delete() }
        val file = File(folder(context), wanted.apk)
        val part = File(folder(context), wanted.apk + ".part")
        val connection = open(base + wanted.apk)
        try {
            if (connection.responseCode != 200) throw IOException("HTTP ${connection.responseCode}")
            connection.inputStream.use { from ->
                part.outputStream().use { to ->
                    val piece = ByteArray(64 * 1024)
                    var done = 0L
                    while (true) {
                        val n = from.read(piece)
                        if (n < 0) break
                        done += n
                        if (done > wanted.size) throw IOException("larger than the release says")
                        to.write(piece, 0, n)
                        val percent = (done * 100 / wanted.size).toInt()
                        if (percent != state.percent) now(State.DOWNLOADING, percent)
                    }
                }
            }
        } finally {
            connection.disconnect()
        }
        wrong(part, wanted)?.let { part.delete(); throw IOException("the file is not the one of the release: $it") }
        if (!part.renameTo(file)) throw IOException("the file could not be kept")
    }

    private fun wrong(file: File, wanted: Release): Release.Wrong? {
        if (!file.isFile) return Release.Wrong.SIZE
        val sum = MessageDigest.getInstance("SHA-256")
        file.inputStream().use { from ->
            val piece = ByteArray(64 * 1024)
            while (true) { val n = from.read(piece); if (n < 0) break; sum.update(piece, 0, n) }
        }
        return wanted.wrong(file.length(), sum.digest().joinToString("") { "%02x".format(it) })
    }

    /** Hands the file to Android, which asks him, and which refuses another signature or an older version. */
    fun install(context: Context) {
        val wanted = release ?: return
        if (!on || state.state != State.READY) return
        val file = File(folder(context), wanted.apk)
        now(State.INSTALLING)
        Work.aside("the installation") {
            val why = if (wrong(file, wanted) != null) R.string.update_not_whole else refused(context, file)
            if (why != null) return@aside now(State.FAILED, error = context.getString(why))
            try {
                val installer = context.packageManager.packageInstaller
                val session = installer.createSession(PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply {
                    setAppPackageName(context.packageName)
                    setSize(file.length())
                })
                installer.openSession(session).use { open ->
                    open.openWrite("huo", 0, file.length()).use { to ->
                        file.inputStream().use { it.copyTo(to) }
                        open.fsync(to)
                    }
                    // Android writes the result in it, so it cannot be one that nobody may change; only this app receives it.
                    val changes = if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0
                    open.commit(PendingIntent.getBroadcast(context, session, Intent(context, InstallReceiver::class.java),
                        PendingIntent.FLAG_UPDATE_CURRENT or changes).intentSender)
                }
            } catch (error: IOException) {
                Log.w(TAG, "the installation did not begin: ${error.message}")
                now(State.FAILED, error = context.getString(R.string.update_refused))
            }
        }
    }

    /** What Android would refuse, said before it asks him. Null when nothing is seen: Android looks again in any case. */
    @VisibleForTesting
    fun refused(context: Context, file: File): Int? {
        val packages = context.packageManager
        val new = packages.getPackageArchiveInfo(file.path, PackageManager.GET_SIGNING_CERTIFICATES) ?: return R.string.update_not_whole
        val here = packages.getPackageInfo(context.packageName, PackageManager.GET_SIGNING_CERTIFICATES)
        val signers = new.signingInfo?.apkContentsSigners?.toSet()
        return when {
            new.packageName != context.packageName -> R.string.update_other_app
            PackageInfoCompat.getLongVersionCode(new) <= PackageInfoCompat.getLongVersionCode(here) -> R.string.update_older
            signers != null && signers != here.signingInfo?.apkContentsSigners?.toSet() -> R.string.update_other_key
            else -> null
        }
    }

    fun result(context: Context, status: Int, said: String?) = when (status) {
        PackageInstaller.STATUS_SUCCESS -> now(State.CURRENT)
        PackageInstaller.STATUS_FAILURE_ABORTED -> now(State.READY)        // he said no: it stays there
        else -> {
            Log.w(TAG, "Android did not install it: $status $said")
            now(State.FAILED, error = context.getString(when (status) {
                PackageInstaller.STATUS_FAILURE_CONFLICT -> R.string.update_other_key
                PackageInstaller.STATUS_FAILURE_STORAGE -> R.string.update_no_room
                PackageInstaller.STATUS_FAILURE_BLOCKED -> R.string.update_blocked
                else -> R.string.update_refused
            }))
        }
    }

    private fun folder(context: Context) = File(context.noBackupFilesDir, "update").apply { mkdirs() }

    private fun open(url: String) = (URL(url).openConnection() as HttpURLConnection).apply {
        connectTimeout = 15_000
        readTimeout = 30_000
        setRequestProperty("User-Agent", "huo-android")
    }
}

class UpdateWorker(context: Context, given: WorkerParameters) : Worker(context, given) {
    override fun doWork(): Result {
        Updater.look(applicationContext, asked = false)
        return Result.success()
    }
}

/** What Android says while it installs. Only Android can send it: it is not exported. */
class InstallReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)
        if (status != PackageInstaller.STATUS_PENDING_USER_ACTION) {
            Updater.result(context, status, intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE))
            return
        }
        val ask = IntentCompat.getParcelableExtra(intent, Intent.EXTRA_INTENT, Intent::class.java) ?: return
        context.startActivity(ask.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }
}
