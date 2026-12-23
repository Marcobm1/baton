package io.github.marcobm1.huo.core

import org.json.JSONObject

/** One notice of the feed. Its texts are shown as they are, never run nor opened by themselves. */
data class Notice(
    val id: Long, val at: Double, val title: String, val body: String, val link: String, val tag: String,
    val asks: Boolean, val short: Boolean, val silent: Boolean, val again: Boolean,
) {
    enum class Channel { ASKS, ANSWERS, UPDATES }

    /** Where it goes: a notice of the same subject takes the place of the one before. */
    val key: String get() = tag.ifEmpty { "id-$id" }

    val channel: Channel get() = when {
        asks -> Channel.ASKS
        tag.startsWith("update") -> Channel.UPDATES
        else -> Channel.ANSWERS
    }

    /** Ordinary answers only if he wants every one; and never the page that is in front of him. */
    fun wanted(everyAnswer: Boolean, viewing: String): Boolean = (everyAnswer || asks || !short) && !Links.same(link, viewing)

    companion object {
        fun read(from: JSONObject): Notice? {
            val title = from.optString("title").take(300)
            val body = from.optString("body").take(4000)
            if (title.isBlank() && body.isBlank()) return null
            return Notice(
                id = from.optLong("id"), at = from.optDouble("at", 0.0), title = title, body = body,
                link = Links.own(from.optString("link")) ?: Links.START, tag = from.optString("tag").take(120),
                asks = from.optBoolean("asks"), short = from.optBoolean("short"),
                silent = from.optBoolean("silent"), again = from.optBoolean("again"),
            )
        }
    }
}
