package io.github.marcobm1.huo.core

import org.json.JSONException
import org.json.JSONObject

/** What the page says to the app (docs/apps.md). Anything else is not a message: null. */
sealed interface Said {
    data object Hello : Said
    data class Look(val dark: Boolean, val bar: Int) : Said
    data class Badge(val n: Int) : Said
    data class Viewing(val link: String) : Said
    data object Check : Said
    data object Download : Said
    data object Install : Said
    data object Options : Said
}

data class UpdateState(val state: State, val version: String = "", val percent: Int = 0, val error: String = "") {
    enum class State { CURRENT, CHECKING, AVAILABLE, DOWNLOADING, READY, INSTALLING, FAILED, OFF }
}

object Bridge {
    private val COLOUR = Regex("^#[0-9A-Fa-f]{6}$")

    fun read(text: String?): Said? {
        val said = try {
            JSONObject(text ?: return null)
        } catch (_: JSONException) {
            return null
        }
        return when (said.opt("do")) {
            "hello" -> Said.Hello
            "look" -> {
                val bar = said.opt("bar") as? String ?: return null
                if (!COLOUR.matches(bar)) return null
                Said.Look(said.opt("dark") as? Boolean ?: return null, 0xFF000000.toInt() or bar.substring(1).toInt(16))
            }
            "badge" -> Said.Badge((said.opt("n") as? Number ?: return null).toInt().coerceIn(0, 999))
            "viewing" -> {
                val link = said.opt("link") as? String ?: return null
                if (link.isEmpty()) Said.Viewing("") else Links.own(link)?.let { Said.Viewing(it) }
            }
            "check" -> Said.Check
            "download" -> Said.Download
            "install" -> Said.Install
            "options" -> Said.Options
            else -> null
        }
    }

    fun state(version: String, update: UpdateState): String = JSONObject()
        .put("shell", "android").put("version", version).put("os", "android")
        .put("update", JSONObject().put("state", update.state.name.lowercase()).put("version", update.version)
            .put("percent", update.percent).put("error", update.error))
        .toString()
}
