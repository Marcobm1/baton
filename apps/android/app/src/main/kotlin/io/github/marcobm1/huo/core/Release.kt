package io.github.marcobm1.huo.core

import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject

/** `latest.json` of the release `android`: the newest version of this app. */
data class Release(val version: String, val code: Long, val apk: String, val sha256: String, val size: Long, val notes: String) {
    fun newerThan(code: Long): Boolean = this.code > code

    /** Why the file that came is not the one the release says, or null when it is. */
    fun wrong(size: Long, sha256: String): Wrong? = when {
        size != this.size -> Wrong.SIZE
        !sha256.equals(this.sha256, ignoreCase = true) -> Wrong.SUM
        else -> null
    }

    enum class Wrong { SIZE, SUM }

    companion object {
        private val VERSION = Regex("^[0-9A-Za-z.+-]{1,40}$")
        private val APK = Regex("^[0-9A-Za-z][0-9A-Za-z._-]{0,120}\\.apk$")       // a name, never a path
        private val SUM = Regex("^[0-9A-Fa-f]{64}$")
        private const val LARGEST = 200L * 1024 * 1024

        fun read(text: String): Release? {
            val said = try {
                JSONObject(text)
            } catch (_: JSONException) {
                return null
            }
            val notes = when (val it = said.opt("notes")) {
                is JSONArray -> (0 until it.length()).joinToString("\n") { i -> it.optString(i) }
                is String -> it
                else -> ""
            }
            val release = Release(said.optString("version"), said.optLong("code"), said.optString("apk"),
                said.optString("sha256").lowercase(), said.optLong("size"), notes.trim().take(2000))
            return release.takeIf {
                VERSION.matches(it.version) && it.code in 1..Int.MAX_VALUE && APK.matches(it.apk) && SUM.matches(it.sha256) && it.size in 1..LARGEST
            }
        }
    }
}
