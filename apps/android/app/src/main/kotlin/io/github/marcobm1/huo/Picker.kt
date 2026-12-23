package io.github.marcobm1.huo

import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.Intent
import android.net.Uri
import android.provider.MediaStore
import android.util.Log
import android.webkit.ValueCallback
import android.webkit.WebChromeClient
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.result.contract.ActivityResultContracts
import androidx.core.content.FileProvider
import java.io.File
import java.util.UUID

/** Files, photos and the camera for a "choose a file" of the page. The page sees only what he chooses. */
class Picker(private val activity: ComponentActivity) {
    private var give: ValueCallback<Array<Uri>>? = null
    private var photo: File? = null

    private val open = activity.registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result ->
        val taken = photo?.takeIf { it.length() > 0 }?.let { FileProvider.getUriForFile(activity, authority(), it) }
        val chosen = if (result.resultCode == Activity.RESULT_OK) chosen(result.data) ?: taken?.let { arrayOf(it) } else null
        give?.onReceiveValue(chosen)
        give = null
        photo = null
    }

    private fun authority() = "${activity.packageName}.photos"

    private fun chosen(data: Intent?): Array<Uri>? {
        val several = data?.clipData?.let { clip -> (0 until clip.itemCount).mapNotNull { clip.getItemAt(it).uri } }.orEmpty()
        val all = several.ifEmpty { listOfNotNull(data?.data) }
        // "content" only: a "file:" from another app could name one of this app's own.
        return all.filter { it.scheme == "content" }.toTypedArray().takeIf { it.isNotEmpty() }
    }

    fun ask(wants: WebChromeClient.FileChooserParams, give: ValueCallback<Array<Uri>>): Boolean {
        this.give?.onReceiveValue(null)
        this.give = give
        val types = wants.acceptTypes.orEmpty().flatMap { it.split(',') }.map { it.trim() }.filter { it.isNotEmpty() }
        val camera = if (types.isEmpty() || types.any { it.startsWith("image/") || it == "*/*" }) camera() else null
        val start = if (wants.isCaptureEnabled && camera != null) camera else {
            // Endings such as ".md" have no type that Android knows: then any file is offered, and the page says what it takes.
            val known = types.filter { '/' in it }.takeIf { it.size == types.size && it.isNotEmpty() }
            val files = Intent(Intent.ACTION_GET_CONTENT).addCategory(Intent.CATEGORY_OPENABLE)
                .setType(known?.singleOrNull() ?: "*/*")
                .putExtra(Intent.EXTRA_ALLOW_MULTIPLE, wants.mode == WebChromeClient.FileChooserParams.MODE_OPEN_MULTIPLE)
            if (known != null && known.size > 1) files.putExtra(Intent.EXTRA_MIME_TYPES, known.toTypedArray())
            Intent.createChooser(files, null).apply { if (camera != null) putExtra(Intent.EXTRA_INITIAL_INTENTS, arrayOf(camera)) }
        }
        return try {
            open.launch(start)
            true
        } catch (error: ActivityNotFoundException) {
            Log.w(TAG, "nothing to choose files with: ${error.javaClass.simpleName}")
            Toast.makeText(activity, R.string.nothing_opens, Toast.LENGTH_LONG).show()
            this.give = null
            false
        }
    }

    /** The camera's own app takes it, so this one needs no permission for the camera. */
    private fun camera(): Intent {
        val folder = File(activity.cacheDir, "photos").apply { mkdirs() }
        folder.listFiles()?.filter { System.currentTimeMillis() - it.lastModified() > 86_400_000 }?.forEach { it.delete() }
        val file = File(folder, "photo-${UUID.randomUUID()}.jpg").also { photo = it }
        val uri = FileProvider.getUriForFile(activity, authority(), file)
        return Intent(MediaStore.ACTION_IMAGE_CAPTURE).putExtra(MediaStore.EXTRA_OUTPUT, uri)
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION)
            .apply { clipData = android.content.ClipData.newRawUri(null, uri) }
    }
}
