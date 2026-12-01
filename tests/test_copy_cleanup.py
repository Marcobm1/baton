"""GN-57 (RV-C2): one language per page, drawn icons in scripts, short help texts."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from baton import github, quotas, stored_text
from baton.config import Settings
from baton.i18n import STRINGS
from baton.runner import Task, TaskStore
from baton.web import create_app

ROOT = Path(__file__).resolve().parents[1] / "baton"
STATIC = ROOT / "static"


# ----------------------------------------------------------------- icons

def _macro_paths() -> dict[str, str]:
    base = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")
    body = base[base.index("{% macro icon(name)"):base.index("{%- endmacro %}")]
    return dict(re.findall(r"name == '([\w-]+)' %\}(.*)", body))


def _script_paths() -> dict[str, str]:
    js = (STATIC / "icons.js").read_text(encoding="utf-8")
    return dict(re.findall(r'^\s*"([\w-]+)": \'(.*)\',?$', js, re.M))


def test_script_icons_draw_the_same_shapes_as_the_template_macro():
    macro, script = _macro_paths(), _script_paths()
    assert script, "no icons found in icons.js"
    for name, paths in script.items():
        assert macro.get(name) == paths, f"icon {name!r} differs between icons.js and base.html"


# Symbols that RV-C replaced by drawn icons in templates. Text arrows (← → ↑ ↓)
# stay, as in the templates; "●" stays inside <option>, which cannot hold SVG.
SYMBOLS = "✓✔✕✗☐☑▾▸▴↶↷↻✎⎇■−＋⚠★☁🖥🔒"


def test_scripts_draw_icons_instead_of_text_symbols():
    for name in ("task-map.js", "chat-common.js", "chat.js", "agents-chat.js"):
        code = "\n".join(
            line for line in (STATIC / name).read_text(encoding="utf-8").splitlines()
            if not line.lstrip().startswith("//")
        )
        found = sorted({ch for ch in code if ch in SYMBOLS})
        assert not found, f"{name} still writes {found}; use HuoIcon from icons.js"


def test_icons_script_loads_before_page_scripts(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    html = TestClient(create_app(Settings(data_dir=tmp_path, self_update=False))).get("/chat").text
    assert html.index("/static/icons.js") < html.index("/static/chat-common.js")


# ------------------------------------------------------------- help texts

def test_no_ui_text_over_160_characters():
    # Longer help belongs in the docs; a label or hint should fit two lines.
    long = [f"{lang}.{key} ({len(text)})" for lang, table in STRINGS.items()
            for key, text in table.items() if len(text) > 160]
    assert not long, "UI texts over 160 characters: " + ", ".join(long)


# ---------------------------------------------------- stored English text

def test_stored_task_messages_and_quota_errors_are_translated_for_display():
    es = lambda text: stored_text.localize(text, "es", "Huo")  # noqa: E731
    assert es("Done: review the pull request.") == "Hecha: revisa la pull request."
    assert es("Done: merged into main after a review by Claude Code.") == \
        "Hecha: fusionada en main tras la revisión de Claude Code."
    assert es("Chain stopped because GN-01 was failed.") == "Cadena detenida: GN-01 falló."
    assert es("Waiting for checklist items: GN-01, GN-02") == "Esperando a las tareas: GN-01, GN-02"
    # A message built from several sentences comes out whole.
    assert es("Cancelled. Nothing was committed or pushed; the worktree and the local branch were removed.") == \
        "Cancelada. No se hizo commit ni push; se borraron el worktree y la rama local."
    assert es("Stopped after 30 minutes. What the agent had already done stays in the folder. "
              "Files changed: 2 created, 1 modified, 0 deleted.") == (
        "Parada tras 30 minutos. Lo que el agente ya había hecho se queda en la carpeta. "
        "Archivos cambiados: 2 creados, 1 modificados, 0 borrados.")
    assert es("Baton stopped while this task was running.") == "Huo se paró mientras esta tarea se ejecutaba."
    assert es("key not valid (401)") == "clave no válida (401)"
    assert es("no answer (TimeoutError)") == "sin respuesta (TimeoutError)"
    # What Baton did not write (an exception's own words) is left alone; English pages are untouched.
    assert es("fatal: not a git repository") == "fatal: not a git repository"
    assert stored_text.localize("Done: review the pull request.", "en") == "Done: review the pull request."
    assert stored_text.localize("", "es") == ""
    # A title with a backslash is not read as a regex group reference.
    assert stored_text.localize("Huo stopped while this task was running.", "es", r"A\1B").startswith(r"A\1B ")


def test_task_page_shows_the_stored_message_in_spanish(tmp_path):
    store = TaskStore(tmp_path)
    store.save(Task(
        id="t-msg", repo="u/demo", title="Polish UI", details="", agent="codex", where="local",
        created_at=1.0, finished_at=2.0, status="no-changes",
        message="The agent finished without changing anything.",
    ))
    client = TestClient(create_app(Settings(data_dir=tmp_path, lang="es", self_update=False)))
    html = client.get("/tasks/t-msg").text
    assert "El agente terminó sin cambiar nada." in html
    assert "The agent finished without changing anything." not in html


def test_quotas_error_and_refresh_line_read_as_sentences(tmp_path, monkeypatch):
    app = create_app(Settings(data_dir=tmp_path, lang="es", self_update=False))
    ctx = app.state.ctx
    monkeypatch.setattr(ctx, "refresh_go", lambda: "key not valid (401)")
    monkeypatch.setattr(ctx, "gemini_error", lambda: "")
    monkeypatch.setattr(quotas, "all_windows", lambda *a, **k: [])
    ctx.scheduler.claude_minutes, ctx.scheduler.codex_minutes, ctx.scheduler.hours = 30, 60, "8-24"
    ctx.scheduler.results = {"claude": (0.0, True, "ok")}
    html = TestClient(app).get("/quotas").text
    assert "OpenCode Go: clave no válida (401)" in html
    assert "Comprobación automática: Claude cada 30 min, Codex cada 60 min, de 8:00 a 24:00" in html
    assert "Claude /30m" not in html


# --------------------------------------------------------------- ranking

def test_ranking_criteria_fold_away_instead_of_one_long_line(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    app = create_app(Settings(data_dir=tmp_path, lang="en", self_update=False))
    ranking = app.state.ctx.ranking
    job = ranking.start("opencode-go/glm-5.3", "search", "Find the config loader")
    ranking.finish(job, "done", "Found it")
    ranking.review(job, "human", 8, 7, 6, "")
    html = TestClient(app).get("/ranking").text
    assert '<details class="criteria"><summary>By criterion</summary>' in html
    assert "<dt>Assignment fulfillment</dt><dd>8.0</dd>" in html
