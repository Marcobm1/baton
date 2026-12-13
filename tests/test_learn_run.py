"""LE-07: python run blocks run in the Docker sandbox (docs/learning.md#runnable-python-blocks-le-07-2026-12-13).

No test runs Docker. The web tests give ``LearnRunner`` a fake sandbox that records
what it was asked to run; ``DockerSandbox.run`` is tested with ``docker_command``
swapped for this Python, so the cap, the time limit and the exit statuses are real
process behaviour without a container. ``tests/conftest.py`` makes the real sandbox
"no Docker" everywhere else."""

from __future__ import annotations

import html
import logging
import os
import re
import sys
import threading
from pathlib import Path

import pytest

from baton import learn_run
from baton.learn_render import PartRenderer
from baton.learn_run import (IMAGE, REQUIREMENTS_FILE, BlockRef, DockerSandbox, LearnRunner, Limits, Refused,
                             RunResult, SandboxError, code_hash, docker_command, dockerfile, find_block,
                             parse_requirements, read_requirements, run_blocks)
from baton.learning import load_course, read_part
from test_learn_pages import EN, ES, EXAMPLE, PART1, TOPIC, TOPIC_DIR, course_copy, edit, make_client  # noqa: F401
from test_learn_progress import token

PART_FILE = f"{TOPIC_DIR}/01-what-a-list-holds.md"
PART_ID = "01-what-a-list-holds"
RUN_URL = f"{TOPIC}/run/{PART_ID}/1"
STATUS_URL = f"{TOPIC}/run/status"
BUILD_URL = f"{TOPIC}/run/build"
EVIL = "import os\nos.system('calc.exe')\n"


class FakeSandbox:
    """Records every call. ``gate`` (an Event) makes ``run`` wait until it is set."""

    def __init__(self, state: str = "ready", result: RunResult | None = None):
        self._state = state
        self.result = result or RunResult(0, "[1, 2, 3, 4]\nTrue\n", seconds=0.42)
        self.runs: list[tuple[str, Limits, Path | None]] = []
        self.builds: list[tuple[str, str]] = []
        self.asked: list[str] = []
        self.gate: threading.Event | None = None
        self.started = threading.Event()

    def state(self, sha: str) -> str:
        self.asked.append(sha)
        return self._state

    def run(self, code: str, limits: Limits, data: Path | None) -> RunResult:
        self.runs.append((code, limits, data))
        self.started.set()
        if self.gate is not None:
            self.gate.wait(5)
        return self.result

    def build(self, requirements: str, sha: str, log: Path) -> bool:
        self.builds.append((requirements, sha))
        return True


def disk_code(root: Path = EXAMPLE, index: int = 1) -> str:
    course = load_course(root)
    topic = course.subject("01-python-basics").topic("01-lists")
    part = read_part(root, topic.dir, "01-what-a-list-holds.md")
    return run_blocks(part)[index - 1].code


def client_with(tmp_path, sandbox: FakeSandbox, folder: Path = EXAMPLE, lang: str = "en", **kw):
    client = make_client(tmp_path, folder, lang)
    ctx = client.app.state.ctx
    ctx.learn_runner = LearnRunner(ctx.settings.data_dir, sandbox=sandbox, **kw)
    return client


def run(client, sha: str, url: str = RUN_URL, csrf: str | None = None, **headers):
    csrf = token(client) if csrf is None else csrf
    body = {"sha": sha} if not isinstance(sha, dict) else sha
    return client.post(url, json=body, headers={"X-Baton-CSRF": csrf, **headers})


# --- the browser never sends code -----------------------------------------------------------

def test_a_run_executes_the_block_on_disk_and_never_code_from_the_request(tmp_path):
    fake = FakeSandbox()
    client = client_with(tmp_path, fake)
    code = disk_code()
    r = run(client, {"sha": code_hash(code), "code": EVIL, "source": EVIL})
    assert r.status_code == 200, r.text
    assert [c for c, _, _ in fake.runs] == [code]
    assert "os.system" not in code
    data = r.json()
    assert data["exit"] == 0 and data["timed_out"] is False and data["truncated"] is False
    assert "[1, 2, 3, 4]" in data["html"] and "learn-run-result is-ok" in data["html"]


