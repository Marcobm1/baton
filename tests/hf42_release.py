"""HF-42 uses the build job's trusted digest or a tiny offline package in ordinary pytest."""

import os
from pathlib import Path

import pytest

from test_hf22_package import build, bundle  # noqa: F401


@pytest.fixture
def candidate(bundle):  # noqa: F811
    if "HF22_PACKAGE" in os.environ or "HF22_DIGEST" in os.environ:
        return Path(os.environ["HF22_PACKAGE"]), os.environ["HF22_DIGEST"]
    return bundle
