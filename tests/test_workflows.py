"""Workflow & skills frontmatter, path escaping, and CLI smoke tests."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from unreal_antigravity_bridge.project import install as installer
from unreal_antigravity_bridge.project.configure import ini_content

ROOT = Path(__file__).resolve().parents[1]


class WorkflowTests(unittest.TestCase):
    """Verify skills metadata, Windows INI path quoting, and CLI entrypoints."""

    def test_skills_exist_with_matching_frontmatter_names(self) -> None:
        for skill in ("unreal-mcp", "unreal-game", "unreal-playtest", "create-toolset", "unreal-skill"):
            skill_md = ROOT / "skills" / skill / "SKILL.md"
            self.assertTrue(skill_md.is_file(), f"Missing skill: {skill}")
            text = skill_md.read_text(encoding="utf-8")
            self.assertRegex(text, rf"(?m)^name:\s*{re.escape(skill)}\s*$")
            self.assertRegex(text, r"(?m)^description:\s*\S+")

    def test_windows_paths_with_backslashes_survive_ini_updates(self) -> None:
        updated = ini_content(
            "[/Script/Custom]\nOther=1\n",
            "/Script/Custom",
            {"ProjectDir": r'"C:\Projects\UnrealDemo\Saved"'},
        )
        self.assertIn(r'ProjectDir="C:\Projects\UnrealDemo\Saved"', updated)

    def test_installer_guidance_is_bounded_and_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            proj_dir = Path(tmpdir)
            installer.merge_agent_guidance(proj_dir, bundle=ROOT)
            installer.merge_agent_guidance(proj_dir, bundle=ROOT)
            text = (proj_dir / "AGENTS.md").read_text(encoding="utf-8")
            self.assertEqual(text.count(installer.START_MARKER), 1)
            self.assertEqual(text.count(installer.END_MARKER), 1)

    def test_cli_wrappers_execute_help_without_editable_install(self) -> None:
        env = dict(os.environ)
        env.pop("PYTHONPATH", None)
        for script_name in (
            "configure.py",
            "install.py",
            "doctor.py",
            "editor_lifecycle.py",
            "playtest.py",
            "validate_plugin.py",
        ):
            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / script_name), "--help"],
                cwd=ROOT,
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, f"{script_name} failed: {proc.stderr}")
