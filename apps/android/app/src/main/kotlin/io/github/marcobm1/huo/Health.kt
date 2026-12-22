package io.github.marcobm1.huo

import io.github.marcobm1.huo.core.Address
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.net.UnknownHostException
import javax.net.ssl.SSLException

/** Whether Huo is there, and if not, why, in words that say what to look at. */
enum class Health(val words: Int) {
    GOOD(0),
    NO_NAME(R.string.why_no_name),          // Tailscale is off on the phone, or the name is wrong
    SILENT(R.string.why_silent),            // the PC sleeps, or Tailscale is off on one side
    NOT_SAFE(R.string.why_not_safe),
    NOT_RUNNING(R.string.why_not_running),  // the PC answers, Huo does not
    NOT_HUO(R.string.why_not_huo),
    DIED(R.string.why_died);                // not Huo's fault: the WebView's own process ended twice

    companion object {
        private const val PATIENCE = 6000

        /** GET /healthz. Huo marks its own answers with X-Huo, so a proxy's page does not count. */
        fun check(address: Address): Health {
            val connection = URL(address.url("/healthz")).openConnection() as HttpURLConnection
            return try {
                connection.connectTimeout = PATIENCE
                connection.readTimeout = PATIENCE
                connection.instanceFollowRedirects = false
                connection.useCaches = false
                val status = connection.responseCode
                val own = connection.getHeaderField("X-Huo") != null
                when {
                    own && status == 200 -> GOOD
                    own || status in 502..504 -> NOT_RUNNING
                    else -> NOT_HUO
                }
            } catch (_: UnknownHostException) {
                NO_NAME
            } catch (_: SSLException) {
                NOT_SAFE
            } catch (_: IOException) {
                SILENT
            } finally {
                connection.disconnect()
            }
        }
    }
}
