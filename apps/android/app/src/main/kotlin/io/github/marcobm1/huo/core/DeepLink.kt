package io.github.marcobm1.huo.core

import java.net.URLDecoder

/** `huo://open?address=…&path=…` (docs/apps.md). Anyone can write one: this only says what it asks for. */
class DeepLink private constructor(val address: Address, val link: String?) {
    companion object {
        private val SHAPE = Regex("^huo://open/?\\?([^#]*)$", RegexOption.IGNORE_CASE)
        private val PAIR = Regex("^/pair#[A-Za-z0-9_-]{20,64}$")

        fun read(uri: String?, plainHttp: Boolean): DeepLink? {
            val query = SHAPE.matchEntire(uri.orEmpty())?.groupValues?.get(1) ?: return null
            val said = mutableMapOf<String, String>()
            for (part in query.split('&').filter { it.isNotEmpty() }) {
                val value = try {
                    URLDecoder.decode(part.substringAfter('=', ""), "UTF-8")
                } catch (_: IllegalArgumentException) {
                    return null
                }
                if (said.put(part.substringBefore('='), value) != null) return null      // said twice: which one?
            }
            val address = Address.typed(said["address"].orEmpty(), plainHttp) as? Address.Typed.Good ?: return null
            val link = said["path"]                 // none: the page that is open, or the first one
            return if (link == null || link == "/" || PAIR.matches(link)) DeepLink(address.address, link) else null
        }
    }
}
