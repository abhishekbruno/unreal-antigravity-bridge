"""Windows-exclusive Unreal Engine editor lifecycle CLI for Google Antigravity.

Subcommands: ``detect``, ``create``, ``prepare``, ``launch``, ``connect``, ``doctor``, ``status``, ``uninstall``.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

from unreal_antigravity_bridge.antigravity.config import DEFAULT_SERVER_NAME
from unreal_antigravity_bridge.errors import PlatformNotSupportedError
from unreal_antigravity_bridge.mcp.client import Client
from unreal_antigravity_bridge.project import configure, doctor
from unreal_antigravity_bridge.windows.adapter import WindowsPlatformAdapter, get_platform_adapter


def create_project(project_path: Path | str, engine_root: Path | str | None = None) -> dict[str, Any]:
    """Create a new Windows ``.uproject`` with ``ModelContextProtocol`` and ``AllToolsets`` enabled.

    Adapted from ``bridge-main`` project-creation validation with POSIX-normalized relative paths.
    """
    path = Path(project_path).expanduser().resolve()
    if path.suffix.lower() != ".uproject":
        raise ValueError("Supply a .uproject file path.")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", path.stem):
        raise ValueError("Use letters, digits and underscores for the new game name, starting with a letter.")
    if path.parent.exists() and any(path.parent.iterdir()):
        raise ValueError("Create the game in a new or empty folder.")

    association = ""
    if engine_root:
        root = Path(engine_root).expanduser().resolve()
        if not (root / "Engine/Build/Build.version").is_file():
            raise ValueError(f"Missing Engine/Build/Build.version under {root}")
        try:
            rel = os.path.relpath(root, path.parent).replace("\\", "/")
            association = rel if "/" in rel else f"./{rel}"
        except ValueError:
            # Different drive letters on Windows (e.g. C: vs D:) cannot form a relative path
            association = root.as_posix()

    data: dict[str, Any] = {
        "FileVersion": 3,
        "EngineAssociation": association,
        "Category": "Games",
        "Plugins": [
            {"Name": "ModelContextProtocol", "Enabled": True, "TargetAllowList": ["Editor"]},
            {"Name": "AllToolsets", "Enabled": True, "TargetAllowList": ["Editor"]},
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as dest:
        dest.write(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    return {"status": "created", "project": str(path), "engine_association": association}


def cmd_detect(args: argparse.Namespace, adapter: WindowsPlatformAdapter) -> dict[str, Any]:
    """Detect Windows OS, architecture, installed Unreal Engines, and nearby projects."""
    os_info = adapter.detect_os()
    arch = adapter.detect_architecture()
    engines = adapter.discover_engine_installations()
    toolchain = adapter.check_toolchain_prerequisites()

    search_root = Path(args.search_dir or os.getcwd()).resolve()
    projects: list[str] = []
    try:
        for proj in search_root.rglob("*.uproject"):
            if "Saved" not in proj.parts and "Intermediate" not in proj.parts:
                projects.append(str(proj))
                if len(projects) >= 20:
                    break
    except OSError:
        pass

    agy_cli = adapter.resolve_antigravity_cli()
    return {
        "platform": os_info,
        "architecture": arch,
        "antigravity_cli": str(agy_cli) if agy_cli else "Not detected on PATH (optional for App/IDE)",
        "toolchain": toolchain,
        "installed_engines": [
            {"version": e["version"], "path": str(e["path"]), "source": e["source"]} for e in engines
        ],
        "discovered_projects": projects,
    }


def cmd_create(args: argparse.Namespace, adapter: WindowsPlatformAdapter) -> dict[str, Any]:
    """Create a fresh ``.uproject`` bound to an Unreal Engine installation."""
    del adapter
    return create_project(args.project, args.engine or os.environ.get("UE_ENGINE_ROOT"))


def cmd_prepare(args: argparse.Namespace, adapter: WindowsPlatformAdapter) -> dict[str, Any]:
    """Validate and configure Unreal project, INI loopback settings, and Antigravity MCP config."""
    if not args.project:
        raise ValueError("Specify --project <path/to/Project.uproject>")
    proj = Path(args.project).resolve()
    engine = adapter.resolve_engine_root(args.engine, proj)

    uproj_changed = False
    uproj_backup: Path | None = None
    raw_desc = proj.read_bytes().decode("utf-8-sig")
    new_desc = configure.plugin_content(raw_desc)
    if new_desc != raw_desc:
        uproj_backup = configure.backup(proj)
        proj.write_text(new_desc, encoding="utf-8")
        uproj_changed = True

    engine_ini = proj.parent / "Config/DefaultEngine.ini"
    engine_changed = False
    engine_backup: Path | None = None
    if engine_ini.exists():
        raw_ini = configure.read(engine_ini)
        configure.guard_listener_overrides([engine_ini], args.port)
        if "[HTTPServer.Listeners]" not in raw_ini:
            engine_backup = configure.backup(engine_ini)
            addition = "\n[HTTPServer.Listeners]\nDefaultBindAddress=127.0.0.1\n"
            engine_ini.write_text(raw_ini + addition, encoding="utf-8")
            engine_changed = True

    user_ini = proj.parent / "Config/DefaultEditorPerProjectUserSettings.ini"
    user_changed = False
    user_backup: Path | None = None
    mcp_section = "[/Script/ModelContextProtocolEngine.ModelContextProtocolSettings]"
    if not user_ini.exists() or mcp_section not in configure.read(user_ini):
        user_ini.parent.mkdir(parents=True, exist_ok=True)
        raw_user = configure.read(user_ini) if user_ini.exists() else ""
        user_backup = configure.backup(user_ini) if user_ini.exists() else None
        mcp_cfg = (
            f"\n{mcp_section}\nbAutoStartServer=True\nServerPortNumber={args.port}\nServerUrlPath=/mcp\n"
        )
        user_ini.write_text(raw_user + mcp_cfg, encoding="utf-8")
        user_changed = True

    mcp_cfg_path = proj.parent / ".agents" / "mcp_config.json"
    endpoint = f"http://127.0.0.1:{args.port}/mcp"
    raw_mcp = configure.read(mcp_cfg_path)
    new_mcp = configure.antigravity_mcp_content(raw_mcp, endpoint)
    mcp_backup: str | None = None
    mcp_modified = False
    if new_mcp != raw_mcp:
        mcp_backup = configure.write_backed_up(mcp_cfg_path, new_mcp)
        mcp_modified = True

    return {
        "status": "prepared",
        "project": str(proj),
        "engine": str(engine),
        "uproject_modified": uproj_changed,
        "uproject_backup": str(uproj_backup) if uproj_backup else None,
        "engine_ini_modified": engine_changed,
        "engine_ini_backup": str(engine_backup) if engine_backup else None,
        "user_ini_modified": user_changed,
        "user_ini_backup": str(user_backup) if user_backup else None,
        "antigravity_mcp_modified": mcp_modified,
        "antigravity_mcp_backup": mcp_backup,
    }


def cmd_launch(args: argparse.Namespace, adapter: WindowsPlatformAdapter) -> dict[str, Any]:
    """Launch UnrealEditor.exe with the designated project."""
    if not args.project:
        raise ValueError("Specify --project <path/to/Project.uproject>")
    proj = Path(args.project).resolve()
    engine = adapter.resolve_engine_root(args.engine, proj)
    return adapter.launch_editor(proj, engine, port=args.port)


def cmd_connect(args: argparse.Namespace, adapter: WindowsPlatformAdapter) -> dict[str, Any]:
    """Verify Windows process identity and establish an MCP session."""
    endpoint = f"http://127.0.0.1:{args.port}/mcp"
    if not adapter.is_port_in_use(args.port):
        raise ConnectionError(f"No process listening on port {args.port}. Launch Unreal Editor first.")

    proj = Path(args.project).resolve() if args.project else None
    if proj:
        engine = adapter.resolve_engine_root(args.engine, proj)
        if not adapter.verify_project_identity(args.port, proj, engine):
            raise ConnectionError(f"Process on port {args.port} does not match target project: {proj}")

    client = Client(endpoint, timeout=args.timeout)
    init_res = client.initialize()
    tools = client.tools()

    return {
        "status": "connected",
        "endpoint": endpoint,
        "server_info": init_res.get("serverInfo", {}),
        "protocol_version": init_res.get("protocolVersion"),
        "tool_count": len(tools),
        "tools": [t["name"] for t in tools[:10]],
    }


def cmd_doctor(args: argparse.Namespace, adapter: WindowsPlatformAdapter) -> dict[str, Any]:
    """Run Windows and Antigravity preflight diagnostics."""
    proj = Path(args.project).resolve() if args.project else None
    engine = adapter.resolve_engine_root(args.engine, proj)
    endpoint = f"http://127.0.0.1:{args.port}/mcp"
    return doctor.run(proj, engine, endpoint, full=args.full)


def cmd_status(args: argparse.Namespace, adapter: WindowsPlatformAdapter) -> dict[str, Any]:
    """Query Windows engine, editor executable, port ownership, and live MCP status."""
    proj = Path(args.project).resolve() if args.project else None
    engine = adapter.resolve_engine_root(args.engine, proj)
    editor_exe = adapter.resolve_editor_executable(engine)
    is_listening = adapter.is_port_in_use(args.port)
    port_owner = adapter.inspect_port_owner(args.port) if is_listening else None

    status_data: dict[str, Any] = {
        "platform": adapter.detect_os(),
        "architecture": adapter.detect_architecture(),
        "project": str(proj) if proj else None,
        "engine": str(engine),
        "editor_executable": str(editor_exe),
        "editor_exists": editor_exe.is_file(),
        "port": args.port,
        "is_listening": is_listening,
        "listener_pid": port_owner,
    }

    if is_listening:
        try:
            conn = cmd_connect(args, adapter)
            status_data["mcp_status"] = "operational"
            status_data["mcp_tool_count"] = conn.get("tool_count")
        except (OSError, ValueError, RuntimeError) as exc:
            status_data["mcp_status"] = f"unreachable: {exc}"
    else:
        status_data["mcp_status"] = "offline"

    return status_data


def cmd_uninstall(args: argparse.Namespace, adapter: WindowsPlatformAdapter) -> dict[str, Any]:
    """Safely revert Antigravity workspace MCP registration with backup."""
    del adapter
    if not args.project:
        raise ValueError("Specify --project <path/to/Project.uproject>")
    proj = Path(args.project).resolve()
    mcp_cfg = proj.parent / ".agents" / "mcp_config.json"
    reverted = False
    if mcp_cfg.is_file():
        data = json.loads(configure.read(mcp_cfg) or "{}")
        servers = data.get("mcpServers")
        if isinstance(servers, dict) and DEFAULT_SERVER_NAME in servers:
            configure.backup(mcp_cfg)
            del servers[DEFAULT_SERVER_NAME]
            mcp_cfg.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            reverted = True

    return {
        "status": "uninstalled",
        "project": str(proj),
        "antigravity_mcp_reverted": reverted,
    }


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for Windows Unreal Engine Editor lifecycle management."""
    parser = argparse.ArgumentParser(description="Windows Unreal Engine Editor Lifecycle Manager")
    parser.add_argument(
        "--platform",
        default=None,
        help="Optional platform check override (only 'windows' is supported)",
    )
    subparsers = parser.add_subparsers(dest="action", required=True)

    p_detect = subparsers.add_parser("detect", help="Discover Windows environment, engines, and projects")
    p_detect.add_argument("--search-dir", help="Base directory to search for .uproject files")

    p_create = subparsers.add_parser("create", help="Create a new .uproject with Unreal MCP enabled")
    p_create.add_argument("--project", required=True, help="Target .uproject file path")
    p_create.add_argument("--engine", help="Unreal Engine root directory")

    p_prepare = subparsers.add_parser("prepare", help="Prepare .uproject, INI, and Antigravity MCP settings")
    p_prepare.add_argument("--project", required=True, help="Path to .uproject file")
    p_prepare.add_argument("--engine", help="Explicit path to Unreal Engine root")
    p_prepare.add_argument("--port", type=int, default=8000, help="MCP listener port")

    p_launch = subparsers.add_parser("launch", help="Launch UnrealEditor.exe with target project")
    p_launch.add_argument("--project", required=True, help="Path to .uproject file")
    p_launch.add_argument("--engine", help="Explicit path to Unreal Engine root")
    p_launch.add_argument("--port", type=int, default=8000, help="MCP listener port")

    p_connect = subparsers.add_parser("connect", help="Verify and connect to running MCP server")
    p_connect.add_argument("--project", help="Path to target .uproject file for identity verification")
    p_connect.add_argument("--engine", help="Explicit path to Unreal Engine root")
    p_connect.add_argument("--port", type=int, default=8000, help="MCP listener port")
    p_connect.add_argument("--timeout", type=int, default=15, help="Connection timeout in seconds")

    p_doctor = subparsers.add_parser("doctor", help="Run Windows and Antigravity preflight diagnostics")
    p_doctor.add_argument("--project", required=True, help="Path to .uproject file")
    p_doctor.add_argument("--engine", help="Explicit path to Unreal Engine root")
    p_doctor.add_argument("--port", type=int, default=8000, help="MCP listener port")
    p_doctor.add_argument("--full", action="store_true", help="Include full toolset descriptions")

    p_status = subparsers.add_parser("status", help="Query editor and MCP runtime status")
    p_status.add_argument("--project", help="Path to .uproject file")
    p_status.add_argument("--engine", help="Explicit path to Unreal Engine root")
    p_status.add_argument("--port", type=int, default=8000, help="MCP listener port")
    p_status.add_argument("--timeout", type=int, default=10, help="Connection timeout in seconds")

    p_uninstall = subparsers.add_parser("uninstall", help="Safely remove Antigravity MCP registration")
    p_uninstall.add_argument("--project", required=True, help="Path to .uproject file")

    args = parser.parse_args(argv)

    try:
        adapter = get_platform_adapter(force_platform=args.platform)
    except PlatformNotSupportedError as err:
        print(json.dumps({"error": str(err)}, indent=2))
        return 2

    handlers = {
        "detect": cmd_detect,
        "create": cmd_create,
        "prepare": cmd_prepare,
        "launch": cmd_launch,
        "connect": cmd_connect,
        "doctor": cmd_doctor,
        "status": cmd_status,
        "uninstall": cmd_uninstall,
    }

    try:
        result = handlers[args.action](args, adapter)
        print(json.dumps(result, indent=2, default=str))
        if args.action == "doctor" and result.get("checks"):
            return doctor.result_code(result["checks"])
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
        return 1
