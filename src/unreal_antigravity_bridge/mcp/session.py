"""Dynamic toolset discovery, schema validation, and Windows two-factor identity verification."""

from __future__ import annotations

import ntpath
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from unreal_antigravity_bridge.errors import IdentityVerificationError, MCPError
from unreal_antigravity_bridge.mcp.client import Client, content, verify_project
from unreal_antigravity_bridge.windows.process_guard import inspect_windows_port_listeners

if TYPE_CHECKING:
    from unreal_antigravity_bridge.automation.auto_save import AutoSaveManager
    from unreal_antigravity_bridge.automation.level_transaction import LevelTransaction


def parse_toolsets(text: Any) -> list[str]:
    """Parse toolset names from ``list_toolsets`` markdown/bullet output."""
    if not isinstance(text, str):
        raise MCPError("Unrecognized list_toolsets response; inspect the live schema")
    return list(dict.fromkeys(re.findall(r"^- (\w+(?:\.\w+)+):", text, re.M)))


def validate_inputs(schema: dict[str, Any], value: Any, path: str = "arguments") -> None:
    """Validate arguments against a JSON Schema subset prior to MCP tool dispatch."""
    kind = schema.get("type")
    types: dict[str, Any] = {
        "object": dict,
        "array": list,
        "string": str,
        "number": (int, float),
        "integer": int,
        "boolean": bool,
    }
    if kind in types and (
        not isinstance(value, types[kind]) or (kind in ("number", "integer") and isinstance(value, bool))
    ):
        raise MCPError(f"{path} must be {kind}")
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                raise MCPError(f"Missing required input {path}.{key}")
        for key, item in value.items():
            if key in schema.get("properties", {}):
                validate_inputs(schema["properties"][key], item, path + "." + key)
    elif isinstance(value, list):
        for item in value:
            validate_inputs(schema.get("items", {}), item, path + "[]")
    if "enum" in schema and value not in schema["enum"]:
        raise MCPError(f"{path} not in advertised enum")


def listener_identity(endpoint: str) -> dict[str, Any]:
    """Inspect the Windows loopback TCP listener owning *endpoint*."""
    port = urlsplit(endpoint).port or 80
    rows = inspect_windows_port_listeners(port)
    return rows[0]


def verify_process_identity(process: dict[str, Any], project: Path | str, engine: Path | str) -> None:
    """Verify Windows ``UnrealEditor.exe`` executable path and canonical ``.uproject`` argument."""
    exe_raw = str(process.get("ExecutablePath") or "")
    expected_exe = ntpath.join(str(engine), "Engine", "Binaries", "Win64", "UnrealEditor.exe")
    if ntpath.normcase(ntpath.normpath(exe_raw)) != ntpath.normcase(ntpath.normpath(expected_exe)):
        raise IdentityVerificationError("MCP listener is not the selected UnrealEditor.exe executable")

    command = str(process.get("CommandLine") or "")
    paths = re.findall(r'"([^"\r\n]+\.uproject)"|([^\s"]+\.uproject)', command, re.I)
    if len(paths) != 1:
        raise IdentityVerificationError("Cannot uniquely identify .uproject in editor command line")
    project_arg = paths[0][0] or paths[0][1]
    if not ntpath.isabs(project_arg) or not ntpath.splitdrive(project_arg)[0]:
        raise IdentityVerificationError("Editor project command-line path must be absolute")
    verify_project(project_arg, project)


