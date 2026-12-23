package io.github.marcobm1.huo

import android.app.Activity
import android.app.Instrumentation
import android.app.NotificationManager
import android.content.ContentValues
import android.content.Intent
import android.content.IntentFilter
import android.graphics.drawable.ColorDrawable
import android.net.Uri
import android.provider.MediaStore
import android.view.View
import androidx.core.view.ViewCompat
import androidx.core.view.WindowInsetsCompat
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.uiautomator.By
import androidx.work.WorkInfo
import androidx.work.WorkManager
import io.github.marcobm1.huo.core.UpdateState
import java.io.File
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.FixMethodOrder
import org.junit.Test
import org.junit.runner.RunWith
import org.junit.runners.MethodSorters

/** The app against tests/fake_huo.py. The first one runs before anybody told Android that the app may show notices. */
@RunWith(AndroidJUnit4::class)
@FixMethodOrder(MethodSorters.NAME_ASCENDING)
class FakeHuoTest {
    private val phone = Phone
    private val app get() = phone.app
    private val notice get() = app.getString(R.string.notices_title)

    @Before fun begin() {
        phone.shell("logcat -c")
        phone.tell("reset")
    }

    @After fun end() {
        Updater.forget()
    }

    private fun allow() = phone.shell("pm grant ${app.packageName} android.permission.POST_NOTIFICATIONS")

    // ------------------------------------------------------------------ first start and notices

    @Test fun a_from_the_first_start_to_a_notice_that_opens_its_page() {
        phone.fresh(address = null, notices = null)
        phone.start()
        val box = phone.find(By.res(app.packageName, "address"))
        box.text = "not an address"
        phone.press(app.getString(R.string.address_go))
        phone.find(By.text(app.getString(R.string.address_not_one)))
        box.text = "http://pc.example.ts.net"
        phone.press(app.getString(R.string.address_go))
        phone.find(By.text(app.getString(R.string.address_not_safe)))
        box.text = "http://localhost:9"
        phone.press(app.getString(R.string.address_go))
        phone.find(By.text(app.getString(R.string.why_silent)))
        box.text = phone.OUTSIDE
        phone.press(app.getString(R.string.address_go))
        phone.find(By.text(app.getString(R.string.why_not_huo)))
        assertEquals("nothing is kept until Huo answers", null, Store(app).address)

        box.text = phone.HUO + "/chat?x=1"
        phone.press(app.getString(R.string.address_go))
        val page = phone.page("/login")
        assertFalse("the question waits for the session", Store(app).picked)
        phone.js(page, "document.querySelector('a').click()")
        phone.find(By.text(notice))
        phone.photo("fake-question")
        phone.find(By.text(app.getString(R.string.notices_now))).click()
        phone.press(app.getString(R.string.notices_do))
        if (android.os.Build.VERSION.SDK_INT >= 33) {
            val yes = By.res(java.util.regex.Pattern.compile(".*permission_allow_button"))
            phone.find(yes, "Android's own question")
            // It takes no finger while it is still opening.
            phone.until("Android's question is answered") { phone.device.findObject(yes)?.click(); Thread.sleep(500); !phone.device.hasObject(yes) }
        }
        phone.until("the service asks and waits") { phone.world().getJSONArray("asked").toString().contains("after=100&state=w0&wait=50") }
        assertTrue("it says who it is", phone.world().getJSONArray("asked").getString(0).contains("HuoApp/"))

        phone.device.pressHome()
        phone.tell("set", "waiting" to 2)
        phone.tell("notice", "title" to "Fix the login", "body" to "May I run the tests?", "link" to "/chat?thread=two", "tag" to "chat-two", "asks" to true)
        phone.until("the notice") { "chat-two" in phone.notices() }
        val shown = phone.notices().getValue("chat-two").notification
        assertEquals(Notices.ASKS, shown.channelId)
        phone.until("the number of what waits") { phone.notices()["chat-two"]?.notification?.number == 2 }

        // The same subject takes its place; an ordinary answer goes to its own channel.
        phone.tell("notice", "title" to "Fix the login", "body" to "Done. 12 tests pass.", "link" to "/chat?thread=two", "tag" to "chat-two", "short" to true)
        phone.until("the second one, in its place") { phone.notices()["chat-two"]?.notification?.channelId == Notices.ANSWERS }
        phone.device.openNotification()
        phone.find(By.text("Fix the login"))
        phone.photo("fake-notice")
        phone.press("Fix the login")
        phone.page("/chat?thread=two")
        phone.until("what he now sees leaves the shade") { "chat-two" !in phone.notices() }

        // With that page in front, its notices are not shown; those of another are.
        phone.tell("notice", "title" to "Not this one", "link" to "/chat?agent=codex&thread=two", "tag" to "chat-two", "asks" to true)
        phone.tell("notice", "title" to "This one", "link" to "/chat?thread=three", "tag" to "chat-three")
        phone.until("the notice of another page") { "chat-three" in phone.notices() }
        assertFalse("chat-two" in phone.notices())
    }

