"""The form tokens outlive a restart, so pages left open keep saving after a self-update.

Before, a new anti-CSRF token at every start made each open page's saves fail
with 403 after an update (seen on 2026-12-16: a cleared chat plan came back).
"""
from __future__ import annotations

from pathlib import Path

from baton import web
from baton.auth import CSRF_TOKEN_FILE, LOGIN_CSRF_TOKEN_FILE, stable_token
from baton.config import Settings


def test_a_restart_keeps_the_form_tokens(tmp_path: Path):
    first = web.create_app(Settings(data_dir=tmp_path, self_update=False)).state.ctx
    again = web.create_app(Settings(data_dir=tmp_path, self_update=False)).state.ctx
    assert first.csrf_token == again.csrf_token and first.login_csrf == again.login_csrf
    assert first.csrf_token != first.login_csrf
    assert (tmp_path / CSRF_TOKEN_FILE).read_text(encoding="ascii") == first.csrf_token
    assert (tmp_path / LOGIN_CSRF_TOKEN_FILE).is_file()


def test_deleting_the_file_gives_a_new_token(tmp_path: Path):
    old = stable_token(tmp_path, "t")
    assert stable_token(tmp_path, "t") == old
    (tmp_path / "t").unlink()
    new = stable_token(tmp_path, "t")
    assert new != old and len(new) >= 32


def test_a_damaged_file_is_replaced(tmp_path: Path):
    (tmp_path / "t").write_text("short", encoding="ascii")
    token = stable_token(tmp_path, "t")
    assert token != "short" and (tmp_path / "t").read_text(encoding="ascii") == token
    (tmp_path / "t").write_text("<script>" * 8, encoding="ascii")
    assert "<" not in stable_token(tmp_path, "t")


def test_without_a_data_folder_each_start_gets_its_own(tmp_path: Path):
    assert stable_token(None, "t") != stable_token(None, "t")
