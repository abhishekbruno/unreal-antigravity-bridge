"""Section 11.6 negative security certification suite."""

from __future__ import annotations

import hashlib
import json
import os
from unittest.mock import Mock, patch

import pytest

from unreal_antigravity_bridge.antigravity.config import validate_plugin_bundle
from unreal_antigravity_bridge.antigravity.hooks import build_pre_tool_use_response
from unreal_antigravity_bridge.blueprint.spec import SpecError, validate_dsl_ast
from unreal_antigravity_bridge.errors import (
    MCPError,
    OptimizationNotImplementedError,
    SecurityViolationError,
)
from unreal_antigravity_bridge.mcp.client import Client, validate_endpoint
from unreal_antigravity_bridge.mcp.inspection_gateway import InspectionGateway
from unreal_antigravity_bridge.mcp.mutation_plan import MutationPlan
from unreal_antigravity_bridge.mcp.operator_review import OperatorReview
from unreal_antigravity_bridge.optimization import get_optimization_registry
from unreal_antigravity_bridge.project.configure import guard_listener_overrides
from unreal_antigravity_bridge.project.install import guard_installation
from unreal_antigravity_bridge.windows.adapter import WindowsPlatformAdapter
from unreal_antigravity_bridge.windows.process_guard import inspect_windows_port_listeners


def test_negative_wildcard_and_remote_ips_rejected(tmp_path):
    ini = tmp_path / "Config/DefaultEngine.ini"
    ini.parent.mkdir(parents=True)
    ini.write_text("[HTTPServer.Listeners]\nDefaultBindAddress=0.0.0.0\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Unsafe"):
        guard_listener_overrides([ini], 8000)

    ini.write_text("[HTTPServer.Listeners]\nDefaultBindAddress=::\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Unsafe"):
        guard_listener_overrides([ini], 8000)

    for bad_ep in ("http://0.0.0.0:8000/mcp", "http://[::]:8000/mcp", "http://192.168.1.50:8000/mcp"):
        with pytest.raises(ValueError):
            validate_endpoint(bad_ep)

    proc_mock = Mock(stdout=json.dumps([{"LocalAddress": "0.0.0.0", "ProcessId": 100}]), returncode=0)
    with (
        patch("unreal_antigravity_bridge.windows.process_guard.subprocess.run", return_value=proc_mock),
        pytest.raises(SecurityViolationError),
    ):
        inspect_windows_port_listeners(8000)


def test_negative_http_redirects_and_proxy_bypass_blocked():
    client = Client("http://127.0.0.1:8000/mcp")
    assert client._host == "127.0.0.1"
    with patch.dict(
        os.environ, {"HTTP_PROXY": "http://evil.invalid:3128", "HTTPS_PROXY": "http://evil.invalid:3128"}
    ):
        # _post_keepalive opens a direct loopback HTTPConnection ignoring proxy env vars.
        fake_conn = Mock()
        fake_resp = Mock()
        fake_resp.status = 302
        fake_resp.reason = "Found"
        fake_resp.read.return_value = b""
        fake_conn.getresponse.return_value = fake_resp
        client._conn = fake_conn
        with pytest.raises(SecurityViolationError, match="redirect"):
            client._post_keepalive(b"{}", {}, "ping", {"jsonrpc": "2.0", "id": 1}, {}, False)


def test_negative_spoofed_editor_identity_and_pre_tool_hook_rejected(tmp_path):
    proj_a = tmp_path / "ProjA/ProjA.uproject"
    proj_b = tmp_path / "ProjB/ProjB.uproject"
    engine = tmp_path / "UE_5.8"
    (engine / "Engine/Binaries/Win64").mkdir(parents=True)
    (engine / "Engine/Binaries/Win64/UnrealEditor.exe").write_text("exe", encoding="utf-8")
    proj_a.parent.mkdir()
    proj_b.parent.mkdir()
    proj_a.write_text("{}", encoding="utf-8")
    proj_b.write_text("{}", encoding="utf-8")

    hook_deny = build_pre_tool_use_response(
        {
            "toolCall": {
                "name": "run_command",
                "args": {"CommandLine": "python s.py --endpoint http://0.0.0.0:8000/mcp"},
            }
        }
    )
    assert hook_deny["decision"] == "deny"

    adapter = WindowsPlatformAdapter()
    proc_row = {
        "ProcessId": 999,
        "ExecutablePath": str(engine / "Engine/Binaries/Win64/UnrealEditor.exe"),
        "CommandLine": f'UnrealEditor.exe "{proj_b}" -ModelContextProtocolPort=8000',
    }
    proc_mock = Mock(stdout=json.dumps(proc_row), returncode=0)
    with (
        patch.object(adapter, "inspect_port_owner", return_value=999),
        patch("unreal_antigravity_bridge.windows.adapter.subprocess.run", return_value=proc_mock),
    ):
        assert adapter.verify_project_identity(8000, proj_a, engine) is False


