package io.github.marcobm1.huo

import android.content.ContentResolver
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.provider.OpenableColumns
import android.util.Log
import android.webkit.WebResourceResponse
import androidx.core.content.IntentCompat
import java.io.FileNotFoundException
import java.util.UUID
import org.json.JSONArray
import org.json.JSONObject

/**
 * What another app shares with Huo. The web app gets it as a form that the browser sends to `/share`, which its service
 * worker takes (docs/offline-and-share.md). Here the same form is made in the page and sent the same way; the files reach
 * the page through an address that only exists inside this WebView, once, under a name nobody can guess.
 */
class Shared private constructor(private val title: String, private val text: String, private val files: List<One>) {
    private class One(val uri: Uri, val name: String, val type: String)

    private val folder = "/.huo-app/shared/${UUID.randomUUID()}/"

    private var tries = 0

    /** Whether to give it once more: a page that never takes it must not get it for ever. */
    fun again(): Boolean = tries++ < 4

    /** The answer to a request of the page for one of the files, or null when [link] is not one. */
    fun file(resolver: ContentResolver, link: String): WebResourceResponse? {
        if (!link.startsWith(folder)) return null
        val one = link.removePrefix(folder).toIntOrNull()?.let(files::getOrNull)
        val stream = try {
            one?.let { resolver.openInputStream(it.uri) }
        } catch (error: FileNotFoundException) {
            null.also { Log.w(TAG, "a shared file is gone: ${error.javaClass.simpleName}") }
        } catch (error: SecurityException) {
            null.also { Log.w(TAG, "a shared file may not be read: ${error.javaClass.simpleName}") }
        }
        val headers = mapOf("Cache-Control" to "no-store")
        return if (one == null || stream == null) WebResourceResponse("text/plain", "utf-8", 404, "Not Found", headers, "".byteInputStream())
        else WebResourceResponse(one.type, null, 200, "OK", headers, stream)
    }

    /** Runs in Huo's page. Without a service worker (it needs https) only the words can go, in the address. */
    fun script(): String {
        val given = JSONObject().put("id", folder).put("title", title).put("text", text).put("files", JSONArray(files.mapIndexed { i, one ->
            JSONObject().put("at", folder + i).put("name", one.name).put("type", one.type)
        }))
        return "($SCRIPT)($given);"
    }

    companion object {
        private const val MOST = 20

        fun from(context: Context, intent: Intent): Shared? {
            val uris = when (intent.action) {
                Intent.ACTION_SEND -> listOfNotNull(IntentCompat.getParcelableExtra(intent, Intent.EXTRA_STREAM, Uri::class.java))
                Intent.ACTION_SEND_MULTIPLE -> IntentCompat.getParcelableArrayListExtra(intent, Intent.EXTRA_STREAM, Uri::class.java).orEmpty()
                else -> return null
            }
            val title = (intent.getStringExtra(Intent.EXTRA_SUBJECT) ?: intent.getStringExtra(Intent.EXTRA_TITLE)).orEmpty().take(1000)
            val text = intent.getCharSequenceExtra(Intent.EXTRA_TEXT)?.toString().orEmpty().take(100_000)
            // Only another app's documents: never a path, nor this app's own files.
            val files = uris.filter { it.scheme == "content" && it.authority?.startsWith(context.packageName) == false }.take(MOST).map { describe(context, it, intent.type) }
            return if (files.isEmpty() && title.isBlank() && text.isBlank()) null else Shared(title, text, files)
        }

        private fun describe(context: Context, uri: Uri, said: String?): One {
            val name = try {
                context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { if (it.moveToFirst()) it.getString(0) else null }
            } catch (error: RuntimeException) {         // another app's code: it can fail as it likes
                null.also { Log.w(TAG, "a shared file has no name: ${error.javaClass.simpleName}") }
            }
            val type = context.contentResolver.getType(uri) ?: said?.takeIf { '*' !in it } ?: "application/octet-stream"
            return One(uri, name?.substringAfterLast('/')?.take(200)?.ifBlank { null } ?: "file", type)
        }

        private val SCRIPT = """
            async function (given) {
              if (window.huoAppShared === given.id) return;             // this same page already has it in hand
              window.huoAppShared = given.id;
              const words = [given.title, given.text].filter(Boolean).join("\n\n");
              const without = () => location.assign(given.files.length ? "/chat?shared=0" : "/chat?prompt=" + encodeURIComponent(words));
              try {
                const worker = navigator.serviceWorker;
                if (!worker) return without();
                await Promise.race([worker.ready, new Promise((_, no) => setTimeout(no, 10000, new Error("no worker")))]);
                const form = document.createElement("form"), bag = new DataTransfer();
                form.method = "post"; form.action = "/share"; form.enctype = "multipart/form-data"; form.hidden = true;
                for (const name of ["title", "text"]) {
                  const box = document.createElement("textarea");
                  box.name = name; box.value = given[name]; form.append(box);
                }
                for (const one of given.files) {
                  const got = await fetch(one.at);
                  if (got.ok) bag.items.add(new File([await got.blob()], one.name, { type: one.type }));
                }
                if (bag.files.length) {
                  const files = document.createElement("input");
                  files.type = "file"; files.name = "files"; files.multiple = true; files.files = bag.files; form.append(files);
                }
                document.documentElement.append(form);
                form.submit();
              } catch (error) { console.warn("Huo app: shared", error); without(); }
            }
        """.trimIndent()
    }
}
