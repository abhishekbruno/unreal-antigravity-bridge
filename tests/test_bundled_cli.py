"""Regression coverage for the installed Windows Antigravity CLI location."""

from pathlib import Path

import pytest

from unreal_antigravity_bridge.project.doctor import resolve_agy_bin
from unreal_antigravity_bridge.windows.adapter import WindowsPlatformAdapter


@pytest.mark.parametrize("resolver", [resolve_agy_bin, WindowsPlatformAdapter().resolve_antigravity_cli])
def test_bundled_cli_without_path(tmp_path, monkeypatch, resolver):
    monkeypatch.setattr("shutil.which", lambda name: None)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    executable = tmp_path / ".gemini/bin/agy.exe"
    executable.parent.mkdir(parents=True)
    executable.touch()
    assert Path(resolver()) == executable


@pytest.mark.parametrize("resolver", [resolve_agy_bin, WindowsPlatformAdapter().resolve_antigravity_cli])
def test_bundled_cli_requires_file(tmp_path, monkeypatch, resolver):
    monkeypatch.setattr("shutil.which", lambda name: None)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    (tmp_path / ".gemini/bin/agy.exe").mkdir(parents=True)
    assert resolver() is None


@pytest.mark.parametrize("resolver", [resolve_agy_bin, WindowsPlatformAdapter().resolve_antigravity_cli])
def test_path_cli_takes_precedence(tmp_path, monkeypatch, resolver):
    executable = tmp_path / "custom/agy.exe"
    monkeypatch.setattr("shutil.which", lambda name: str(executable) if name == "agy.exe" else None)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    bundled = tmp_path / ".gemini/bin/agy.exe"
    bundled.parent.mkdir(parents=True)
    bundled.touch()
    assert Path(resolver()) == executable
