"""Read-only Windows & Antigravity preflight diagnostics."""

from __future__ import annotations

import argparse
import json
import socket
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from unreal_antigravity_bridge.antigravity.config import (
    discover_antigravity_mcp_configs,
    matching_mcp_servers,
)
from unreal_antigravity_bridge.errors import PlatformNotSupportedError
from unreal_antigravity_bridge.mcp.client import validate_endpoint
from unreal_antigravity_bridge.mcp.session import UnrealSession
from unreal_antigravity_bridge.windows.adapter import WindowsPlatformAdapter, detect_system

PLUGIN_PATHS = {
    "ModelContextProtocol": "Engine/Plugins/Experimental/ModelContextProtocol/ModelContextProtocol.uplugin",
    "AllToolsets": "Engine/Plugins/Experimental/Toolsets/AllToolsets/AllToolsets.uplugin",
    "ToolsetRegistry": "Engine/Plugins/Experimental/ToolsetRegistry/ToolsetRegistry.uplugin",
}
SUPPORTED_UE_VERSIONS = {(5, 8), (5, 9)}


def check_engine(engine: Path) -> dict[str, Any]:
    """Verify a Windows Unreal Engine 5.8+ root has ``UnrealEditor.exe`` and native MCP plugins."""
    build = engine / "Engine/Build/Build.version"
    if not build.is_file():
        raise ValueError("Engine Build.version missing; finish installing UE 5.8+")
    version = json.loads(build.read_text(encoding="utf-8-sig"))
    ver_pair = (version.get("MajorVersion"), version.get("MinorVersion"))
    if ver_pair not in SUPPORTED_UE_VERSIONS:
        raise ValueError("This bridge targets Unreal Engine 5.8 or 5.9 only")
    if not (engine / "Engine/Binaries/Win64/UnrealEditor.exe").is_file():
        raise ValueError("UnrealEditor.exe is missing")
    for name, rel_path in PLUGIN_PATHS.items():
        plugin_file = engine / rel_path
        if not plugin_file.is_file():
            raise ValueError("Missing required native plugin: " + name)
        json.loads(plugin_file.read_text(encoding="utf-8-sig"))
    return version


def resolve_agy_bin() -> str | None:
    """Locate the optional CLI using the shared Windows installation discovery."""
    from unreal_antigravity_bridge.windows.adapter import WindowsPlatformAdapter

    executable = WindowsPlatformAdapter().resolve_antigravity_cli()
    return str(executable) if executable else None


def result_code(checks: list[dict[str, Any]]) -> int:
    """Compute diagnostic exit code (0=PASS, 1=FAIL, 2=BLOCKED/NOT TESTED)."""
    statuses = {c["status"] for c in checks}
    return 1 if "FAIL" in statuses else 2 if statuses & {"BLOCKED", "NOT TESTED"} else 0


