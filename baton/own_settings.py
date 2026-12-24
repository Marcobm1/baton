"""HX-57: small choices of the owner that Huo keeps by itself (a switch, one of a few, a number).

One list for all of them: a piece adds its line here, its two texts (`own_<key>` and
`own_<key>_hint`, and `own_<key>_<value>` for each option) and a row on /settings with the
`own` macro. They live in the `meta` table, so they hold for every device.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import db


@dataclass(frozen=True)
class Setting:
    default: Any
    options: tuple[str, ...] = ()         # one of these
    least: int = 0                        # a whole number between the two
    most: int = 0
    group: str = "chats"
    long: int = 0                         # or words of his, this long at most
    lines: int = 0                        # in a box of these many lines, which keeps them

    def read(self, raw: str) -> Any:
        """The value behind what is kept or sent, or ValueError."""
        if isinstance(self.default, bool):
            if raw not in ("on", "off"):
                raise ValueError(raw)
            return raw == "on"
        if self.options:
            if raw not in self.options:
                raise ValueError(raw)
            return raw
        if self.lines:
            return "\n".join(" ".join(line.split()) for line in raw.replace("\0", "").splitlines()).strip()[:self.long]
        if self.long:
            return " ".join(raw.split())[:self.long]
        number = int(raw)
        if not self.least <= number <= self.most:
            raise ValueError(raw)
        return number

    def write(self, value: Any) -> str:
        return ("on" if value else "off") if isinstance(self.default, bool) else str(value)


SETTINGS: dict[str, Setting] = {
    "chat_names": Setting(True),          # a model names each new conversation
    "copy_names": Setting(True),          # and the branch of its copy (HX-90)
    "chat_asks": Setting("each", ("each", "edits", "auto")),       # HX-62: what a new conversation asks him
    "chat_enter": Setting("send", ("send", "line"), group="keys"),       # HX-81: Enter sends, or starts a line
    "chat_busy": Setting("queue", ("queue", "steer")),       # what he writes while the agent works
    "chat_suggest": Setting(False),       # a model suggests his next message (it uses quota)
    "chat_visuals": Setting(True),        # HX-63: agents are told they may draw in an answer, and it is drawn
    "chat_limit": Setting(False),         # HX-76: one stopped by a usage limit goes on when it resets
    "chat_compact": Setting("never", ("never", "70", "80", "90")),       # compact by itself from this % of its context
    "chat_compact_idle": Setting(False),  # and a long one before its cache goes cold
    "chat_handover": Setting("10000", ("5000", "10000", "20000", "40000")),       # HX-92: tokens of what was said that go to another agent
    "chat_tidy": Setting("never", ("never", "7", "14", "30", "90")),     # archive what nobody touched in days
    "chat_done_pull": Setting(True),      # HX-91: a conversation is done when its pull request is merged or closed
    "chat_strain": Setting(True),         # and a warning over the list while this computer has too much on it (`strain.py`)
    "chat_snooze": Setting("", long=400, lines=8, group="snooze"),        # when to put one off until, a line each (`snooze.py`)
    "usage_keep": Setting("365", ("90", "180", "365", "730", "always"), group="computer"),    # HX-73: days of the history of tokens
    # HX-90: the copies of the conversations that go by themselves (`copy_rules.py`). Each apart, and none until he says so.
    "clean_merged": Setting(False, group="clean"),          # its pull request was merged or closed
    "clean_closed": Setting(False, group="clean"),          # its conversations were put away or deleted
    "clean_own": Setting(False, group="clean"),             # no commit was made in it
    "clean_quiet": Setting("never", ("never", "7", "14", "30", "90"), group="clean"),       # nobody used it in days
    "logs_keep": Setting("always", ("always", "30", "90", "180", "365"), group="clean"),    # days of logs (`old_files.py`)
    "awake_pulls": Setting(False, group="awake"),            # the PC stays awake also while a pull request is followed
    "updates_when": Setting("auto", ("auto", "ask"), group="updates"),       # HX-95: a new version of Huo goes in by itself, or when he says so
    "updates_tell": Setting(True, group="updates"),          # and one notice says it is in, with what it brings
    "language": Setting("", ("en", "es"), group="page"),     # HX-75: "" is the one of .env (BATON_LANG)
    # HX-78: other agents and scripts of this computer use the conversations; how free the ones they start are, and how many an hour.
    "outside": Setting(False, group="outside"),
    "outside_mode": Setting("each", ("each", "same", "full"), group="outside"),
    "outside_hour": Setting(6, least=1, most=30, group="outside"),
    "telegram_write": Setting(False, group="telegram"),      # HX-128: he writes to his conversations from there (`telegram_write.py`)
    # HX-89: the texts Huo writes for git (`commit_writer.py`), the message of a merge (`merge_message.py`) and the panel.
    "git_rules": Setting("", long=600, lines=3, group="git"),
    "git_conventional": Setting(False, group="git"),
    "merge_credits": Setting(False, group="git"),      # lines of credit of agents leave the message of a merge of his
    "chat_changes": Setting(False, group="git"),       # Changes opens by itself when a turn that changed files ends
    # HX-64: dictation (`voice.py`): the language he speaks, his own words, the model and where it runs.
    "voice_on": Setting(True, group="voice"),
    "voice_language": Setting("auto", ("auto", "es", "en", "fr", "de", "it", "pt", "ja", "zh", "ko", "nl", "ru", "ar"), group="voice"),
    "voice_words": Setting("", long=1000, group="voice"),
    "voice_where": Setting("auto", ("auto", "card", "cpu"), group="voice"),
    "voice_model": Setting("small", ("small", "large"), group="voice-model"),
    # HX-71: what "+" opens in the terminal; chosen in its menu, which lists the ones this computer has.
    "terminal_shell": Setting("first", ("first", "pwsh", "powershell", "cmd", "gitbash", "bash", "zsh", "fish", "sh", "own"), group="terminal"),
}


def _read(key: str, raw: str) -> Any:
    setting = SETTINGS[key]
    try:
        return setting.read(raw) if raw else setting.default
    except ValueError:
        return setting.default


def get(data_dir: Path, key: str) -> Any:
    return _read(key, db.meta_value(data_dir, "own_" + key))


def put(data_dir: Path, key: str, raw: str) -> Any:
    """Keep what he chose. KeyError for one that does not exist, ValueError for a value it does not take."""
    setting = SETTINGS[key]
    value = setting.read(str(raw).strip())
    db.set_meta_value(data_dir, "own_" + key, setting.write(value))
    return value


def everything(data_dir: Path) -> dict[str, Any]:
    kept = db.meta_values(data_dir, ("own_" + key for key in SETTINGS))
    return {key: _read(key, kept.get("own_" + key, "")) for key in SETTINGS}
