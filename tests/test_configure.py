"""Unit tests for backed-up `.uproject`, Windows INI, and Antigravity MCP config generation."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from unreal_antigravity_bridge.project import configure as c


class ConfigureTests(unittest.TestCase):
    """Verify idempotent Unreal project/INI configuration and loopback listener guards."""

    def test_uproject_enables_required_plugins_without_losing_user_plugins(self) -> None:
        original = json.dumps(
            {
                "FileVersion": 3,
                "EngineAssociation": "5.8",
                "Plugins": [
                    {"Name": "GameplayAbilities", "Enabled": True},
                    {"Name": "ModelContextProtocol", "Enabled": False},
                ],
            }
        )
        updated = json.loads(c.plugin_content(original))
        by_name = {entry["Name"]: entry for entry in updated["Plugins"]}
        self.assertTrue(by_name["GameplayAbilities"]["Enabled"])
        self.assertTrue(by_name["ModelContextProtocol"]["Enabled"])
        self.assertTrue(by_name["AllToolsets"]["Enabled"])
        self.assertNotIn("ToolsetRegistry", by_name)

        # Disabled explicit ToolsetRegistry dependency must still be re-enabled
        with_disabled_registry = json.dumps(
            {
                "FileVersion": 3,
                "Plugins": [
                    {"Name": "ModelContextProtocol", "Enabled": True},
                    {"Name": "AllToolsets", "Enabled": True},
                    {"Name": "ToolsetRegistry", "Enabled": False},
                ],
            }
        )
        fixed = json.loads(c.plugin_content(with_disabled_registry))
        self.assertTrue(next(p for p in fixed["Plugins"] if p["Name"] == "ToolsetRegistry")["Enabled"])

    def test_uproject_duplicate_plugin_rejected(self) -> None:
        bad = json.dumps(
            {
                "FileVersion": 3,
                "Plugins": [
                    {"Name": "ModelContextProtocol", "Enabled": True},
                    {"Name": "ModelContextProtocol", "Enabled": False},
                ],
            }
        )
        with self.assertRaises(ValueError):
            c.plugin_content(bad)

    def test_ini_update_preserves_comments_and_sections(self) -> None:
        original = (
            "; Keep comment\n"
            "[Core.System]\n"
            "Paths=Content\n\n"
            "[/Script/ModelContextProtocolEngine.ModelContextProtocolSettings]\n"
            "bAutoStartServer=False\n"
            "CustomFlag=1\n"
        )
        updated = c.ini_content(
            original,
            "/Script/ModelContextProtocolEngine.ModelContextProtocolSettings",
            {"bAutoStartServer": "True", "ServerPortNumber": "8000"},
        )
        self.assertIn("; Keep comment", updated)
        self.assertIn("CustomFlag=1", updated)
        self.assertIn("bAutoStartServer=True", updated)
        self.assertIn("ServerPortNumber=8000", updated)

    def test_antigravity_mcp_content_is_idempotent_and_preserves_siblings(self) -> None:
        existing = json.dumps(
            {"mcpServers": {"unreal-mcp": {"serverUrl": "http://127.0.0.1:8000/mcp", "timeoutSeconds": 180}}}
        )
        self.assertEqual(c.antigravity_mcp_content(existing, "http://127.0.0.1:8000/mcp"), existing)

        sibling = json.dumps({"mcpServers": {"context7": {"serverUrl": "https://example.com/mcp"}}})
        merged = json.loads(c.antigravity_mcp_content(sibling, "http://127.0.0.1:8000/mcp"))
        self.assertIn("context7", merged["mcpServers"])
        self.assertEqual(
            merged["mcpServers"]["unreal-mcp"]["serverUrl"],
            "http://127.0.0.1:8000/mcp",
        )

    def test_disabled_or_conflicting_mcp_rejected(self) -> None:
        disabled = json.dumps(
            {
                "mcpServers": {
                    "unreal-mcp": {
                        "serverUrl": "http://127.0.0.1:8000/mcp",
                        "disabled": True,
                    }
                }
            }
        )
        with self.assertRaises(ValueError):
            c.antigravity_mcp_content(disabled, "http://127.0.0.1:8000/mcp")

    def test_listener_overrides_security_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            ini = Path(tmpdir) / "DefaultEngine.ini"
            ini.write_text(
                "[HTTPServer.Listeners]\n"
                "DefaultBindAddress=127.0.0.1\n"
                'ListenerOverrides=(Port=8000,BindAddress="127.0.0.1")\n',
                encoding="utf-8",
            )
            c.guard_listener_overrides([ini], 8000)

            ini.write_text(
                "[HTTPServer.Listeners]\nDefaultBindAddress=0.0.0.0\n",
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                c.guard_listener_overrides([ini], 8000)

            ini.write_text(
                '[HTTPServer.Listeners]\nListenerOverrides=(Port=8000,BindAddress="::")\n',
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                c.guard_listener_overrides([ini], 8000)

    def test_backup_and_write_backed_up(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "Config.ini"
            self.assertEqual(c.write_backed_up(target, "a=1\n"), "new file")
            self.assertIsNone(c.write_backed_up(target, "a=1\n"))
            backup_msg = c.write_backed_up(target, "a=2\n")
            self.assertIsNotNone(backup_msg)
            self.assertIn(".backup-", str(backup_msg))