def test_text_that_is_not_a_block_on_disk_never_runs(tmp_path):
    fake = FakeSandbox()
    client = client_with(tmp_path, fake)
    sha = code_hash(disk_code())
    refused = {
        "hash of other code": (code_hash(EVIL), RUN_URL, 409),
        "no second block": (sha, f"{TOPIC}/run/{PART_ID}/2", 404),
        "block zero": (sha, f"{TOPIC}/run/{PART_ID}/0", 400),
        "not a number": (sha, f"{TOPIC}/run/{PART_ID}/1x", 400),
        "full-width digit": (sha, f"{TOPIC}/run/{PART_ID}/%EF%BC%91", 400),
        "part not in topic.yml": (sha, f"{TOPIC}/run/03-nope/1", 404),
        "rubric as part": (sha, f"{TOPIC}/run/reading-check.rubric/1", 404),
        "other topic": (sha, "/learn/01-python-basics/02-nope/run/01-what-a-list-holds/1", 404),
        "dot-dot part": (sha, f"{TOPIC}/run/..%2F..%2Fcourse/1", 404),
        "short hash": (sha[:12], RUN_URL, 400),
        "upper-case hash": (sha.upper(), RUN_URL, 400),
    }
    for name, (sent, url, status) in refused.items():
        r = run(client, sent, url)
        assert r.status_code in (status, 404), (name, r.status_code, r.text)
        assert "error" in r.json() or r.status_code == 404, name
    assert run(client, {"code": EVIL}).status_code == 400
    assert run(client, ["not", "a", "mapping"]).status_code == 400
    assert fake.runs == []


def test_a_block_changed_on_disk_is_refused_until_the_page_has_the_new_one(tmp_path, course_copy):  # noqa: F811
    fake = FakeSandbox()
    client = client_with(tmp_path, fake, course_copy)
    page = client.get(PART1).text
    shown = re.search(r'data-run-sha="([0-9a-f]{64})"', page).group(1)
    assert shown == code_hash(disk_code(course_copy))
    edit(course_copy, PART_FILE, "print(a is b)  # True", "print(a is b)  # True\nimport os; os.listdir('/')")
    r = run(client, shown)
    assert r.status_code == 409 and r.json()["error"] == EN["learn_run_changed"]
    assert fake.runs == []
    # The new version runs at once, even before the course cache reads the folder again.
    new = disk_code(course_copy)
    assert run(client, code_hash(new)).status_code == 200
    assert fake.runs[0][0] == new


def test_find_block_reads_the_part_again_from_disk(course_copy):  # noqa: F811
    course = load_course(course_copy)
    sha = code_hash(disk_code(course_copy))
    ref = BlockRef("01-python-basics", "01-lists", PART_ID, 1, sha)
    assert find_block(course, ref)[1] == disk_code(course_copy)
    (course_copy / PART_FILE).unlink()
    with pytest.raises(Refused) as caught:
        find_block(course, ref)      # the cached course still lists it; the disk does not
    assert caught.value.status == 404


def test_read_part_goes_through_the_topic_gate(tmp_path):
    topic_dir = EXAMPLE / TOPIC_DIR
    assert read_part(EXAMPLE, topic_dir, "01-what-a-list-holds.md") is not None
    for name in ("../01-lists/01-what-a-list-holds.md", "..\\x.md", "/etc/passwd", "C:/x.md",
                 "reading-check.rubric.md", "widgets/list-boxes.html", "missing.md"):
        assert read_part(EXAMPLE, topic_dir, name) is None, name


# --- the sandbox and its limits --------------------------------------------------------------

def test_the_limits_reach_the_sandbox(tmp_path):
    fake = FakeSandbox()
    limits = Limits(seconds=7, memory="128m", cpus="0.5", pids=16, output_bytes=1000, work_mb=8)
    client = client_with(tmp_path, fake, limits=limits)
    assert run(client, code_hash(disk_code())).status_code == 200
    assert fake.runs[0][1] == limits
    assert fake.runs[0][2] is None          # the example topic has no data/ folder


