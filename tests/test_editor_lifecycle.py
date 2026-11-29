"""Unit tests for the Windows Unreal Engine editor lifecycle CLI (`project/lifecycle.py`)."""

from __future__ import annotations

import argparse
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from unreal_antigravity_bridge.project import lifecycle
from unreal_antigravity_bridge.windows.adapter import WindowsPlatformAdapter


class MockWindowsAdapter(WindowsPlatformAdapter):
    """Deterministic Windows adapter stub for offline lifecycle CLI tests."""

    def __init__(self, tmp_engine: Path | None = None) -> None:
        self.tmp_engine = tmp_engine or Path(r"C:\Epic\UE_5.8")

    def detect_os(self) -> dict[str, str]:
        return {"platform": "windows", "system": "Windows", "release": "11"}

    def detect_architecture(self) -> str:
        return "x86_64"

    def resolve_antigravity_cli(self) -> Path | None:
        return Path(r"C:\Program Files\Antigravity\agy.cmd")

    def discover_engine_installations(self) -> list[dict[str, object]]:
        return [{"version": "5.8.4", "path": self.tmp_engine, "source": "MockWindows"}]

    def check_toolchain_prerequisites(self) -> dict[str, object]:
        return {"has_compiler": True, "compiler_path": "cl.exe", "details": ["MSVC ok"]}

    def resolve_engine_root(self, explicit: str | None = None, project_path: Path | None = None) -> Path:
        return Path(explicit) if explicit else self.tmp_engine

    def resolve_editor_executable(self, engine_root: Path) -> Path:
        return engine_root / "Engine" / "Binaries" / "Win64" / "UnrealEditor.exe"

    def is_port_in_use(self, port: int, host: str = "127.0.0.1") -> bool:
        return False


class TestEditorLifecycle(unittest.TestCase):
    """Test `detect`, `create`, `prepare`, `status`, and `uninstall` lifecycle flows."""

    def test_detect_command(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            adapter = MockWindowsAdapter()
            args = argparse.Namespace(search_dir=tmpdir)
            res = lifecycle.cmd_detect(args, adapter)
            self.assertEqual(res["platform"]["platform"], "windows")
            self.assertEqual(res["installed_engines"][0]["version"], "5.8.4")
            self.assertIn("agy.cmd", res["antigravity_cli"])

    def test_create_project_uses_posix_relative_association_on_windows(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            engine = tmp / "UE_5.8"
            (engine / "Engine" / "Build").mkdir(parents=True)
            (engine / "Engine" / "Build" / "Build.version").write_text("{}", encoding="utf-8")

            uproject = tmp / "Games" / "NewDemo" / "NewDemo.uproject"
            res = lifecycle.create_project(uproject, engine)
            self.assertEqual(res["status"], "created")
            self.assertEqual(res["engine_association"], "../../UE_5.8")

            data = json.loads(uproject.read_text(encoding="utf-8"))
            plugins = {p["Name"]: p["Enabled"] for p in data["Plugins"]}
            self.assertTrue(plugins["ModelContextProtocol"])
            self.assertTrue(plugins["AllToolsets"])

            # Existing non-empty directory must be rejected cleanly
            with self.assertRaises(ValueError):
                lifecycle.create_project(uproject, engine)

    def test_prepare_creates_antigravity_mcp_and_ini_settings(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            proj_dir = tmp / "Proj"
            (proj_dir / "Config").mkdir(parents=True)
            uproject = proj_dir / "Proj.uproject"
            uproject.write_text(json.dumps({"FileVersion": 3, "Plugins": []}), encoding="utf-8")
            (proj_dir / "Config" / "DefaultEngine.ini").write_text("[Core.System]\n", encoding="utf-8")

            adapter = MockWindowsAdapter(tmp / "UE_5.8")
            args = argparse.Namespace(project=str(uproject), engine=str(tmp / "UE_5.8"), port=8000)
            res = lifecycle.cmd_prepare(args, adapter)

            self.assertEqual(res["status"], "prepared")
            self.assertTrue(res["uproject_modified"])
            self.assertTrue(res["engine_ini_modified"])
            self.assertTrue(res["antigravity_mcp_modified"])
            mcp_data = json.loads((proj_dir / ".agents" / "mcp_config.json").read_text(encoding="utf-8"))
            self.assertEqual(
                mcp_data["mcpServers"]["unreal-mcp"]["serverUrl"],
                "http://127.0.0.1:8000/mcp",
            )

    def test_status_offline(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            uproject = tmp / "Game.uproject"
            uproject.write_text('{"FileVersion": 3}', encoding="utf-8")
            adapter = MockWindowsAdapter(tmp / "UE_5.8")
            args = argparse.Namespace(project=str(uproject), engine=str(tmp / "UE_5.8"), port=8000)
            res = lifecycle.cmd_status(args, adapter)
            self.assertEqual(res["mcp_status"], "offline")
            self.assertFalse(res["is_listening"])

    def test_uninstall_reverts_antigravity_mcp_preserving_siblings(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            agents = tmp / ".agents"
            agents.mkdir(parents=True)
            mcp_cfg = agents / "mcp_config.json"
            mcp_cfg.write_text(
                json.dumps(
                    {
                        "mcpServers": {
                            "unreal-mcp": {"serverUrl": "http://127.0.0.1:8000/mcp"},
                            "other": {"serverUrl": "https://example.com/mcp"},
                        }
                    }
                ),
                encoding="utf-8",
            )
            adapter = MockWindowsAdapter()
            args = argparse.Namespace(project=str(tmp / "Game.uproject"))
            res = lifecycle.cmd_uninstall(args, adapter)
            self.assertTrue(res["antigravity_mcp_reverted"])
            updated = json.loads(mcp_cfg.read_text(encoding="utf-8"))
            self.assertNotIn("unreal-mcp", updated["mcpServers"])
            self.assertIn("other", updated["mcpServers"])

    def test_launch_delegates_to_adapter(self) -> None:
        with patch.object(
            MockWindowsAdapter, "launch_editor", return_value={"status": "launched", "pid": 42}
        ) as m:
            adapter = MockWindowsAdapter()
            args = argparse.Namespace(project=r"C:\Proj\Game.uproject", engine=r"C:\UE", port=8000)
            res = lifecycle.cmd_launch(args, adapter)
            self.assertEqual(res["pid"], 42)
            m.assert_called_once()
