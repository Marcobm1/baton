package io.github.marcobm1.huo.core

/** Rules for the addresses that come from the page, from a notice or from another app. */
object Links {
    private const val LONGEST = 4000

    /** The page that opens when nothing says one. */
    const val START = "/chat"

    /** Where a link that the page follows goes. */
    enum class Way { HERE, OUTSIDE, DEEP, NOWHERE }

    /** [link] when it is a page of Huo: one "/" first. Two would be another computer's name. */
    fun own(link: String?): String? = link?.takeIf {
        it.length in 1..LONGEST && it[0] == '/' && (it.length == 1 || (it[1] != '/' && it[1] != '\\')) && it.none { c -> c < ' ' || c == '\u007f' }
    }

    /** Whether [link] is where he signs in. */
    fun door(link: String): Boolean = link.substringBefore('#').substringBefore('?') in setOf("/login", "/pair")

    /** Whether [link] is the new conversation that opens with what another app shared (Shared.kt). */
    fun tookShare(link: String): Boolean =
        link.substringBefore('?') == "/chat" && link.substringBefore('#').substringAfter('?', "").split('&').any { it.startsWith("shared=") || it.startsWith("prompt=") }

    fun way(url: String, huo: Address): Way = when {
        huo.owns(url) -> Way.HERE
        Address.of(url) != null -> Way.OUTSIDE
        url.substringBefore(':').lowercase() in setOf("mailto", "tel") -> Way.OUTSIDE
        url.startsWith("huo:", ignoreCase = true) -> Way.DEEP
        else -> Way.NOWHERE             // intent:, file:, content:, javascript: and whatever comes next
    }

    /** Whether two links show the same page: the same conversation, or the same address without its "#…". */
    fun same(a: String, b: String): Boolean {
        if (a.isEmpty() || b.isEmpty()) return false
        val one = a.substringBefore('#')
        val other = b.substringBefore('#')
        if (one == other) return true
        val thread = thread(one)
        return thread != null && one.substringBefore('?') == other.substringBefore('?') && thread == thread(other)
    }

    private fun thread(link: String): String? =
        link.substringAfter('?', "").split('&').firstOrNull { it.startsWith("thread=") }?.removePrefix("thread=")?.takeIf { it.isNotEmpty() }
}