def test_the_container_has_no_network_no_host_and_every_limit():
    limits = Limits(seconds=7, memory="128m", cpus="0.5", pids=16, output_bytes=1000, work_mb=8)
    args = docker_command(container="baton-learn-run-x", limits=limits, docker_bin="docker")
    joined = " ".join(args)
    for flag in ("--rm", "--init", "--network=none", "--read-only", "--cap-drop=ALL",
                 "--security-opt=no-new-privileges:true", "--pids-limit=16", "--memory=128m",
                 "--memory-swap=128m", "--cpus=0.5"):
        assert flag in args, flag
    assert args[args.index("--user") + 1] == "10001:10001"
    tmpfs = [args[i + 1] for i, a in enumerate(args) if a == "--tmpfs"]
    assert [t.split(":")[0] for t in tmpfs] == ["/work", "/tmp"]
    assert all("noexec" in t and "nosuid" in t and "size=8m" in t for t in tmpfs)
    # No host folder, socket, volume, privileged mode, host network or environment.
    for word in ("-v", "--volume", "--mount", "--privileged", "--network=host", "--env-file", "docker.sock",
                 "--cap-add", "--pid=host", "--ipc=host"):
        assert word not in args, word
    assert args[-4:] == [IMAGE, "python", "-I", "-"]      # the code goes on standard input
    assert "print" not in joined


def test_a_data_folder_is_mounted_read_only_and_must_stay_in_the_topic(tmp_path, course_copy):  # noqa: F811
    data = course_copy / TOPIC_DIR / "data"
    data.mkdir()
    (data / "numbers.csv").write_text("1,2,3\n", encoding="utf-8")
    fake = FakeSandbox()
    client = client_with(tmp_path, fake, course_copy)
    assert run(client, code_hash(disk_code(course_copy))).status_code == 200
    mounted = fake.runs[0][2]
    assert mounted == data.resolve()
    args = docker_command(container="c", limits=Limits(), data=mounted, docker_bin="docker")
    mount = args[args.index("--mount") + 1]
    assert mount.endswith(",dst=/data,readonly") and mount.startswith("type=bind,src=")
    # A hard link shares its file with a place outside the folder: refused, not mounted.
    outside = tmp_path / "secret.txt"
    outside.write_text("secret", encoding="utf-8")
    try:
        os.link(outside, data / "linked.txt")
    except OSError:
        pytest.skip("no hard links on this file system")
    r = run(client, code_hash(disk_code(course_copy)))
    assert r.status_code == 409 and r.json()["error"] == EN["learn_run_bad_data"]
    assert len(fake.runs) == 1


def test_a_data_link_out_of_the_topic_is_refused(tmp_path, course_copy):  # noqa: F811
    outside = tmp_path / "outside"
    outside.mkdir()
    link = course_copy / TOPIC_DIR / "data"
    if os.name == "nt":
        import _winapi   # a junction needs no Developer Mode, unlike a symbolic link
        _winapi.CreateJunction(str(outside), str(link))
    else:
        link.symlink_to(outside, target_is_directory=True)
    fake = FakeSandbox()
    client = client_with(tmp_path, fake, course_copy)
    r = run(client, code_hash(disk_code(course_copy)))
    assert r.status_code == 409 and fake.runs == []


_real_run = DockerSandbox.run    # captured at import, before conftest stubs it for every test


@pytest.fixture
def local_process(monkeypatch):
    """The real ``DockerSandbox.run`` with ``docker_command`` swapped for this Python running a script."""
    removed: list[str] = []

    def use(script: str):
        monkeypatch.setattr(learn_run, "docker_command", lambda **kw: [sys.executable, "-I", "-c", script])
        monkeypatch.setattr(learn_run, "_remove", lambda exe, container: removed.append(container))
        monkeypatch.setattr(DockerSandbox, "run", _real_run)
        return DockerSandbox(docker_bin=sys.executable), removed
    return use


def test_output_is_capped_and_the_container_stopped(local_process):
    sandbox, removed = local_process("import sys\nwhile True: sys.stdout.write('x' * 4096)")
    result = sandbox.run("", Limits(seconds=20, output_bytes=10_000), None)
    assert result.truncated and not result.timed_out and result.exit_code is None
    assert len(result.output) == 10_000 and set(result.output) == {"x"}
    assert len(removed) == 1 and removed[0].startswith("baton-learn-run-")