def test_negative_direct_http_and_legacy_claude_references_rejected(tmp_path):
    bundle = tmp_path / "bad_bundle"
    (bundle / "scripts").mkdir(parents=True)
    (bundle / "scripts/inspection_gateway.py").write_text("# ok", encoding="utf-8")
    (bundle / "assets").mkdir()
    (bundle / "assets/logo.svg").write_text("<svg/>", encoding="utf-8")
    (bundle / "LICENSE").write_text("MIT", encoding="utf-8")
    (bundle / "plugin.json").write_text(
        json.dumps(
            {
                "name": "bad-bridge",
                "displayName": "Bad Bridge",
                "version": "0.1.0",
                "description": "Legacy test bundle",
                "license": "MIT",
                "logo": "assets/logo.svg",
            }
        ),
        encoding="utf-8",
    )
    (bundle / "mcp_config.json").write_text(
        json.dumps({"mcpServers": {"unreal-mcp": {"serverUrl": "http://127.0.0.1:8000/mcp"}}}),
        encoding="utf-8",
    )
    (bundle / "hooks.json").write_text(
        json.dumps(
            {
                "h": {
                    "enabled": True,
                    "SessionStart": [{"type": "command", "command": "echo ${CLAUDE_PLUGIN_ROOT}"}],
                }
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="stdio gateway"):
        guard_installation(tmp_path / "Game", 8000, bundle)
    report = validate_plugin_bundle(bundle)
    assert report["valid"] is False
    assert any("CLAUDE_PLUGIN_ROOT" in err or "stdio" in err or "command" in err for err in report["errors"])


def test_negative_unapproved_mutation_tampering_replay_and_silent_dirty_level(tmp_path):
    project = tmp_path / "Game/Game.uproject"
    map_file = tmp_path / "Game/Content/Maps/Main.umap"
    map_file.parent.mkdir(parents=True)
    project.write_text("{}", encoding="utf-8")
    map_file.write_bytes(b"umap")
    engine = tmp_path / "UE_5.8"
    engine.mkdir()

    session = Mock()
    session.verify_identity.return_value = {"project": str(project)}
    session.top_tools = []
    session.tool.return_value = ({}, {"inputSchema": {"type": "object"}})
    session.invoke.side_effect = lambda ts, tn, **kw: (
        {
            "schemaVersion": 1,
            "editorSession": "E1",
            "worldInstance": "W1",
            "level": "/Game/Maps/Main",
            "pieRunning": False,
            "singlePackage": True,
            "loadedLevels": ["/Game/Maps/Main"],
            "streamingLevelCount": 0,
            "dirtyPackages": [],
        }
        if tn == "GetWorldState"
        else (tn != "is_dirty")
    )
    gw = InspectionGateway(session, project, engine)
    gw.handle(
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}}
    )
    unapproved = gw.handle(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "call_tool",
                "arguments": {"toolset_name": "BlueprintTools", "tool_name": "create", "arguments": {}},
            },
        }
    )
    assert unapproved["result"]["isError"] is True

    doc = {
        "version": 2,
        "project": str(project),
        "engine": str(engine),
        "level": "/Game/Maps/Main",
        "operations": [
            {
                "toolset_name": "editor_toolset.toolsets.asset.AssetTools",
                "tool_name": "save_assets",
                "arguments": {"asset_paths": ["/Game/Maps/Main"]},
            }
        ],
        "postconditions": [
            [
                {
                    "toolset_name": "editor_toolset.toolsets.asset.AssetTools",
                    "tool_name": "is_dirty",
                    "arguments": {"asset_path": "/Game/Maps/Main"},
                    "expected": False,
                }
            ]
        ],
    }
    plan_file = tmp_path / "approved.json"
    raw = (json.dumps(doc, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    plan_file.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    plan = MutationPlan(plan_file, digest, project, engine)

    # Wrong digest rejected
    with pytest.raises(MCPError):
        MutationPlan(plan_file, "0" * 64, project, engine)

    # Tampered operation rejected
    tampered = json.loads(json.dumps(doc["operations"][0]))
    tampered["arguments"]["asset_paths"] = ["/Game/Maps/Other"]
    with pytest.raises(MCPError, match="does not match"):
        plan.execute(session, tampered)

    # Dirty level requires explicit operator review choice, never silent save/discard
    dirty_session = Mock()
    dirty_session.invoke.side_effect = lambda ts, tn, **kw: (
        {
            "schemaVersion": 1,
            "editorSession": "E1",
            "worldInstance": "W1",
            "level": "/Game/Maps/Main",
            "pieRunning": False,
            "singlePackage": True,
            "loadedLevels": ["/Game/Maps/Main"],
            "streamingLevelCount": 0,
            "dirtyPackages": ["/Game/Maps/Main"],
        }
        if tn == "GetWorldState"
        else True
    )
    review = OperatorReview(project, engine, dirty_reviewer=lambda _ctx: "invalid_silent_action")
    with pytest.raises(MCPError):
        review.resolve_dirty_level(dirty_session)


def test_negative_banned_dsl_unsafe_config_and_optimization_guards(tmp_path):
    with pytest.raises(SpecError, match="banned Blueprint call"):
        validate_dsl_ast(
            '(event EventBeginPlay ()\n  (System|ExecuteConsoleCommand :Command "quit"))\n', "EventGraph"
        )
    with pytest.raises(SpecError, match="unbounded"):
        validate_dsl_ast(
            '(event EventBeginPlay ()\n  (while true\n    (Development|PrintString :InString "loop")))\n',
            "EventGraph",
        )

    project = tmp_path / "Game.uproject"
    umap = tmp_path / "Content/Maps/Main.umap"
    umap.parent.mkdir(parents=True)
    project.write_text("{}", encoding="utf-8")
    umap.write_bytes(b"u")
    plan_file = tmp_path / "bad_cfg.json"
    bad_cfg = {
        "version": 2,
        "project": str(project),
        "engine": str(tmp_path / "UE_5.8"),
        "level": "/Game/Maps/Main",
        "operations": [
            {
                "toolset_name": "ConfigSettingsToolset.ConfigSettingsToolset",
                "tool_name": "SetSectionProperties",
                "arguments": {
                    "containerName": "Engine",
                    "categoryName": "HTTP",
                    "sectionName": "HTTPServer.Listeners",
                    "propertiesJson": '{"DefaultBindAddress":"0.0.0.0"}',
                },
            }
        ],
        "postconditions": [
            [
                {
                    "toolset_name": "editor_toolset.toolsets.asset.AssetTools",
                    "tool_name": "is_dirty",
                    "arguments": {"asset_path": "/Game/Maps/Main"},
                    "expected": False,
                }
            ]
        ],
    }
    raw = json.dumps(bad_cfg).encode("utf-8")
    plan_file.write_bytes(raw)
    with pytest.raises(MCPError):
        MutationPlan(plan_file, hashlib.sha256(raw).hexdigest(), project, tmp_path / "UE_5.8")

    reg = get_optimization_registry()
    opt = reg["windows-optimizer"]
    action_id = opt.list_planned_actions()[0].action_id
    with pytest.raises(SecurityViolationError, match="protected Windows/Unreal process"):
        opt.execute_action(action_id, target_process="msmpeng.exe")
    with pytest.raises(SecurityViolationError, match="violates mandatory Windows security policy"):
        opt.execute_action("disable_defender")
    with pytest.raises(OptimizationNotImplementedError):
        opt.execute_action(action_id)
