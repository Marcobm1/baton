package io.github.marcobm1.huo

import android.content.ClipData
import android.content.ContentValues
import android.content.Intent
import android.provider.MediaStore
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.uiautomator.By
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith

/** The app against the Huo of this checkout (tests/real_huo.py): signing in, sharing, and the photos, by day and by night. */
@RunWith(AndroidJUnit4::class)
class RealHuoTest {
    private val phone = Phone
    private val app get() = phone.app
    private val huo = "http://localhost:8787"

    @Before fun begin() {
        phone.shell("pm grant ${app.packageName} android.permission.POST_NOTIFICATIONS")
        phone.shell("settings put secure show_ime_with_hard_keyboard 1")
    }

    @After fun end() { phone.shell("cmd uimode night no") }

    private fun signIn(): Page {
        phone.fresh(address = huo)
        phone.start()
        val page = phone.page()
        if (phone.js(page, "location.pathname") == "/login") {
            phone.js(page, "document.querySelector('#access-key').value = 'a key of the emulator'; document.querySelector('#access-key').form.submit()")
            phone.until("the session") { phone.js(page, "document.readyState + location.href").orEmpty().let { it.startsWith("complete$huo/") && "/login" !in it } }
        }
        return page
    }

    private fun photos(mode: String) {
        phone.shell("cmd uimode night " + if (mode == "dark") "yes" else "no")
        phone.fresh(address = null)
        phone.start()
        phone.find(By.res(app.packageName, "address"))
        Thread.sleep(1000)                                  // the bar's letters change colour little by little
        phone.photo("$mode-first-start")

        val page = signIn()
        phone.until("the page follows the phone") { phone.js(page, "matchMedia('(prefers-color-scheme: dark)').matches") == (mode == "dark").toString() }
        phone.screen { page.open("/chat") }
        // Its address changes by itself afterwards, to the agent and the model he used last.
        phone.until("a new conversation") { phone.js(page, "location.pathname + !!document.querySelector('[data-text]')") == "/chattrue" }
        phone.painted(page)
        phone.photo("$mode-new-conversation")
        assertEquals("the page keeps clear of the line of gestures", "true", phone.js(page, "(() => { const e = document.body.appendChild(document.createElement('i')); " +
            "e.style.cssText = 'position:fixed;height:env(safe-area-inset-bottom)'; const high = e.getBoundingClientRect().height; e.remove(); return high > 0; })()"))
        phone.js(page, "[...document.querySelectorAll('[data-sidebar-toggle]')].find((b) => b.offsetParent)?.click()")
        Thread.sleep(1200)
        phone.photo("$mode-list")
        val thread = phone.js(page, "document.querySelector('[data-thread-list] .thread-link').getAttribute('href')")!!
        phone.screen { page.open(thread) }
        phone.until("the conversation") { phone.js(page, "document.querySelectorAll('.msg-assistant').length") != "0" }
        phone.painted(page)
        phone.photo("$mode-conversation")
        phone.js(page, "document.querySelector('[data-text]').focus()")
        phone.find(By.clazz("android.widget.EditText")).click()
        Thread.sleep(2500)
        phone.photo("$mode-keyboard")
        assertEquals("the message box is above the keyboard", "true", phone.js(page, "document.querySelector('[data-text]').getBoundingClientRect().bottom <= innerHeight"))
        phone.device.pressBack()

        phone.start(Intent(app, OptionsActivity::class.java))
        phone.find(By.res(app.packageName, "change"))
        phone.photo("$mode-options")
        phone.screen { Notices.show(app, listOf(io.github.marcobm1.huo.core.Notice(9, System.currentTimeMillis() / 1000.0, "The login fails with a long password",
            "Claude Code · Asks for approval\npytest tests/test_auth.py", "/chat", "chat-photo", asks = true, short = false, silent = false, again = false)), 1) }
        phone.device.openNotification()
        phone.find(By.textContains("long password"))
        phone.photo("$mode-notification")
        phone.device.pressBack()
    }

    @Test fun photos_by_day() = photos("light")