def test_the_time_limit_stops_it(local_process):
    sandbox, removed = local_process("import time\nprint('start', flush=True)\ntime.sleep(30)")
    result = sandbox.run("", Limits(seconds=1.5), None)
    assert result.timed_out and result.exit_code is None and result.output.strip() == "start"
    assert 1.4 < result.seconds < 15 and len(removed) == 1


def test_the_code_goes_on_standard_input_and_the_exit_status_comes_back(local_process):
    sandbox, removed = local_process("import sys\ncode = sys.stdin.read()\nprint(len(code))\nsys.exit(3)")
    result = sandbox.run("print('hi')\n", Limits(seconds=20), None)
    assert result.exit_code == 3 and result.output.strip() == "12" and not result.truncated
    assert removed == []


def test_docker_s_own_failure_is_not_shown_as_output(local_process):
    sandbox, removed = local_process("import sys\nprint('docker: Error response from daemon')\nsys.exit(125)")
    with pytest.raises(SandboxError):
        sandbox.run("", Limits(seconds=20), None)


def test_the_result_is_escaped_and_says_how_it_ended():
    render = PartRenderer(load_course(EXAMPLE), EN)
    limits = Limits(seconds=30, output_bytes=64 * 1024)
    out = render.run_result(RunResult(1, "<script>alert(1)</script>\n<img src=x onerror=alert(2)>", seconds=0.5),
                            limits)
    assert "<script>" not in out and "<img" not in out
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in out
    assert "is-error" in out and html.escape(EN["learn_run_exit"] % (1, "0.5")) in out
    timed = render.run_result(RunResult(None, "", timed_out=True, seconds=30.2), limits)
    assert html.escape(EN["learn_run_timeout"] % "30") in timed and EN["learn_run_no_output"] in timed
    cut = render.run_result(RunResult(None, "x" * 10, truncated=True), limits)
    assert html.escape(EN["learn_run_stopped"]) in cut and EN["learn_run_truncated"] % 64 in cut


def test_the_output_in_the_reply_is_escaped(tmp_path):
    fake = FakeSandbox(result=RunResult(0, '</pre><script>fetch("/api")</script>', seconds=0.1))
    client = client_with(tmp_path, fake)
    data = run(client, code_hash(disk_code())).json()
    assert "<script>" not in data["html"] and "&lt;script&gt;" in data["html"]


# --- not ready: refuse and say why, never run on the host --------------------------------------

def test_without_docker_the_run_is_refused_with_the_reason(tmp_path):
    client = make_client(tmp_path)          # the real runner; conftest says "no Docker"
    status = client.get(STATUS_URL).json()
    assert status == {"ready": False, "state": "no-docker", "message": EN["learn_run_state_no_docker"],
                      "can_build": False, "building": False, "build": EN["learn_run_build"]}
    r = run(client, code_hash(disk_code()))
    assert r.status_code == 503 and r.json() == {"error": EN["learn_run_state_no_docker"], "state": "no-docker"}


@pytest.mark.parametrize("state", ["docker-stopped", "no-image", "stale-image", "no-docker"])
def test_each_state_that_is_not_ready_refuses(tmp_path, state):
    fake = FakeSandbox(state)
    client = client_with(tmp_path, fake)
    assert run(client, code_hash(disk_code())).status_code == 503
    status = client.get(STATUS_URL).json()
    assert status["ready"] is False and status["can_build"] is (state in ("no-image", "stale-image"))
    assert fake.runs == [] and fake.builds == []


def test_the_image_is_checked_against_the_requirements_it_was_built_from(tmp_path, course_copy):  # noqa: F811
    fake = FakeSandbox()
    client = client_with(tmp_path, fake, course_copy)
    client.get(STATUS_URL)
    text = (course_copy / REQUIREMENTS_FILE).read_text(encoding="utf-8")
    assert fake.asked == [read_requirements(course_copy)[1]]
    assert read_requirements(course_copy) == (text, code_hash(text))


