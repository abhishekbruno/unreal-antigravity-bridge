"""Execution-boundary tests: unknown capabilities never reach Unreal."""

from unittest.mock import Mock

import pytest

from unreal_antigravity_bridge.errors import IdentityVerificationError
from unreal_antigravity_bridge.mcp.inspection_gateway import InspectionGateway
from unreal_antigravity_bridge.mcp.inspection_gateway import main as gateway_main
from unreal_antigravity_bridge.mcp.session import UnrealSession


def gateway():
    session = Mock()
    session.connect.return_value = {"protocolVersion": "2025-11-25"}
    session.client.call.return_value = {"content": []}
    bridge = InspectionGateway(session, "Selected.uproject", "Engine")
    bridge.handle(
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}}
    )
    session.reset_mock()
    return bridge, session


def request(toolset, tool):
    return {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {
            "name": "call_tool",
            "arguments": {"toolset_name": toolset, "tool_name": tool, "arguments": {}},
        },
    }


@pytest.mark.parametrize(
    "toolset,tool",
    [
        ("editor_toolset.toolsets.scene.SceneTools", "add_to_scene_from_asset"),
        ("editor_toolset.toolsets.asset.AssetTools", "write_file"),
        ("untrusted.SceneTools", "get_current_level"),
        ("editor_toolset.toolsets.scene.SceneTools", "get_current_level.extra"),
    ],
)
def test_unapproved_capability_is_never_forwarded(toolset, tool):
    bridge, session = gateway()
    result = bridge.handle(request(toolset, tool))
    assert result["result"]["isError"] is True
    session.client.call.assert_not_called()


def test_read_checks_identity_on_every_call():
    bridge, session = gateway()
    for _ in range(2):
        assert "error" not in bridge.handle(
            request("editor_toolset.toolsets.scene.SceneTools", "get_current_level")
        )
    assert session.verify_identity.call_count == 2
    assert session.client.call.call_count == 2


def test_mutation_requires_operator_plan_and_uses_its_dispatch():
    bridge, session = gateway()
    plan = Mock()
    plan.execute.return_value = {"content": []}
    bridge.mutation_plan = plan
    message = request("editor_toolset.toolsets.scene.SceneTools", "add_to_scene_from_asset")
    result = bridge.handle(message)
    assert result["result"] == {"content": []}
    plan.execute.assert_called_once_with(session, message["params"]["arguments"])
    session.client.call.assert_not_called()


def test_changed_editor_identity_stops_forwarding():
    bridge, session = gateway()
    session.verify_identity.side_effect = IdentityVerificationError("wrong project")
    assert bridge.handle(request("editor_toolset.toolsets.scene.SceneTools", "get_current_level"))["result"][
        "isError"
    ]
    session.client.call.assert_not_called()


def test_notification_cannot_invoke_tools():
    bridge, session = gateway()
    payload = request("editor_toolset.toolsets.scene.SceneTools", "get_current_level")
    del payload["id"]
    assert bridge.handle(payload) is None
    session.client.call.assert_not_called()


@pytest.mark.parametrize(
    "payload", [[], None, {}, {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": []}]
)
def test_malformed_input_is_structured_error(payload):
    bridge, session = gateway()
    assert "error" in bridge.handle(payload)
    session.client.call.assert_not_called()


def test_uninitialized_gateway_fails_closed():
    session = Mock()
    bridge = InspectionGateway(session, "Selected.uproject", "Engine")
    resp = bridge.handle(request("editor_toolset.toolsets.scene.SceneTools", "get_current_level"))
    assert resp["error"]["code"] == -32000
    session.client.call.assert_not_called()


def test_direct_mutable_tool_and_unknown_method_denied():
    bridge, session = gateway()
    denied = bridge.handle(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "delete_asset", "arguments": {"path": "/Game/Test"}},
        }
    )
    assert denied["result"]["isError"] is True
    unsupported = bridge.handle({"jsonrpc": "2.0", "id": 5, "method": "prompts/list", "params": {}})
    assert unsupported["error"]["code"] == -32601
    bad_proto = bridge.handle(
        {"jsonrpc": "2.0", "id": 6, "method": "initialize", "params": {"protocolVersion": "1999-01-01"}}
    )
    assert bad_proto["error"]["code"] == -32602
    session.client.call.assert_not_called()


def test_non_loopback_endpoint_rejected_before_connection(tmp_path):
    uproject = tmp_path / "Demo.uproject"
    uproject.write_text("{}", encoding="utf-8")
    engine = tmp_path / "UE_5.8"
    (engine / "Engine/Build").mkdir(parents=True)
    (engine / "Engine/Build/Build.version").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="loopback"):
        UnrealSession("http://192.168.1.25:8000/mcp", timeout=30, auto_save=False)
    with pytest.raises(SystemExit) as exc_info:
        gateway_main(
            [
                "--project",
                str(uproject),
                "--engine",
                str(engine),
                "--endpoint",
                "http://192.168.1.25:8000/mcp",
            ]
        )
    assert exc_info.value.code == 2
