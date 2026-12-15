"""Fail-closed, read-only stdio gateway to a selected native Unreal MCP editor.

This gateway cannot grant its own mutation permissions. It exposes an audited
inspection surface and optional operator-approved exact scene operations.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from unreal_antigravity_bridge.errors import IdentityVerificationError, MCPError
from unreal_antigravity_bridge.mcp.client import Client, validate_endpoint
from unreal_antigravity_bridge.mcp.mutation_plan import MutationPlan
from unreal_antigravity_bridge.mcp.operator_review import (
    REVIEW_TOOL_ARG_KEY,
    REVIEW_TOOLS,
    OperatorReview,
)
from unreal_antigravity_bridge.mcp.session import UnrealSession

READ_TOOLS = {
    "AntigravityWorldState.BridgeWorldStateToolset": {"GetWorldState"},
    "editor_toolset.toolsets.scene.SceneTools": {"get_current_level", "find_actors", "get_folders"},
    "editor_toolset.toolsets.actor.ActorTools": {
        "get_label",
        "get_actor_transform",
        "get_actor_bounds",
        "get_components",
        "get_tags",
        "has_tag",
        "get_root_component",
        "get_parent_component",
    },
    "editor_toolset.toolsets.asset.AssetTools": {
        "exists",
        "is_dirty",
        "find_assets",
        "get_asset_class",
        "get_dependencies",
        "get_referencers",
    },
    "editor_toolset.toolsets.object.ObjectTools": {"get_properties", "list_properties", "get_class"},
    "editor_toolset.toolsets.blueprint.BlueprintTools": {
        "list_graphs",
        "list_variables",
        "list_functions",
        "list_events",
        "list_event_dispatchers",
        "list_component_events",
        "get_parent",
        "get_default_object",
        "get_graph",
        "get_graph_dsl_docs",
        "find_nodes",
        "get_node_infos",
        "get_connected_subgraph",
        "read_graph_dsl",
    },
    "UMGToolSet.UMGToolSet": {
        "GetWidgets",
        "GetNamedSlots",
        "ListWidgetBlueprints",
        "ListWidgetClasses",
        "GetWidgetClassInfo",
        "GetWidgetDescription",
        "GetWidgetTreeDepth",
    },
    "editor_toolset.toolsets.material.MaterialTools": {"get_expressions", "list_parameter_groups"},
    "editor_toolset.toolsets.material_instance.MaterialInstanceTools": {
        "list_parameters",
        "get_scalar_parameter",
        "get_vector_parameter",
        "get_texture_parameter",
    },
    "editor_toolset.toolsets.static_mesh.StaticMeshTools": {
        "get_material",
        "get_material_slots",
        "get_bounds",
    },
    "ConfigSettingsToolset.ConfigSettingsToolset": {
        "ListContainers",
        "ListCategories",
        "ListSections",
        "GetSectionPropertyValues",
    },
    "EditorToolset.EditorAppToolset": {"IsPIERunning", "GetSelectedActors", "GetOpenAssets"},
    "EditorToolset.LogsToolset": {"GetLogEntries"},
}
META_TOOLS = {"list_toolsets", "describe_toolset", "describe_toolsets", "describe_tools"}
MAX_LINE = 1024 * 1024
_HOST_PATH_RE = re.compile(r"(?:[A-Za-z]:\\|\\\\|/(?:Users|home)/)[^\s\"',;]+")


def _safe_error_message(exc: BaseException) -> str:
    """Expose safe domain failure reasons without leaking host paths, logs, or secrets."""
    if isinstance(exc, MCPError) and not isinstance(exc, IdentityVerificationError):
        cleaned = _HOST_PATH_RE.sub("<path>", str(exc)).strip()
        if cleaned:
            return cleaned[:240]
    return "Unreal inspection failed; verify selected editor identity and connectivity"


class InspectionGateway:
    """Terminate the client session and forward only identity-verified reads."""

    def __init__(
        self,
        session: UnrealSession,
        project: Path | str,
        engine: Path | str,
        mutation_plan: MutationPlan | None = None,
        operator_review: OperatorReview | None = None,
    ):
        self.session = session
        self.project = Path(project).resolve()
        self.engine = Path(engine).resolve()
        self.initialized = False
        self.mutation_plan = mutation_plan
        if mutation_plan is not None and operator_review is not None:
            raise ValueError("Select either an operator-reviewed session or a pre-approved exact plan")
        self.operator_review = operator_review

    def _dispatch_review_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        assert self.operator_review is not None
        if name == "get_world_status":
            return self.operator_review.world_status(self.session)
        if name == "resolve_dirty_level":
            return self.operator_review.resolve_dirty_level(self.session)
        if name == "bootstrap_level":
            return self.operator_review.bootstrap_level(
                self.session,
                arguments["level_path"],
                set_startup_map=arguments.get("set_startup_map", True),
            )
        if name == "set_startup_map":
            return self.operator_review.set_startup_map(self.session, arguments["level_path"])
        if name == "propose_scene_plan":
            return self.operator_review.propose(arguments["plan"], session=self.session)
        if name == "request_plan_review":
            return self.operator_review.request_approval(arguments["proposal_id"], self.session)
        if name == "execute_scene_plan":
            return self.operator_review.execute_approved(arguments["proposal_id"], self.session)
        if name == "reconcile_scene_plan":
            return self.operator_review.reconcile_proposal(arguments["proposal_id"], self.session)
        if name == "get_scene_proposal":
            return self.operator_review.inspect(arguments["proposal_id"])
        if name == "review_scene_plan":
            return self.operator_review.review_and_execute(arguments["proposal_id"], self.session)
        if name == "run_pie_check":
            return self.operator_review.run_pie_check(
                self.session,
                duration=arguments.get("duration", 5),
                expected_signals=arguments.get("expected_signals"),
            )
        raise MCPError("Unsupported operator review tool")

    def handle(self, message: Any) -> dict[str, Any] | None:
        """Return a JSON-RPC response, or no response for a notification."""
        request_id = message.get("id") if isinstance(message, dict) else None

        def error(code: int, text: str) -> dict[str, Any]:
            return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": text}}

        if (
            not isinstance(message, dict)
            or message.get("jsonrpc") != "2.0"
            or not isinstance(message.get("method"), str)
        ):
            return error(-32600, "Invalid JSON-RPC request")
        # Notifications must never execute tools, even if a client omits an ID.
        if "id" not in message:
            return None
        if isinstance(request_id, bool) or not isinstance(request_id, (str, int)):
            return error(-32600, "Request ID must be a string or integer")
        method = message["method"]
        params = message.get("params", {})
        if not isinstance(params, dict):
            return error(-32602, "Parameters must be an object")
        try:
            if method == "initialize":
                protocol = params.get("protocolVersion")
                if protocol not in Client.SUPPORTED_PROTOCOLS:
                    return error(-32602, "Unsupported MCP protocol version")
                self.initialized = False
                self.session.connect()
                self.session.verify_identity(self.project, self.engine)
                self.initialized = True
                result: Any = {
                    "protocolVersion": protocol,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "unreal-inspection-gateway", "version": "0.1.0"},
                    "instructions": (
                        "Scene proposals require a local human Approve/Reject window. "
                        "Use get_world_status / resolve_dirty_level if the map has unsaved edits. "
                        "Never self-approve."
                        if self.operator_review
                        else "Unreal inspection with operator-approved exact scene operations; no generic execution."
                        if self.mutation_plan
                        else "Read-only Unreal inspection. Mutations and generic execution are disabled."
                    ),
                }
            elif not self.initialized:
                return error(-32000, "Initialize the gateway first")
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                self.session.verify_identity(self.project, self.engine)
                result = {
                    "tools": [t for t in self.session.top_tools if t["name"] in META_TOOLS | {"call_tool"}]
                }
                if self.operator_review is not None:
                    result["tools"].extend(REVIEW_TOOLS)
            elif method == "tools/call":
                name = params.get("name")
                arguments = params.get("arguments", {})
                if not isinstance(name, str) or not isinstance(arguments, dict):
                    return error(-32602, "Tool name and arguments are required")
                if self.operator_review is not None and name in REVIEW_TOOL_ARG_KEY:
                    expected_key = REVIEW_TOOL_ARG_KEY[name]
                    if expected_key == "__bootstrap__":
                        valid_args = (
                            "level_path" in arguments
                            and isinstance(arguments.get("level_path"), str)
                            and set(arguments) <= {"level_path", "set_startup_map"}
                            and isinstance(arguments.get("set_startup_map", True), bool)
                        )
                    elif expected_key == "__startup__":
                        valid_args = set(arguments) == {"level_path"} and isinstance(
                            arguments.get("level_path"), str
                        )
                    elif expected_key == "__pie__":
                        dur = arguments.get("duration", 5)
                        sigs = arguments.get("expected_signals")
                        valid_args = (
                            set(arguments) <= {"duration", "expected_signals"}
                            and isinstance(dur, int)
                            and not isinstance(dur, bool)
                            and (
                                sigs is None
                                or (isinstance(sigs, list) and all(isinstance(s, str) for s in sigs))
                            )
                        )
                    else:
                        expected_keys = {expected_key} if expected_key is not None else set()
                        valid_args = set(arguments) == expected_keys
                    if not valid_args:
                        return error(
                            -32602, "Only the declared proposal argument is accepted; no approval flags"
                        )
                    self.session.verify_identity(self.project, self.engine)
                    review_result = self._dispatch_review_tool(name, arguments)
                    return {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "result": {"content": [{"type": "text", "text": json.dumps(review_result)}]},
                    }
                allowed = name in META_TOOLS
                if name == "call_tool":
                    toolset = arguments.get("toolset_name")
                    tool = arguments.get("tool_name")
                    allowed = (
                        isinstance(toolset, str)
                        and isinstance(tool, str)
                        and tool in READ_TOOLS.get(toolset, set())
                    )
                if not allowed and name == "call_tool" and self.mutation_plan is not None:
                    result = self.mutation_plan.execute(self.session, arguments)
                elif not allowed:
                    result = {
                        "isError": True,
                        "content": [{"type": "text", "text": "Read-only gateway: capability denied"}],
                    }
                else:
                    self.session.verify_identity(self.project, self.engine)
                    result = self.session.client.call(name, arguments)
            else:
                return error(-32601, "Method not supported by inspection gateway")
            return {"jsonrpc": "2.0", "id": request_id, "result": result}
        except (MCPError, ValueError, OSError, KeyError, TypeError, RuntimeError) as exc:
            # Do not expose editor logs, paths, arguments or credentials in errors.
            failure = {
                "isError": True,
                "content": [
                    {
                        "type": "text",
                        "text": _safe_error_message(exc),
                    }
                ],
            }
            if method == "tools/call":
                return {"jsonrpc": "2.0", "id": request_id, "result": failure}
            return error(-32000, "Unreal connection or identity verification failed")


def main(argv: list[str] | None = None) -> int:
    """Serve bounded newline-delimited JSON; stdout is protocol-only."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--engine", required=True, type=Path)
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--approved-plan", type=Path)
    parser.add_argument("--approved-sha256")
    parser.add_argument(
        "--operator-review",
        action="store_true",
        help="Opt in to a native local human approval window for each frozen scene plan",
    )
    parser.add_argument(
        "--reconcile-only",
        action="store_true",
        help="Verify approved postconditions and update the local journal; dispatch no edits",
    )
    args = parser.parse_args(argv)
    if not args.project.is_file() or args.project.suffix.lower() != ".uproject":
        parser.error("An existing .uproject file is required")
    if not (args.engine / "Engine/Build/Build.version").is_file():
        parser.error("An existing Unreal engine root is required")
    try:
        validate_endpoint(args.endpoint)
    except ValueError as exc:
        parser.error(str(exc))
    if bool(args.approved_plan) != bool(args.approved_sha256):
        parser.error("Supply both --approved-plan and --approved-sha256")
    if args.reconcile_only and not args.approved_plan:
        parser.error("Reconciliation requires an approved plan and digest")
    if args.operator_review and args.approved_plan:
        parser.error("Operator review and pre-approved plan modes are mutually exclusive")
    plan = None
    if args.approved_plan:
        try:
            plan = MutationPlan(args.approved_plan, args.approved_sha256, args.project, args.engine)
        except (MCPError, OSError, ValueError, TypeError, KeyError) as exc:
            parser.error(str(exc))
    gateway = InspectionGateway(
        UnrealSession(args.endpoint, timeout=30, auto_save=False),
        args.project,
        args.engine,
        plan,
        operator_review=OperatorReview(args.project, args.engine) if args.operator_review else None,
    )
    if args.reconcile_only:
        try:
            gateway.session.connect()
            result = plan.reconcile(gateway.session)
        except (MCPError, OSError, ValueError, TypeError, KeyError) as exc:
            print(f"Reconciliation refused: {exc}", file=sys.stderr)
            return 1
        print(json.dumps({"status": result["status"], "next": result["next"]}))
        return 0
    while True:
        line = sys.stdin.buffer.readline(MAX_LINE + 1)
        if not line:
            return 0
        if len(line) > MAX_LINE:
            print("Oversized MCP request; closing gateway", file=sys.stderr)
            return 1
        try:
            message = json.loads(line)
        except (ValueError, UnicodeError):
            response = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Invalid JSON"}}
        else:
            response = gateway.handle(message)
        if response is not None:
            print(json.dumps(response), flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
