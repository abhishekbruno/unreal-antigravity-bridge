"""Source archives must be reproducible, bounded and explicitly uncertified."""

import json
import zipfile
from pathlib import Path

import pytest

from unreal_antigravity_bridge.project.package import build_bundle


def test_source_distribution_is_reproducible_and_excludes_generated_files(tmp_path):
    root = Path(__file__).resolve().parents[1]
    first, second = tmp_path / "first.zip", tmp_path / "second.zip"
    build_bundle(root, first)
    build_bundle(root, second)
    assert first.read_bytes() == second.read_bytes()
    with zipfile.ZipFile(first) as archive:
        names = archive.namelist()
        assert "plugin.json" in names
        assert "src/unreal_antigravity_bridge/mcp/world_state.py" in names
        assert not any("Binaries/" in name or "__pycache__/" in name for name in names)
        manifest = json.loads(archive.read("distribution-manifest.json"))
        assert manifest["status"] == "UNCERTIFIED"
        assert manifest["native_binaries_included"] is False
    with pytest.raises(FileExistsError):
        build_bundle(root, first)
