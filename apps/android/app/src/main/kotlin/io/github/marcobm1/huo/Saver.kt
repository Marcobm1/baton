package io.github.marcobm1.huo

import android.app.DownloadManager
import android.content.ContentValues
import android.content.Context
import android.os.Environment
import android.provider.MediaStore
import android.util.Base64
import android.util.Log
import android.webkit.CookieManager
import android.webkit.URLUtil
import android.widget.Toast
import androidx.core.net.toUri
import java.io.IOException
import org.json.JSONException
import org.json.JSONObject

/** Puts in Downloads what the page offers to save. */
object Saver {
    private const val LARGEST = 25 * 1024 * 1024

    /** A file of Huo: Android's own download manager gets it, with the session. Never call it with another origin. */
    fun fetch(context: Context, url: String, agent: String, disposition: String?, type: String?) {
        val name = clean(URLUtil.guessFileName(url, disposition, type))
        val wanted = DownloadManager.Request(url.toUri()).setTitle(name).setMimeType(type)
            .addRequestHeader("User-Agent", agent)
            .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
            .setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS, name)
        CookieManager.getInstance().getCookie(url)?.let { wanted.addRequestHeader("Cookie", it) }
        context.getSystemService(DownloadManager::class.java).enqueue(wanted)
        Toast.makeText(context, context.getString(R.string.saving, name), Toast.LENGTH_SHORT).show()
    }

    /** A file that the page made itself (a table, an answer as Markdown): it has no address that Android could ask for. */
    fun keep(context: Context, message: String?) = Work.aside("saving a file") {
        val name = try {
            val said = JSONObject(message.orEmpty())
            if (said.has("failed")) throw IOException(said.optString("failed"))
            val bytes = Base64.decode(said.optString("data"), Base64.DEFAULT)
            clean(said.optString("name")).also { write(context, it, said.optString("type").substringBefore(';'), bytes) }
        } catch (error: JSONException) {
            null.also { Log.w(TAG, "not saved: ${error.javaClass.simpleName}") }
        } catch (error: IllegalArgumentException) {
            null.also { Log.w(TAG, "not saved: ${error.javaClass.simpleName}") }
        } catch (error: IOException) {
            null.also { Log.w(TAG, "not saved: ${error.message}") }
        }
        Work.screen { Toast.makeText(context, if (name == null) context.getString(R.string.not_saved) else context.getString(R.string.saved, name), Toast.LENGTH_LONG).show() }
    }

    private fun write(context: Context, name: String, type: String, bytes: ByteArray) {
        val resolver = context.contentResolver
        val row = ContentValues().apply {
            put(MediaStore.Downloads.DISPLAY_NAME, name)
            if (type.isNotEmpty()) put(MediaStore.Downloads.MIME_TYPE, type)
            put(MediaStore.Downloads.IS_PENDING, 1)
        }
        val uri = resolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, row) ?: throw IOException("Android gave no place for it")
        try {
            (resolver.openOutputStream(uri) ?: throw IOException("Android gave no file for it")).use { it.write(bytes) }
            resolver.update(uri, ContentValues().apply { put(MediaStore.Downloads.IS_PENDING, 0) }, null, null)
        } catch (error: IOException) {
            resolver.delete(uri, null, null)
            throw error
        }
    }

    private fun clean(name: String): String =
        name.replace(Regex("[\\\\/:*?\"<>|\\p{Cntrl}]"), "_").trim('.', ' ').take(120).ifEmpty { "huo" }

    /** The page's side: a link to a "blob:" that is pressed is sent here instead. The object it uses is taken out of the page's sight. */
    val SCRIPT = """
        (() => {
          const app = window.HuoShellSave;
          if (!app || window.top !== window) return;
          try { delete window.HuoShellSave; } catch (error) {}
          const say = (what) => app.postMessage(JSON.stringify(what));
          const keep = (link) => {
            if (!link || !link.hasAttribute("download") || !/^(blob|data):/.test(link.href)) return false;
            const name = link.getAttribute("download");
            fetch(link.href).then((got) => got.blob()).then((blob) => {
              if (blob.size > $LARGEST) { say({ failed: "too large" }); return; }
              const reader = new FileReader();
              reader.onload = () => say({ name, type: blob.type, data: String(reader.result).split(",")[1] || "" });
              reader.onerror = () => say({ failed: "not read" });
              reader.readAsDataURL(blob);
            }).catch((error) => say({ failed: String(error) }));
            return true;
          };
          window.addEventListener("click", (event) => {
            const link = event.target && event.target.closest ? event.target.closest("a[download]") : null;
            if (keep(link)) event.preventDefault();
          }, true);
          const press = HTMLAnchorElement.prototype.click;
          HTMLAnchorElement.prototype.click = function () {
            if (!this.isConnected && keep(this)) return;
            press.call(this);
          };
        })();
    """.trimIndent()
}