def run(project: Path | None, engine: Path | None, endpoint: str, full: bool = False) -> dict[str, Any]:
    """Execute full Windows, Antigravity, engine, project, and live MCP preflight checks."""
    checks: list[dict[str, Any]] = []
    report: dict[str, Any] = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "endpoint": endpoint,
        "checks": checks,
        "live_creation": "NOT TESTED: run scripts/live_test.py separately",
    }

    def check(name: str, action: Any, missing: str = "FAIL") -> Any:
        try:
            value = action()
            checks.append({"name": name, "status": "PASS", "detail": value})
            return value
        except (
            OSError,
            ValueError,
            RuntimeError,
            subprocess.SubprocessError,
            PlatformNotSupportedError,
        ) as exc:
            checks.append({"name": name, "status": missing, "detail": str(exc)})
            return None

    check("python", lambda: sys.version)
    check(
        "windows_platform",
        lambda: {"system": detect_system(), "os": WindowsPlatformAdapter().detect_os()},
    )

    def project_check() -> dict[str, Any]:
        if not project or not project.is_file() or project.suffix.lower() != ".uproject":
            raise ValueError("Supply the full path to an existing target .uproject")
        data = json.loads(project.read_text(encoding="utf-8-sig"))
        enabled = {p["Name"]: p.get("Enabled") for p in data.get("Plugins", [])}
        for name in ("ModelContextProtocol", "AllToolsets"):
            if enabled.get(name) is not True:
                raise ValueError(name + " is not enabled")
        if enabled.get("ToolsetRegistry") is False:
            raise ValueError("ToolsetRegistry dependency explicitly disabled")
        return {"path": str(project), "plugins": enabled}

    project_data = check("project_and_plugins", project_check, "BLOCKED")
    version = check(
        "engine",
        lambda: check_engine(engine) if engine else (_ for _ in ()).throw(ValueError("Missing --engine")),
        "BLOCKED",
    )

    def antigravity_config_check() -> dict[str, Any]:
        if not project_data or project is None:
            raise ValueError("Project unavailable")
        plugin_root = Path(__file__).resolve().parents[3]
        configs = discover_antigravity_mcp_configs(project.parent, plugin_root=plugin_root)
        matched_paths: list[str] = []
        for cfg in configs:
            try:
                data = json.loads(cfg.read_text(encoding="utf-8-sig"))
            except (OSError, ValueError):
                continue
            matches = matching_mcp_servers(data, endpoint)
            if len(matches) == 1 and data["mcpServers"][matches[0]].get("disabled") is not True:
                matched_paths.append(str(cfg))
        if not matched_paths:
            raise ValueError("No enabled Antigravity mcp_config.json registration found for endpoint")
        agy_bin = resolve_agy_bin()
        return {
            "configs": matched_paths,
            "agy_cli": agy_bin or "not on PATH (optional for Antigravity App/IDE)",
        }

    check("antigravity_configuration", antigravity_config_check, "BLOCKED")

    valid = check("loopback_endpoint", lambda: validate_endpoint(endpoint))

    def tcp() -> str:
        parsed = urlsplit(endpoint)
        with socket.create_connection((parsed.hostname, parsed.port or 80), timeout=3):
            return "Reachable; not proof of MCP"

    if valid:
        check("tcp", tcp)

    session = UnrealSession(endpoint) if valid else None
    init = check("mcp_initialization_and_discovery", lambda: session.connect(full)) if session else None
    if init is not None and session is not None:
        report["initialization"] = init
        report["capabilities"] = session.capability_report()
        report["toolset_names"] = session.names
        identity = (
            check("active_project_identity", lambda: session.verify_identity(project, engine))
            if project_data and version and project is not None and engine is not None
            else None
        )
        if identity:
            report["identity"] = identity
            check("current_level", lambda: session.invoke("SceneTools", "get_current_level"))
            check(
                "actor_listing",
                lambda: session.invoke("SceneTools", "find_actors", name="", tag="", collision_channels=[]),
            )
        else:
            checks.append(
                {
                    "name": "scene_inspection",
                    "status": "BLOCKED",
                    "detail": "Project identity was not verified",
                }
            )
    else:
        checks.append(
            {
                "name": "active_project_identity",
                "status": "BLOCKED",
                "detail": "No initialized MCP session",
            }
        )
        checks.append(
            {
                "name": "scene_inspection",
                "status": "NOT TESTED",
                "detail": "No initialized MCP session",
            }
        )

    if session:
        report["transcript"] = session.client.transcript
    report["exit_code"] = result_code(checks)
    return report


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for read-only Windows/Antigravity Unreal MCP diagnostics."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--engine", type=Path, required=True)
    parser.add_argument("--endpoint", default="http://127.0.0.1:8000/mcp")
    parser.add_argument("--full", action="store_true", help="Describe all toolsets sequentially")
    parser.add_argument("--output", type=Path, default=Path("evidence/doctor.json"))
    args = parser.parse_args(argv)

    try:
        detect_system()
    except PlatformNotSupportedError as exc:
        print(f"FAIL platform {exc}", file=sys.stderr)
        return 1

    report = run(args.project.resolve(), args.engine.resolve(), args.endpoint, args.full)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    for item in report["checks"]:
        detail = item["detail"]
        if item["name"] == "actor_listing" and isinstance(detail, list):
            detail = f"{len(detail)} actors"
        print(item["status"], item["name"], str(detail)[:500])
    print("Evidence:", args.output.resolve())
    return int(report["exit_code"])
