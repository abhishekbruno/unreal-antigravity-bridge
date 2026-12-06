from unittest.mock import Mock

from test_inspection_gateway import gateway
from unreal_antigravity_bridge.errors import IdentityVerificationError, MCPError
from unreal_antigravity_bridge.mcp.inspection_gateway import InspectionGateway
from unreal_antigravity_bridge.mcp.operator_review import REVIEW_TOOLS


def call(name, arguments):
    return {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {"name": name, "arguments": arguments},
    }


def test_review_tool_names_fit_antigravity_64_char_limit():
    prefix = "mcp_unreal-antigravity-bridge_unreal-mcp_"
    assert len(prefix) == 41
    for tool in REVIEW_TOOLS:
        assert len(prefix + tool["name"]) <= 64, tool["name"]


def test_default_gateway_cannot_request_or_grant_operator_approval():
    bridge, session = gateway()
    for tool in REVIEW_TOOLS:
        assert bridge.handle(call(tool["name"], {}))["result"]["isError"]
    session.client.call.assert_not_called()


def test_review_gateway_rejects_model_approval_and_dirty_action_flags():
    broker = Mock()
    session = Mock()
    bridge = InspectionGateway(session, "Selected.uproject", "Engine", operator_review=broker)
    bridge.initialized = True
    for name, args in (
        ("review_scene_plan", {"proposal_id": "a" * 32, "approved": True}),
        ("request_plan_review", {"proposal_id": "a" * 32, "approved": True}),
        ("execute_scene_plan", {"proposal_id": "a" * 32, "force": True}),
        ("reconcile_scene_plan", {"proposal_id": "a" * 32, "auto_approve": True}),
        ("bootstrap_level", {"level_path": "/Game/Map", "approved": True}),
        ("set_startup_map", {"level_path": "/Game/Map", "approved": True}),
        ("resolve_dirty_level", {"action": "save"}),
        ("get_world_status", {"level": "/Game/Other"}),
    ):
        result = bridge.handle(call(name, args))
        assert "error" in result
        assert result["error"]["code"] == -32602
    broker.request_approval.assert_not_called()
    broker.execute_approved.assert_not_called()
    broker.resolve_dirty_level.assert_not_called()
    broker.bootstrap_level.assert_not_called()
    broker.set_startup_map.assert_not_called()


def test_review_gateway_routes_to_human_reviewer_not_raw_tool_dispatch():
    broker = Mock()
    broker.review_and_execute.return_value = {"status": "rejected", "executed": 0}
    session = Mock()
    bridge = InspectionGateway(session, "Selected.uproject", "Engine", operator_review=broker)
    bridge.initialized = True
    result = bridge.handle(call("review_scene_plan", {"proposal_id": "a" * 32}))
    assert '"rejected"' in result["result"]["content"][0]["text"]
    broker.review_and_execute.assert_called_once_with("a" * 32, session)
    session.client.call.assert_not_called()


def test_review_gateway_routes_decoupled_lifecycle_and_sanitizes_host_paths():
    broker = Mock()
    broker.request_approval.return_value = {"status": "approved"}
    broker.execute_approved.return_value = {"status": "complete", "executed": 5}
    broker.reconcile_proposal.return_value = {"status": "complete"}
    broker.world_status.return_value = {"world_clean": False}
    broker.resolve_dirty_level.return_value = {"status": "saved", "dirty": False}
    session = Mock()
    bridge = InspectionGateway(session, "Selected.uproject", "Engine", operator_review=broker)
    bridge.initialized = True

    assert (
        '"approved"'
        in bridge.handle(call("request_plan_review", {"proposal_id": "a" * 32}))["result"]["content"][0][
            "text"
        ]
    )
    assert (
        '"complete"'
        in bridge.handle(call("execute_scene_plan", {"proposal_id": "a" * 32}))["result"]["content"][0][
            "text"
        ]
    )
    assert (
        '"complete"'
        in bridge.handle(call("reconcile_scene_plan", {"proposal_id": "a" * 32}))["result"]["content"][0][
            "text"
        ]
    )
    assert '"world_clean"' in bridge.handle(call("get_world_status", {}))["result"]["content"][0]["text"]
    assert '"saved"' in bridge.handle(call("resolve_dirty_level", {}))["result"]["content"][0]["text"]

    broker.request_approval.side_effect = MCPError(
        "Unsaved changes in C:\\Users\\operator\\Secret.uproject must be resolved"
    )
    err = bridge.handle(call("request_plan_review", {"proposal_id": "a" * 32}))
    text = err["result"]["content"][0]["text"]
    assert err["result"]["isError"] is True
    assert "Secret.uproject" not in text
    assert "Unsaved changes" in text

    session.verify_identity.side_effect = IdentityVerificationError("wrong project path details")
    ident_err = bridge.handle(call("get_world_status", {}))
    assert "wrong project" not in ident_err["result"]["content"][0]["text"]
