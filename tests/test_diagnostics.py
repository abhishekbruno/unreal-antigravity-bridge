"""Unit tests for Windows & Antigravity preflight diagnostics (`project/doctor.py`)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from unreal_antigravity_bridge.errors import MCPError
from unreal_antigravity_bridge.mcp.session import (
    UnrealSession,
    parse_toolsets,
    validate_inputs,
    verify_process_identity,
)
from unreal_antigravity_bridge.project.doctor import check_engine, result_code


class DiagnosticsTests(unittest.TestCase):
    """Validate engine checks (5.8 & 5.9), toolset parsing, schema validation, and identity guards."""

    def test_engine_requires_58_or_59_binary_and_plugins(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = Path(tmpdir)
            for minor, expect_ok in ((7, False), (8, True), (9, True)):
                (engine / "Engine" / "Build").mkdir(parents=True, exist_ok=True)
                (engine / "Engine" / "Build" / "Build.version").write_text(
                    json.dumps({"MajorVersion": 5, "MinorVersion": minor, "PatchVersion": 0}),
                    encoding="utf-8",
                )
                (engine / "Engine" / "Binaries" / "Win64").mkdir(parents=True, exist_ok=True)
                (engine / "Engine" / "Binaries" / "Win64" / "UnrealEditor.exe").touch()
                for rel in (
                    "Engine/Plugins/Experimental/ModelContextProtocol/ModelContextProtocol.uplugin",
                    "Engine/Plugins/Experimental/Toolsets/AllToolsets/AllToolsets.uplugin",
                    "Engine/Plugins/Experimental/ToolsetRegistry/ToolsetRegistry.uplugin",
                ):
                    target = engine / rel
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text("{}", encoding="utf-8")

                if expect_ok:
                    parsed = check_engine(engine)
                    self.assertEqual(parsed["MinorVersion"], minor)
                else:
                    with self.assertRaises(ValueError):
                        check_engine(engine)

    def test_parse_toolsets_and_schema_validation(self) -> None:
        names = parse_toolsets("- SceneTools.a: x\n- SceneTools.b: y\n- ActorTools.c: z\n")
        self.assertEqual(names, ["SceneTools.a", "SceneTools.b", "ActorTools.c"])
        with self.assertRaises(MCPError):
            parse_toolsets(123)

        schema = {
            "type": "object",
            "required": ["packagePath"],
            "properties": {"packagePath": {"type": "string"}},
        }
        validate_inputs(schema, {"packagePath": "/Game/Test"})
        with self.assertRaises(MCPError):
            validate_inputs(schema, {})

    def test_identity_requires_matching_windows_executable_and_absolute_project(self) -> None:
        proj = Path(r"C:\Games\Demo\Demo.uproject")
        eng = Path(r"C:\Epic\UE_5.8")
        verify_process_identity(
            {
                "ExecutablePath": r"C:\Epic\UE_5.8\Engine\Binaries\Win64\UnrealEditor.exe",
                "CommandLine": r'"C:\Epic\UE_5.8\Engine\Binaries\Win64\UnrealEditor.exe" "C:\Games\Demo\Demo.uproject"',
            },
            proj,
            eng,
        )
        with self.assertRaises(MCPError):
            verify_process_identity(
                {
                    "ExecutablePath": r"C:\Epic\UE_5.8\Engine\Binaries\Win64\UnrealEditor.exe",
                    "CommandLine": r"UnrealEditor.exe Demo.uproject",
                },
                proj,
                eng,
            )

    def test_capability_report_supports_describe_toolset_and_ue59_variants(self) -> None:
        s1 = UnrealSession()
        s1.top = {
            "list_toolsets": {"inputSchema": {"type": "object"}},
            "describe_toolset": {"inputSchema": {"type": "object", "required": ["toolset_name"]}},
            "call_tool": {"inputSchema": {"type": "object"}},
        }
        s1.catalog = [
            {
                "name": "UnrealMCP.SceneTools",
                "tools": [{"name": "get_current_level", "inputSchema": {}}],
            }
        ]
        report = s1.capability_report()
        self.assertEqual(len(report), 1)
        self.assertEqual(report[0]["classification"], "read-only")

        s2 = UnrealSession()
        s2.top = {
            "list_toolsets": {"inputSchema": {"type": "object"}},
            "describe_toolsets": {"inputSchema": {"type": "object", "required": ["toolset_names"]}},
            "describe_tools": {"inputSchema": {"type": "object"}},
            "call_tool": {"inputSchema": {"type": "object"}},
        }
        with unittest.mock.patch.object(
            s2.client,
            "call",
            return_value={
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(
                            [
                                {
                                    "name": "UnrealMCP.SceneTools",
                                    "tools": [{"name": "get_current_level", "inputSchema": {}}],
                                }
                            ]
                        ),
                    }
                ]
            },
        ):
            desc = s2._describe_toolset_payload("UnrealMCP.SceneTools")
        self.assertEqual(desc["name"], "UnrealMCP.SceneTools")

    def test_result_code_levels(self) -> None:
        self.assertEqual(result_code([{"status": "PASS"}]), 0)
        self.assertEqual(result_code([{"status": "PASS"}, {"status": "BLOCKED"}]), 2)
        self.assertEqual(result_code([{"status": "FAIL"}, {"status": "BLOCKED"}]), 1)