class UnrealSession:
    """High-level Unreal Editor MCP session with on-demand toolset loading and auto-save hooks."""

    CORE_TOOLSETS = (
        "SceneTools",
        "ActorTools",
        "AssetTools",
        "ObjectTools",
        "LogsToolset",
        "EditorAppToolset",
    )

    def __init__(
        self,
        endpoint: str = "http://127.0.0.1:8000/mcp",
        timeout: float = 45.0,
        auto_save: bool = True,
    ) -> None:
        self.client = Client(endpoint, timeout)
        self.catalog: list[dict[str, Any]] = []
        self.identity: dict[str, Any] | None = None
        self.auto_save_enabled = auto_save
        self._auto_save_manager: AutoSaveManager | None = None
        self.top_tools: list[dict[str, Any]] = []
        self.top: dict[str, dict[str, Any]] = {}
        self.names: list[str] = []

    @property
    def auto_save_manager(self) -> AutoSaveManager:
        """Lazily construct the session's :class:`AutoSaveManager`."""
        if self._auto_save_manager is None:
            from unreal_antigravity_bridge.automation.auto_save import AutoSaveManager

            self._auto_save_manager = AutoSaveManager(self, enabled=self.auto_save_enabled)
        return self._auto_save_manager

    @auto_save_manager.setter
    def auto_save_manager(self, manager: AutoSaveManager) -> None:
        self._auto_save_manager = manager

    def _describe_toolset_payload(self, toolset_full_name: str) -> dict[str, Any]:
        """Describe a single toolset, supporting UE 5.8 ``describe_toolset`` and 5.9 ``describe_toolsets``."""
        if "describe_toolset" in self.top:
            arguments = {"toolset_name": toolset_full_name}
            validate_inputs(self.top["describe_toolset"]["inputSchema"], arguments)
            description = content(self.client.call("describe_toolset", arguments))
            if not isinstance(description, dict) or not isinstance(description.get("tools"), list):
                raise MCPError("Invalid describe_toolset response: " + toolset_full_name)
            return description

        if "describe_toolsets" in self.top:
            arguments = {"toolset_names": [toolset_full_name]}
            validate_inputs(self.top["describe_toolsets"]["inputSchema"], arguments)
            descriptions = content(self.client.call("describe_toolsets", arguments))
            if isinstance(descriptions, list) and descriptions and isinstance(descriptions[0], dict):
                return descriptions[0]
            if isinstance(descriptions, dict) and isinstance(descriptions.get("tools"), list):
                return descriptions
            raise MCPError("Invalid describe_toolsets response: " + toolset_full_name)

        raise MCPError("Neither describe_toolset nor describe_toolsets is advertised by Unreal MCP")

    def connect(self, full: bool = False) -> dict[str, Any]:
        """Initialize the MCP connection, validate tool-search meta-tools, and load core toolsets."""
        initialized = self.client.initialize()
        self.top_tools = self.client.tools()
        top = {t["name"]: t for t in self.top_tools}
        has_describe = "describe_toolset" in top or "describe_toolsets" in top
        if not {"list_toolsets", "call_tool"}.issubset(top) or not has_describe:
            raise MCPError(
                "Required tool-search interface missing. Enable bEnableToolSearch in Unreal MCP settings."
            )
        self.top = top
        validate_inputs(top["list_toolsets"]["inputSchema"], {})
        names = parse_toolsets(content(self.client.call("list_toolsets", {})))
        self.names = names
        for name in names:
            if full or name.rsplit(".", 1)[-1] in self.CORE_TOOLSETS:
                self.catalog.append(self._describe_toolset_payload(name))
        return initialized

    def load_toolset(self, toolset: str) -> dict[str, Any]:
        """Load a toolset into the session catalog on demand if not already cached."""
        if not self.names:
            raise MCPError("Session not connected or no toolsets discovered; call connect() first")
        for desc in self.catalog:
            if desc.get("name") == toolset or desc.get("name", "").split(".")[-1] == toolset:
                return desc
        matching = [n for n in self.names if n == toolset or n.split(".")[-1] == toolset]
        if not matching:
            raise MCPError(f"Unknown toolset: {toolset}")
        if len(matching) > 1:
            raise MCPError(f"Ambiguous toolset name: {toolset} matches {matching}")
        description = self._describe_toolset_payload(matching[0])
        self.catalog.append(description)
        return description

    def tool(self, toolset: str, name: str) -> tuple[dict[str, Any], dict[str, Any]]:
        """Resolve a tool schema from *toolset*, loading *toolset* on demand if needed."""
        desc = self.load_toolset(toolset)
        matches = [
            (desc, t)
            for t in desc.get("tools", [])
            if t.get("name") == name or t.get("name", "").split(".")[-1] == name
        ]
        if not matches:
            avail = [t.get("name", "").split(".")[-1] for t in desc.get("tools", [])]
            raise MCPError(f"Tool {name} not found in toolset {toolset}. Available: {avail}")
        if len(matches) > 1:
            raise MCPError(f"Ambiguous capability: {toolset}.{name}")
        return matches[0]

    def invoke(self, toolset: str, tool_name: str, **arguments: Any) -> Any:
        """Validate arguments and dispatch *toolset*.*tool_name* via ``call_tool``."""
        description, tool = self.tool(toolset, tool_name)
        validate_inputs(tool["inputSchema"], arguments)
        args = {"toolset_name": description["name"], "tool_name": tool_name, "arguments": arguments}
        validate_inputs(self.top["call_tool"]["inputSchema"], args)
        result = content(self.client.call("call_tool", args))
        ret_val = result["returnValue"] if isinstance(result, dict) and "returnValue" in result else result
        if getattr(self, "auto_save_enabled", False):
            from unreal_antigravity_bridge.automation.auto_save import is_entity_creation_tool

            if is_entity_creation_tool(toolset, tool_name):
                self.auto_save_manager.handle_post_invoke(toolset, tool_name, arguments, ret_val)
        return ret_val

    def verify_identity(self, project: Path | str, engine: Path | str) -> dict[str, Any]:
        """Perform two-factor identity verification via Windows listener + ``LogsToolset``."""
        project_path = Path(project)
        engine_path = Path(engine)
        process = listener_identity(self.client.endpoint)
        verify_process_identity(process, project_path, engine_path)

        lines = self.invoke(
            "LogsToolset",
            "GetLogEntries",
            category="",
            pattern=r"^LogInit:.*(Running engine for game:|Engine Version:|Base Directory:)",
            maxEntries=30,
        )
        if not isinstance(lines, list):
            raise IdentityVerificationError("No project identity log returned by MCP")
        if not any(line.endswith("Running engine for game: " + project_path.stem) for line in lines):
            raise IdentityVerificationError(
                "MCP current-session project name does not match selected project"
            )
        if not any(
            ("Engine Version: 5.8." in line or "Engine Version: 5.9." in line) and "Compatible" not in line
            for line in lines
        ):
            raise IdentityVerificationError("MCP editor version is not verified as UE 5.8+")

        self.identity = {
            "project_file": str(project_path),
            "engine": str(engine_path),
            "listener": process,
            "mcp_log_entries": lines,
        }
        return self.identity

    def level_transaction(
        self,
        project: Path | str,
        engine: Path | str,
        target: str,
        journal: Path | str,
        owned: set[str] | list[str] | frozenset[str],
        complete_world_state_verified: bool = False,
    ) -> LevelTransaction:
        """Build a guarded level workflow using this connected transport."""
        from unreal_antigravity_bridge.automation.level_transaction import LevelTransaction

        return LevelTransaction(
            self,
            project,
            engine,
            target,
            journal,
            owned,
            complete_world_state_verified,
        )

    def capability_report(self) -> list[dict[str, Any]]:
        """Classify cached tools conservatively as read-only vs potentially mutating."""
        verified_reads = {
            ("SceneTools", "get_current_level"),
            ("SceneTools", "find_actors"),
            ("ActorTools", "get_actor_transform"),
            ("ActorTools", "get_label"),
            ("ActorTools", "get_components"),
            ("AssetTools", "exists"),
            ("AssetTools", "find_assets"),
            ("AssetTools", "is_dirty"),
            ("ObjectTools", "get_properties"),
            ("ObjectTools", "list_properties"),
            ("LogsToolset", "GetLogEntries"),
            ("EditorAppToolset", "IsPIERunning"),
        }
        rows: list[dict[str, Any]] = []
        for desc in self.catalog:
            for tool in desc["tools"]:
                readonly = (
                    tool.get("annotations", {}).get("readOnlyHint") is True
                    or (desc["name"].split(".")[-1], tool["name"].split(".")[-1]) in verified_reads
                )
                rows.append(
                    {
                        "toolset": desc["name"],
                        "tool": tool["name"],
                        "description": tool.get("description", ""),
                        "required_inputs": tool["inputSchema"].get("required", []),
                        "input_schema": tool["inputSchema"],
                        "output_schema": tool.get("outputSchema"),
                        "availability": "discovered",
                        "classification": "read-only" if readonly else "write",
                        "classification_basis": (
                            "reviewed read/schema hint"
                            if readonly
                            else "conservative: may write; review before invocation"
                        ),
                    }
                )
        return rows
