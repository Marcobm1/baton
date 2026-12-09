"""GN-190: a configured model started outside Baton counts as known GPU use."""

import json
from types import SimpleNamespace

import psutil

from baton import alerts, machines, models


def _setup(tmp_path):
    server = tmp_path / "llama-server.exe"
    server.write_text("")
    gguf = tmp_path / "m.gguf"
    gguf.write_text("")
    (tmp_path / models.CONFIG_NAME).write_text(json.dumps({
        "server": str(server),
        "models": [{"id": "m", "file": str(gguf), "port": 18123}]}), encoding="utf-8")
    return server, gguf


def _fake_procs(monkeypatch, *procs):
    monkeypatch.setattr(psutil, "process_iter", lambda attrs=None: [
        SimpleNamespace(info={"name": n, "cmdline": c}) for n, c in procs])


def test_a_hand_started_configured_server_counts(tmp_path, monkeypatch):
    server, gguf = _setup(tmp_path)
    _fake_procs(monkeypatch, ("llama-server.exe", [str(server), "-m", str(gguf), "-ngl", "99"]))
    assert models.LocalModels(tmp_path).uses_gpu() is True


def test_the_equals_form_counts(tmp_path, monkeypatch):
    server, gguf = _setup(tmp_path)
    _fake_procs(monkeypatch, ("llama-server", [str(server), f"--model={gguf}"]))
    assert models.LocalModels(tmp_path).uses_gpu() is True


def test_an_unlisted_file_or_other_process_does_not_count(tmp_path, monkeypatch):
    server, gguf = _setup(tmp_path)
    _fake_procs(monkeypatch,
                ("llama-server.exe", [str(server), "-m", str(tmp_path / "other.gguf")]),
                ("python.exe", ["python", "-m", str(gguf)]),
                ("llama-server.exe", [str(server)]))
    assert models.LocalModels(tmp_path).uses_gpu() is False


def test_the_gpu_apps_are_parsed_and_named_in_the_alert(tmp_path):
    apps = machines.parse_gpu_apps(
        "4242, C:\\Tools\\bench.exe\nbad line\n4242, bench.exe\n77, python.exe\n")
    assert apps == [{"pid": 4242, "name": "bench.exe"}, {"pid": 77, "name": "python.exe"}]
    assert machines.sanitize_metrics({"gpu": {"apps": apps + [{"pid": "x", "name": "n"}]}})["gpu"]["apps"] == apps

    engine = alerts.AlertEngine(tmp_path)
    card = {"id": "local", "name": "PC", "status": "online", "local": True,
            "metrics": {"gpu": {"util_pct": 90.0, "apps": apps}}}
    engine.evaluate([card], local_gpu_busy=False, now=1000.0)
    opened = engine.evaluate([card], local_gpu_busy=False, now=1030.0)
    assert "bench.exe (PID 4242)" in opened[0]["message"]
