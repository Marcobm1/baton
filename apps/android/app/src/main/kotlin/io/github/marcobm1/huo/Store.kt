package io.github.marcobm1.huo

import android.content.Context
import android.content.SharedPreferences
import androidx.core.content.edit
import io.github.marcobm1.huo.core.Address
import io.github.marcobm1.huo.core.Position

/** What the app remembers. The session is not here: it is a cookie, in the WebView's own storage. */
class Store(context: Context) {
    enum class Notices { OFF, NOW, QUARTER }

    private val kept: SharedPreferences = context.applicationContext.getSharedPreferences("huo", Context.MODE_PRIVATE)

    var address: Address?
        get() = kept.getString("address", null)?.let(Address::of)
        set(value) = kept.edit {
            // Another Huo: what was read of the one before says nothing about it.
            if (value?.origin != kept.getString("address", null)) {
                remove("last").remove("state").remove("stopped").remove("asked").remove("answered")
            }
            putString("address", value?.origin)
        }

    /** Every 15 minutes until he chooses, which [picked] says. */
    var notices: Notices
        get() = Notices.entries.firstOrNull { it.name == kept.getString("notices", null) } ?: Notices.QUARTER
        set(value) = kept.edit { putString("notices", value.name).putBoolean("picked", true) }

    val picked: Boolean get() = kept.getBoolean("picked", false)

    var everyAnswer: Boolean
        get() = kept.getBoolean("every", true)
        set(value) = kept.edit { putBoolean("every", value) }

    var position: Position
        get() = Position(kept.getString("last", "").orEmpty(), kept.getString("state", "").orEmpty())
        set(value) = kept.edit { putString("last", value.last).putString("state", value.state) }

    /** Why nobody asks for notices: "" (somebody does), "out" (nobody signed in) or "looks" (this phone only looks). */
    var stopped: String
        get() = kept.getString("stopped", "").orEmpty()
        set(value) = kept.edit { putString("stopped", value) }

    var waiting: Int
        get() = kept.getInt("waiting", 0)
        set(value) = kept.edit { putInt("waiting", value) }

    /** When Huo was last asked for notices, and when it last answered. */
    var asked: Long
        get() = kept.getLong("asked", 0)
        set(value) = kept.edit { putLong("asked", value) }
    var answered: Long
        get() = kept.getLong("answered", 0)
        set(value) = kept.edit { putLong("answered", value) }

    /** The page's own name for this browser: the feed says the same one, so Huo sees one device. */
    var agent: String
        get() = kept.getString("agent", null) ?: "HuoApp/${BuildConfig.VERSION_NAME} (Android)"
        set(value) = kept.edit { putString("agent", value) }

    /** How the page looked, so that the next start is painted at once: its bar's colour, and whether it is dark. */
    var bar: Int
        get() = kept.getInt("bar", 0)
        set(value) = kept.edit { putInt("bar", value) }
    var dark: Boolean
        get() = kept.getBoolean("dark", false)
        set(value) = kept.edit { putBoolean("dark", value) }

    /** The newest version of the app that a notice already told. */
    var told: Long
        get() = kept.getLong("told", 0)
        set(value) = kept.edit { putLong("told", value) }

    fun forget() = kept.edit { clear() }
}
