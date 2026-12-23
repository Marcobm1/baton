package io.github.marcobm1.huo

import android.util.Log
import android.webkit.CookieManager
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.uiautomator.By
import io.github.marcobm1.huo.core.UpdateState
import java.io.IOException
import java.net.InetSocketAddress
import java.net.Socket
import org.junit.Test
import org.junit.runner.RunWith

/** What tests/emulator.sh runs one by one and finishes by itself, from outside the app. */
@RunWith(AndroidJUnit4::class)
class LastTest {
    private val phone = Phone

    /** Before the phone starts again: the script then sends a notice and looks for it in the shade. */
    @Test fun leaves_it_listening() {
        phone.tell("reset")
        phone.shell("pm grant ${phone.app.packageName} android.permission.POST_NOTIFICATIONS")
        phone.fresh(notices = Store.Notices.NOW)
        phone.start()
        phone.page("/chat")
        phone.until("the service waits") { phone.world().getJSONArray("asked").toString().contains("wait=50") }
        phone.screen { CookieManager.getInstance().flush() }
    }

    /** Says yes to Android's question. This process ends when the new version takes its place: the script looks at the number. */
    @Test fun installs_the_new_version() {
        phone.shell("appops set ${phone.app.packageName} REQUEST_INSTALL_PACKAGES allow")
        phone.fresh()
        phone.start()
        phone.page("/chat")
        Updater.on = true
        Updater.base = phone.OUTSIDE + "/release/"
        Updater.check(phone.app)
        phone.until("it is found") { Updater.state.state == UpdateState.State.AVAILABLE }
        phone.screen { Updater.download(phone.app) }
        phone.until("it is here") { Updater.state.state == UpdateState.State.READY }
        phone.screen { Updater.install(phone.app) }
        val yes = phone.find(By.text(java.util.regex.Pattern.compile("Update|Install", java.util.regex.Pattern.CASE_INSENSITIVE)), "Android's question")
        phone.photo("fake-install")
        yes.click()
        Thread.sleep(20_000)
        throw AssertionError("still the old version: ${Updater.state}")
    }

    /**
     * Only asks through the VPN of Tunnel.java; the script reads whether the question went out. The other question, to the
     * computer of the emulator, is the proof that Android does close the local network to this app.
     */
    @Test fun asks_through_a_vpn() {
        val local = try {
            Socket().use { it.connect(InetSocketAddress("10.0.2.2", 8790), 4000) }
            "open"
        } catch (error: IOException) {
            "closed: ${error.message}"
        }
        Log.i("HuoTunnel", "the local network is $local")
        try {
            Socket().use { it.connect(InetSocketAddress("100.100.100.100", 443), 4000) }
        } catch (_: IOException) {
            // silent: nobody is there; what matters is whether it was sent
        }
    }
}
