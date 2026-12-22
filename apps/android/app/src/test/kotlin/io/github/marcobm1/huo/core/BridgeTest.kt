package io.github.marcobm1.huo.core

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class BridgeTest {
    @Test fun `each message of the page`() {
        val said = mapOf(
            """{"do":"hello"}""" to Said.Hello,
            """{"do":"look","dark":true,"bar":"#131312","ink":"#e8e6df","high":44}""" to Said.Look(true, 0xFF131312.toInt()),
            """{"do":"badge","n":2}""" to Said.Badge(2),
            """{"do":"badge","n":-3}""" to Said.Badge(0),
            """{"do":"viewing","link":"/chat?thread=ab12"}""" to Said.Viewing("/chat?thread=ab12"),
            """{"do":"viewing","link":""}""" to Said.Viewing(""),
            """{"do":"check"}""" to Said.Check, """{"do":"download"}""" to Said.Download, """{"do":"install","new":1}""" to Said.Install,
            """{"do":"options"}""" to Said.Options,
        )
        for ((text, message) in said) assertEquals(text, message, Bridge.read(text))
    }

    @Test fun `anything else is not a message`() {
        for (text in listOf(null, "", "hello", "[]", "3", "{}", """{"do":"run","what":"rm"}""", """{"do":["hello"]}""", """{"do":"look","dark":true}""",
            """{"do":"look","dark":"yes","bar":"#131312"}""", """{"do":"look","dark":true,"bar":"red"}""", """{"do":"look","dark":true,"bar":"url(x)"}""",
            """{"do":"badge","n":"2"}""", """{"do":"viewing","link":"//evil.net"}""", """{"do":"viewing"}""")) {
            assertNull(text, Bridge.read(text))
        }
    }

    @Test fun `the state has the shape of the contract`() {
        val state = JSONObject(Bridge.state("0.1.42", UpdateState(UpdateState.State.DOWNLOADING, "0.1.43", 40)))
        assertEquals("android", state.getString("shell"))
        assertEquals("android", state.getString("os"))
        assertEquals("0.1.42", state.getString("version"))
        assertEquals("""{"state":"downloading","version":"0.1.43","percent":40,"error":""}""", state.getJSONObject("update").let {
            """{"state":"${it.getString("state")}","version":"${it.getString("version")}","percent":${it.getInt("percent")},"error":"${it.getString("error")}"}"""
        })
        assertEquals(listOf("current", "checking", "available", "downloading", "ready", "installing", "failed", "off"),
            UpdateState.State.entries.map { JSONObject(Bridge.state("1", UpdateState(it))).getJSONObject("update").getString("state") })
    }
}

class ReleaseTest {
    private val sum = "ab".repeat(32)
    private fun json(version: String = "0.1.43", code: String = "43", apk: String = "huo-0.1.43.apk", sha256: String = sum, size: String = "1000", notes: String = "\"New\"") =
        """{"version":"$version","code":$code,"apk":"$apk","sha256":"$sha256","size":$size,"notes":$notes}"""

    @Test fun `a release is read`() {
        assertEquals(Release("0.1.43", 43, "huo-0.1.43.apk", sum, 1000, "New"), Release.read(json()))
        assertEquals("a\nb", Release.read(json(notes = """["a","b"]"""))!!.notes)
        assertEquals("", Release.read(json(notes = "null"))!!.notes)
    }

    @Test fun `one that is not what it should be is no release`() {
        for (text in listOf("", "[]", "{}", "<html>", json(version = ""), json(version = "1 <b>"), json(code = "0"), json(code = "\"x\""), json(apk = "../evil.apk"), json(apk = "https://evil.net/a.apk"),
            json(apk = "a.exe"), json(sha256 = "abc"), json(size = "0"), json(size = "99999999999"))) {
            assertNull(text, Release.read(text))
        }
    }

    @Test fun `only a higher number is newer, and the file must be the one it says`() {
        val release = Release.read(json())!!
        assertEquals(listOf(true, false, false), listOf(42L, 43L, 44L).map(release::newerThan))
        assertNull(release.wrong(1000, sum.uppercase()))
        assertEquals(Release.Wrong.SIZE, release.wrong(999, sum))
        assertEquals(Release.Wrong.SUM, release.wrong(1000, "cd".repeat(32)))
    }
}