    @Test fun b_signed_out_it_stops_and_goes_on_after_a_page() {
        allow()
        phone.fresh(notices = Store.Notices.NOW)
        phone.start()
        phone.page("/chat")
        phone.until("the service waits") { phone.world().getJSONArray("asked").toString().contains("wait=50") }
        phone.device.pressHome()
        phone.tell("set", "signed" to false)
        phone.until("it says so once") { "app-signed-out" in phone.notices() }
        phone.until("the service ends") { !FeedService.alive() }
        val asked = phone.world().getJSONArray("asked").length()
        Thread.sleep(3000)
        assertEquals("nobody asks while signed out", asked, phone.world().getJSONArray("asked").length())

        phone.start()
        val page = phone.page()
        phone.screen { page.open("/enter") }
        phone.page("/chat")
        phone.until("it is listening again") { FeedService.alive() }
        phone.until("and does not say it any more") { "app-signed-out" !in phone.notices() }
        phone.device.pressHome()
        phone.until("it waits again") { phone.world().getJSONArray("asked").length() > asked }
        phone.tell("notice", "title" to "Back", "tag" to "back")
        phone.until("a notice after signing in") { "back" in phone.notices() }
    }

    @Test fun c_every_fifteen_minutes_asks_once_and_does_not_wait() {
        allow()
        phone.fresh(notices = Store.Notices.QUARTER)
        FeedWorker.once(app)
        phone.tell("notice", "title" to "Short", "tag" to "short", "short" to true)
        phone.tell("notice", "title" to "Quiet", "body" to "At night", "tag" to "quiet", "silent" to true)
        Store(app).everyAnswer = false
        val before = System.currentTimeMillis()
        FeedWorker.once(app)
        assertTrue("it did not wait", System.currentTimeMillis() - before < 10_000)
        phone.until("the quiet one") { "quiet" in phone.notices() }              // Android shows it a moment after it is given
        assertEquals(setOf("quiet"), phone.notices().keys)
        FeedWorker.once(app)
        assertTrue(phone.world().getJSONArray("asked").getString(2).startsWith("/api/app/feed?after=102&state=w0&wait=0 "))

        phone.screen { Notices.apply(app) }
        val works = { WorkManager.getInstance(app).getWorkInfosForUniqueWork("feed").get().map { it.state } }
        phone.until("Android has it in its plans") { works().any { it == WorkInfo.State.ENQUEUED || it == WorkInfo.State.RUNNING } }
        assertFalse(FeedService.alive())
        Store(app).notices = Store.Notices.OFF
        phone.screen { Notices.apply(app) }
        phone.until("off is off") { works().none { it == WorkInfo.State.ENQUEUED || it == WorkInfo.State.RUNNING } }
    }

    @Test fun d_the_channels_have_their_importance() {
        val manager = app.getSystemService(NotificationManager::class.java)
        assertEquals(listOf(NotificationManager.IMPORTANCE_HIGH, NotificationManager.IMPORTANCE_DEFAULT, NotificationManager.IMPORTANCE_LOW, NotificationManager.IMPORTANCE_LOW),
            listOf(Notices.ASKS, Notices.ANSWERS, Notices.UPDATES, Notices.CONNECTION).map { manager.getNotificationChannel(it).importance })
    }

