package io.github.marcobm1.huo.core

import io.github.marcobm1.huo.core.Address.Typed
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class AddressTest {
    private val huo = Address("https", "pc.example.ts.net", 443)

    private fun typed(text: String, plain: Boolean = false) = Address.typed(text, plain)

    @Test fun `what he types or pastes becomes the origin alone`() {
        for (text in listOf("pc.example.ts.net", " https://pc.example.ts.net/ ", "HTTPS://PC.Example.ts.net./chat?thread=a#b", "https://pc.example.ts.net:443")) {
            assertEquals(text, Typed.Good(huo), typed(text))
        }
        assertEquals("https://pc.example.ts.net:8443", (typed("pc.example.ts.net:8443/x") as Typed.Good).address.origin)
    }

    @Test fun `what is not an address is said to be so`() {
        for (text in listOf("", "   ", "https://", "https://a b", "ftp://pc", "javascript://x", "https://user@pc.net", "https://pc.net:0", "https://pc.net:99999", "https://pc.net:x", "https://-pc.net", "https://pc..net", "https://пк.net")) {
            assertEquals(text, Typed.NotOne, typed(text))
        }
    }

    @Test fun `http is only for the emulator, in the debug build`() {
        assertEquals(Typed.NotSafe, typed("http://pc.example.ts.net", plain = true))
        assertEquals(Typed.NotSafe, typed("http://10.0.2.2:8787"))
        assertEquals("http://10.0.2.2:8787", (typed("http://10.0.2.2:8787", plain = true) as Typed.Good).address.origin)
        assertEquals(Typed.NotSafe, typed("http://localhost.evil.net", plain = true))
    }

    @Test fun `only its own origin is Huo`() {
        assertTrue(huo.owns("https://pc.example.ts.net/chat?thread=ab#x"))
        assertTrue(huo.owns("https://PC.example.ts.net"))
        for (url in listOf("http://pc.example.ts.net/", "https://pc.example.ts.net:444/", "https://pc.example.ts.net.evil.net/", "https://pc.example.ts.net@evil.net/",
            "https://evil.net/https://pc.example.ts.net/", "https://evil.net\\@pc.example.ts.net/", "about:blank", "null", "")) {
            assertFalse(url, huo.owns(url))
        }
        assertFalse(huo.owns(null))
        assertNull(Address.of("blob:https://pc.example.ts.net/1"))
    }

    @Test fun `the link of a page is what comes after the origin`() {
        assertEquals("/chat?a=1#b", huo.link("https://pc.example.ts.net/chat?a=1#b"))
        assertEquals("/", huo.link("https://pc.example.ts.net"))
        assertEquals("", huo.link("https://evil.net/chat"))
        assertEquals("https://pc.example.ts.net/quotas", huo.url("/quotas"))
    }
}

class LinksTest {
    private val huo = Address("https", "pc.example.ts.net", 443)

    @Test fun `a link of Huo has one slash first`() {
        for (link in listOf("/", "/chat?thread=ab12", "/tasks/3#race")) assertEquals(link, Links.own(link))
        for (link in listOf(null, "", "chat", "//evil.net", "/\\evil.net", "https://evil.net", "/a\nb", "/\t/evil.net", "/" + "a".repeat(5000))) assertNull(link, Links.own(link))
    }

    @Test fun `which page took what was shared, and which one signs him in`() {
        for (link in listOf("/chat?shared=1", "/chat?agent=codex&shared=0", "/chat?prompt=a%20b#x")) assertTrue(link, Links.tookShare(link))
        for (link in listOf("", "/chat", "/chat?agent=codex", "/chat?thread=shared", "/tasks?shared=1", "/chat#shared=1")) assertFalse(link, Links.tookShare(link))
        for (link in listOf("/login", "/login?next=%2Fchat", "/pair#abc")) assertTrue(link, Links.door(link))
        for (link in listOf("", "/", "/chat?x=/login", "/pairs")) assertFalse(link, Links.door(link))
    }

    @Test fun `each link goes its way`() {
        val ways = mapOf(
            "https://pc.example.ts.net/chat" to Links.Way.HERE,
            "https://github.com/x" to Links.Way.OUTSIDE, "http://pc.example.ts.net/" to Links.Way.OUTSIDE, "mailto:a@b.c" to Links.Way.OUTSIDE,
            "huo://open?address=x" to Links.Way.DEEP,
            "intent://x#Intent;end" to Links.Way.NOWHERE, "file:///data/x" to Links.Way.NOWHERE, "content://x/y" to Links.Way.NOWHERE, "javascript:alert(1)" to Links.Way.NOWHERE,
        )
        for ((url, way) in ways) assertEquals(url, way, Links.way(url, huo))
    }

    @Test fun `the same conversation is the same page, however it is written`() {
        assertTrue(Links.same("/chat?thread=ab12", "/chat?agent=codex&thread=ab12#find=x"))
        assertTrue(Links.same("/tasks/3#race", "/tasks/3"))
        assertFalse(Links.same("/chat?thread=ab12", "/chat?thread=ab13"))
        assertFalse(Links.same("/chat?agent=codex", "/chat?agent=gemini"))
        assertFalse(Links.same("/chat?thread=a", "/tasks?thread=a"))
        assertFalse(Links.same("", ""))
    }
}

class DeepLinkTest {
    private val code = "a".repeat(32)
    private fun link(query: String) = "huo://open?$query"

    @Test fun `what the page of a QR code offers`() {
        val asks = DeepLink.read(link("address=https%3A%2F%2Fpc.example.ts.net&path=%2Fpair%23$code"), false)!!
        assertEquals("https://pc.example.ts.net", asks.address.origin)
        assertEquals("/pair#$code", asks.link)
        assertEquals("/", DeepLink.read(link("address=https%3A%2F%2Fpc.example.ts.net&path=%2F"), false)!!.link)
        assertNull("no page said: the one that is open stays", DeepLink.read(link("address=https%3A%2F%2Fpc.example.ts.net"), false)!!.link)
    }

    @Test fun `anything else is not one`() {
        for (uri in listOf(null, "", "huo://open", "huo://other?address=https%3A%2F%2Fpc.net", "https://open?address=https%3A%2F%2Fpc.net", link(""), link("path=%2F"),
            link("address=http%3A%2F%2Fpc.net"), link("address=https%3A%2F%2Fpc.net&path=%2Fsettings"), link("address=https%3A%2F%2Fpc.net&path=%2F%2Fevil.net"),
            link("address=https%3A%2F%2Fpc.net&path=%2Fpair%23short"), link("address=https%3A%2F%2Fpc.net&path=%2Fpair%23$code%2F..%2Fx"),
            link("address=https%3A%2F%2Fpc.net&address=https%3A%2F%2Fevil.net"), link("address=%zz"))) {
            assertNull(uri, DeepLink.read(uri, false))
        }
    }
}
