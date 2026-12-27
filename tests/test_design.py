"""Design system guards: the mode switch on every page, colours only in the token file
(Paper and Night, static/paper-night.css), both Night blocks identical, the contrast
of every text on its background, and the four states apart in lightness (DS-02)."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from baton import github, pwa
from baton.config import Settings
from baton.web import create_app
from design_tokens import (ALL_SHEETS, HUO_SHEETS, LOOKS, MODES, blocks, colour, contrast, declaration, lightness, over, rgba,
                           rules, tokens)

STATIC = Path(__file__).resolve().parents[1] / "baton" / "static"
TEMPLATES = STATIC.parent / "templates"
CSS = (STATIC / "style.css").read_text(encoding="utf-8")
DOC = (Path(__file__).resolve().parents[1] / "docs" / "design.md").read_text(encoding="utf-8")
HEX = re.compile(r"#[0-9a-fA-F]{3,8}\b")


@pytest.mark.parametrize("lang", ["en", "es"])
def test_theme_switch_on_every_page(tmp_path, monkeypatch, lang):
    async def no_projects(self, force=False):
        return [], []
    monkeypatch.setattr(github.Hub, "load", no_projects)
    client = TestClient(create_app(Settings(data_dir=tmp_path, lang=lang, self_update=False)))
    for path in ("/", "/tasks", "/tasks/new", "/quotas", "/models", "/chat", "/townhall", "/ranking", "/machines",
                 "/tools", "/notes"):
        page = client.get(path).text
        head = page[:page.index("</head>")]
        # DS-02: Paper and Night on every page, with the token file and the two first faces.
        assert f'<html lang="{lang}" class="paper-night">' in page, path
        assert "/static/paper-night.css?v=" in head and "/static/fonts/inter-latin.woff2" in head, path
        # The saved theme is applied by an inline script before the stylesheet loads.
        assert head.index('localStorage.getItem("baton-theme")') < head.index("/static/style.css"), path
        assert "data-theme-choice=" not in page
        if path == "/chat":
            assert page.count("data-theme-cycle") == 2                    # the rail's, and the drawer's on a phone
            assert 'class="mobile-top"' not in page and 'class="lk-foot"' in page
        else:
            assert page.count("data-theme-cycle") == 2, path               # the rail's, and the top bar's on a phone
            assert 'class="tab-bar"' in page and 'class="lk-foot"' not in page, path
        # HX-126: the places and the list of conversations are the same on all of them.
        assert page.count('class="rail"') == page.count('id="chat-sidebar"') == page.count("data-thread-list>") == 1, path
    assert client.get("/static/theme.js").status_code == 200


def test_colours_live_only_in_the_token_file():
    # DS-02: static/paper-night.css is the one place with colours. Every other stylesheet
    # and every template uses var(--…); the pieces that cannot (theme-color tags, the
    # manifest, the offline page) read the file through pwa.mode_colours().
    for name in sorted(p.name for p in STATIC.glob("*.css")):
        if name == "paper-night.css" or name.startswith(("xterm-", "katex-")):   # their own files, unchanged (HX-23, HX-63)
            continue
        css = re.sub(r"/\*.*?\*/", "", (STATIC / name).read_text(encoding="utf-8"), flags=re.S)
        assert not HEX.findall(css), (name, HEX.findall(css))
        assert not re.search(r"\b(rgba?|hsla?|hwb|lab|lch|oklab|oklch)\(", css), name
    for path in sorted(TEMPLATES.glob("*.html")):
        text = path.read_text(encoding="utf-8")
        # A colour in a template is a hex after a colon, a quote of content= or a space;
        # links to an anchor (href="#notes") are not colours.
        found = re.findall(r"(?:[:\s]|content=\")(#[0-9a-fA-F]{3,8})\b(?![\w-])", text)
        assert not found, (path.name, found)
        assert not re.search(r"\b(rgba?|hsla?)\(", text), path.name
    # Scripts: only the white a photo gets under a transparent PNG before it becomes a JPEG.
    for path in sorted(STATIC.glob("*.js")):
        if path.name.startswith(("mermaid-", "katex-")):              # their own files, unchanged (HX-42, HX-63)
            continue
        found = [h for h in re.findall(r"[\"'](#[0-9a-fA-F]{3,8})[\"']", path.read_text(encoding="utf-8"))]
        assert found == (["#fff"] if path.name == "chat-common.js" else []), (path.name, found)


def test_the_pieces_without_a_stylesheet_use_the_token_file(tmp_path):
    paper, night = pwa.mode_colours()["light"], pwa.mode_colours()["dark"]
    assert paper == blocks()["light"] and night == blocks()["dark"]
    client = TestClient(create_app(Settings(data_dir=tmp_path, lang="en", self_update=False)))
    head = client.get("/").text.split("</head>")[0]
    assert f'name="theme-color" content="{paper["bar"]}"' in head and f'name="theme-color" content="{night["bar"]}"' in head
    manifest = client.get("/manifest.webmanifest").json()
    assert manifest["background_color"] == night["ground"] and manifest["theme_color"] == night["bar"]
    offline = pwa.offline_document({"offline_title": "%s", "offline_text": "%s", "offline_retry": "r", "offline_auto": "a"},
                                   "Huo", "en")
    for role in ("ground", "text", "text-muted", "accent", "on-accent"):
        assert paper[role] in offline and night[role] in offline, role
    # The offline page follows his choice too (the same key as every page).
    assert offline.index('localStorage.getItem("baton-theme")') < offline.index("<style>")
    assert ':root[data-theme="dark"]' in offline


def test_type_and_radius_use_the_tokens():
    # Sizes and corners come from the scale in style.css (docs/design.md), not from
    # one-off numbers. `em`, `%`, `inherit`, 0 and 999px (a pill) are shapes, not steps.
    for name in ALL_SHEETS:
        css = re.sub(r"/\*.*?\*/", "", (STATIC / name).read_text(encoding="utf-8"), flags=re.S)
        for value in re.findall(r"font-size:\s*([^;}]+)", css):
            assert not re.search(r"\d(rem|px)", value), (name, "font-size", value)
        for value in re.findall(r"border-radius:\s*([^;}]+)", css):
            assert not re.search(r"\d(px|rem)", value.replace("999px", "")), (name, "border-radius", value)
    for token in ("fs-xs", "fs-sm", "fs-md", "fs-base", "fs-lg", "fs-xl", "fs-2xl", "fs-field", "radius-xs"):
        assert f"--{token}:" in CSS, token


def test_night_blocks_match():
    # "Auto" on a dark system and the explicit "Night" choice must look the same, and
    # Night gives a value to every colour Paper has.
    found = blocks()
    assert found["dark"] == found["dark-auto"] and set(found["dark"]) == set(found["light"])
    # The other sets (HX-30, HX-93) only change roles that exist, the same way.
    extra = {"bubble", "primary", "on-primary"}      # names of Huo that are aliases in Paper and Night
    for look in LOOKS:
        assert found[f"{look}-dark"] == found[f"{look}-dark-auto"]
        assert set(found[f"{look}-light"]) <= set(found["light"]) | extra and set(found[f"{look}-dark"]) <= set(found["dark"]) | extra
    # And the page, the script and the sheet know the same ones.
    named = "|".join(LOOKS)
    assert f"/^({named})$/" in (TEMPLATES / "base.html").read_text(encoding="utf-8")
    assert f'LOOKS = ["", {", ".join(chr(34) + look + chr(34) for look in LOOKS)}]' in (STATIC / "theme.js").read_text(encoding="utf-8")


# The colours a text may have, and what is drawn under it where no rule sets a background.
TEXTS = ("ink", "muted", "faint", "accent", "accent-text", "ok", "warn", "bad", "queued", "info", "merged", "claude", "openai")
GROUNDS = ("bg", "sidebar", "panel", "panel-2", "surface-off", "code-block")
# Fills that never carry text of their own: progress, lines, dots and stripes.
DECOR = ("track", "line", "line-strong", "outline", "seen", "gemini", "opencode", "high", "medium", "low")
# A rule whose background is a tint of what lies under it, by selector.
UNDER = {".chip[aria-current] .count": "primary"}


@pytest.mark.parametrize("mode", MODES)
def test_every_text_colour_reaches_4_5_to_1_on_every_ground(mode):
    values = tokens(mode)
    failing = [(fg, bg, round(contrast(rgba(values[fg]), rgba(values[bg])), 2))
               for fg in TEXTS for bg in GROUNDS if contrast(rgba(values[fg]), rgba(values[bg])) < 4.5]
    # On the tints: everything but plain accent (accent-text is the accent on a tint, as in Learn).
    for bg in ("selected", "accent-soft", "review-tint"):
        failing += [(fg, bg) for fg in TEXTS if fg != "accent" and contrast(rgba(values[fg]), rgba(values[bg])) < 4.5]
    for fg, bg in (("on-primary", "primary"), ("on-accent", "accent"), ("on-accent", "bad"), ("on-accent", "ok")):
        if contrast(rgba(values[fg]), rgba(values[bg])) < 4.5:
            failing.append((fg, bg))
    assert not failing, failing


@pytest.mark.parametrize("mode", MODES)
def test_every_rule_with_a_text_and_a_background_reaches_4_5_to_1(mode):
    # Every rule of every Huo stylesheet that sets both: its text over its background
    # (a see-through background over what lies under it, a card unless UNDER says).
    values = tokens(mode)
    checked, failing = 0, []
    for name in HUO_SHEETS:
        for selector, body in rules((STATIC / name).read_text(encoding="utf-8")):
            text = declaration(body, "color")
            ground = declaration(body, "background-color") or declaration(body, "background")
            if not text or not ground:
                continue
            fg = colour(text, values)
            bg = colour(ground, values, fg) if fg else None
            if fg is None or bg is None:
                continue
            under = rgba(values[UNDER.get(selector, "panel")])
            bg = over(bg, under)
            ratio = contrast(over(fg, bg), bg)
            checked += 1
            if ratio < 4.5:
                failing.append((name, selector[:80], text, ground, round(ratio, 2)))
    assert checked > 150 and not failing, failing


@pytest.mark.parametrize("mode", MODES)
def test_more_contrast_is_more_in_every_look(mode):
    # HX-93: asked for by him or by the system, with the same words; the faint text reaches 7:1 and a line is seen.
    css = re.sub(r"/\*.*?\*/", "", (STATIC / "paper-night.css").read_text(encoding="utf-8"), flags=re.S)
    his = re.search(r':root\.paper-night\[data-type-contrast="more"\]\[data-type-contrast\] \{(.*?)\}', css, re.S)[1]
    system = re.search(r"@media \(prefers-contrast: more\) \{\s*:root\.paper-night:root\.paper-night \{(.*?)\}", css, re.S)[1]
    assert his.split() == system.split()
    values = tokens(mode)
    more = {name: colour(value, values) for name, value in re.findall(r"--([a-z-]+): ([^;]+);", his) if not value.startswith("var(")}
    for ground in ("bg", "panel", "panel-2", "sidebar"):
        under = rgba(values[ground])
        for name in ("text-secondary", "text-muted"):
            assert contrast(more[name], under) >= 7 and contrast(more[name], under) > contrast(rgba(values[name]), under), (name, ground)
        assert contrast(more["outline"], under) >= 3 and contrast(more["line"], under) > contrast(rgba(values["line"]), under), ground


def test_text_and_background_use_the_right_kind_of_token():
    # A text colour is a text role, a background is a ground or a tint: a new colour
    # cannot slip past the two lists above. Plain accent never sits on its own tint.
    allowed_text = {*TEXTS, "on-primary", "on-accent", "text", "text-secondary", "text-muted", "review", "st-color",
                    "code-comment", "code-string", "code-number", "code-word", "code-call", "code-name",
                    "diff-add", "diff-del",      # the pair of colours he chose (HX-89), read on its tints in the test below
                    "hue"}      # the mark of a project (HX-30) or of who speaks (TC-13): decorative, its name is beside it
    for name in HUO_SHEETS:
        for selector, body in rules((STATIC / name).read_text(encoding="utf-8")):
            for used in re.findall(r"(?:^|[;\s])color:\s*var\(--([a-z0-9-]+)\)", body):
                assert used in allowed_text, (name, selector, used)
            ground = declaration(body, "background") or ""
            if re.fullmatch(r"var\(--(accent-soft|selected)\)", ground.replace("!important", "").strip()):
                assert declaration(body, "color") != "var(--accent)", (name, selector)


@pytest.mark.parametrize("mode", MODES)
def test_both_pairs_of_colours_of_a_diff_are_read_on_their_tint(mode):
    # HX-89: green and red, or blue and amber; a line lies on 11 % of its own colour, over a card (chat.css).
    css = (STATIC / "paper-night.css").read_text(encoding="utf-8")
    pairs = re.findall(r"--diff-add: var\(--([a-z]+)\);\s*--diff-del: var\(--([a-z]+)\)", css)
    assert pairs == [("ok", "bad"), ("info", "warn")]
    values = tokens(mode)
    for name in (name for pair in pairs for name in pair):
        ink = rgba(values[name])
        assert contrast(ink, over((*ink[:3], .11), rgba(values["panel"]))) >= 4.5, name


def test_the_states_differ_in_lightness_not_hue_alone():
    # Done, running, failed (and alerts) and queued: every pair at least 5 CIE L* apart in
    # both modes, so they still read apart in grey or for colour-blind eyes (docs/design.md).
    for mode in MODES:
        values = tokens(mode)
        states = {name: lightness(values[name]) for name in ("ok", "warn", "bad", "queued")}
        names = sorted(states)
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                assert abs(states[a] - states[b]) >= 5, (mode, a, b, states)
    # And the table in docs/design.md is the file.
    rows = dict((r[0], (r[1], r[2])) for r in re.findall(
        r"^\s*\| `--([a-z-]+)` \| [^|]* \| `(#[0-9A-F]{6})` \| `(#[0-9A-F]{6})` \|", DOC, re.M))
    assert {"ok", "warn", "bad", "queued"} <= set(rows)
    for name, (paper, night) in rows.items():
        assert (blocks()["light"][name], blocks()["dark"][name]) == (paper, night), name


def _is_bare(selector: str) -> bool:
    # A selector made only of element names (button, a:hover, ul li) matches
    # every such element: nothing in it narrows it with a class, id or attribute.
    narrowed = re.sub(r":[\w-]+(\([^)]*\))?", "", selector)
    return not re.search(r"[.#\[]", narrowed)


def test_no_important_on_bare_element_selectors():
    # `button { color: x !important }` beats every class on every button, so a
    # chip that sets its own text colour turns invisible. That happened in the
    # dark theme of /chat (suggestion chips, the attach button, Sign out).
    for name in ALL_SHEETS:
        for selectors, body in rules((STATIC / name).read_text(encoding="utf-8")):
            if "!important" not in body or selectors.lstrip().startswith("@"):
                continue
            for sel in selectors.split(","):
                if sel.strip() == "*" and "transition: none" in body:
                    continue  # prefers-reduced-motion: meant to beat everything
                assert not _is_bare(sel.strip()), (name, sel.strip())


def test_hidden_attribute_always_wins():
    # .btn sets display: inline-flex; without a global !important rule the JS
    # `el.hidden = true` did nothing on buttons (e.g. "Convert to task" showed
    # on an empty chat).
    assert "[hidden] { display: none !important; }" in CSS


def test_git_branch_helper_handles_repo_worktree_detached_and_plain(tmp_path):
    from baton.routes.deps import _git_branch

    # Plain directory -> ""
    plain = tmp_path / "plain"
    plain.mkdir()
    assert _git_branch(plain) == ""

    # Standard repository (.git/HEAD -> ref)
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    (repo / ".git" / "HEAD").write_text("ref: refs/heads/feature/ui-2\n", encoding="utf-8")
    assert _git_branch(repo) == "feature/ui-2"

    # Detached HEAD -> 7-char SHA
    (repo / ".git" / "HEAD").write_text("0123456789abcdef0123456789abcdef01234567\n", encoding="utf-8")
    assert _git_branch(repo) == "0123456"

    # Git worktree (.git file pointing via relative gitdir)
    wt_git = tmp_path / "wt-meta"
    wt_git.mkdir()
    (wt_git / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    wt = tmp_path / "worktree"
    wt.mkdir()
    (wt / ".git").write_text("gitdir: ../wt-meta\n", encoding="utf-8")
    assert _git_branch(wt) == "main"


def test_ui2_chat_full_height_layout_header_and_branch_badges(tmp_path, monkeypatch):
    from baton import web
    from test_models import model_item, write_config

    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    monkeypatch.setattr(web, "find_agy", lambda: "agy")
    monkeypatch.setattr(
        web, "catalog",
        lambda agent: {"gemini-3.8-flash": {"label": "Gemini 3.8 Flash", "efforts": ["low"]}} if agent == "gemini" else {},
    )
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    write_config(data_dir, [model_item(data_dir, "qwen")])
    repo_dir = tmp_path / "demo-repo"
    (repo_dir / ".git").mkdir(parents=True)
    (repo_dir / ".git" / "HEAD").write_text("ref: refs/heads/ui-2-branch\n", encoding="utf-8")
    scratch_dir = tmp_path / "scratch"
    scratch_dir.mkdir()

    app = web.create_app(Settings(data_dir=data_dir, lang="es", self_update=False, chat_scratch=str(scratch_dir)))
    app.state.ctx.runner.repos.all = lambda: {"u/demo": repo_dir}
    client = TestClient(app)

    # Non-chat pages keep their own body class and are not affected by body.page-chat rules.
    home_html = client.get("/").text
    assert '<body class="page-projects">' in home_html

    # Both Local and Agent views on /chat render the full-height UI-2 shell, slim topbar,
    # ⋯ overflow menu, centred conversation column, bottom composer dock, and mobile drawer.
    for path in ("/chat", "/chat?agent=gemini"):
        html = client.get(path).text
        assert '<body class="page-chat">' in html, path
        assert "data-chat-topbar" in html, path
        assert "data-chat-title" in html, path
        assert "data-chat-folder-badge" in html, path
        assert "data-chat-branch-badge" in html, path
        assert "data-chat-menu" in html, path
        assert 'data-to-task="/tasks/new" hidden' in html, path
        assert "data-thread-rename" in html, path
        assert "data-thread-delete" in html, path
        assert "data-chat-scroll" in html and 'class="chat-column"' in html, path
        assert "data-chat-dock" in html and 'class="chat-dock-inner"' in html, path
        assert 'class="chat-sidebar"' in html and "data-sidebar-toggle" in html, path
        assert 'class="tab-bar"' not in html and 'class="lk-brand" href="/"' in html, path
        assert 'data-branch="ui-2-branch"' in html, path

    chat_css = (STATIC / "chat.css").read_text(encoding="utf-8")
    assert "body.page-chat main" in chat_css
    assert "max-width: 760px" in chat_css


def test_readable_model_name_formats_slugs_and_keeps_catalog_labels():
    from baton.task_models import readable_model_name

    assert readable_model_name("gemini-4-neon", "Gemini 4 Neon") == "Gemini 4 Neon"
    assert readable_model_name("opencode-go/qwen3.8-max") == "Qwen 3.8 Max"
    assert readable_model_name("opencode-go/claude-haiku-5-5") == "Claude Haiku 5.5"
    assert readable_model_name("opencode-go/deepseek-v4.1-flash") == "DeepSeek V4.1 Flash"
    assert readable_model_name("opencode-go/glm-5.3-flash") == "GLM 5.3 Flash"
    assert readable_model_name("opencode-go/gpt-5.6-luna") == "GPT 5.6 Luna"
    assert readable_model_name("opencode-go/minimax-m3.1-flash") == "MiniMax M3.1 Flash"
    assert readable_model_name("local-inkling/inkling-2-mini") == "Inkling 2 Mini"


def test_ui3_composer_control_centre_chips_and_readable_names(tmp_path, monkeypatch):
    from baton import web
    from test_models import model_item, write_config

    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    monkeypatch.setattr(web, "find_agy", lambda: "agy")
    monkeypatch.setattr(
        web, "catalog",
        lambda agent: {"gemini-4-neon": {"label": "Gemini 4 Neon", "efforts": ["low", "high"]}} if agent == "gemini" else {},
    )
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    write_config(data_dir, [model_item(data_dir, "qwen")])
    scratch_dir = tmp_path / "scratch"
    scratch_dir.mkdir()
    app = web.create_app(Settings(data_dir=data_dir, lang="es", self_update=False, chat_scratch=str(scratch_dir)))
    client = TestClient(app)

    for path in ("/chat", "/chat?agent=gemini"):
        html = client.get(path).text
        assert 'data-composer-bar' in html, path
        assert 'data-cc-popover' in html, path
        for chip in ("agent", "model", "folder", "mode"):
            assert f'data-cc-chip="{chip}"' in html, (path, chip)
        assert 'class="composer-native" hidden' in html, path

    gem_html = client.get("/chat?agent=gemini").text
    assert ">Gemini 4 Neon</option>" in gem_html
    assert 'class="composer-kbd' in gem_html or "data-composer-status" in gem_html


def test_ui4_claude_code_messages_diffs_approvals_and_status_line(tmp_path, monkeypatch):
    from baton import web
    from test_models import model_item, write_config

    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    monkeypatch.setattr(web, "find_agy", lambda: "agy")
    monkeypatch.setattr(
        web, "catalog",
        lambda agent: {"gemini-4-neon": {"label": "Gemini 4 Neon", "efforts": ["low"]}} if agent == "gemini" else {},
    )
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    write_config(data_dir, [model_item(data_dir, "qwen")])
    scratch_dir = tmp_path / "scratch"
    scratch_dir.mkdir()
    app = web.create_app(Settings(data_dir=data_dir, lang="es", self_update=False, chat_scratch=str(scratch_dir)))
    client = TestClient(app)

    for path in ("/chat", "/chat?agent=gemini"):
        html = client.get(path).text
        assert "data-composer-status" in html, path
        assert "data-status-text" in html, path
        assert '"thinking_s"' in html and '"thought_for"' in html, path
        assert '"perm_keys"' in html and '"diff_unchanged"' in html, path

    chat_css = (STATIC / "chat.css").read_text(encoding="utf-8")
    assert ".msg-assistant { align-self: stretch; background: transparent; border: 0;" in chat_css
    assert ".ag-dot" in chat_css
    assert ".ag-diff-table" in chat_css and ".ag-ln" in chat_css
    assert ".ag-kbd" in chat_css
    assert ".composer-status" in chat_css

    common_js = (STATIC / "chat-common.js").read_text(encoding="utf-8")
    assert "registerPendingPerm" in common_js
    assert "createThinkTimer" in common_js
    assert "ag-diff-row" in common_js


def test_ui5_unified_chat_template_and_shared_renderer(tmp_path, monkeypatch):
    from baton import web
    from test_models import model_item, write_config

    tpl = (Path(__file__).resolve().parents[1] / "baton" / "templates" / "chat.html").read_text(encoding="utf-8")
    # Template must have ONE unified chat root, composer, log, and i18n payload — not duplicated agent/local branches.
    assert tpl.count('<section class="chat ') == 1
    assert tpl.count('<form class="chat-input composer"') == 1
    assert tpl.count('<div class="chat-log"') == 1
    assert tpl.count('<script id="chat-strings"') == 1
    assert 'id="agents-strings"' not in tpl

    common_js = (STATIC / "chat-common.js").read_text(encoding="utf-8")
    chat_js = (STATIC / "chat.js").read_text(encoding="utf-8")
    agents_js = (STATIC / "agents-chat.js").read_text(encoding="utf-8")
    for sym in ("createAssistantBubble", "createToolsView", "attachCopyButton", "selectedLabel", "shortFolder", "bindAutosize"):
        assert sym in common_js, sym
    for js_name, js_src in (("chat.js", chat_js), ("agents-chat.js", agents_js)):
        assert "function readToolCategory" not in js_src, js_name
        assert "function updateGroupSummary" not in js_src, js_name
        assert "function updateToolGroupSummary" not in js_src, js_name
        assert "function selectedLabel" not in js_src, js_name
        assert "function shortFolder" not in js_src, js_name
        assert "function autosize" not in js_src, js_name
        assert "createAssistantBubble" in js_src, js_name
        assert "createToolsView" in js_src, js_name
        assert "BC.strings" in js_src and "BC.boot" in js_src, js_name
        assert 'getElementById("chat-strings")' not in js_src, js_name
    assert common_js.count('pageData("chat-strings")') == 1
    assert common_js.count('pageData("chat-bootstrap")') == 1
    assert "agents-strings" not in agents_js

    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    monkeypatch.setattr(web, "find_agy", lambda: "agy")
    monkeypatch.setattr(
        web, "catalog",
        lambda agent: {"gemini-4-neon": {"label": "Gemini 4 Neon", "efforts": ["low"]}} if agent == "gemini" else {},
    )
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    write_config(data_dir, [model_item(data_dir, "qwen")])
    scratch_dir = tmp_path / "scratch"
    scratch_dir.mkdir()
    app = web.create_app(Settings(data_dir=data_dir, lang="es", self_update=False, chat_scratch=str(scratch_dir)))
    client = TestClient(app)

    for path in ("/chat", "/chat?agent=gemini"):
        html = client.get(path).text
        assert "data-chat-root" in html, path
        assert 'id="chat-strings"' in html, path
        assert 'id="chat-bootstrap"' in html, path
        assert 'id="agents-strings"' not in html, path


def test_huo_brand_favicon_and_dynamic_title(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    app = create_app(Settings(data_dir=tmp_path, lang="es", self_update=False, access_key="secret-k"))
    client = TestClient(app)

    # Favicon asset is served as SVG.
    icon = client.get("/static/huo-icon.svg")
    assert icon.status_code == 200
    assert "image/svg+xml" in icon.headers.get("content-type", "")
    assert "<svg" in icon.text

    # Login page shows Huo title, dynamic heading, and the Huo icon (no legacy diamond).
    login_html = client.get("/login").text
    assert '<link rel="icon" type="image/svg+xml" href="/static/huo-icon.svg?v=' in login_html
    assert 'class="mark-img" src="/static/huo-icon.svg?v=' in login_html
    assert ">◆<" not in login_html
    assert "Desbloquear Huo" in login_html
    assert '<span class="brand-name">Huo</span>' in login_html

    # Authenticated main shell and custom BATON_TITLE propagate cleanly.
    custom_app = create_app(
        Settings(data_dir=tmp_path, lang="es", self_update=False, title="MiHuo"),
        restart=lambda: None,
    )
    custom_client = TestClient(custom_app)
    page = custom_client.get("/settings").text
    assert '<link rel="icon" type="image/svg+xml" href="/static/huo-icon.svg?v=' in page
    assert '<a class="lk-brand" href="/" title="Proyectos"><img src="/static/huo-icon.svg?v=' in page
    assert ">◆<" not in page
    assert 'alt="">MiHuo</a>' in page
    assert "Reiniciar MiHuo" in page
    assert "Actualizaciones de MiHuo" in page
    assert "reinicia MiHuo" in page


def test_the_list_is_folded_before_the_first_paint(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    client = TestClient(create_app(Settings(data_dir=tmp_path, lang="es", self_update=False)))

    home = client.get("/").text
    home_head = home[:home.index("</head>")]
    assert home_head.index('localStorage.getItem("huo-list")') < home_head.index("/static/style.css")
    chat = client.get("/chat").text
    for page in (home, chat):                       # HX-126: one answer for every page
        assert 'if (list === "folded") d.dataset.list = "folded";' in page[:page.index("</head>")]
        assert "data-sidebar-toggle" in page
    assert ':root:not([data-list="folded"]) { --side-w: calc(var(--rail-w) + var(--list-w)); }' in CSS


def test_pwa_manifest_icons_and_unauthenticated_access(tmp_path, monkeypatch):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    app = create_app(Settings(data_dir=tmp_path, lang="es", self_update=False, title="HuoLab", access_key="secret-k"))
    client = TestClient(app)

    # Manifest and icons must stay reachable without a session cookie so mobile browsers can install the PWA.
    manifest_resp = client.get("/manifest.webmanifest")
    assert manifest_resp.status_code == 200
    assert "application/manifest+json" in manifest_resp.headers.get("content-type", "")
    manifest = manifest_resp.json()
    assert manifest["name"] == "HuoLab"
    assert manifest["short_name"] == "HuoLab"
    assert manifest["display"] == "standalone"
    assert manifest["start_url"] == "/"
    icon_srcs = [item["src"] for item in manifest["icons"]]
    assert "/static/huo-icon-192.png" in icon_srcs
    assert "/static/huo-icon-512.png" in icon_srcs
    assert "/static/huo-icon.svg" in icon_srcs

    for png in ("/static/apple-touch-icon.png", "/static/huo-icon-192.png", "/static/huo-icon-512.png"):
        r = client.get(png)
        assert r.status_code == 200, png
        assert r.content.startswith(b"\x89PNG\r\n\x1a\n"), png

    # Home-screen shortcuts (GN-89): localized names, in-scope URLs, and 192px PNG icons.
    shortcuts_es = manifest["shortcuts"]
    assert [(s["name"], s["url"]) for s in shortcuts_es] == [
        ("Nueva tarea", "/tasks/new"),
        ("Chat", "/chat"),
        ("Cuotas", "/quotas"),
    ]
    for s in shortcuts_es:
        assert s["short_name"] == s["name"]
        assert s["description"]
        assert s["url"].startswith(manifest["scope"])
        assert s["icons"] == [{"src": "/static/huo-icon-192.png", "sizes": "192x192", "type": "image/png"}]

    # Login and normal pages expose PWA manifest, apple-touch-icon, and light/dark theme-color tags.
    open_client = TestClient(create_app(Settings(data_dir=tmp_path, lang="es", self_update=False)))
    for html in (client.get("/login").text, open_client.get("/").text):
        assert '<link rel="manifest" href="/manifest.webmanifest">' in html
        assert '<link rel="apple-touch-icon" sizes="180x180" href="/static/apple-touch-icon.png?v=' in html
        assert f'name="theme-color" content="{pwa.theme_colours()["light"]}"' in html
        assert f'name="theme-color" content="{pwa.theme_colours()["dark"]}"' in html

    # Every shortcut URL opens cleanly without query parameters, and English labels match.
    for s in shortcuts_es:
        assert open_client.get(s["url"]).status_code == 200, s["url"]

    en_client = TestClient(create_app(Settings(data_dir=tmp_path, lang="en", self_update=False)))
    shortcuts_en = en_client.get("/manifest.webmanifest").json()["shortcuts"]
    assert [(s["name"], s["url"]) for s in shortcuts_en] == [
        ("New task", "/tasks/new"),
        ("Chat", "/chat"),
        ("Quotas", "/quotas"),
    ]


def _mobile_top(html: str) -> str:
    start = html.index('<header class="mobile-top">')
    return html[start:html.index("</header>", start)]


@pytest.mark.parametrize("lang,expected", [
    ("en", {
        "/": "Projects", "/tasks": "Tasks", "/chat": "Chat", "/townhall": "Town Hall",
        "/quotas": "Quota windows", "/models": "Models", "/machines": "Machines", "/settings": "Settings", "/ranking": "Ranking",
    }),
    ("es", {
        "/": "Proyectos", "/tasks": "Tareas", "/chat": "Chat", "/townhall": "Town Hall",
        "/quotas": "Cuotas", "/models": "Modelos", "/machines": "Máquinas", "/settings": "Ajustes", "/ranking": "Ranking",
    }),
])
def test_mobile_top_shows_section_title_on_every_section(tmp_path, monkeypatch, lang, expected):
    async def no_projects(self, force=False):
        return [], []

    monkeypatch.setattr(github.Hub, "load", no_projects)
    client = TestClient(create_app(Settings(data_dir=tmp_path, lang=lang, self_update=False)))
    for path, label in expected.items():
        if path == "/chat":
            assert 'class="chat-topbar-title"' in client.get(path).text
            continue
        bar = _mobile_top(client.get(path).text)
        assert f'<span class="mobile-loc-cur">{label}</span>' in bar, (path, bar)
        assert 'class="brand-name"' not in bar, path
        assert "data-sidebar-toggle" in bar, path              # HX-126: his conversations, one press away


def test_mobile_top_shows_project_and_task_breadcrumbs(tmp_path, monkeypatch):
    from baton.status import parse
    from baton.task_store import Task

    status = parse("---\nname: Baton Hub\nstatus: active\npriority: high\n---\n\n## Next\n- [ ] Demo\n")
    project = github.Project(
        "Marcobm1/baton", "Marcobm1/baton", "STATUS.md", "main", False,
        "https://github.com/Marcobm1/baton", None, status,
    )

    async def one_project(self, force=False):
        return [project], []

    monkeypatch.setattr(github.Hub, "load", one_project)
    work_dir = tmp_path / "analisis"
    work_dir.mkdir()
    app = create_app(Settings(
        data_dir=tmp_path, lang="en", self_update=False,
        work_folders=(("Analisis", str(work_dir)),),
    ))
    store = app.state.ctx.store
    t_repo = Task(
        id="task-repo", repo="Marcobm1/baton", title="Fix mobile header",
        details="", agent="claude-code", where="local", status="done", created_at=1.0,
    )
    t_map = Task(
        id="task-map", repo="Marcobm1/baton", title="Linked map task",
        details="", agent="claude-code", where="local", status="done", created_at=2.0,
        status_project_id="Marcobm1/baton", status_task_id="GN-90",
    )
    t_folder = Task(
        id="task-folder", repo="folder:analisis", title="Review notes",
        details="", agent="claude-code", where="local", status="done", created_at=3.0,
    )
    for t in (t_repo, t_map, t_folder):
        store.save(t)

    client = TestClient(app)

    # Task detail: Project › Task (links to repo filter, or to project page when linked to a map item).
    bar_repo = _mobile_top(client.get("/tasks/task-repo").text)
    assert 'href="/tasks?repo=Marcobm1/baton"' in bar_repo
    assert ">baton</a>" in bar_repo
    assert '<span class="mobile-loc-sep" aria-hidden="true">›</span>' in bar_repo
    assert ">Fix mobile header</span>" in bar_repo

    bar_map = _mobile_top(client.get("/tasks/task-map").text)
    assert 'href="/p/Marcobm1/baton"' in bar_map
    assert ">baton</a>" in bar_map
    assert ">Linked map task</span>" in bar_map

    bar_folder = _mobile_top(client.get("/tasks/task-folder").text)
    assert ">Analisis</a>" in bar_folder
    assert ">Review notes</span>" in bar_folder

    # New task: Project › New task when preselected, Tasks › New task otherwise.
    bar_new_repo = _mobile_top(client.get("/tasks/new?repo=Marcobm1/baton").text)
    assert ">baton</a>" in bar_new_repo and ">New task</span>" in bar_new_repo
    bar_new_plain = _mobile_top(client.get("/tasks/new").text)
    assert ">Tasks</a>" in bar_new_plain and ">New task</span>" in bar_new_plain

    # Project detail: Projects › Project name.
    bar_proj = _mobile_top(client.get("/p/Marcobm1/baton").text)
    assert 'href="/"' in bar_proj and ">Projects</a>" in bar_proj
    assert ">Baton Hub</span>" in bar_proj

    # Sub-pages under Chat and Models.
    bar_notes = _mobile_top(client.get("/notes").text)
    assert ">Chat</a>" in bar_notes and ">Notes</span>" in bar_notes
    bar_tools = _mobile_top(client.get("/tools").text)
    assert ">Models</a>" in bar_tools and ">Tools</span>" in bar_tools





def test_gn147_touch_layer_and_one_chevron():
    # Coarse pointers: 16 px fields, a press effect that reduced motion switches
    # off, and an invisible 44 px hit area for small buttons.
    assert "@media (pointer: coarse)" in CSS
    assert "html textarea { font-size: var(--fs-field); }" in CSS and "--fs-field: 16px" in CSS
    assert ":active { transform: scale(.97); }" in CSS
    assert "(pointer: coarse) and (prefers-reduced-motion: no-preference)" in CSS
    assert "width: max(100%, 44px)" in CSS
    # One chevron: no text markers left on summaries.
    for name in ("style.css", "chat.css", "machines.css"):
        text = (STATIC / name).read_text(encoding="utf-8")
        for line in text.splitlines():
            if "summary" in line and "::before" in line or "summary::after" in line:
                assert 'content: "' not in line or 'content: ""' in line, (name, line)
    assert 'content: "▸"' not in CSS and 'content: "›"' not in CSS


def test_gn147_theme_color_follows_the_choice_and_pulses_pause():
    js = (STATIC / "theme.js").read_text(encoding="utf-8")
    assert 'meta[name="theme-color"]' in js and "paintThemeColor(theme)" in js
    assert "data-tab-hidden" in js and "visibilitychange" in js
    assert "html[data-tab-hidden]" in CSS and "animation-play-state: paused" in CSS


def _at_blocks(css: str, prelude: str) -> list[str]:
    # The bodies of every `@media <prelude> { … }` in a stylesheet, braces balanced.
    css, found, start = re.sub(r"/\*.*?\*/", "", css, flags=re.S), [], 0
    while (at := css.find(prelude + " {", start)) >= 0:
        opening, depth = css.index("{", at), 0
        for i in range(opening, len(css)):
            depth += {"{": 1, "}": -1}.get(css[i], 0)
            if depth == 0:
                break
        found.append(css[opening + 1:i])
        start = i
    return found


def test_tl04_one_dialog_rule_that_moves_only_with_motion_allowed():
    # Every <dialog> enters from @starting-style and keeps display and its top-layer place
    # (overlay) while it fades out; the "Later" menu does the same and the More sheet
    # slides. All of it sits in no-preference blocks: under reduced motion nothing moves.
    moving = "".join(_at_blocks(CSS, "@media (prefers-reduced-motion: no-preference)"))
    assert "--ease-drawer: cubic-bezier(.32, .72, 0, 1)" in CSS
    assert "transition-property: opacity, transform, overlay, display;" in moving
    assert "transition-behavior: allow-discrete;" in moving
    assert "@starting-style" in moving and "dialog[open]::backdrop { opacity: 0; }" in moving
    assert ".snooze-menu[hidden] { opacity: 0;" in moving and "animation: huo-sheet-up" in moving
    phone_moving = "".join(_at_blocks(CSS, "@media (max-width: 639px) and (prefers-reduced-motion: no-preference)"))
    assert "transform: translateY(1rem)" in phone_moving
    outside = re.sub(r"/\*.*?\*/", "", CSS, flags=re.S)
    for block in _at_blocks(CSS, "@media (prefers-reduced-motion: no-preference)") + [phone_moving]:
        outside = outside.replace(block, "")
    for name in ALL_SHEETS:
        if name != "style.css":
            text = re.sub(r"/\*.*?\*/", "", (STATIC / name).read_text(encoding="utf-8"), flags=re.S)
            # HX-30: the blocks of an answer fade in as they arrive, also only with motion allowed.
            text = text.replace("@starting-style { .msg-body.is-live > * { opacity: 0; } }", "")
            assert "@starting-style" not in text and "allow-discrete" not in text.replace(
                "content-visibility .2s allow-discrete", ""), name
    assert "@starting-style" not in outside and "huo-sheet-up .2s" not in outside
    # And the rule that already stops every transition under reduced motion is still there.
    reduce = "".join(_at_blocks((STATIC / "paper-night.css").read_text(encoding="utf-8"),
                                "@media (prefers-reduced-motion: reduce)"))
    assert "transition-duration: 0s !important; animation-duration: 0s !important;" in reduce


def test_tl04_dialogs_are_sheets_on_a_phone():
    # Under 640 px a dialog sits at the bottom, full width, above the home indicator; the
    # full-screen ones (Learn's search, the map's panel) and the picture viewer keep theirs.
    phone = _at_blocks(CSS, "@media (max-width: 639px)")[0]
    assert "dialog:not(.learn-search, .tm-mdp, .lightbox) { width: 100%; max-width: 100%; margin: auto 0 0;" in phone
    assert "padding-bottom: calc(var(--sheet-pad, 1rem) + env(safe-area-inset-bottom));" in phone
    # Ctrl+K's own rule is an id: it repeats the shape, with the inset as its only padding.
    assert "border-radius: var(--radius) var(--radius) 0 0; padding-bottom: env(safe-area-inset-bottom); }" in phone
    assert "--sheet-pad:1.2rem" in (STATIC / "daily.css").read_text(encoding="utf-8")
    assert "--sheet-pad: 0px" in (STATIC / "thread-list.css").read_text(encoding="utf-8")


def test_tl04_finish_pack():
    assert "dialog, .snooze-menu, .tab-more-sheet { overscroll-behavior: contain; }" in CSS
    assert ":root { scrollbar-color: var(--outline) transparent; }" in CSS
    assert "text-wrap-style: pretty;" in CSS and "text-wrap: pretty" not in CSS
    assert ":where(time, .badge, .pill, .tab-badge, .nav-badge, .needs-new) { font-variant-numeric: tabular-nums; }" in CSS
    forced = "".join(_at_blocks(CSS, "@media (forced-colors: active)"))
    assert "outline: 2px solid Highlight !important;" in forced and ":focus-visible" in forced
    # Lora stays preloaded on every page: every page's title is set in it
    # (tests/test_paper_night_browser.py checks the font of every main h1 and h2).
    assert ":where(:root.paper-night) :is(h1, h2) { font-family: var(--font-reading);" in (
        STATIC / "paper-night.css").read_text(encoding="utf-8")


def test_nothing_hangs_from_the_top_of_the_page_with_has():
    """`:root:has(.x) .y` makes the browser look for every `.y` of the page with each change of anything in it (HX-126: 64
    elements with each piece of an answer, and not 9). The same applies to the whole chat (HX-107)."""
    asks = re.compile(r"(?:^|[\s,}{])(?::root|html|body|\.chat(?:-scroll)?(?![\w-]))[^\s,{}>+~]*:has\((?:[^()]|\([^()]*\))*\)[^\s,{}>+~]*\s*[\s>+~]\s*[.#\[:*\w][^{}]*\{")
    sheets = Path(__file__).parents[1].glob("baton/static/*.css")
    assert [(one.name, found[0].strip()[:90]) for one in sheets for found in asks.finditer(re.sub(r"/\*.*?\*/", "", one.read_text(encoding="utf-8"), flags=re.S))] == []
