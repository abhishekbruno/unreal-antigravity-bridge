"""Google Antigravity configuration, plugin validation, and Windows hook handlers."""

from __future__ import annotations

from unreal_antigravity_bridge.antigravity.config import (
    DEFAULT_SERVER_NAME,
    antigravity_global_dir,
    discover_antigravity_mcp_configs,
    matching_mcp_servers,
    mcp_config_content,
    validate_plugin_bundle,
)
from unreal_antigravity_bridge.antigravity.hooks import (
    build_pre_tool_use_response,
    build_session_start_response,
    find_unreal_project_root,
    run_hook_cli,
)

__all__ = [
    "DEFAULT_SERVER_NAME",
    "antigravity_global_dir",
    "build_pre_tool_use_response",
    "build_session_start_response",
    "discover_antigravity_mcp_configs",
    "find_unreal_project_root",
    "matching_mcp_servers",
    "mcp_config_content",
    "run_hook_cli",
    "validate_plugin_bundle",
]