    @Test fun photos_by_night() = photos("dark")

    /** The page's side of the bridge and the app's, with nobody pretending to be either (docs/apps.md). */
    @Test fun the_page_and_the_app_know_each_other() {
        val page = signIn()
        phone.screen { page.open("/tasks") }
        phone.until("the page knows where it is") { phone.js(page, "location.pathname + ' ' + window.HuoApp?.is + ' ' + window.HuoApp?.now?.version") == "/tasks android ${BuildConfig.VERSION_NAME}" }
        assertEquals("its own update is in the page's hands", "off", phone.js(page, "window.HuoApp.now.update.state"))
        phone.until("the app knows what he looks at") { Notices.viewing == "/tasks" }
        val store = Store(app)
        for (theme in listOf("dark", "light")) {
            phone.js(page, "document.documentElement.dataset.theme = '$theme'")
            phone.until("the bars are $theme, as the page") { store.dark == (theme == "dark") }
            val ground = phone.js(page, "getComputedStyle(document.body).backgroundColor")
            assertEquals(ground, "rgb(${store.bar shr 16 and 255}, ${store.bar shr 8 and 255}, ${store.bar and 255})")
        }
        phone.js(page, "HuoApp.say({ do: 'options' })")
        phone.find(By.res(app.packageName, "change"))
    }

    @Test fun the_session_is_kept_when_the_app_closes() {
        signIn()
        close()
        phone.start()
        val page = phone.page()
        assertTrue(phone.js(page, "location.pathname") != "/login")
    }

    private fun close() {
        val window = phone.front<MainActivity>()!!
        phone.screen { window.finishAndRemoveTask() }
        phone.until("it is closed") { phone.resumed() == null }
    }

    /** As another app does it: words and a file. */
    private fun share(title: String, words: String, name: String): android.net.Uri {
        val file = app.contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, ContentValues().apply {
            put(MediaStore.Downloads.DISPLAY_NAME, name); put(MediaStore.Downloads.MIME_TYPE, "text/markdown") })!!
        app.contentResolver.openOutputStream(file)!!.use { it.write("# Notes".toByteArray()) }
        phone.start(Intent(Intent.ACTION_SEND).setClassName(app, "io.github.marcobm1.huo.ShareDoor").setType("text/markdown")
            .putExtra(Intent.EXTRA_SUBJECT, title).putExtra(Intent.EXTRA_TEXT, words).putExtra(Intent.EXTRA_STREAM, file)
            .apply { clipData = ClipData.newRawUri(null, file) }.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION))
        return file
    }

    private fun box(page: Page) = phone.js(page, "document.querySelector('[data-text]')?.value").orEmpty()

    @Test fun what_another_app_shares_is_in_a_new_message() {
        val page = signIn()
        val file = share("A page", "https://example.com/a\nand a line", "notes.md")
        phone.until("the words are in the box") { "and a line" in box(page) }
        assertTrue(box(page).startsWith("A page"))
        phone.until("and the file beside them") { phone.js(page, "document.body.innerText").orEmpty().contains("notes.md") }
        phone.painted(page)
        phone.photo("light-shared")
        app.contentResolver.delete(file, null, null)
    }

    /** The chat then opens for the agent used last, which it does by changing its own address while it loads. */
    @Test fun what_is_shared_with_the_app_closed_is_not_lost() {
        val before = signIn()
        phone.screen { before.open("/chat") }
        phone.until("the chat") { phone.js(before, "document.readyState + !!document.querySelector('[data-agent-switch]')") == "completetrue" }
        phone.js(before, "(() => { const s = document.querySelector('[data-agent-switch]'); localStorage.setItem('baton-chat-agent', [...s.options].find((o) => o.value !== s.value).value); })()")
        close()
        val file = share("From outside", "with the app closed", "closed.md")
        val page = phone.page()
        phone.until("the words are in the box") { "with the app closed" in box(page) }
        phone.until("and the file beside them") { phone.js(page, "document.body.innerText").orEmpty().contains("closed.md") }
        app.contentResolver.delete(file, null, null)
    }
}
