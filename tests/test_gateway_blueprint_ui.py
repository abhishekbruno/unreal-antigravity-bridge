"""Tests for guarded native MCP Blueprint, UMG, Config, and PIE workflows."""

from __future__ import annotations

import hashlib
import json
from unittest.mock import Mock, patch

import pytest

from unreal_antigravity_bridge.errors import MCPError
from unreal_antigravity_bridge.mcp.inspection_gateway import InspectionGateway
from unreal_antigravity_bridge.mcp.mutation_plan import MutationPlan
from unreal_antigravity_bridge.mcp.operator_review import REVIEW_TOOLS, OperatorReview

LEVEL = "/Game/Tests/MainMap"


def _setup_project(tmp_path):
    project = tmp_path / "Game.uproject"
    project.write_text("{}", encoding="utf-8")
    saved = tmp_path / "Content/Tests/MainMap.umap"
    saved.parent.mkdir(parents=True)
    saved.write_bytes(b"baseline umap")
    existing_bp = tmp_path / "Content/Tests/BP_Existing.uasset"
    existing_bp.write_bytes(b"baseline bp uasset")
    engine = tmp_path / "UE_5.8"
    engine.mkdir()
    return project, engine


def _mock_session(level: str = LEVEL):
    session = Mock()
    created_paths: set[str] = set()
    dirty_paths: set[str] = set()
    bp_path = "/Game/SentinelGame/BP_Core"
    bp_ref = f"{bp_path}.BP_Core"
    wbp_path = "/Game/SentinelGame/WBP_HUD"
    wbp_ref = f"{wbp_path}.WBP_HUD"
    widget_ref = f"{wbp_ref}:WidgetTree.HealthText"
    slot_ref = f"{wbp_ref}:WidgetTree.Slot_0"

    def invoke(toolset, tool_name, **kw):
        if tool_name == "GetWorldState":
            return {
                "schemaVersion": 1,
                "editorSession": "editor-1",
                "worldInstance": "world-1",
                "level": level,
                "pieRunning": False,
                "singlePackage": True,
                "loadedLevels": [level],
                "streamingLevelCount": 0,
                "dirtyPackages": sorted(dirty_paths),
            }
        if tool_name == "exists":
            return kw["path"] in created_paths
        if tool_name == "is_dirty":
            return kw["asset_path"] in dirty_paths
        if tool_name == "IsPIERunning":
            return False
        if tool_name == "list_functions":
            return [{"name": "UpdateScore"}]
        if tool_name == "read_graph_dsl":
            return '(fn UpdateScore ()\n  (Development|PrintString "ok")\n  (return))\n'
        if tool_name == "GetWidgetTreeDepth":
            return 1
        return True

    def call(method, payload):
        assert method == "call_tool"
        tn, args = payload["tool_name"], payload["arguments"]
        if payload["toolset_name"].endswith("BlueprintTools") and tn == "create":
            asset = f"{args['folder_path']}/{args['asset_name']}"
            created_paths.add(asset)
            dirty_paths.add(asset)
            return {"content": [{"type": "text", "text": json.dumps({"returnValue": {"refPath": bp_ref}})}]}
        if tn == "add_function_graph":
            return {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps({"returnValue": {"refPath": f"{bp_ref}:{args['graph_name']}"}}),
                    }
                ]
            }
        if tn == "CreateWidgetBlueprint":
            asset = f"{args['folderPath']}/{args['assetName']}"
            created_paths.add(asset)
            dirty_paths.add(asset)
            return {"content": [{"type": "text", "text": json.dumps({"returnValue": {"refPath": wbp_ref}})}]}
        if tn == "AddWidget":
            return {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(
                            {
                                "returnValue": {
                                    "widget": {"refPath": widget_ref},
                                    "slot": {"refPath": slot_ref},
                                }
                            }
                        ),
                    }
                ]
            }
        if tn == "save_assets":
            for p in args["asset_paths"]:
                dirty_paths.discard(p)
        return {"content": []}

    session.invoke.side_effect = invoke
    session.tool.return_value = ({}, {"inputSchema": {"type": "object"}})
    session.client.call.side_effect = call
    session.client.endpoint = "http://127.0.0.1:51022/mcp"
    return session


