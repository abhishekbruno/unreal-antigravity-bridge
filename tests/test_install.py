"""Tests for Windows Antigravity project installer (`project/install.py`)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from unreal_antigravity_bridge.project import install as installer


class InstallTests(unittest.TestCase):
    """Verify idempotent installation of `.uproject`, WindowsEditor INI, `.agents/`, and plugin bundle."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.uproject = self.root / "DemoGame.uproject"
        self.uproject.write_text(json.dumps({"FileVersion": 3, "Plugins": []}), encoding="utf-8")
        self.bundle = Path(__file__).resolve().parents[1]

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def run_install(self, port: int = 8000, *, no_autostart: bool = False) -> None:
        installer.enable_project_plugins(self.uproject)
        if not no_autostart:
            installer.enable_autostart(self.root, port)
        installer.install_plugin_files(self.root, port, bundle=self.bundle)
        installer.merge_antigravity_mcp(self.root, port)
        installer.merge_agent_guidance(self.root, bundle=self.bundle)

    def test_first_install_and_idempotency(self) -> None:
        self.run_install(8000)

        uproj = json.loads(self.uproject.read_text(encoding="utf-8"))
        plugins = {p["Name"]: p["Enabled"] for p in uproj["Plugins"]}
        self.assertTrue(plugins["ModelContextProtocol"])
        self.assertTrue(plugins["AllToolsets"])

        ini = self.root / "Saved" / "Config" / "WindowsEditor" / "EditorPerProjectUserSettings.ini"
        self.assertTrue(ini.is_file())
        ini_text = ini.read_text(encoding="utf-8")
        self.assertIn("bAutoStartServer=True", ini_text)
        self.assertIn("ServerPortNumber=8000", ini_text)

        staged = self.root / ".agents" / "plugins" / "unreal-antigravity-bridge"
        self.assertTrue((staged / "plugin.json").is_file())
        self.assertTrue((staged / "hooks.json").is_file())
        self.assertTrue((staged / "skills" / "unreal-game" / "SKILL.md").is_file())
        self.assertTrue((staged / "skills" / "unreal-playtest" / "SKILL.md").is_file())
        self.assertTrue((staged / "rules" / "AGENTS.md").is_file())
        self.assertTrue((staged / "scripts" / "antigravity_hook.py").is_file())

        mcp_cfg = json.loads((self.root / ".agents" / "mcp_config.json").read_text(encoding="utf-8"))
        self.assertEqual(
            mcp_cfg["mcpServers"]["unreal-mcp"]["serverUrl"],
            "http://127.0.0.1:8000/mcp",
        )

        # Re-run must be idempotent
        self.run_install(8000)
        agents_md = (self.root / "AGENTS.md").read_text(encoding="utf-8")
        self.assertEqual(agents_md.count(installer.START_MARKER), 1)
        self.assertEqual(len(list(self.root.glob("DemoGame.uproject.backup-*"))), 1)

    def test_preserves_existing_antigravity_servers_and_guidance(self) -> None:
        agents_dir = self.root / ".agents"
        agents_dir.mkdir(parents=True)
        (agents_dir / "mcp_config.json").write_text(
            json.dumps(
                {
                    "mcpServers": {
                        "context7": {"serverUrl": "https://example.com/mcp"},
                        "unreal-mcp": {"serverUrl": "http://127.0.0.1:9999/mcp"},
                    }
                }
            ),
            encoding="utf-8",
        )
        (self.root / "AGENTS.md").write_text("Custom studio rules.\n", encoding="utf-8")

        self.run_install(8234, no_autostart=True)

        cfg = json.loads((agents_dir / "mcp_config.json").read_text(encoding="utf-8"))
        self.assertIn("context7", cfg["mcpServers"])
        self.assertEqual(
            cfg["mcpServers"]["unreal-mcp"]["serverUrl"],
            "http://127.0.0.1:8234/mcp",
        )
        self.assertTrue(
            (self.root / "AGENTS.md").read_text(encoding="utf-8").startswith("Custom studio rules.")
        )
        staged_mcp = json.loads(
            (self.root / ".agents" / "plugins" / "unreal-antigravity-bridge" / "mcp_config.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(
            staged_mcp["mcpServers"]["unreal-mcp"]["serverUrl"],
            "http://127.0.0.1:8234/mcp",
        )