    // ------------------------------------------------------------------ the page and the bridge

    @Test fun e_the_bridge_answers_and_paints_the_bars() {
        phone.fresh()
        phone.start()
        val page = phone.page("/chat")
        phone.until("the page has the app's state") { phone.js(page, "said.length") != "0" }
        assertEquals("android ${BuildConfig.VERSION_NAME} android off", phone.js(page, "[said[0].shell, said[0].version, said[0].os, said[0].update.state].join(' ')"))
        assertEquals("the object that saves files is out of the page's sight", "undefined", phone.js(page, "typeof window.HuoShellSave"))
        val root = phone.front<MainActivity>()!!.findViewById<View>(R.id.screen)
        phone.until("the bars have the page's colour") { (root.background as? ColorDrawable)?.color == 0xFF123456.toInt() }
        assertEquals("/chat", Notices.viewing)
        phone.photo("fake-page")
        phone.press("Options")
        phone.find(By.text(app.getString(R.string.options)))
        phone.until("nothing is in front with the options open") { Notices.viewing.isEmpty() }
        phone.photo("fake-options")
        phone.press(app.getString(R.string.back))
        phone.page("/chat")
    }

    @Test fun f_back_goes_back_in_the_page_and_then_leaves() {
        phone.fresh()
        phone.start()
        phone.page("/chat")
        phone.press("Another page")
        phone.page("/chat?thread=two")
        phone.device.pressBack()
        phone.page("/chat")
        phone.device.pressBack()
        phone.until("the app is left") { phone.resumed() == null }
    }

    @Test fun g_a_foreign_link_leaves_and_the_page_stays() {
        phone.fresh()
        phone.start()
        phone.page("/chat")
        val browser = phone.run.addMonitor(IntentFilter(Intent.ACTION_VIEW).apply { addCategory(Intent.CATEGORY_BROWSABLE); addDataScheme("http") },
            Instrumentation.ActivityResult(Activity.RESULT_OK, null), true)
        try {
            phone.press("Foreign page")
            phone.until("the browser is called") { browser.hits == 1 }
            phone.press("Goes elsewhere")                   // an address of Huo that ends outside
            phone.until("the browser is called again") { browser.hits == 2 }
            val page = phone.page("/chat")
            phone.js(page, "location.href = 'intent://x#Intent;scheme=http;end'")
            phone.js(page, "location.href = 'file:///etc/hosts'")
            Thread.sleep(1000)
            assertEquals(2, browser.hits)
            phone.page("/chat")
        } finally {
            phone.run.removeMonitor(browser)
        }
    }

    @Test fun h_the_keyboard_does_not_cover_the_message() {
        phone.shell("settings put secure show_ime_with_hard_keyboard 1")
        phone.fresh()
        phone.start()
        val page = phone.page("/chat")
        val high = phone.js(page, "innerHeight")!!.toInt()
        phone.find(By.clazz("android.widget.EditText")).click()
        val root = phone.front<MainActivity>()!!.findViewById<View>(R.id.screen)
        phone.until("the keyboard is out") { ViewCompat.getRootWindowInsets(root)?.isVisible(WindowInsetsCompat.Type.ime()) == true }
        phone.until("the page is shorter") { phone.js(page, "innerHeight")!!.toInt() < high - 100 }
        assertEquals("true", phone.js(page, "document.getElementById('box').getBoundingClientRect().bottom <= innerHeight"))
        phone.photo("fake-keyboard")
        phone.device.pressBack()
        phone.until("the keyboard is away and the page is whole") { phone.js(page, "innerHeight")!!.toInt() == high }
    }

    @Test fun i_files_go_in_and_out() {
        phone.fresh()
        phone.start()
        val page = phone.page("/chat")
        val one = app.contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, ContentValues().apply { put(MediaStore.Downloads.DISPLAY_NAME, "given.md") })!!
        app.contentResolver.openOutputStream(one)!!.use { it.write("hello".toByteArray()) }
        val chooser = phone.run.addMonitor(IntentFilter(Intent.ACTION_CHOOSER), Instrumentation.ActivityResult(Activity.RESULT_OK, Intent().setData(one)), true)
        try {
            phone.tap(page, "#files")
            phone.until("the page has the file") { phone.js(page, "got.join()") == "given.md:5" }
        } finally {
            phone.run.removeMonitor(chooser)
        }

