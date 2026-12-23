package io.github.marcobm1.huo.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

private fun notice(id: Int, tag: String = "", again: Boolean = false) =
    """{"id":$id,"at":1766448000.1,"title":"T$id","body":"B","link":"/chat?thread=t$id","tag":"$tag","asks":false,"short":false,"silent":false,"again":$again}"""

private fun answer(last: Int, vararg notices: String, state: String = "s$last", waiting: Int = 0) =
    Answer(200, """{"last":"$last","state":"$state","notices":[${notices.joinToString(",")}],"waiting":$waiting,"build":"x"}""")

class FeedTest {
    private fun news(feed: Feed, answer: Answer) = feed.took(answer) as Turn.News

    @Test fun `the first time only says where it is`() {
        val feed = Feed(Position())
        assertEquals("/api/app/feed?wait=0", feed.path(0))
        assertEquals(emptyList<Notice>(), news(feed, answer(184, notice(184), waiting = 2)).notices)
        assertEquals(Position("184", "s184"), feed.position)
        assertEquals("/api/app/feed?after=184&state=s184&wait=50", feed.path(90))
    }

    @Test fun `the state and the position are sent as they came, whatever they are`() {
        assertEquals("/api/app/feed?after=1%262&state=a+b&wait=0", Feed(Position("1&2", "a b")).path(0))
    }

    @Test fun `what is new is told once, the last of each subject`() {
        val feed = Feed(Position("1", "a"))
        val told = news(feed, answer(5, notice(2, "chat-a"), notice(3, "chat-b"), notice(4, "chat-a", again = true), notice(5, "chat-a"), waiting = 3))
        assertEquals(listOf(3L, 5L), told.notices.map { it.id })
        assertTrue("one that had to sound again still does", told.notices.last().again)
        assertEquals(3, told.waiting)
        assertEquals("5", feed.position.last)
    }

    @Test fun `a night with the phone off is not a wall of notices`() {
        val told = news(Feed(Position("1", "a")), answer(99, *(2..99).map { notice(it) }.toTypedArray())).notices
        assertEquals((80L..99L).toList(), told.map { it.id })
    }

    @Test fun `failures wait longer each time, up to a minute, and an answer forgets them`() {
        val feed = Feed(Position("1", "a"))
        val bad = listOf(Answer(0), Answer(502), Answer(200, "<html>"), Answer(200, "{}"), Answer(404), Answer(500), Answer(0))
        assertEquals(listOf(2L, 4, 8, 16, 32, 60, 60).map { it * 1000 }, bad.map { (feed.took(it) as Turn.Failed).pause })
        assertEquals("nothing is lost on the way", Position("1", "a"), feed.position)
        news(feed, answer(2))
        assertEquals(2000, (feed.took(Answer(0)) as Turn.Failed).pause)
    }

    @Test fun `nobody signed in, and a phone that only looks`() {
        assertEquals(Turn.SignedOut, Feed(Position()).took(Answer(401)))
        assertEquals(Turn.OnlyLooks, Feed(Position()).took(Answer(403)))
    }

    @Test fun `a bad link in a notice opens Huo, and one without words is not shown`() {
        val told = news(Feed(Position("1", "a")), answer(4, notice(2).replace("/chat?thread=t2", "//evil.net"), notice(3).replace("T3", "").replace("\"B\"", "\"\""), notice(4)))
        assertEquals(listOf(Links.START, "/chat?thread=t4"), told.notices.map { it.link })
    }
}

class NoticeTest {
    private val answer = Notice(1, 0.0, "T", "B", "/chat?thread=a", "chat-a", asks = false, short = true, silent = false, again = false)

    @Test fun `ordinary answers only if he wants every one, and never what he is looking at`() {
        assertTrue(answer.wanted(everyAnswer = true, viewing = ""))
        assertFalse(answer.wanted(everyAnswer = false, viewing = ""))
        assertTrue(answer.copy(short = false).wanted(everyAnswer = false, viewing = "/chat?thread=b"))
        assertTrue("what asks him is always shown", answer.copy(asks = true).wanted(everyAnswer = false, viewing = ""))
        assertFalse(answer.copy(asks = true).wanted(everyAnswer = true, viewing = "/chat?agent=codex&thread=a"))
    }

    @Test fun `each goes to its channel, and has a name of its own without a tag`() {
        assertEquals(Notice.Channel.ANSWERS, answer.channel)
        assertEquals(Notice.Channel.ASKS, answer.copy(asks = true).channel)
        assertEquals(Notice.Channel.UPDATES, answer.copy(tag = "update").channel)
        assertEquals("chat-a", answer.key)
        assertEquals("id-1", answer.copy(tag = "").key)
    }
}

class FeedLoopTest {
    /** A Huo that answers what it is told, and a clock that only moves when somebody waits. */
    private class World(vararg answers: Pair<Long, Answer>) {
        val left = ArrayDeque(answers.toList())
        val asked = mutableListOf<String>()
        val pauses = mutableListOf<Long>()
        val told = mutableListOf<Long>()
        var clock = 0L
        val feed = Feed(Position("1", "a"))

        fun run() = FeedLoop(feed, { path, _ ->
            asked += path
            val (takes, answer) = left.removeFirst()
            clock += takes
            answer
        }, { clock }, { pauses += it; clock += it }, { told += it.notices.map(Notice::id) }).run { left.isNotEmpty() }
    }

    @Test fun `it asks again after each answer from where it was`() {
        val world = World(50_000L to answer(1, state = "a"), 3_000L to answer(2, notice(2)), 10L to answer(3, notice(3)), 0L to Answer(401), 0L to Answer(500))
        assertEquals(FeedLoop.End.SIGNED_OUT, world.run())
        assertEquals(listOf(2L, 3L), world.told)
        assertEquals(emptyList<Long>(), world.pauses)
        assertEquals("/api/app/feed?after=3&state=s3&wait=50", world.asked.last())
        assertEquals("it stops there", 1, world.left.size)
    }

    @Test fun `failures pause it, and a phone that only looks stops it`() {
        val world = World(0L to Answer(0), 0L to Answer(503), 50_000L to answer(2), 0L to Answer(0), 0L to Answer(403), 0L to Answer(0))
        assertEquals(FeedLoop.End.ONLY_LOOKS, world.run())
        assertEquals(listOf(2000L, 4000L, 2000L), world.pauses)
    }

    @Test fun `a Huo that answers at once with nothing is not asked without pause`() {
        val world = World(5L to answer(1), 5L to answer(1), 0L to Answer(401), 0L to Answer(0))
        world.run()
        assertEquals(listOf(1000L, 1000L), world.pauses)
    }

    @Test fun `told to stop while it waits, it shows nothing more`() {
        val world = World(50_000L to answer(2, notice(2)))
        assertEquals(FeedLoop.End.STOPPED, world.run())
        assertEquals(emptyList<Long>(), world.told)
    }
}
