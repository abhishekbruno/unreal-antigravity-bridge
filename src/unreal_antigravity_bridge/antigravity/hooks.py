"""Windows-native Python lifecycle hook handlers for Google Antigravity."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from unreal_antigravity_bridge.mcp.client import validate_endpoint


def _is_unreal_project_root(directory: Path) -> bool:
    if not directory.is_dir():
        return False
    if (directory / "GenerateProjectFiles.bat").is_file():
        return True
    return any(directory.glob("*.uproject"))


def find_unreal_project_root(start_dir: Path) -> tuple[Path | None, str, str | None]:
    """Walk upward from *start_dir* to detect an Unreal project or Engine source root.

    Returns ``(root_path, project_type, uproject_filename)``.
    """
    current = start_dir.resolve()
    while True:
        if _is_unreal_project_root(current):
            project_type = "engine" if (current / "Engine").is_dir() else "game"
            uprojects = sorted(current.glob("*.uproject"))
            uproject_name = uprojects[0].name if uprojects else None
            return current, project_type, uproject_name
        parent = current.parent
        if parent == current:
            return None, "", None
        current = parent


def build_session_start_response(payload: dict[str, Any]) -> dict[str, Any]:
    """Build an Antigravity ``SessionStart`` hook response for Unreal workspaces."""
    candidates: list[Path] = []
    for wp in payload.get("workspacePaths") or []:
        if isinstance(wp, str) and wp.strip():
            candidates.append(Path(wp))
    cwd = payload.get("cwd")
    if isinstance(cwd, str) and cwd.strip():
        candidates.append(Path(cwd))

    detected: tuple[Path, str, str | None] | None = None
    for cand in candidates:
        root, ptype, uname = find_unreal_project_root(cand)
        if root is not None:
            detected = (root, ptype, uname)
            break

    if detected is None:
        return {}

    root, project_type, uproject_name = detected
    has_mcp = (root / ".agents" / "mcp_config.json").is_file() or (
        root / ".agents" / "plugins" / "unreal-antigravity-bridge" / "mcp_config.json"
    ).is_file()

    parts = ["This Windows workspace is an Unreal Engine project."]
    if project_type == "engine":
        parts.append("It is an Unreal Engine source tree.")
    elif uproject_name:
        parts.append(f"Project descriptor: `{uproject_name}`.")
    parts.append("Use the `unreal-mcp` skill and loopback MCP (`127.0.0.1`) when driving Unreal Editor.")
    if has_mcp:
        parts.append("Antigravity `.agents` MCP configuration is present at the project root.")
    else:
        parts.append(
            "No workspace `.agents/mcp_config.json` is configured yet; run "
            "`python scripts/install.py --project <path.uproject>` or enable the "
            "`unreal-antigravity-bridge` plugin."
        )

    return {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": " ".join(parts),
                }
            }
        ]
    }


def build_pre_tool_use_response(payload: dict[str, Any]) -> dict[str, Any]:
    """Guard ``run_command`` invocations against non-loopback Unreal MCP endpoints."""
    tool_call = payload.get("toolCall") or {}
    if tool_call.get("name") != "run_command":
        return {"decision": "allow"}

    args = tool_call.get("args") or {}
    cmd_line = str(args.get("CommandLine") or "")
    endpoint_matches = re.findall(r"--endpoint(?:=|\s+)([^\s\"']+)", cmd_line)
    for ep in endpoint_matches:
        try:
            validate_endpoint(ep)
        except ValueError as exc:
            return {
                "decision": "deny",
                "reason": f"Blocked non-loopback or invalid Unreal MCP endpoint {ep!r}: {exc}",
            }
    return {"decision": "allow"}


def run_hook_cli(argv: list[str] | None = None) -> int:
    """CLI entrypoint invoked by Antigravity ``hooks.json``."""
    parser = argparse.ArgumentParser(description="Antigravity Unreal Bridge lifecycle hook handler")
    parser.add_argument("event", choices=["session-start", "pre-tool-use"])
    args = parser.parse_args(argv)

    raw_stdin = sys.stdin.read().strip()
    payload = json.loads(raw_stdin) if raw_stdin else {}
    if not isinstance(payload, dict):
        payload = {}

    if args.event == "session-start":
        response = build_session_start_response(payload)
    else:
        response = build_pre_tool_use_response(payload)

    print(json.dumps(response))
    return 0
