"""Pytest session fixtures keeping test evidence and temporary state isolated from the repo."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _isolated_evidence_dir(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[Path]:
    """Redirect journal/lock evidence output to a temporary directory during tests."""
    evidence_dir = tmp_path_factory.mktemp("uab_evidence")
    monkeypatch.setenv("UAB_EVIDENCE_DIR", str(evidence_dir))
    yield evidence_dir