def test_line_endings_do_not_change_the_requirements_sha(course_copy):  # noqa: F811
    # A Windows checkout (git autocrlf) writes CRLF; the image must not look stale for it.
    path = course_copy / REQUIREMENTS_FILE
    lf = path.read_text(encoding="utf-8")
    path.write_bytes(lf.replace("\n", "\r\n").encode("utf-8"))
    crlf_found = read_requirements(course_copy)
    path.write_bytes(lf.encode("utf-8"))
    assert crlf_found == read_requirements(course_copy) == (lf, code_hash(lf))


def test_a_course_without_requirements_cannot_run(tmp_path, course_copy):  # noqa: F811
    (course_copy / REQUIREMENTS_FILE).unlink()
    fake = FakeSandbox()
    client = client_with(tmp_path, fake, course_copy)
    assert client.get(STATUS_URL).json()["state"] == "no-requirements"
    r = run(client, code_hash(disk_code(course_copy)))
    assert r.status_code == 503 and r.json()["error"] == EN["learn_run_state_no_requirements"]
    assert fake.runs == [] and fake.asked == []


def test_bad_requirements_say_which_line(tmp_path, course_copy):  # noqa: F811
    (course_copy / REQUIREMENTS_FILE).write_text("numpy==2.5.5\n--index-url https://evil.example/simple\n",
                                                 encoding="utf-8")
    client = client_with(tmp_path, FakeSandbox(), course_copy, lang="es")
    status = client.get(STATUS_URL).json()
    assert status["state"] == "bad-requirements" and "line 2" in status["message"]
    assert status["message"].startswith("requirements-run.txt no es válido")


@pytest.mark.parametrize("line", [
    "numpy>=2", "numpy", "numpy==2.*", "-r other.txt", "--index-url https://x.example", "-e .",
    "git+https://github.com/x/y", "numpy @ https://x.example/numpy.whl", "numpy==2.5.5; python_version<'4'",
    "numpy[dev]==2.5.5", "numpy == 2.5.5", "./local.whl",
])
def test_requirements_take_exact_pins_only(line):
    with pytest.raises(ValueError, match="line 2"):
        parse_requirements(f"# comment\n{line}\n")


def test_requirements_pins_and_the_image_they_build():
    pins = parse_requirements("\ufeff# runner\nnumpy==2.5.5   # same as his PC\n\nPyYAML==6.0.4\n")
    assert pins == ["numpy==2.5.5", "PyYAML==6.0.4"]
    assert parse_requirements("# standard library only\n") == []
    file = dockerfile(pins)
    assert "FROM python:3.13-slim" in file and "--no-deps --only-binary=:all:" in file and "pip check" in file
    assert "USER 10001:10001" in file
    assert "pip install" not in dockerfile([])


# --- building the image: only when he asks -------------------------------------------------------

def test_a_run_or_a_status_never_builds(tmp_path):
    fake = FakeSandbox("no-image")
    client = client_with(tmp_path, fake)
    client.get(STATUS_URL)
    run(client, code_hash(disk_code()))
    assert fake.builds == []


def test_the_build_button_builds_once_from_the_content_requirements(tmp_path):
    fake = FakeSandbox("no-image")
    client = client_with(tmp_path, fake)
    r = client.post(BUILD_URL, headers={"X-Baton-CSRF": token(client)})
    assert r.status_code == 202 and r.json()["building"] is True
    runner = client.app.state.ctx.learn_runner
    for _ in range(200):
        if fake.builds and not runner._building:
            break
        threading.Event().wait(0.02)
    text, sha = read_requirements(EXAMPLE)
    assert fake.builds == [(text, sha)]


def test_the_build_needs_docker_and_valid_requirements(tmp_path, course_copy):  # noqa: F811
    client = make_client(tmp_path)          # no Docker
    r = client.post(BUILD_URL, headers={"X-Baton-CSRF": token(client)})
    assert r.status_code == 503
    (course_copy / REQUIREMENTS_FILE).unlink()
    fake = FakeSandbox("no-image")
    client = client_with(tmp_path, fake, course_copy)
    r = client.post(BUILD_URL, headers={"X-Baton-CSRF": token(client)})
    assert r.status_code == 409 and fake.builds == []


# --- the same checks as every write --------------------------------------------------------------

