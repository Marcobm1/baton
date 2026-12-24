"""HX-64: dictation. What he says is turned into words on this computer, by llama.cpp's own server.

The local models already need `llama-server` (`models.py`), and it writes down speech with a model made
for that, so nothing else is installed. The model is downloaded once, at his press, from the page of
llama.cpp's authors on Hugging Face: one exact version, checked against its SHA-256 before it is used.

The server runs only while he dictates and a few minutes more, on 127.0.0.1, at a port of its own and with a
key made for that run, so no other program uses it. The recording comes from the page as WAV, goes to it from
memory and is gone: it is never written to the disk, and nothing of it leaves this computer.
"""

from __future__ import annotations

import hashlib
import io
import itertools
import logging
import os
import secrets
import shutil
import socket
import subprocess
import threading
import time
import wave
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from . import own_settings, programs
from .models import NO_WINDOW, load_config
from .proc import attach_job, close_job, kill_tree

_log = logging.getLogger(__name__)

FOLDER = "voice"
RATE = 16_000                       # what the page sends: 16 bits, one channel
MAX_SECONDS = 300
MAX_WAV = 44 + RATE * 2 * MAX_SECONDS + RATE * 2       # and a second more
IDLE = 300.0                        # seconds without a word before the model leaves the memory
START_SECONDS = 90.0
MAX_WORDS = 1000                    # characters of his own words
LANGUAGES = {"es": "Spanish", "en": "English", "fr": "French", "de": "German", "it": "Italian", "pt": "Portuguese", "ja": "Japanese",
             "zh": "Chinese", "ko": "Korean", "nl": "Dutch", "ru": "Russian", "ar": "Arabic"}
HUB = "https://huggingface.co"


@dataclass(frozen=True)
class Speech:
    """A model that writes down what it hears: its repository at one commit, and its two files."""
    name: str
    repo: str
    commit: str
    files: tuple[tuple[str, int, str], ...]        # (name, bytes, SHA-256): the model, then what hears
    vram_mib: int                                  # with its context, on a graphics card

    @property
    def size(self) -> int:
        return sum(size for _, size, _ in self.files)


MODELS = {
    "small": Speech("Qwen3-ASR 0.6B", "ggml-org/Qwen3-ASR-0.6B-GGUF", "b98bf4381df3b400b929dcaff0dc83b6dafe221b", (
        ("Qwen3-ASR-0.6B-Q8_0.gguf", 804_749_536, "05c9e10cecb37f6fc0cac0e786195dba82f12c15021f0b8a09473dbf3b6f090d"),
        ("mmproj-Qwen3-ASR-0.6B-Q8_0.gguf", 214_392_544, "3b5e371a03e7d14bc1b5a66f38ff3c5eec3a99b3f96deb72b3814da9adafb16d")), 2200),
    "large": Speech("Qwen3-ASR 1.7B", "ggml-org/Qwen3-ASR-1.7B-GGUF", "3b2c29585c2180452ccb14d3b6b58127f352400d", (
        ("Qwen3-ASR-1.7B-Q8_0.gguf", 2_165_035_232, "cd5f5ce9d7c9c03ff47d54d7f2726e63a39e61e3001640c5d08b6e4d3aed1e6d"),
        ("mmproj-Qwen3-ASR-1.7B-Q8_0.gguf", 355_709_376, "24eaf9a96fa94fe36ed0c1de68d44cccdb3f2229ee614e5b1b5bab951bc37883")), 4300),
}


class VoiceError(RuntimeError):
    """`key` names the text (`voc_err_<key>`)."""

    def __init__(self, key: str, status: int = 409, **words: Any):
        super().__init__(key)
        self.key, self.status, self.words = key, status, words


