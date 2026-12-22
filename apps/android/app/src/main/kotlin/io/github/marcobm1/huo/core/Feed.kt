package io.github.marcobm1.huo.core

import java.net.URLEncoder
import org.json.JSONException
import org.json.JSONObject

/** How Huo answered: [status] 0 when it was not reached. */
class Answer(val status: Int, val body: String = "")

fun interface Transport {
    /** GET [path] of Huo, which may take [wait] seconds to answer. */
    fun get(path: String, wait: Int): Answer
}

/** How far this phone has read. */
data class Position(val last: String = "", val state: String = "")

/** What to do after an answer of `GET /api/app/feed` (docs/apps.md). */
sealed interface Turn {
    data class News(val notices: List<Notice>, val waiting: Int) : Turn
    data class Failed(val pause: Long) : Turn
    data object SignedOut : Turn
    data object OnlyLooks : Turn
}

class Feed(var position: Position) {
    private var failures = 0

    fun path(wait: Int): String {
        val query = buildList {
            if (position.last.isNotEmpty()) add("after=" + URLEncoder.encode(position.last, "UTF-8"))
            if (position.state.isNotEmpty()) add("state=" + URLEncoder.encode(position.state, "UTF-8"))
            add("wait=${wait.coerceIn(0, 50)}")
        }
        return "/api/app/feed?" + query.joinToString("&")
    }

    /** The network is back: the next failure is the first again. */
    fun fresh() { failures = 0 }

    fun took(answer: Answer): Turn {
        if (answer.status == 401) return Turn.SignedOut
        if (answer.status == 403) return Turn.OnlyLooks
        val said = if (answer.status == 200) parse(answer.body) else null
        if (said == null) {
            failures++
            return Turn.Failed(pause(failures))
        }
        failures = 0
        val first = position.last.isEmpty()
        position = Position(said.optString("last").ifEmpty { position.last }, said.optString("state"))
        return Turn.News(if (first) emptyList() else notices(said), said.optInt("waiting").coerceAtLeast(0))
    }

    private fun parse(body: String): JSONObject? = try {
        JSONObject(body).takeIf { it.has("last") }
    } catch (_: JSONException) {
        null                            // a proxy's page, or half an answer: it counts as a failure
    }

    /** The last of each subject, and not a wall of them after a night with the phone off. */
    private fun notices(said: JSONObject): List<Notice> {
        val list = said.optJSONArray("notices") ?: return emptyList()
        val kept = LinkedHashMap<String, Notice>()
        for (i in 0 until list.length()) {
            val one = list.optJSONObject(i)?.let(Notice::read) ?: continue
            val before = kept.remove(one.key)
            kept[one.key] = if (before != null && before.again) one.copy(again = true) else one
        }
        return kept.values.toList().takeLast(MOST)
    }

    companion object {
        private const val MOST = 20

        /** 2, 4, 8… up to 60 seconds. */
        fun pause(failures: Int): Long = (1000L shl failures.coerceIn(1, 6)).coerceAtMost(60_000)
    }
}

/** Asks again and again until told to stop. The clock and the waiting come from outside, so a test takes no time. */
class FeedLoop(
    private val feed: Feed,
    private val transport: Transport,
    private val clock: () -> Long,
    private val pause: (Long) -> Unit,
    private val news: (Turn.News) -> Unit,
    private val failed: () -> Unit = {},
) {
    enum class End { STOPPED, SIGNED_OUT, ONLY_LOOKS }

    fun run(goesOn: () -> Boolean): End {
        while (goesOn()) {
            val began = clock()
            val turn = feed.took(transport.get(feed.path(WAIT), WAIT))
            if (!goesOn()) return End.STOPPED
            when (turn) {
                Turn.SignedOut -> return End.SIGNED_OUT
                Turn.OnlyLooks -> return End.ONLY_LOOKS
                is Turn.Failed -> { failed(); pause(turn.pause) }
                is Turn.News -> {
                    news(turn)
                    // A server that does not wait must not turn this into a thousand questions a minute.
                    if (turn.notices.isEmpty() && clock() - began < QUICK) pause(QUICK)
                }
            }
        }
        return End.STOPPED
    }

    companion object {
        const val WAIT = 50
        private const val QUICK = 1000L
    }
}