def test_review_tool_names_stay_within_antigravity_23_char_limit():
    assert all(len(t["name"]) <= 20 for t in REVIEW_TOOLS)
    assert "run_pie_check" in {t["name"] for t in REVIEW_TOOLS}


def test_approved_plan_builds_blueprint_umg_config_and_saves_cleanly(tmp_path):
    project, engine = _setup_project(tmp_path)
    session = _mock_session()
    bp_asset = "/Game/SentinelGame/BP_Core"
    wbp_asset = "/Game/SentinelGame/WBP_HUD"

    ops = [
        {
            "toolset_name": "editor_toolset.toolsets.blueprint.BlueprintTools",
            "tool_name": "create",
            "arguments": {
                "folder_path": "/Game/SentinelGame",
                "asset_name": "BP_Core",
                "asset_type": {"refPath": "/Script/Engine.Actor"},
            },
        },
        {
            "toolset_name": "editor_toolset.toolsets.blueprint.BlueprintTools",
            "tool_name": "add_function_graph",
            "arguments": {"blueprint": {"refPath": "$result:0"}, "graph_name": "UpdateScore"},
        },
        {
            "toolset_name": "editor_toolset.toolsets.blueprint.BlueprintTools",
            "tool_name": "write_graph_dsl",
            "arguments": {
                "graph": {"refPath": "$result:1"},
                "code": '(fn UpdateScore ()\n  (Development|PrintString "ok")\n  (return))\n',
            },
        },
        {
            "toolset_name": "editor_toolset.toolsets.blueprint.BlueprintTools",
            "tool_name": "compile_blueprint",
            "arguments": {"blueprint": {"refPath": "$result:0"}, "warnings_as_errors": True},
        },
        {
            "toolset_name": "UMGToolSet.UMGToolSet",
            "tool_name": "CreateWidgetBlueprint",
            "arguments": {
                "folderPath": "/Game/SentinelGame",
                "assetName": "WBP_HUD",
                "parentClass": {"refPath": "/Script/UMG.UserWidget"},
            },
        },
        {
            "toolset_name": "UMGToolSet.UMGToolSet",
            "tool_name": "AddWidget",
            "arguments": {
                "widgetBlueprint": {"refPath": "$result:4"},
                "widgetClass": {"refPath": "/Script/UMG.TextBlock"},
                "widgetDisplayName": "HealthText",
            },
        },
        {
            "toolset_name": "editor_toolset.toolsets.object.ObjectTools",
            "tool_name": "set_properties",
            "arguments": {
                "instance": {"refPath": "$result:5.widget"},
                "values": json.dumps({"Text": "HP: 100"}),
            },
        },
        {
            "toolset_name": "UMGToolSet.UMGToolSet",
            "tool_name": "CompileWidgetBlueprint",
            "arguments": {"widgetBlueprint": {"refPath": "$result:4"}},
        },
        {
            "toolset_name": "ConfigSettingsToolset.ConfigSettingsToolset",
            "tool_name": "SetSectionProperties",
            "arguments": {
                "containerName": "Project",
                "categoryName": "Project",
                "sectionName": "Maps",
                "propertiesJson": json.dumps({"editorStartupMap": {"refPath": LEVEL}}),
            },
        },
        {
            "toolset_name": "editor_toolset.toolsets.asset.AssetTools",
            "tool_name": "save_assets",
            "arguments": {"asset_paths": [LEVEL, bp_asset, wbp_asset]},
        },
    ]
    postconditions = [
        [
            {
                "toolset_name": "editor_toolset.toolsets.asset.AssetTools",
                "tool_name": "exists",
                "arguments": {"path": bp_asset},
                "expected": True,
            }
        ],
        [
            {
                "toolset_name": "editor_toolset.toolsets.blueprint.BlueprintTools",
                "tool_name": "list_functions",
                "arguments": {"blueprint": {"refPath": "$result:0"}},
                "expected": [{"name": "UpdateScore"}],
            }
        ],
        [
            {
                "toolset_name": "editor_toolset.toolsets.blueprint.BlueprintTools",
                "tool_name": "read_graph_dsl",
                "arguments": {"graph": {"refPath": "$result:1"}},
                "expected": '(fn UpdateScore ()\n  (Development|PrintString "ok")\n  (return))\n',
            }
        ],
        [
            {
                "toolset_name": "editor_toolset.toolsets.asset.AssetTools",
                "tool_name": "exists",
                "arguments": {"path": bp_asset},
                "expected": True,
            }
        ],
        [
            {
                "toolset_name": "editor_toolset.toolsets.asset.AssetTools",
                "tool_name": "exists",
                "arguments": {"path": wbp_asset},
                "expected": True,
            }
        ],
        [
            {
                "toolset_name": "UMGToolSet.UMGToolSet",
                "tool_name": "GetWidgetTreeDepth",
                "arguments": {"widgetBlueprint": {"refPath": "$result:4"}},
                "expected": 1,
            }
        ],
        [
            {
                "toolset_name": "UMGToolSet.UMGToolSet",
                "tool_name": "GetWidgetTreeDepth",
                "arguments": {"widgetBlueprint": {"refPath": "$result:4"}},
                "expected": 1,
            }
        ],
        [
            {
                "toolset_name": "UMGToolSet.UMGToolSet",
                "tool_name": "GetWidgetTreeDepth",
                "arguments": {"widgetBlueprint": {"refPath": "$result:4"}},
                "expected": 1,
            }
        ],
        [
            {
                "toolset_name": "editor_toolset.toolsets.asset.AssetTools",
                "tool_name": "is_dirty",
                "arguments": {"asset_path": LEVEL},
                "expected": False,
            }
        ],
        [
            {
                "toolset_name": "editor_toolset.toolsets.asset.AssetTools",
                "tool_name": "is_dirty",
                "arguments": {"asset_path": wbp_asset},
                "expected": False,
            }
        ],
    ]

    doc = {
        "version": 2,
        "project": str(project),
        "engine": str(engine),
        "level": LEVEL,
        "operations": ops,
        "postconditions": postconditions,
    }
    plan_file = tmp_path / "plan.json"
    raw = json.dumps(doc).encode("utf-8")
    plan_file.write_bytes(raw)
    plan = MutationPlan(plan_file, hashlib.sha256(raw).hexdigest(), project, engine)
    for op in ops:
        plan.execute(session, op)
        state = plan.reconcile(session)
    assert state["status"] == "complete"


