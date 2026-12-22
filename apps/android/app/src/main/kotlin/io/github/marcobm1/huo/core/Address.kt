package io.github.marcobm1.huo.core

/** The one Huo this app opens: scheme, host and port, and nothing after them. */
data class Address(val scheme: String, val host: String, val port: Int) {
    val origin: String get() = "$scheme://$host" + if (port == usual(scheme)) "" else ":$port"

    fun url(link: String): String = origin + link

    /** Whether [url] is a page of this Huo. */
    fun owns(url: String?): Boolean = url != null && of(url) == this

    /** What of [url] comes after the origin, or "" when it is not this Huo's. */
    fun link(url: String?): String {
        if (url == null || !owns(url)) return ""
        val rest = SHAPE.matchEntire(url)?.groupValues?.get(3).orEmpty()
        return if (rest.startsWith("/")) rest else "/$rest"
    }

    sealed interface Typed {
        data class Good(val address: Address) : Typed
        data object NotOne : Typed
        data object NotSafe : Typed
    }

    companion object {
        private val SHAPE = Regex("^([A-Za-z][A-Za-z0-9+.-]*)://([^/?#\\\\]*)([/?#\\\\].*)?$", RegexOption.DOT_MATCHES_ALL)
        private val HOST = Regex("^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*$")

        /** Where the computer that runs an emulator is, and this phone itself: only in the debug build. */
        private val PLAIN = setOf("10.0.2.2", "localhost", "127.0.0.1")

        private fun usual(scheme: String) = if (scheme == "https") 443 else 80

        /** The origin of an http or https address, or null. */
        fun of(url: String): Address? {
            val (scheme, authority) = SHAPE.matchEntire(url)?.destructured ?: return null
            val kind = scheme.lowercase()
            if (kind != "https" && kind != "http") return null
            val at = authority.lastIndexOf(':')
            val port = if (at < 0) usual(kind) else authority.substring(at + 1).takeIf { it.length in 1..5 && it.all { c -> c in '0'..'9' } }?.toInt() ?: return null
            val host = (if (at < 0) authority else authority.substring(0, at)).lowercase().removeSuffix(".")
            if (port !in 1..65535 || host.length > 253 || !HOST.matches(host)) return null
            return Address(kind, host, port)
        }

        /** What he wrote or pasted: any page of his Huo will do, and https:// may be missing. */
        fun typed(text: String, plainHttp: Boolean): Typed {
            val said = text.trim()
            val found = of(if ("://" in said) said else "https://$said") ?: return Typed.NotOne
            val safe = found.scheme == "https" || (plainHttp && found.host in PLAIN)
            return if (safe) Typed.Good(found) else Typed.NotSafe
        }
    }
}
