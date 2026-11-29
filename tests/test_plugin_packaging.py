"""Antigravity plugin packaging, cleanliness, and secret/platform hygiene tests."""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from unreal_antigravity_bridge.antigravity.config import validate_plugin_bundle

ROOT = Path(__file__).resolve().parents[1]


class TestPluginPackaging(unittest.TestCase):
    """Verify Antigravity native packaging and absence of Codex/Claude/macOS artifacts."""

    def test_native_antigravity_bundle_passes_strict_validation(self) -> None:
        result = validate_plugin_bundle(ROOT)
        self.assertTrue(result["valid"], msg=f"Errors: {result['errors']}")
        self.assertEqual(result["warnings"], [], msg=f"Warnings: {result['warnings']}")
        self.assertEqual(result["name"], "unreal-antigravity-bridge")

    def test_manifest_complies_with_antigravity_naming_and_prompts(self) -> None:
        manifest = json.loads((ROOT / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["$schema"], "https://antigravity.google/schemas/v1/plugin.json")
        self.assertFalse(
            manifest["displayName"].lower().startswith(("antigravity", "gemini", "claude", "cursor"))
        )
        self.assertLessEqual(len(manifest["suggestedPrompts"]), 3)
        self.assertTrue((ROOT / manifest["logo"]).is_file())

    def test_codex_claude_and_macos_artifacts_removed(self) -> None:
        forbidden = (
            ".codex-plugin",
            ".claude-plugin",
            ".mcp.json",
            "mcp.json",
            "AGENTS.md",
            "AGENTS.unreal-codex.md",
            "scripts/validate_macos.py",
            "scripts/platform_adapter/macos.py",
            "tests/test_macos_adapter.py",
            "templates/config.toml.example",
        )
        for rel in forbidden:
            self.assertFalse((ROOT / rel).exists(), f"Forbidden legacy/non-Windows artifact present: {rel}")

    def test_no_private_local_paths_or_secrets_in_shipped_sources(self) -> None:
        forbidden_re = re.compile(r"(D:/newpproject|D:\\\\Users\\\\zone|OPENAI_API_KEY\s*=\s*sk-)")
        for folder in ("src", "scripts", "skills", "rules", "templates", "benchmarks"):
            target = ROOT / folder
            for path in target.rglob("*"):
                if not path.is_file():
                    continue
                content = path.read_text(encoding="utf-8-sig", errors="ignore")
                self.assertIsNone(
                    forbidden_re.search(content),
                    f"Private path or secret pattern leaked in {path.relative_to(ROOT)}",
                )
