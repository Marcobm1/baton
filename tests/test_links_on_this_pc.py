"""A PC that may not make symbolic links skips the tests about links, and only those."""

import os

import pytest
from _pytest.pathlib import make_numbered_dir

from conftest import _skipping_symlink


class NoPrivilege(OSError):
    winerror = 1314


@pytest.fixture
def no_links(monkeypatch):
    asked = []

    def refuse(target, link, *args, **kwargs):
        asked.append(str(link))
        raise NoPrivilege("A required privilege is not held by the client")

    monkeypatch.setattr(os, "symlink", _skipping_symlink(refuse))
    return asked


def test_the_folder_of_a_test_does_not_need_a_link(no_links, tmp_path):
    folder = make_numbered_dir(tmp_path, "a-test")      # what tmp_path does for each test
    assert folder.is_dir()
    assert no_links and no_links[0].endswith("a-testcurrent")


@pytest.mark.parametrize("make", [
    lambda folder: os.symlink(folder, folder / "link"),
    lambda folder: (folder / "link").symlink_to(folder),
])
def test_a_test_that_makes_a_link_is_skipped(no_links, tmp_path, make):
    with pytest.raises(pytest.skip.Exception):
        make(tmp_path)


def test_another_error_is_still_an_error(monkeypatch, tmp_path):
    def refuse(*args, **kwargs):
        raise FileExistsError("there is one already")

    monkeypatch.setattr(os, "symlink", _skipping_symlink(refuse))
    with pytest.raises(FileExistsError):
        os.symlink(tmp_path, tmp_path / "link")
