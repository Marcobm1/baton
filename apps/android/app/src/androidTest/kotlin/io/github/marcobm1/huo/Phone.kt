package io.github.marcobm1.huo

import android.app.Activity
import android.app.NotificationManager
import android.content.Context
import android.content.Intent
import android.webkit.CookieManager
import androidx.test.platform.app.InstrumentationRegistry
import androidx.test.runner.lifecycle.ActivityLifecycleMonitorRegistry
import androidx.test.runner.lifecycle.Stage
import androidx.test.uiautomator.By
import androidx.test.uiautomator.BySelector
import androidx.test.uiautomator.UiDevice
import androidx.test.uiautomator.UiObject2
import androidx.test.uiautomator.Until
import java.net.HttpURLConnection
import java.net.URL
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertTrue
import org.junit.Assert.fail

/** What the tests do with the phone. Everything waits for what it needs, and says what it was if it does not come. */
object Phone {
    const val HUO = "http://localhost:8790"
    const val OUTSIDE = "http://localhost:8791"
    const val PATIENCE = 30_000L

    val run get() = InstrumentationRegistry.getInstrumentation()
    val app: Context get() = run.targetContext
    val device: UiDevice by lazy { UiDevice.getInstance(run) }

    fun shell(command: String): String = device.executeShellCommand(command)

    fun until(what: String, patience: Long = PATIENCE, yes: () -> Boolean) {
        val end = System.currentTimeMillis() + patience
        while (System.currentTimeMillis() < end) {
            if (yes()) return
            Thread.sleep(150)
        }
        photo("failed-" + what.replace(Regex("[^a-z0-9]+"), "-").take(40))
        fail("it did not happen: $what")
    }

    fun find(by: BySelector, what: String = by.toString()): UiObject2 {
        val found = device.wait(Until.findObject(by), PATIENCE)
        if (found == null) photo("failed-find")
        assertTrue("not on the screen: $what", found != null)
        return found!!
    }

    fun press(text: String) = find(By.text(text)).click()

    /** Saved where `adb pull` gets it (tests/emulator.sh). */
    fun photo(name: String) {
        device.waitForIdle(2000)
        shell("mkdir -p /data/local/tmp/shots")
        shell("screencap -p /data/local/tmp/shots/$name.png")
    }

    // ------------------------------------------------------------------ the app

    /** As if it had just been installed, but for what Android was told. */
    fun fresh(address: String? = HUO, notices: Store.Notices? = Store.Notices.OFF) {
        // Again and again: a window that Android was making anew (day to night) comes back after being closed.
        until("the app is closed") {
            run.runOnMainSync { all().filter { !it.isFinishing }.forEach { it.finishAndRemoveTask() } }
            all().isEmpty()
        }
        FeedService.stop(app)
        app.getSystemService(NotificationManager::class.java).cancelAll()
        val clean = CountDownLatch(1)
        run.runOnMainSync { CookieManager.getInstance().removeAllCookies { clean.countDown() } }
        clean.await(10, TimeUnit.SECONDS)
        Store(app).forget()
        if (address != null) {
            Store(app).address = io.github.marcobm1.huo.core.Address.of(address)
            run.runOnMainSync { CookieManager.getInstance().setCookie(address, "baton_session=fake; Path=/; HttpOnly") }
        }
        if (notices != null) Store(app).notices = notices
        // Not the key: on a busy phone it is handled after what the test starts next, and covers it.
        shell("am start -a android.intent.action.MAIN -c android.intent.category.HOME")
    }

    private fun all(): List<Activity> {
        val found = AtomicReference<List<Activity>>()
        val stages = listOf(Stage.CREATED, Stage.STARTED, Stage.RESUMED, Stage.PAUSED, Stage.STOPPED, Stage.RESTARTED)
        val look = { found.set(stages.flatMap { ActivityLifecycleMonitorRegistry.getInstance().getActivitiesInStage(it) }) }
        if (android.os.Looper.myLooper() == android.os.Looper.getMainLooper()) look() else run.runOnMainSync(look)
        return found.get()
    }

    inline fun <reified T : Activity> front(): T? = resumed() as? T

    fun resumed(): Activity? {
        val found = AtomicReference<Activity?>()
        run.runOnMainSync { found.set(ActivityLifecycleMonitorRegistry.getInstance().getActivitiesInStage(Stage.RESUMED).firstOrNull()) }
        return found.get()
    }

    fun start(intent: Intent = app.packageManager.getLaunchIntentForPackage(app.packageName)!!) {
        app.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    /** The page in front, once it has loaded; [link] is its address after the origin. */
    fun page(link: String? = null): Page {
        var page: Page? = null
        until("the page ${link.orEmpty()}") {
            page = front<MainActivity>()?.page
            val at = page?.let { js(it, "(location.protocol === 'about:' ? 'nothing' : document.readyState) + ' ' + location.pathname + location.search") }
            at != null && at.startsWith("complete ") && (link == null || at == "complete $link")
        }
        return page!!
    }

    /** What [script] gives, as text. */
    fun js(page: Page, script: String): String? {
        val answer = AtomicReference<String?>()
        val done = CountDownLatch(1)
        run.runOnMainSync { page.view.evaluateJavascript(script) { answer.set(it); done.countDown() } }
        done.await(10, TimeUnit.SECONDS)
        val said = answer.get() ?: return null
        return JSONArray("[$said]").opt(0)?.toString()
    }

    /** A finger on something of the page: a page may only ask for files after one. */
    fun tap(page: Page, what: String) = touch(page, "document.querySelector('$what')")

    fun tapWords(page: Page, words: String) = touch(page, "[...document.querySelectorAll('a, button')].find((e) => e.textContent.trim() === '$words')")

    private fun touch(page: Page, which: String) {
        val at = JSONArray(js(page, "(() => { const e = $which; e.scrollIntoView(); const r = e.getBoundingClientRect(); return JSON.stringify([r.left + 20, r.top + r.height / 2]); })()"))
        val corner = IntArray(2)
        screen { page.view.getLocationOnScreen(corner) }
        val dots = app.resources.displayMetrics.density
        device.click(corner[0] + (at.getDouble(0) * dots).toInt(), corner[1] + (at.getDouble(1) * dots).toInt())
    }

    /** Waits until what the page is now is on the glass, and a little more for what it brings in afterwards. */
    fun painted(page: Page) {
        Thread.sleep(1500)
        val done = CountDownLatch(1)
        run.runOnMainSync {
            page.view.postVisualStateCallback(1, object : android.webkit.WebView.VisualStateCallback() { override fun onComplete(id: Long) = done.countDown() })
        }
        done.await(10, TimeUnit.SECONDS)
    }

    fun screen(run: () -> Unit) = this.run.runOnMainSync(run)

    // ------------------------------------------------------------------ the fake Huo

    fun world(): JSONObject = JSONObject(http("$HUO/_test/world", null))

    fun tell(what: String, vararg said: Pair<String, Any>): JSONObject = JSONObject(http("$HUO/_test/$what", JSONObject(said.toMap()).toString()))

    private fun http(url: String, body: String?): String {
        val connection = URL(url).openConnection() as HttpURLConnection
        connection.connectTimeout = 5000
        if (body != null) {
            connection.doOutput = true
            connection.outputStream.use { it.write(body.toByteArray()) }
        }
        return connection.inputStream.bufferedReader().use { it.readText() }
    }

    // ------------------------------------------------------------------ the notices

    fun notices(): Map<String, android.service.notification.StatusBarNotification> =
        app.getSystemService(NotificationManager::class.java).activeNotifications.filter { it.tag != null }.associateBy { it.tag }
}
