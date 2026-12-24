"""HX-132: he says it to the bot. It is written down on this computer, he sees what it understood, and it goes when he presses."""

from __future__ import annotations

import io
import logging

import av
import httpx
import pytest

from baton import own_settings
from baton.telegram_approvals import TelegramApprovals
from baton.telegram_write import LATE, MOST, NotSent
from baton.voice import MAX_SECONDS, VoiceError, check_wav, from_ogg
from test_gn178_confirm_container import env  # noqa: F401
from test_hx128_telegram_write import BOT, HIM, T, Bot, _wait, data, site  # noqa: F401


def ogg(seconds: float, codec: str = "libopus", box: str = "ogg", layout: str = "mono") -> bytes:
    """What the Telegram of a phone sends: Opus in Ogg, at 48 kHz."""
    out, size = io.BytesIO(), 960
    with av.open(out, "w", format=box) as made:
        stream = made.add_stream(codec, rate=48000, layout=layout)
        for n in range(round(seconds * 50)):
            frame = av.AudioFrame(format="s16", layout=layout, samples=size)
            frame.sample_rate, frame.pts = 48000, n * size
            frame.planes[0].update(bytes(frame.planes[0].buffer_size))
            made.mux(stream.encode(frame))
        made.mux(stream.encode(None))
    return out.getvalue()


# ------------------------------------------------------------------ the sound

@pytest.mark.parametrize("layout", ["mono", "stereo"])
def test_a_voice_message_becomes_the_wav_of_the_dictation(layout):
    assert check_wav(from_ogg(ogg(2, layout=layout))) == pytest.approx(2, abs=.1)


@pytest.mark.parametrize("sound", [b"", b"OggS" + bytes(60), b"RIFF" + bytes(60), b"#EXTM3U\nhttp://127.0.0.1/x\n"])
def test_what_is_not_one_is_refused(sound):
    with pytest.raises(VoiceError) as no:
        from_ogg(sound)
    assert no.value.key == "ogg"


def test_only_opus_in_ogg_and_not_for_hours():
    for other in (ogg(1, "flac"), ogg(1, "libopus", "matroska")):
        with pytest.raises(VoiceError) as no:
            from_ogg(other)
        assert no.value.key == "ogg"
    long = ogg(MAX_SECONDS + 2)
    assert len(long) < MOST                                 # so little that its size does not say it
    with pytest.raises(VoiceError) as no:
        from_ogg(long)
    assert no.value.key == "long"


# ------------------------------------------------------------------ the bot

@pytest.fixture
def bot(data):  # noqa: F811
    bot = Bot(data)
    places = bot.places
    places.heard, places.says, places.why = [], "Is the form done?", ""
    places.deaf = lambda: places.why

    def hear(sound):
        places.heard.append(sound)
        if isinstance(places.says, Exception):
            raise places.says
        return places.says
    places.hear = hear
    bot.asked = []
    bot.writer._fetch = lambda file, most: bot.asked.append((file, most)) or b"sound"
    return bot


def says(bot, **more):
    return bot.writes(voice={"file_id": "F1", "duration": 4, "mime_type": "audio/ogg", "file_size": 9000}, **more)


def test_it_shows_what_it_understood_and_waits(bot):
    ident = says(bot)
    assert bot.places.sent == [] and bot.asked == [("F1", MOST)] and bot.places.heard == [b"sound"]
    assert bot.telegram.texts() == [f"🎙 Is the form done?\n\n{T['tg_whom']}"]
    assert [name for name, _ in bot.telegram.buttons()] == ["Fix the form · web", "Notes · docs", f"Lookout · {T['tg_new']}", T["tg_drop"]]
    bot.press(bot.telegram.buttons()[0][1])
    assert bot.places.sent == [("chat:one", "Is the form done?", ident)]
    assert [b["text"] for m, b in bot.telegram.said if m == "editMessageText"] == [f"🎙 Is the form done?\n\n{T['tg_to'].format(name='Fix the form')}"]
    # Now it knows for whom, and it waits all the same. He can say another.
    second = says(bot)
    assert len(bot.places.sent) == 1 and bot.telegram.texts()[-1] == "🎙 Is the form done?"
    send, other, drop = bot.telegram.buttons()
    assert (send[0], other[0], drop[0]) == (T["tg_send"].format(name="Fix the form"), T["tg_other"], T["tg_drop"])
    bot.press(other[1])
    method, body = bot.telegram.said[-1]
    rows = [(row[0]["text"], row[0]["callback_data"]) for row in body["reply_markup"]["inline_keyboard"]]
    assert method == "editMessageReplyMarkup" and rows[1][0] == "Notes · docs" and len(bot.places.sent) == 1
    bot.press(send[1])                                      # the one of before is spent
    assert len(bot.places.sent) == 1
    bot.press(rows[1][1])
    assert bot.places.sent[-1] == ("chat:two", "Is the form done?", second)
    assert len(bot.writer._times) == 2                      # each counted once


def test_he_leaves_it(bot):
    says(bot)
    bot.press(bot.telegram.buttons()[-1][1])
    assert bot.places.sent == [] and bot.telegram.said[-1][1]["text"].endswith(T["tg_dropped"])