@pytest.mark.parametrize("url", [RUN_URL, BUILD_URL])
def test_runs_and_builds_need_the_token_and_the_same_origin(tmp_path, url):
    fake = FakeSandbox("no-image" if url == BUILD_URL else "ready")
    client = client_with(tmp_path, fake)
    sha = code_hash(disk_code())
    good = token(client)
    assert client.post(url, json={"sha": sha}).status_code == 403
    assert client.post(url, json={"sha": sha}, headers={"X-Baton-CSRF": "wrong"}).status_code == 403
    assert client.post(url, json={"sha": sha}, headers={"X-Baton-CSRF": good,
                                                        "Origin": "https://evil.example"}).status_code == 403
    # A form post (what another site could send without scripts) has no header token.
    assert client.post(url, data={"csrf": good, "sha": sha}).status_code == 403
    assert fake.runs == [] and fake.builds == []
    ok = client.post(url, json={"sha": sha}, headers={"X-Baton-CSRF": good, "Origin": "http://testserver"})
    assert ok.status_code in (200, 202)


def test_one_run_at_a_time(tmp_path):
    fake = FakeSandbox()
    fake.gate = threading.Event()
    runner = LearnRunner(tmp_path, sandbox=fake)
    course = load_course(EXAMPLE)
    ref = BlockRef("01-python-basics", "01-lists", PART_ID, 1, code_hash(disk_code()))
    first = threading.Thread(target=runner.run, args=(course, ref))
    first.start()
    assert fake.started.wait(5)
    with pytest.raises(Refused) as caught:
        runner.run(course, ref)
    assert caught.value.status == 429 and caught.value.key == "learn_run_busy"
    fake.gate.set()
    first.join(5)
    assert runner.run(course, ref).exit_code == 0
    assert len(fake.runs) == 2


def test_a_few_runs_per_minute(tmp_path):
    now = [1000.0]
    fake = FakeSandbox()
    client = client_with(tmp_path, fake, max_runs=3, window=60, clock=lambda: now[0])
    sha = code_hash(disk_code())
    assert [run(client, sha).status_code for _ in range(4)] == [200, 200, 200, 429]
    assert run(client, sha).json()["error"] == EN["learn_run_too_many"]
    now[0] += 61
    assert run(client, sha).status_code == 200
    assert len(fake.runs) == 4


def test_each_run_is_logged_without_its_output(tmp_path, caplog):
    fake = FakeSandbox(result=RunResult(0, "le07-private-output\n", seconds=1.25))
    client = client_with(tmp_path, fake)
    sha = code_hash(disk_code())
    with caplog.at_level(logging.INFO, logger="baton.learn_run"):
        run(client, sha)
    lines = [r.getMessage() for r in caplog.records if r.name == "baton.learn_run"]
    assert any(f"01-python-basics/01-lists/{PART_ID} block 1 ({sha[:12]}) exit=0 1.25s" in line for line in lines)
    assert "le07-private-output" not in caplog.text


# --- the page ---------------------------------------------------------------------------------

@pytest.mark.parametrize("lang,t", [("en", EN), ("es", ES)])
def test_the_block_has_run_and_copy_and_names_itself_without_its_code(tmp_path, lang, t):
    page = make_client(tmp_path, lang=lang).get(PART1).text
    block = re.search(r'<div class="learn-codeblock learn-run".*?</div>\n</div>', page, re.S).group(0)
    sha = code_hash(disk_code())
    assert f'data-run-url="{RUN_URL}"' in block and f'data-run-sha="{sha}"' in block
    assert f'data-run-status="{STATUS_URL}"' in block
    assert f'data-learn-run-go hidden>{t["learn_run"]}</button>' in block      # shown only once ready
    assert f'data-learn-copy>{t["learn_copy"]}</button>' in block
    assert html.escape(t["learn_run_running"]) in block and 'aria-live="polite"' in block
    head = block[:block.index(">")]
    assert "print(" not in head and "append" not in head                    # the code is in <pre> only
    assert "b.append(4)" in block


def test_every_run_string_is_in_both_languages():
    keys = {k for k in EN if k.startswith("learn_run")}
    assert len(keys) > 15 and keys == {k for k in ES if k.startswith("learn_run")}
    for state in learn_run.STATES:
        if state != "ready":
            assert learn_run.state_key(state) in keys, state