        phone.tapWords(page, "Get the file")
        phone.until("Huo gave the file to somebody signed in") { phone.world().getJSONArray("fetched").let { it.length() > 0 && it.getJSONObject(0).getBoolean("signed") } }
        phone.until("it is in Downloads") { phone.shell("ls /sdcard/Download").contains("from-huo") }
        phone.tapWords(page, "Save the table")
        phone.until("what the page made is there too") { phone.shell("ls /sdcard/Download").contains("table") }
        phone.shell("rm -f /sdcard/Download/from-huo* /sdcard/Download/table* /sdcard/Download/given*")
    }

    @Test fun j_the_microphone_is_only_for_Huo_and_he_is_asked() {
        phone.shell("pm grant ${app.packageName} android.permission.RECORD_AUDIO")
        phone.fresh()
        phone.start()
        val page = phone.page("/chat")
        phone.js(page, "window.heard = ''; navigator.mediaDevices.getUserMedia({ audio: true }).then(() => heard = 'yes', (e) => heard = e.name)")
        phone.until("an answer about the sound") { phone.js(page, "heard").orEmpty().isNotEmpty() }
        assertTrue("not refused: ${phone.js(page, "heard")}", phone.js(page, "heard") in listOf("yes", "NotFoundError", "NotReadableError"))
        phone.js(page, "window.seen = ''; navigator.mediaDevices.getUserMedia({ video: true }).then(() => seen = 'yes', (e) => seen = e.name)")
        phone.until("an answer about the camera") { phone.js(page, "seen").orEmpty().isNotEmpty() }
        assertTrue("the camera is never given: ${phone.js(page, "seen")}", phone.js(page, "seen") != "yes")
    }

    // ------------------------------------------------------------------ from outside

    private fun deep(address: String, path: String? = null) =
        Intent(Intent.ACTION_VIEW, Uri.parse("huo://open?address=${Uri.encode(address)}" + path?.let { "&path=${Uri.encode(it)}" }.orEmpty()))

    @Test fun k_huo_links_ask_before_another_address() {
        phone.fresh()
        phone.start(deep(phone.HUO))
        phone.page("/chat")                                     // the one he has: no question
        assertEquals(null, phone.device.findObject(By.text(app.getString(R.string.other_title))))

        val other = "http://127.0.0.1:8790"
        phone.start(deep(other))
        phone.find(By.textContains(other))
        phone.photo("fake-other")
        phone.press(app.getString(R.string.other_no))
        assertEquals(phone.HUO, Store(app).address?.origin)

        phone.start(deep(other, "/pair#" + "a".repeat(32)))
        phone.find(By.textContains(other))
        phone.press(app.getString(R.string.other_yes))
        phone.until("it is at the other one") { phone.front<MainActivity>()?.page?.address?.origin == other }
        phone.page("/login")
        assertEquals(other, Store(app).address?.origin)

        phone.start(deep("http://evil.example"))
        phone.start(Intent(Intent.ACTION_VIEW, Uri.parse("huo://open?address=${Uri.encode(phone.HUO)}&path=%2Fsettings")))
        Thread.sleep(1500)
        assertEquals("what is not a link of Huo's changes nothing", other, Store(app).address?.origin)
    }

    @Test fun l_a_link_works_before_there_is_any_address() {
        phone.fresh(address = null)
        phone.start(deep(phone.HUO))
        phone.find(By.textContains(phone.HUO))
        phone.press(app.getString(R.string.other_no))
        phone.find(By.res(app.packageName, "address"))
        phone.fresh(address = null)
        phone.start(deep(phone.HUO))
        phone.press(app.getString(R.string.other_yes))
        phone.page("/login")
    }

    @Test fun m_other_apps_cannot_choose_the_page() {
        phone.fresh()
        phone.start(app.packageManager.getLaunchIntentForPackage(app.packageName)!!.putExtra(MainActivity.LINK, "/chat?thread=two"))
        phone.page("/chat")
        val info = app.packageManager.getActivityInfo(android.content.ComponentName(app, MainActivity::class.java), 0)
        assertFalse(info.exported)
        phone.start(Intent(app, MainActivity::class.java).putExtra(MainActivity.LINK, "//localhost:8791/there"))
        phone.page("/chat")
        phone.start(Intent(app, MainActivity::class.java).putExtra(MainActivity.LINK, "/chat?thread=two"))
        phone.page("/chat?thread=two")
    }

    // ------------------------------------------------------------------ when things go wrong

    @Test fun n_when_Huo_does_not_answer_it_says_so_and_comes_back() {
        phone.fresh()
        phone.tell("set", "down" to true)
        phone.start()
        phone.find(By.text(app.getString(R.string.why_not_running)))
        phone.photo("fake-away")
        phone.press(app.getString(R.string.options))
        phone.find(By.res(app.packageName, "change"))
        phone.press(app.getString(R.string.back))
        phone.find(By.text(app.getString(R.string.away_title)))
        phone.tell("set", "down" to false)
        phone.page("/chat")
        phone.until("the page is seen again") { phone.device.findObject(By.text(app.getString(R.string.away_title))) == null }
    }

    @Test fun o_the_page_s_process_dies_and_another_takes_its_place() {
        phone.fresh()
        phone.start()
        phone.page("/chat")
        phone.press("Another page")
        val before = phone.page("/chat?thread=two")
        phone.screen { before.view.loadUrl("chrome://crash") }
        phone.until("another page") { phone.front<MainActivity>()?.page.let { it != null && it !== before } }
        phone.page("/chat?thread=two")
    }

    // ------------------------------------------------------------------ the app's own updates

    private fun state() = Updater.state.state

    @Test fun p_a_new_version_is_found_fetched_and_checked() {
        allow()
        phone.fresh()
        phone.start()
        val page = phone.page("/chat")
        Updater.on = true
        Updater.base = phone.OUTSIDE + "/broken/"
        Updater.check(app)
        phone.until("it is found") { state() == UpdateState.State.AVAILABLE }
        phone.until("it is told once") { "app-update" in phone.notices() }
        phone.until("the page knows") { phone.js(page, "said.at(-1).update.state + said.at(-1).update.version") == "available0.1.2" }
        phone.screen { Updater.download(app) }
        phone.until("a file that is not the one is refused") { state() == UpdateState.State.FAILED }
        assertEquals(app.getString(R.string.update_not_whole), Updater.state.error)

        Updater.base = phone.OUTSIDE + "/release/"
        Updater.check(app)
        phone.until("found again") { state() == UpdateState.State.AVAILABLE }
        phone.screen { Updater.download(app) }
        phone.until("it is here") { state() == UpdateState.State.READY }
        assertEquals("the same version is not newer", app.getString(R.string.update_older), Updater.refused(app, File(app.packageCodePath))?.let(app::getString))
        val test = File(phone.run.context.packageCodePath)
        assertEquals("another app is not this one", app.getString(R.string.update_other_app), Updater.refused(app, test)?.let(app::getString))
        phone.start(Intent(app, OptionsActivity::class.java))
        phone.find(By.text(app.getString(R.string.update_ready, "0.1.2")))
        phone.photo("fake-update")
    }

    @Test fun q_options_say_what_is_missing() {
        phone.fresh(notices = Store.Notices.NOW)
        phone.start(Intent(app, OptionsActivity::class.java))
        phone.find(By.text(app.getString(R.string.update_off)))
        phone.find(By.res(app.packageName, "awake"))
        val where = phone.find(By.res(app.packageName, "where"))
        assertEquals(phone.HUO, where.text)
        phone.find(By.text(app.getString(R.string.heard_never)))
        phone.press(app.getString(R.string.notices_quarter))
        phone.until("it is kept") { Store(app).notices == Store.Notices.QUARTER }
    }
}
