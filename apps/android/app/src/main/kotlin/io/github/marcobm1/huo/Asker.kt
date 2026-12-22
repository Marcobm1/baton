package io.github.marcobm1.huo

import android.util.Log
import android.webkit.CookieManager
import io.github.marcobm1.huo.core.Address
import io.github.marcobm1.huo.core.Answer
import io.github.marcobm1.huo.core.Transport
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

/** Asks Huo for the feed with the session of the page: its cookie, in the WebView's own storage. */
class Asker(private val address: Address, private val agent: String) : Transport {
    @Volatile private var going: HttpURLConnection? = null

    override fun get(path: String, wait: Int): Answer {
        val url = address.url(path)
        val cookies = CookieManager.getInstance()
        val session = cookies.getCookie(url) ?: ""
        val connection = URL(url).openConnection() as HttpURLConnection
        going = connection
        return try {
            connection.connectTimeout = 15_000
            connection.readTimeout = (wait + 15) * 1000
            connection.instanceFollowRedirects = false          // the cookie goes to Huo and nowhere else
            connection.useCaches = false
            connection.setRequestProperty("User-Agent", agent)
            connection.setRequestProperty("Accept", "application/json")
            if (session.isNotEmpty()) connection.setRequestProperty("Cookie", session)
            val status = connection.responseCode
            // Huo renews a session that is used: the new cookie is kept as the browser would.
            connection.headerFields.filterKeys { it.equals("Set-Cookie", ignoreCase = true) }.values.flatten().forEach { cookies.setCookie(url, it) }
            Answer(status, if (status == 200) connection.inputStream.use { String(it.readNBytesUpTo(LARGEST), Charsets.UTF_8) } else "")
        } catch (error: IOException) {
            Log.i(TAG, "feed: ${error.javaClass.simpleName}")
            Answer(0)
        } finally {
            going = null
            connection.disconnect()
        }
    }

    /** Lets go of a question that waits on a network that is no longer there. */
    fun drop() { going?.disconnect() }

    private companion object {
        const val LARGEST = 2 * 1024 * 1024

        fun java.io.InputStream.readNBytesUpTo(most: Int): ByteArray {
            val out = java.io.ByteArrayOutputStream()
            val piece = ByteArray(16 * 1024)
            while (out.size() < most) {
                val n = read(piece)
                if (n < 0) return out.toByteArray()
                out.write(piece, 0, n)
            }
            throw IOException("an answer larger than $most bytes")
        }
    }
}
