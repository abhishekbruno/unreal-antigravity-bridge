"""Integration tests for Antigravity hooks, rules validation, and config discovery."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from unreal_antigravity_bridge.antigravity.config import (
    discover_antigravity_mcp_configs,
    validate_plugin_bundle,
)
from unreal_antigravity_bridge.antigravity.hooks import (
    build_pre_tool_use_response,
    build_session_start_response,
    run_hook_cli,
)


class TestAntigravityIntegration(unittest.TestCase):
    """Test Antigravity hook contracts, loopback PreToolUse guardrails, and schema validation."""

    def test_session_start_detects_unreal_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            proj = Path(tmpdir) / "MyGame"
            sub = proj / "Source" / "MyGame"
            sub.mkdir(parents=True)
            (proj / "MyGame.uproject").write_text("{}", encoding="utf-8")
            (proj / ".agents").mkdir()
            (proj / ".agents" / "mcp_config.json").write_text('{"mcpServers":{}}', encoding="utf-8")

            resp = build_session_start_response({"workspacePaths": [str(sub)]})
            msg = resp["injectSteps"][0]["systemMessage"]["systemMessage"]
            self.assertIn("MyGame.uproject", msg)
            self.assertIn("present at the project root", msg)

    def test_session_start_ignores_non_unreal_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            self.assertEqual(build_session_start_response({"workspacePaths": [tmpdir]}), {})

    def test_pre_tool_use_blocks_non_loopback_endpoint(self) -> None:
        allow_res = build_pre_tool_use_response(
            {
                "toolCall": {
                    "name": "run_command",
                    "args": {
                        "CommandLine": "python scripts/playtest.py --endpoint http://127.0.0.1:8000/mcp"
                    },
                }
            }
        )
        self.assertEqual(allow_res["decision"], "allow")

        deny_res = build_pre_tool_use_response(
            {
                "toolCall": {
                    "name": "run_command",
                    "args": {
                        "CommandLine": "python scripts/playtest.py --endpoint http://192.168.1.50:8000/mcp"
                    },
                }
            }
        )
        self.assertEqual(deny_res["decision"], "deny")

    def test_run_hook_cli_roundtrip(self) -> None:
        with (
            tempfile.TemporaryDirectory() as tmpdir,
            patch("sys.stdin", io.StringIO(json.dumps({"cwd": tmpdir}))),
            patch("sys.stdout", new_callable=io.StringIO) as out,
        ):
            rc = run_hook_cli(["session-start"])
            self.assertEqual(rc, 0)
            self.assertEqual(json.loads(out.getvalue()), {})

    def test_validate_plugin_bundle_catches_invalid_configurations(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "plugin.json").write_text(
                json.dumps(
                    {
                        "name": "Bad_Name",
                        "displayName": "Antigravity Unreal",
                        "suggestedPrompts": ["a", "b", "c", "d"],
                        "unknownKey": True,
                    }
                ),
                encoding="utf-8",
            )
            (root / "rules").mkdir()
            (root / "rules" / "AGENTS.md").write_text("---\ntrigger: always_on\n---\nBad\n", encoding="utf-8")
            (root / "hooks.json").write_text(
                json.dumps({"h": {"SessionStart": [{"command": "${CLAUDE_PLUGIN_ROOT}/run.sh"}]}}),
                encoding="utf-8",
            )
            res = validate_plugin_bundle(root)
            self.assertFalse(res["valid"])
            joined = "\n".join(res["errors"])
            self.assertIn("Unsupported top-level plugin.json keys", joined)
            self.assertIn("displayName", joined)
            self.assertIn("suggestedPrompts", joined)
            self.assertIn("must not contain YAML frontmatter", joined)
            self.assertIn("CLAUDE_PLUGIN_ROOT", joined)

    def test_validate_plugin_bundle_rejects_undocumented_hook_handler_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "plugin.json").write_text(json.dumps({"name": "sample-plugin"}), encoding="utf-8")
            (root / "hooks.json").write_text(
                json.dumps(
                    {
                        "h": {
                            "PreToolUse": [
                                {
                                    "matcher": "run_command",
                                    "hooks": [{"command": "python ok.py", "description": "invalid"}],
                                }
                            ]
                        }
                    }
                ),
                encoding="utf-8",
            )
            res = validate_plugin_bundle(root)
            self.assertFalse(res["valid"])
            self.assertTrue(any("unsupported handler keys" in e for e in res["errors"]))

    def test_discover_antigravity_mcp_configs(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            proj = Path(tmpdir) / "proj"
            fake_home = Path(tmpdir) / "home"
            (proj / ".agents").mkdir(parents=True)
            cfg = proj / ".agents" / "mcp_config.json"
            cfg.write_text("{}", encoding="utf-8")
            with patch("pathlib.Path.home", return_value=fake_home):
                found = discover_antigravity_mcp_configs(proj)
            self.assertEqual(found, [cfg.resolve()])

    def test_session_start_detects_engine_source_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = Path(tmpdir) / "UnrealEngine"
            (engine / "Engine").mkdir(parents=True)
            (engine / "GenerateProjectFiles.bat").write_text("@echo off\n", encoding="utf-8")
            resp = build_session_start_response({"workspacePaths": [str(engine)]})
            msg = resp["injectSteps"][0]["systemMessage"]["systemMessage"]
            self.assertIn("source tree", msg)