@pytest.mark.parametrize(
    "bad_op",
    [
        {
            "toolset_name": "ConfigSettingsToolset.ConfigSettingsToolset",
            "tool_name": "SetSectionProperties",
            "arguments": {
                "containerName": "Engine",
                "categoryName": "Engine",
                "sectionName": "HTTPServer.Listeners",
                "propertiesJson": '{"DefaultBindAddress":"0.0.0.0"}',
            },
        },
        {
            "toolset_name": "editor_toolset.toolsets.blueprint.BlueprintTools",
            "tool_name": "write_graph_dsl",
            "arguments": {
                "graph": {"refPath": "$result:0"},
                "code": '(event EventBeginPlay (ExecutePython "evil"))',
            },
        },
        {
            "toolset_name": "editor_toolset.toolsets.blueprint.BlueprintTools",
            "tool_name": "create",
            "arguments": {
                "folder_path": "/Game/User/Secret",
                "asset_name": "BP_Bad",
                "asset_type": {"refPath": "/Script/Engine.Actor"},
            },
        },
        {
            "toolset_name": "UMGToolSet.UMGToolSet",
            "tool_name": "AddWidget",
            "arguments": {
                "widgetBlueprint": {"refPath": "/Game/Unrelated/WBP_Victim.WBP_Victim"},
                "widgetClass": {"refPath": "/Script/UMG.TextBlock"},
                "widgetDisplayName": "Bad",
            },
        },
    ],
)
def test_gateway_blocks_config_escape_banned_dsl_and_unrelated_assets(tmp_path, bad_op):
    project, engine = _setup_project(tmp_path)
    doc = {
        "version": 1,
        "project": str(project),
        "engine": str(engine),
        "level": LEVEL,
        "operations": [bad_op],
    }
    plan_file = tmp_path / "bad.json"
    raw = json.dumps(doc).encode("utf-8")
    plan_file.write_bytes(raw)
    with pytest.raises(MCPError):
        MutationPlan(plan_file, hashlib.sha256(raw).hexdigest(), project, engine)