def check_wav(sound: bytes) -> float:
    """Its seconds. Only what the page makes gets in: PCM, 16 bits, one channel, 16 kHz, as long as it says."""
    if len(sound) > MAX_WAV:
        raise VoiceError("long", 413, n=MAX_SECONDS // 60)
    number = lambda at, size: int.from_bytes(sound[at:at + size], "little")  # noqa: E731
    if (sound[:4], sound[8:16], sound[36:40]) != (b"RIFF", b"WAVEfmt ", b"data") or \
            (number(20, 2), number(22, 2), number(24, 4), number(34, 2)) != (1, 1, RATE, 16) or number(40, 4) != len(sound) - 44:
        raise VoiceError("sound", 400)
    return (len(sound) - 44) / (RATE * 2)


def from_ogg(sound: bytes) -> bytes:
    """A voice message of Telegram (Ogg, Opus) as the WAV that `check_wav` lets in (HX-132). Only that: no other box, no other sound."""
    import av                       # FFmpeg, 80 MB: only when there is one to read

    said, most = bytearray(), RATE * 2 * MAX_SECONDS
    try:
        with av.open(io.BytesIO(sound), format="ogg") as box:
            if [s.codec_context.name for s in box.streams] != ["opus"]:
                raise VoiceError("ogg", 400)
            same = av.AudioResampler(format="s16", layout="mono", rate=RATE)
            for piece in itertools.chain(box.decode(audio=0), [None]):      # None: what was left inside
                for part in same.resample(piece):
                    said += bytes(part.planes[0])[:part.samples * 2]
                if len(said) > most:            # as it comes: hours of silence fit in very little
                    raise VoiceError("long", 413, n=MAX_SECONDS // 60)
    except av.FFmpegError as exc:
        _log.warning("A voice message could not be read (%s)", type(exc).__name__)
        raise VoiceError("ogg", 400) from exc
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(RATE)
        wav.writeframes(bytes(said))
    return out.getvalue()


# ------------------------------------------------------------------ the model on the disk

class Downloads:
    """At most one at a time. What was got stays when it is cut, and the next press goes on from there."""

    def __init__(self, folder: Path):
        self.folder, self.hub = folder, HUB        # a test has its own hub
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self.now = ""                              # the model under way
        self.done, self.why = 0, ""                # bytes of it here, and the text of what went wrong

    def there(self, key: str) -> bool:
        """Whole ones have their own name: `.part` until the hash is right."""
        return all(_size(self.folder / name) == size for name, size, _ in MODELS[key].files)

    def start(self, key: str) -> None:
        with self._lock:
            if self.now or self.there(key):
                return
            free, wanted = shutil.disk_usage(_first_there(self.folder)).free, MODELS[key].size
            if free < wanted + 2 * 1024 ** 3:
                raise VoiceError("disk", gb=round((wanted + 2 * 1024 ** 3) / 1024 ** 3, 1))
            self._stop.clear()
            self.now, self.done, self.why = key, 0, ""
        threading.Thread(target=self._run, args=(key,), daemon=True, name="voice-model").start()

    def cancel(self) -> None:
        self._stop.set()

    def remove(self, key: str) -> None:
        with self._lock:
            if self.now == key:
                raise VoiceError("downloading")
            for name, _, _ in MODELS[key].files:
                for path in (self.folder / name, self.folder / (name + ".part")):
                    path.unlink(missing_ok=True)

    def _run(self, key: str) -> None:
        model, before = MODELS[key], 0
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            with httpx.Client(follow_redirects=True, timeout=httpx.Timeout(30.0)) as client:
                for name, size, digest in model.files:
                    self.done = before
                    if _size(self.folder / name) != size:
                        self._get(client, f"{self.hub}/{model.repo}/resolve/{model.commit}/{name}", self.folder / name, size, digest, before)
                    before += size
        except _Stopped:
            pass
        except (httpx.HTTPError, OSError) as exc:
            _log.warning("The dictation model could not be downloaded (%s)", type(exc).__name__)
            self.why = "disk_write" if isinstance(exc, OSError) else "network"
        except VoiceError as exc:
            _log.warning("The dictation model was refused (%s)", exc.key)
            self.why = exc.key
        finally:
            with self._lock:
                self.now = ""

    def _get(self, client: httpx.Client, address: str, target: Path, size: int, digest: str, before: int) -> None:
        part, sum_ = target.with_name(target.name + ".part"), hashlib.sha256()
        have = _size(part)
        if have > size:
            part.unlink()
            have = 0
        if have:
            with open(part, "rb") as kept:
                while piece := kept.read(1 << 20):
                    sum_.update(piece)
        if have < size:
            with client.stream("GET", address, headers={"Range": f"bytes={have}-"} if have else {}) as answer:
                answer.raise_for_status()
                if have and answer.status_code != 206:       # it starts again from the beginning
                    have, sum_ = 0, hashlib.sha256()
                with open(part, "ab" if have else "wb") as out:
                    for piece in answer.iter_bytes(1 << 20):
                        if self._stop.is_set():
                            raise _Stopped
                        have += len(piece)
                        if have > size:
                            break
                        out.write(piece)
                        sum_.update(piece)
                        self.done = before + have
        if have < size:
            raise httpx.TransportError("cut")
        if have != size or sum_.hexdigest() != digest:
            part.unlink(missing_ok=True)
            raise VoiceError("changed", 502)
        part.replace(target)


class _Stopped(Exception):
    pass


def _size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:                  # silent: it is not there
        return 0


def _first_there(path: Path) -> Path:
    return next(p for p in (path, *path.parents) if p.exists())


# ------------------------------------------------------------------ what listens

class Voice:
    def __init__(self, data_dir: Path, gpus: Callable[[], list[dict[str, Any]]]):
        self.data_dir, self._gpus = Path(data_dir), gpus
        self.models = Downloads(self.data_dir / FOLDER)
        self._lock = threading.RLock()             # one recording at a time: the server has one place
        self._proc: subprocess.Popen[bytes] | None = None
        self._runs = ("", False)                   # (the model, on the graphics card)
        self._port, self._key, self._used = 0, "", 0.0

    def _own(self, key: str) -> Any:
        return own_settings.get(self.data_dir, "voice_" + key)

    def server(self) -> str:
        """llama.cpp's program: the one of the local models, or the one on the PATH."""
        found = load_config(self.data_dir).server or programs.which("llama-server") or ""
        return found if found and Path(found).is_file() else ""

    def state(self) -> dict[str, Any]:
        """For the page: whether there is a microphone button, and whether it is ready to write."""
        chosen, server = self._own("model"), bool(self.server())
        return {"on": self._own("on") and server, "ready": server and self.models.there(chosen), "server": server, "model": chosen,
                "now": self.models.now, "why": self.models.why,
                "models": [{"id": key, "name": m.name, "size": m.size, "there": self.models.there(key), "used": key == chosen,
                            "percent": min(99, self.models.done * 100 // m.size) if self.models.now == key else None} for key, m in MODELS.items()]}

    # .............................................................. the program

    def _card(self, model: Speech) -> bool:
        """Whether it goes on the graphics card: what he said, or, by itself, only if it fits next to what is there."""
        where = self._own("where")
        if where != "auto":
            return where == "card"
        gpus = self._gpus()
        total, used = (gpus[0].get("vram_total_mib") or 0, gpus[0].get("vram_used_mib") or 0) if gpus else (0, 0)
        return total - used >= model.vram_mib + 512

    def command(self, key: str, card: bool, port: int) -> list[str]:
        model, folder = MODELS[key], self.data_dir / FOLDER
        return [self.server(), "-m", str(folder / model.files[0][0]), "--mmproj", str(folder / model.files[1][0]), "--host", "127.0.0.1", "--port", str(port),
                "-c", "8192", "-np", "1", "--no-webui", *(["-ngl", "99"] if card else ["-ngl", "0", "--no-mmproj-offload"])]

    def _start(self, key: str, card: bool) -> None:
        with socket.create_server(("127.0.0.1", 0)) as free:
            port = free.getsockname()[1]
        secret, args = secrets.token_urlsafe(24), self.command(key, card, port)
        # The key goes in the environment: a command line is there for every program to read.
        env = {**os.environ, "LLAMA_API_KEY": secret}
        log = self.data_dir / FOLDER / "server.log"
        with open(log, "wb") as out:
            try:
                proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, cwd=str(Path(args[0]).parent), env=env,
                                        **({"creationflags": NO_WINDOW} if os.name == "nt" else {"start_new_session": True}))
            except OSError as exc:
                raise VoiceError("start", 500) from exc
        attach_job(proc)
        self._proc, self._runs, self._port, self._key, self._used = proc, (key, card), port, secret, time.monotonic()
        until = time.monotonic() + START_SECONDS
        while time.monotonic() < until and proc.poll() is None:
            try:
                if httpx.get(f"http://127.0.0.1:{port}/health", timeout=2, trust_env=False).status_code == 200:
                    return
            except httpx.HTTPError:     # silent: it is still reading the model
                pass
            time.sleep(.15)
        _log.warning("The dictation server did not start (exit %s)", proc.poll())
        self.stop()
        raise VoiceError("start", 500)

    def warm(self) -> None:
        """The server with the model he chose, ready. On the graphics card, and if it does not start there, without it."""
        with self._lock:
            key = self._own("model")
            if not self.server():
                raise VoiceError("server")
            if not self.models.there(key):
                raise VoiceError("model")
            alive = self._proc is not None and self._proc.poll() is None
            if alive and self._runs[0] == key and self._own("where") in ("auto", "card" if self._runs[1] else "cpu"):
                self._used = time.monotonic()
                return
            self.stop()
            card = self._card(MODELS[key])
            try:
                self._start(key, card)
            except VoiceError:
                if not card or self._own("where") == "card":
                    raise
                self._start(key, False)

    def write(self, sound: bytes, more: str = "") -> str:
        """What is said in the recording. `more`: names to spell as he does, besides his own (HX-92: the project's)."""
        seconds = check_wav(sound)
        if seconds < .3:
            return ""
        with self._lock:
            self.warm()
            words, language = ", ".join(filter(None, (more, self._own("words")))), LANGUAGES.get(self._own("language"), "")
            fields = {"response_format": "json", "temperature": "0", "max_tokens": str(200 + int(seconds * 12)),
                      **({"language": language} if language else {}), **({"prompt": words} if words else {})}
            try:
                answer = httpx.post(f"http://127.0.0.1:{self._port}/v1/audio/transcriptions", data=fields, files={"file": ("said.wav", sound, "audio/wav")},
                                    headers={"Authorization": f"Bearer {self._key}"}, timeout=60 + seconds * 4, trust_env=False)
                answer.raise_for_status()
                said = str(answer.json().get("text") or "")
            except (httpx.HTTPError, ValueError) as exc:
                _log.warning("A recording was not written down (%s)", type(exc).__name__)
                self.stop()              # the next one starts it again
                raise VoiceError("write", 502) from exc
            finally:
                self._used = time.monotonic()
        return " ".join(said.split())

    def tidy(self) -> None:
        """Each minute: with nothing said for a while, the memory is for something else."""
        if self._proc is not None and self._lock.acquire(blocking=False):
            try:
                if time.monotonic() - self._used > IDLE or self._proc is not None and self._proc.poll() is not None:
                    self.stop()
            finally:
                self._lock.release()

    def stop(self) -> None:
        with self._lock:
            proc, self._proc = self._proc, None
            if proc is not None:
                kill_tree(proc)
                close_job(proc)
                _log.info("The dictation server ended")

    def close(self) -> None:
        self.models.cancel()
        self.stop()