def test_an_answer_with_his_voice_goes_to_that_conversation(bot):
    bot.writer.remember(900, "two")
    ident = says(bot, reply_to_message={"message_id": 900})
    bot.press(bot.telegram.buttons()[0][1])
    assert bot.places.sent == [("chat:two", "Is the form done?", ident)]


def test_nothing_is_fetched_when_it_cannot_or_may_not(bot):
    bot.places.why = T["voc_err_model"]
    says(bot)
    bot.places.why = ""
    bot.writes(voice={"file_id": "F2", "duration": MAX_SECONDS + 1})
    bot.writes(voice={"file_id": "F2", "duration": 3, "file_size": MOST + 1})
    says(bot, forward_date=1)
    long = T["voc_err_long"].format(n=MAX_SECONDS // 60)
    assert bot.telegram.texts() == [T["voc_err_model"], long, long, T["tg_forwarded"]]
    bot.give({"update_id": 90, "message": bot.message(voice={"file_id": "F3"}) | {"from": {"id": 1, "is_bot": False}}})
    bot.on = False
    bot.give({"update_id": 91, "message": bot.message(voice={"file_id": "F4"})})
    assert bot.asked == [] and len(bot.telegram.texts()) == 4


def test_a_permission_is_not_answered_with_the_voice_and_a_late_one_is_asked_about(bot):
    bot.writer._asks = lambda ident: ident == 77
    says(bot, reply_to_message={"message_id": 77})
    assert bot.telegram.texts() == [T["tg_use_buttons"]] and bot.asked == []
    bot.writer.remember(900, "two")
    says(bot, reply_to_message={"message_id": 900}, date=int(bot.now) - LATE - 5)
    assert bot.telegram.texts()[-1] == f"🎙 Is the form done?\n\n{T['tg_late']}" and len(bot.telegram.buttons()) == 4


def test_what_goes_wrong_is_said(bot, caplog):
    bot.places.says = NotSent(T["voc_err_ogg"])
    says(bot)
    bot.places.says = ""
    says(bot)
    bot.places.says = RuntimeError("what he said")
    says(bot)
    bot.writer._fetch = lambda *_a: None
    says(bot)
    assert bot.telegram.texts() == [T["voc_err_ogg"], T["tg_no_speech"], T["tg_failed"], T["tg_no_voice"]]
    assert "what he said" not in caplog.text and bot.places.sent == []


def test_a_command_is_not_said_and_a_long_one_is_seen_whole(bot):
    bot.places.says = "/ clear"
    says(bot)
    assert bot.telegram.texts()[-1].startswith("🎙 clear")
    bot.places.says = "word " * 1000
    says(bot)
    first, last = bot.telegram.texts()[-2:]
    assert first + last.removeprefix("🎙 ").partition("\n\n")[0] == bot.places.says and max(map(len, (first, last))) < 4096
    bot.press(bot.telegram.buttons()[0][1])
    assert bot.places.sent[0][1] == bot.places.says


def test_the_file_comes_whole_or_not_at_all_and_its_address_is_not_told(caplog):
    caplog.set_level(logging.INFO, logger="baton")
    asked, answers = [], {"path": "voice/file_1.oga", "status": 200}

    def telegram(request):
        asked.append(request.url.path)
        if request.url.path.endswith("/getFile"):
            return httpx.Response(200, json={"ok": True, "result": {"file_path": answers["path"]}})
        if answers["status"] == 0:
            raise httpx.ConnectError(str(request.url))
        return httpx.Response(answers["status"], content=b"x" * 100, headers={"Location": "http://elsewhere.test/"})
    approvals = TelegramApprovals(bot_token=BOT, chat_id=HIM, find_chat=lambda _id: None, client_factory=lambda: httpx.Client(transport=httpx.MockTransport(telegram), follow_redirects=True))
    assert approvals.fetch("F", 100) == b"x" * 100 and asked[-1] == f"/file/bot{BOT}/voice/file_1.oga"
    assert approvals.fetch("F", 99) is None
    for status in (404, 302, 0):
        answers["status"] = status
        assert approvals.fetch("F", 100) is None
    before = len(asked)
    for path in ("../../bot1/getMe", "voice/../x", "a b", "x?y", "", None, 5):
        answers["path"] = path
        assert approvals.fetch("F", 100) is None
    assert len(asked) == before + 7 and BOT not in caplog.text and "SECRET" not in caplog.text


# ------------------------------------------------------------------ all of it

def test_from_his_voice_to_the_agent(site, monkeypatch):  # noqa: F811
    own_settings.put(site.data, "telegram_write", "on")
    chat, bot, voice = site.his(), site.bot, site.ctx.voice
    bot.writer._fetch = lambda *_a: ogg(1)
    says(bot)
    assert bot.telegram.texts()[-1] in (T["voc_err_server"], T["voc_err_model"])            # nothing is on this computer yet
    monkeypatch.setattr(voice, "state", lambda: {"ready": True, "server": True})
    heard = []
    monkeypatch.setattr(voice, "write", lambda sound: heard.append(check_wav(sound)) or "echo from my voice")
    says(bot)
    assert heard == [pytest.approx(1, abs=.1)] and ("echo from my voice", "") not in site.users(chat._thread_id)
    bot.press(bot.telegram.buttons()[0][1])
    _wait(lambda: any(text.startswith("💬") for text in bot.telegram.texts()))
    assert ("echo from my voice", "") in site.users(chat._thread_id)