def test_approved_existing_blueprint_creates_uasset_snapshot(tmp_path):
    project, engine = _setup_project(tmp_path)
    session = _mock_session()
    existing = "/Game/Tests/BP_Existing"
    op = {
        "toolset_name": "editor_toolset.toolsets.blueprint.BlueprintTools",
        "tool_name": "compile_blueprint",
        "arguments": {"blueprint": {"refPath": f"{existing}.BP_Existing"}},
    }
    doc = {
        "version": 1,
        "project": str(project),
        "engine": str(engine),
        "level": LEVEL,
        "approved_existing_assets": [existing],
        "operations": [op],
    }
    plan_file = tmp_path / "existing.json"
    raw = json.dumps(doc).encode("utf-8")
    plan_file.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    plan = MutationPlan(plan_file, digest, project, engine)
    plan.execute(session, op)
    snaps = list(plan.directory.glob(f"{digest}.*.uasset.snapshot"))
    assert len(snaps) == 1
    assert snaps[0].read_bytes() == b"baseline bp uasset"


def test_readonly_gateway_blocks_dirty_node_inspection_and_review_tools(tmp_path):
    project, engine = _setup_project(tmp_path)
    session = Mock()
    session.top_tools = [
        {"name": "list_toolsets"},
        {"name": "describe_toolset"},
        {"name": "call_tool"},
    ]
    gateway = InspectionGateway(session, project, engine)
    gateway.handle(
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}}
    )

    for forbidden in ("get_node_type_pins", "find_node_types", "create"):
        res = gateway.handle(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "call_tool",
                    "arguments": {
                        "toolset_name": "editor_toolset.toolsets.blueprint.BlueprintTools",
                        "tool_name": forbidden,
                        "arguments": {},
                    },
                },
            }
        )
        assert res["result"]["isError"] is True


def test_operator_review_run_pie_check_matches_expected_signals(tmp_path):
    project, engine = _setup_project(tmp_path)
    session = _mock_session()
    review = OperatorReview(project, engine)
    gateway = InspectionGateway(session, project, engine, operator_review=review)
    session.top_tools = [{"name": "list_toolsets"}, {"name": "describe_toolset"}, {"name": "call_tool"}]
    gateway.handle(
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}}
    )

    bad = gateway.handle(
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "run_pie_check", "arguments": {"duration": True}},
        }
    )
    assert bad["error"]["code"] == -32602

    with patch("unreal_antigravity_bridge.automation.playtest.run_playtest") as mock_pt:
        mock_pt.return_value = {
            "status": "completed",
            "log_telemetry": {"gameplay_events": ["UAB_ARENA_WIN"], "entries": ["LogBlueprint: Ready"]},
        }
        good = gateway.handle(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "run_pie_check",
                    "arguments": {"duration": 3, "expected_signals": ["UAB_ARENA_WIN"]},
                },
            }
        )
        payload = json.loads(good["result"]["content"][0]["text"])
        assert payload["status"] == "completed"
        assert payload["matched_expected_signals"] == ["UAB_ARENA_WIN"]
