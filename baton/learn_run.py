"""Learn section (LE-07): run a ``python run`` block in a Docker sandbox on this computer.

Decided in LE-06 (Marco, 2026-12-13): the code runs here, in a throwaway Docker
container with no network, never in the browser and never on the host. The design
and its limits are in docs/learning.md#runnable-python-blocks-le-07-2026-12-13;
the short version of the threat model:

1. **The browser never sends code.** A run names a block: subject, topic, part, its
   position among the part's ``python run`` blocks and the SHA-256 of its code.
   ``find_block`` reads the part again from disk (``learning.read_part``) and
   refuses when the position does not exist or the hash differs, so the only
   code that can run is a block written in the content folder right now.
2. **Only inside the sandbox.** ``docker_command`` is the whole container: no
   network, read-only root, a non-root user, no capabilities, tmpfs work folders,
   the topic's ``data/`` read-only when it has one, memory, CPU, process and time
   limits; the output is capped and the container removed. When Docker or the
   image is not ready the run is refused (503) and the page offers Copy; there is
   no fallback to the host.
3. **Pinned image, built only on request.** The interpreter is ``python:3.13-slim``
   and the libraries come from ``requirements-run.txt`` at the content root, exact
   ``name==version`` lines only. The image carries the file's hash in a label, so a
   changed file makes the image "out of date" until the owner builds it again from
   the Learn page or with ``baton learn build-runner``. A run never builds.
4. **One run at a time, a few per minute,** and each run is logged (block, time,
   exit status) without its output.

The code goes to ``python -I -`` on standard input: never on a command line and
never through a shell.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import secrets
import subprocess
import tempfile
import threading
import time
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .learning import Course, PythonRun, Topic, is_rubric, read_part, topic_file
from .ping import _NO_WINDOW
from .sandbox import docker_running, find_docker, find_hardlinks

_log = logging.getLogger(__name__)

IMAGE = "baton-learn-run:latest"
REQUIREMENTS_FILE = "requirements-run.txt"   # at the content root, next to course.yml
DATA_FOLDER = "data"                          # inside a topic folder, mounted read-only
LABEL = "baton.learn.requirements"            # the image label: SHA-256 of the requirements it was built from
BASE_IMAGE = "python:3.13-slim"
RUN_USER = "10001:10001"
CONTAINER_WORK = "/work"
CONTAINER_DATA = "/data"
BUILD_LOG = "learn-run-build.log"             # in Baton's data folder
BUILD_TIMEOUT = 30 * 60

# The image Baton builds. Everything the content decides is requirements-run.txt,
# copied as the pinned lines only and installed with --no-deps (every package,
# dependencies included, is listed with its exact version: ``pip freeze`` writes
# that), binary wheels only (no package's setup code runs at build time) and
# ``pip check`` (a missing dependency fails the build instead of the first run).
# A file with no package (only comments) gives Python's standard library alone.
def dockerfile(pins: list[str]) -> str:
    lines = [
        "# Baton's runner for Learn's python run blocks (LE-07, docs/learning.md).",
        f"FROM {BASE_IMAGE}",
        "ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONIOENCODING=utf-8"
        " OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 MPLBACKEND=Agg"
        " PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1",
        f"COPY {REQUIREMENTS_FILE} /opt/learn/{REQUIREMENTS_FILE}",
    ]
    if pins:
        lines.append(f"RUN pip install --no-deps --only-binary=:all: -r /opt/learn/{REQUIREMENTS_FILE} && pip check")
    lines += [
        f"RUN useradd --uid 10001 --no-create-home --home-dir {CONTAINER_WORK} --shell /usr/sbin/nologin runner",
        f"USER {RUN_USER}",
        f"WORKDIR {CONTAINER_WORK}",
    ]
    return "\n".join(lines) + "\n"


# What a page may name.
SHA = re.compile(r"[0-9a-f]{64}")
# ``name==version`` and nothing else: no options (--index-url, -r, -e), no URLs,
# no markers, no ranges. So the content cannot point pip at another index or a
# repository, and the image is the same every time it is built.
_PIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?==[A-Za-z0-9](?:[A-Za-z0-9.+!_-]*[A-Za-z0-9])?")

# The states a page can be told, in the order they are checked.
READY = "ready"
STATES = ("no-requirements", "bad-requirements", "no-docker", "docker-stopped", "building", "no-image",
          "stale-image", READY)


@dataclass(frozen=True)
class Limits:
    """What one run may use. ``seconds`` counts from ``docker run`` (start included)."""
    seconds: float = 30.0
    memory: str = "512m"          # swap the same: no swap on top
    cpus: str = "1"
    pids: int = 64                # processes and threads
    output_bytes: int = 64 * 1024
    work_mb: int = 64             # each tmpfs (/work and /tmp)


@dataclass
class RunResult:
    exit_code: int | None         # None when Baton stopped it (time limit or output cap)
    output: str                   # standard output and error together, as text
    truncated: bool = False
    timed_out: bool = False
    seconds: float = 0.0


@dataclass(frozen=True)
class BlockRef:
    """How a page names a block: never its code."""
    subject: str
    topic: str
    part: str
    index: int                    # 1-based, among the part's ``python run`` blocks
    sha: str                      # SHA-256 of the block's code, hex


class Refused(Exception):
    """A run that does not happen. ``key`` is an i18n key; ``status`` the HTTP status."""

    def __init__(self, status: int, key: str, state: str = "", detail: str = ""):
        super().__init__(key)
        self.status = status
        self.key = key
        self.state = state
        self.detail = detail


class SandboxError(Exception):
    """Docker itself failed (it could not start the container), not the code."""


class Sandbox(Protocol):
    def state(self, requirements_sha: str) -> str: ...
    def run(self, code: str, limits: Limits, data: Path | None) -> RunResult: ...
    def build(self, requirements: str, sha: str, log: Path) -> bool: ...


# --- which block -----------------------------------------------------------------

def code_hash(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def run_blocks(part) -> list[PythonRun]:
    return [b for b in part.blocks if isinstance(b, PythonRun)]


def block_ref(subject: str, topic: str, part: str, index, sha) -> BlockRef:
    """A ``BlockRef`` from what a request sent, or ``Refused(400)``."""
    if isinstance(index, bool) or not isinstance(index, int) or index < 1:
        raise Refused(400, "learn_run_bad_request")
    if not isinstance(sha, str) or not SHA.fullmatch(sha):
        raise Refused(400, "learn_run_bad_request")
    return BlockRef(subject, topic, part, index, sha)


def find_block(course: Course, ref: BlockRef) -> tuple[Topic, str]:
    """The topic and the code of the block ``ref`` names, read from disk now.

    404 when the subject, topic, part (as listed in ``topic.yml``) or position does
    not exist; 409 when the block on disk is not the one the page showed."""
    subject = course.subject(ref.subject)
    topic = subject.topic(ref.topic) if subject else None
    part = topic.part(ref.part) if topic else None
    if topic is None or part is None:
        raise Refused(404, "learn_run_no_block")
    fresh = read_part(course.root, topic.dir, Path(part.file).name)
    blocks = run_blocks(fresh) if fresh is not None else []
    if not 1 <= ref.index <= len(blocks):
        raise Refused(404, "learn_run_no_block")
    code = blocks[ref.index - 1].code
    if not secrets.compare_digest(code_hash(code), ref.sha):
        raise Refused(409, "learn_run_changed")
    return topic, code


def data_folder(topic: Topic) -> Path | None:
    """The topic's ``data/`` folder to mount read-only, ``None`` when it has none.

    It must really be inside the topic folder (``topic_file``: no symlink or
    junction out) and hold no hard link (a hard link shares its file with a place
    outside the folder); otherwise the run is refused rather than mounted."""
    candidate = topic.dir / DATA_FOLDER
    if not candidate.exists() and not candidate.is_symlink():
        return None
    try:
        path = topic_file(topic.dir, DATA_FOLDER)
    except ValueError:
        raise Refused(409, "learn_run_bad_data") from None
    if not path.is_dir() or find_hardlinks(path, limit=1):
        raise Refused(409, "learn_run_bad_data")
    return path


# --- requirements-run.txt --------------------------------------------------------------

def parse_requirements(text: str) -> list[str]:
    """The pinned lines of ``requirements-run.txt``, or ``ValueError("line N: ...")``."""
    pins: list[str] = []
    for n, raw in enumerate(text.lstrip("﻿").splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if not _PIN.fullmatch(line):
            raise ValueError(f"line {n}: write one package as name==version (no options, URLs or ranges)")
        pins.append(line)
    return pins


def read_requirements(course_root: Path) -> tuple[str, str] | None:
    """``(text, sha)`` of the content's ``requirements-run.txt``; ``None`` when there is none.

    ``ValueError`` when it is not valid or leads outside the content folder."""
    root = Path(course_root).resolve()
    path = root / REQUIREMENTS_FILE
    if not path.exists() and not path.is_symlink():
        return None
    real = path.resolve()
    if not real.is_relative_to(root) or not real.is_file() or is_rubric(real.name):
        raise ValueError(f"{REQUIREMENTS_FILE} must be a file inside the content folder")
    data = real.read_bytes()
    if len(data) > 64 * 1024:
        raise ValueError(f"{REQUIREMENTS_FILE} is too long")
    # Line endings are not content: a Windows checkout (CRLF) and a Linux one (LF) of the
    # same file must give the same sha, or the image looks stale after a plain git checkout.
    # This also matches how the rest of the content is read (``read_text``).
    text = data.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n")
    parse_requirements(text)
    return text, hashlib.sha256(text.encode("utf-8")).hexdigest()


# --- the container ----------------------------------------------------------------

def docker_command(*, container: str, limits: Limits, data: Path | None = None, image: str = IMAGE,
                   docker_bin: str | None = None) -> list[str]:
    """The ``docker run`` argument list for one block. The code is not in it: it goes
    on standard input to ``python -I -``.

    - ``--network=none``: no network at all, not even the egress route;
    - ``--read-only`` root, writable only the two tmpfs (``/work``, ``/tmp``), both
      ``noexec`` (nothing written there can be run as a program) and size-capped;
    - ``--user 10001:10001``, ``--cap-drop=ALL``, ``no-new-privileges``;
    - memory (without extra swap), CPU and process limits; ``--init`` reaps children;
    - ``--rm``: the container is removed when it ends (and Baton removes it by name
      when it stops it);
    - only the topic's ``data/``, read-only, at ``/data``: no other host folder,
      no Docker socket, no volume, no environment from the host."""
    exe = docker_bin or find_docker() or "docker"
    tmpfs = f"rw,noexec,nosuid,nodev,size={limits.work_mb}m,mode=1777"
    args = [
        exe, "run", "--rm", "-i", "--init",
        "--name", container,
        "--network=none",
        "--read-only",
        "--user", RUN_USER,
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges:true",
        f"--pids-limit={limits.pids}",
        f"--memory={limits.memory}",
        f"--memory-swap={limits.memory}",
        f"--cpus={limits.cpus}",
        "--tmpfs", f"{CONTAINER_WORK}:{tmpfs}",
        "--tmpfs", f"/tmp:{tmpfs}",
        "-w", CONTAINER_WORK,
        "-e", f"HOME={CONTAINER_WORK}",
    ]
    if data is not None:
        args.extend(["--mount", f"type=bind,src={os.path.realpath(data)},dst={CONTAINER_DATA},readonly"])
    args.extend([image, "python", "-I", "-"])
    return args


def _remove(exe: str, container: str) -> None:
    try:
        subprocess.run([exe, "rm", "-f", container], capture_output=True, timeout=20,
                       stdin=subprocess.DEVNULL, **_NO_WINDOW)
    except (OSError, subprocess.SubprocessError) as exc:
        _log.warning("Learn run: could not remove container %s (%s)", container, type(exc).__name__)


class DockerSandbox:
    """The real sandbox: Docker on this computer. Tests use a fake with the same methods."""

    def __init__(self, image: str = IMAGE, docker_bin: str | None = None):
        self.image = image
        self.docker_bin = docker_bin

    def _exe(self) -> str | None:
        return self.docker_bin or find_docker()

    def state(self, requirements_sha: str) -> str:
        exe = self._exe()
        if not exe:
            return "no-docker"
        try:
            r = subprocess.run([exe, "image", "inspect", "--format", "{{json .Config.Labels}}", self.image],
                               capture_output=True, text=True, timeout=15, stdin=subprocess.DEVNULL, **_NO_WINDOW)
        except (OSError, subprocess.SubprocessError) as exc:
            _log.warning("Learn run: could not inspect the image (%s)", type(exc).__name__)
            return "docker-stopped"
        if r.returncode != 0:
            # Distinguish missing image from a stopped daemon without paying two subprocesses when ready.
            return "no-image" if docker_running() else "docker-stopped"
        try:
            labels = json.loads(r.stdout.strip() or "null") or {}
        except ValueError:
            labels = {}
        return READY if labels.get(LABEL) == requirements_sha else "stale-image"

    def run(self, code: str, limits: Limits, data: Path | None) -> RunResult:
        exe = self._exe()
        if not exe:
            raise SandboxError("docker not found")
        container = f"baton-learn-run-{uuid.uuid4().hex[:12]}"
        args = docker_command(container=container, limits=limits, data=data, image=self.image, docker_bin=exe)
        started = time.monotonic()
        try:
            proc = subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    **_NO_WINDOW)
        except OSError as exc:
            raise SandboxError(type(exc).__name__) from exc
        kept: list[bytes] = []
        size = 0
        over = threading.Event()

        def feed() -> None:
            try:
                proc.stdin.write(code.encode("utf-8"))
                proc.stdin.close()
            except OSError as exc:      # the container ended before reading it all
                _log.info("Learn run: standard input closed early (%s)", type(exc).__name__)

        def drain() -> None:
            nonlocal size
            while True:
                chunk = proc.stdout.read1(8192)
                if not chunk:
                    return
                room = limits.output_bytes - size
                if room > 0:
                    kept.append(chunk[:room])
                size += len(chunk)
                if size > limits.output_bytes:
                    over.set()

        threads = [threading.Thread(target=feed, daemon=True), threading.Thread(target=drain, daemon=True)]
        for thread in threads:
            thread.start()
        deadline = started + limits.seconds
        while proc.poll() is None and not over.is_set() and time.monotonic() < deadline:
            over.wait(0.05)
        stopped = proc.poll() is None
        if stopped:
            _remove(exe, container)     # kills and removes the container itself
            if proc.poll() is None:     # then the docker client, which no longer has one
                proc.kill()
            proc.wait()
        for thread in threads:
            thread.join(timeout=5)
        seconds = time.monotonic() - started
        output = b"".join(kept).decode("utf-8", "replace")
        if not stopped and proc.returncode in (125, 126, 127):
            # docker run's own exit statuses: 125 the daemon could not create or start
            # the container, 126/127 the image's python cannot run. A block that calls
            # sys.exit(125) is taken for one too; the cost is a refusal, never a run.
            _remove(exe, container)
            raise SandboxError(f"docker run exited {proc.returncode}")
        return RunResult(None if stopped else proc.returncode, output, truncated=size > limits.output_bytes,
                         timed_out=stopped and not over.is_set(), seconds=seconds)

    def build(self, requirements: str, sha: str, log: Path) -> bool:
        exe = self._exe()
        if not exe:
            return False
        log.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="baton-learn-run-") as folder:
            context = Path(folder)
            pins = parse_requirements(requirements)
            (context / "Dockerfile").write_text(dockerfile(pins), encoding="utf-8")
            (context / REQUIREMENTS_FILE).write_text("".join(f"{pin}\n" for pin in pins), encoding="utf-8")
            args = [exe, "build", "--pull", "--label", f"{LABEL}={sha}", "-t", self.image,
                    "-f", str(context / "Dockerfile"), str(context)]
            with log.open("w", encoding="utf-8", errors="replace") as out:
                out.write(f"$ {' '.join(args)}\n")
                out.flush()
                try:
                    r = subprocess.run(args, stdout=out, stderr=subprocess.STDOUT, timeout=BUILD_TIMEOUT,
                                       stdin=subprocess.DEVNULL, **_NO_WINDOW)
                except (OSError, subprocess.SubprocessError) as exc:
                    out.write(f"\nbuild failed: {type(exc).__name__}\n")
                    _log.warning("Learn run: image build failed (%s)", type(exc).__name__)
                    return False
            return r.returncode == 0


# --- the service the routes use ---------------------------------------------------------

def state_key(state: str) -> str:
    """The i18n key that explains a state to him (``learn_run_state_no_image``...)."""
    return "learn_run_state_" + state.replace("-", "_")


@dataclass
class Status:
    state: str                    # one of STATES
    detail: str = ""              # what is wrong with requirements-run.txt
    build_failed: bool = False    # the last build Baton started failed

    @property
    def ready(self) -> bool:
        return self.state == READY

    @property
    def can_build(self) -> bool:
        return self.state in ("no-image", "stale-image")


class LearnRunner:
    """Runs blocks one at a time, a few per minute, and builds the image on request."""

    def __init__(self, data_dir: Path, *, sandbox: Sandbox | None = None, limits: Limits | None = None,
                 max_runs: int = 20, window: float = 60.0, status_ttl: float = 10.0,
                 clock: Callable[[], float] = time.monotonic):
        self.data_dir = Path(data_dir)
        self.sandbox: Sandbox = sandbox or DockerSandbox()
        self.limits = limits or Limits()
        self.max_runs = max_runs
        self.window = window
        self.status_ttl = status_ttl
        self.clock = clock
        self._busy = threading.Lock()
        self._lock = threading.Lock()
        self._probe_lock = threading.Lock()
        self._runs: deque[float] = deque()
        self._cache: dict[str, tuple[float, str]] = {}
        self._building = False
        self._build_failed = False

    @property
    def build_log(self) -> Path:
        return self.data_dir / BUILD_LOG

    def forget(self) -> None:
        with self._lock:
            self._cache.clear()

    def status(self, course_root: Path) -> Status:
        try:
            found = read_requirements(course_root)
        except ValueError as exc:
            return Status("bad-requirements", str(exc))
        except OSError as exc:
            _log.warning("Learn run: could not read %s (%s)", REQUIREMENTS_FILE, type(exc).__name__)
            return Status("bad-requirements", type(exc).__name__)
        if found is None:
            return Status("no-requirements")
        if self._building:
            return Status("building")
        sha = found[1]
        now = self.clock()
        with self._lock:
            cached = self._cache.get(sha)
        if cached and now - cached[0] < self.status_ttl:
            state = cached[1]
        else:
            with self._probe_lock:
                now = self.clock()
                with self._lock:
                    cached = self._cache.get(sha)
                if cached and now - cached[0] < self.status_ttl:
                    state = cached[1]
                else:
                    state = self.sandbox.state(sha)
                    with self._lock:
                        self._cache = {sha: (now, state)}
        return Status(state, build_failed=self._build_failed and state != READY)

    def _count(self) -> None:
        now = self.clock()
        with self._lock:
            while self._runs and self._runs[0] <= now - self.window:
                self._runs.popleft()
            if len(self._runs) >= self.max_runs:
                raise Refused(429, "learn_run_too_many")
            self._runs.append(now)

    def run(self, course: Course, ref: BlockRef) -> RunResult:
        topic, code = find_block(course, ref)
        return self.run_program(course, topic, code, f"{ref.subject}/{ref.topic}/{ref.part} block {ref.index} ({ref.sha[:12]})")

    def run_program(self, course: Course, topic: Topic, program: str, name: str) -> RunResult:
        """``program`` in the sandbox, with everything a run is held to. ``name`` is for the log. It is a block
        of the content (``run``) or his answer to one with its tests (``learn_code``, LE-22), nothing else."""
        status = self.status(course.root)
        if not status.ready:
            raise Refused(503, state_key(status.state), status.state, status.detail)
        data = data_folder(topic)
        if not self._busy.acquire(blocking=False):
            raise Refused(429, "learn_run_busy")
        try:
            self._count()
            try:
                result = self.sandbox.run(program, self.limits, data)
            except SandboxError as exc:
                self.forget()
                _log.warning("Learn run: %s: the sandbox failed (%s)", name, exc)
                raise Refused(503, "learn_run_failed") from None
        finally:
            self._busy.release()
        # Which block, how long, how it ended. Never the output (it may hold anything).
        _log.info("Learn run: %s exit=%s %.2fs%s%s", name, result.exit_code, result.seconds,
                  " timed-out" if result.timed_out else "", " truncated" if result.truncated else "")
        return result

    def start_build(self, course_root: Path) -> Status:
        """Build the image in the background (the owner asked). Refused unless the
        requirements are valid and Docker runs; a build already running is left alone."""
        status = self.status(course_root)
        if status.state not in ("no-image", "stale-image", READY, "building"):
            raise Refused(409 if "requirements" in status.state else 503, state_key(status.state), status.state,
                          status.detail)
        with self._lock:
            if self._building:
                return Status("building")
            self._building = True
        text, sha = read_requirements(course_root) or ("", "")
        threading.Thread(target=self._build, args=(text, sha), name="learn-run-build", daemon=True).start()
        return Status("building")

    def build_now(self, course_root: Path) -> bool:
        """The CLI's build: in the foreground. ``ValueError`` for bad requirements."""
        found = read_requirements(course_root)
        if found is None:
            raise ValueError(f"no {REQUIREMENTS_FILE} in {course_root}")
        ok = self.sandbox.build(found[0], found[1], self.build_log)
        self.forget()
        return ok

    def _build(self, text: str, sha: str) -> None:
        ok = False
        try:
            ok = self.sandbox.build(text, sha, self.build_log)
        except Exception as exc:
            _log.warning("Learn run: image build failed (%s)", type(exc).__name__)
        finally:
            _log.info("Learn run: image build %s (requirements %s)", "finished" if ok else "failed", sha[:12])
            with self._lock:
                self._building = False
                self._build_failed = not ok
                self._cache.clear()
