"""Install Antigravity plugin, skills, hooks, rules, and MCP config for a Windows Unreal project."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from unreal_antigravity_bridge.project.configure import backup, guard_listener_overrides, ini_content

PLUGIN_NAME = "unreal-antigravity-bridge"
BUNDLE_FILES = ("plugin.json", "mcp_config.json", "hooks.json", "LICENSE", "THIRD_PARTY_NOTICES.md")
BUNDLE_DIRS = ("assets", "rules", "skills", "unreal")
SKILL_NAMES = ("unreal-mcp", "unreal-game", "unreal-playtest", "create-toolset", "unreal-skill")
START_MARKER = "<!-- unreal-antigravity-start -->"
END_MARKER = "<!-- unreal-antigravity-end -->"


def resolve_bundle_root() -> Path:
    """Locate the repository/plugin root containing ``plugin.json`` and ``skills/``."""
    package_root = Path(__file__).resolve().parents[3]
    if (package_root / "plugin.json").is_file() and (package_root / "skills").is_dir():
        return package_root
    cwd_root = Path.cwd()
    if (cwd_root / "plugin.json").is_file() and (cwd_root / "skills").is_dir():
        return cwd_root
    return package_root


def write_text_if_changed(path: Path, content: str) -> bool:
    """Write UTF-8 text to *path* only if its content differs."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text(encoding="utf-8") == content:
        return False
    path.write_text(content, encoding="utf-8")
    return True


def enable_project_plugins(uproject: Path) -> bool:
    """Enable ``ModelContextProtocol`` and ``AllToolsets`` in *uproject* with a timestamped backup."""
    with uproject.open(encoding="utf-8-sig") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("Project .uproject must contain a JSON object")
    plugins = data.setdefault("Plugins", [])
    if not isinstance(plugins, list):
        raise ValueError("Expected a Plugins JSON array in .uproject")

    changed = False
    for name in ("ModelContextProtocol", "AllToolsets"):
        existing = next((p for p in plugins if isinstance(p, dict) and p.get("Name") == name), None)
        if existing is None:
            plugins.append({"Name": name, "Enabled": True})
            changed = True
        elif existing.get("Enabled") is not True:
            existing["Enabled"] = True
            changed = True

    if changed:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        backup_path = uproject.with_name(uproject.name + f".backup-{stamp}")
        shutil.copy2(uproject, backup_path)
        uproject.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"  Enabled Unreal MCP and AllToolsets; backup: {backup_path}")
    return changed


def enable_autostart(project_dir: Path, port: int) -> None:
    """Configure Windows Editor per-project user settings to auto-start Unreal MCP on *port*."""
    ini = project_dir / "Saved" / "Config" / "WindowsEditor" / "EditorPerProjectUserSettings.ini"
    header = "/Script/ModelContextProtocolEngine.ModelContextProtocolSettings"
    existing = ini.read_text(encoding="utf-8-sig") if ini.exists() else ""
    updated = ini_content(
        existing,
        header,
        {
            "bAutoStartServer": "True",
            "ServerPortNumber": str(port),
            "ServerUrlPath": "/mcp",
        },
    )
    if existing != updated:
        backup(ini)
        write_text_if_changed(ini, updated)


def guard_installation(project_dir: Path, port: int, bundle: Path) -> None:
    """Validate listener policy and the source gateway before changing project files."""
    config = json.loads((bundle / "mcp_config.json").read_text(encoding="utf-8"))
    server = config["mcpServers"]["unreal-mcp"]
    if (
        not isinstance(server, dict)
        or server.get("command") != "python"
        or "serverUrl" in server
        or not isinstance(server.get("args"), list)
        or server["args"][:1] != ["${PLUGIN_ROOT}/scripts/inspection_gateway.py"]
        or not (bundle / "scripts/inspection_gateway.py").is_file()
    ):
        raise ValueError("Installation requires the guarded stdio gateway")
    paths = list((project_dir / "Config").rglob("*.ini"))
    paths.extend((project_dir / "Saved/Config").rglob("*.ini"))
    guard_listener_overrides(paths, port)


def configure_loopback(project_dir: Path) -> None:
    """Set the project listener default explicitly, retaining a configuration backup."""
    path = project_dir / "Config/DefaultEngine.ini"
    existing = path.read_text(encoding="utf-8-sig") if path.exists() else ""
    updated = ini_content(existing, "HTTPServer.Listeners", {"DefaultBindAddress": "127.0.0.1"})
    if updated != existing:
        backup(path)
        write_text_if_changed(path, updated)


def install_plugin_files(project_dir: Path, port: int, bundle: Path | None = None) -> Path:
    """Stage the native Antigravity plugin bundle into ``<project_dir>/.agents/plugins/``."""
    src_bundle = bundle or resolve_bundle_root()
    dst = project_dir / ".agents" / "plugins" / PLUGIN_NAME
    dst.mkdir(parents=True, exist_ok=True)

    for name in BUNDLE_FILES:
        src_file = src_bundle / name
        if not src_file.is_file():
            continue
        payload = src_file.read_text(encoding="utf-8")
        if name == "mcp_config.json":
            data = json.loads(payload)
            server = data["mcpServers"]["unreal-mcp"]
            if "command" not in server:
                server["serverUrl"] = f"http://127.0.0.1:{port}/mcp"
            payload = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
        write_text_if_changed(dst / name, payload)

    for folder in BUNDLE_DIRS:
        src_dir = src_bundle / folder
        if src_dir.is_dir():
            shutil.copytree(
                src_dir,
                dst / folder,
                dirs_exist_ok=True,
                ignore=shutil.ignore_patterns("Binaries", "Intermediate", "__pycache__", "*.pyc"),
            )

    for script_name in ("antigravity_hook.py", "inspection_gateway.py", "build_world_state.ps1"):
        script = src_bundle / "scripts" / script_name
        if script.is_file():
            write_text_if_changed(dst / "scripts" / script_name, script.read_text(encoding="utf-8"))

    for document in ("WORLD_STATE_RECOVERY.md", "BUILD_PREREQUISITES.md", "DISTRIBUTION.md"):
        source = src_bundle / "docs" / "integration" / document
        if source.is_file():
            write_text_if_changed(dst / "docs" / "integration" / document, source.read_text(encoding="utf-8"))

    # Also copy src/ package if present so standalone staged hook/CLI execution resolves cleanly
    src_pkg = src_bundle / "src" / "unreal_antigravity_bridge"
    if src_pkg.is_dir():
        shutil.copytree(
            src_pkg,
            dst / "src" / "unreal_antigravity_bridge",
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )

    return dst


def merge_antigravity_mcp(project_dir: Path, port: int) -> None:
    """Merge ``unreal-mcp`` into ``<project_dir>/.agents/mcp_config.json`` without clobbering siblings."""
    cfg_path = project_dir / ".agents" / "mcp_config.json"
    existing = cfg_path.read_text(encoding="utf-8-sig") if cfg_path.exists() else ""
    staged = project_dir / ".agents" / "plugins" / PLUGIN_NAME
    staged_config = staged / "mcp_config.json"
    if staged_config.is_file():
        server = json.loads(staged_config.read_text(encoding="utf-8"))["mcpServers"]["unreal-mcp"]
        if "command" in server:
            data = json.loads(existing) if existing.strip() else {}
            servers = data.setdefault("mcpServers", {})
            if not isinstance(servers, dict):
                raise ValueError("mcpServers must be an object")
            current = servers.get("unreal-mcp")
            if (
                isinstance(current, dict)
                and isinstance(current.get("command"), str)
                and current["command"].strip()
            ):
                # Preserve existing configured command gateways (variables, disabled state, args, formatting) byte-for-byte.
                return
            # Workspace registrations cannot expand PLUGIN_ROOT. Keep them off
            # until the operator supplies the intended project and engine.
            server["args"] = [
                arg.replace("${PLUGIN_ROOT}", str(staged.resolve())) for arg in server.get("args", [])
            ]
            server["disabled"] = True
            servers["unreal-mcp"] = server
            updated = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
            if existing.strip() and existing != updated:
                stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
                shutil.copy2(cfg_path, cfg_path.with_name(cfg_path.name + f".backup-{stamp}"))
            write_text_if_changed(cfg_path, updated)
            return
    raise ValueError("A staged stdio gateway is required; direct HTTP registration is disabled")


def merge_agent_guidance(project_dir: Path, bundle: Path | None = None) -> None:
    """Append bounded Antigravity Unreal guidance into ``<project_dir>/AGENTS.md``."""
    src_bundle = bundle or resolve_bundle_root()
    agents = project_dir / "AGENTS.md"
    content = agents.read_text(encoding="utf-8-sig") if agents.exists() else ""
    if START_MARKER in content:
        return
    rules_file = src_bundle / "rules" / "AGENTS.md"
    guidance = (
        rules_file.read_text(encoding="utf-8")
        if rules_file.is_file()
        else (
            "# Unreal Editor automation conventions for Antigravity\n\n"
            "Use the `unreal-mcp` skill and loopback `unreal-mcp` tools to inspect and modify "
            "the running Windows Unreal Editor. Never claim an asset or level was edited unless "
            "live MCP tools succeeded.\n"
        )
    )
    suffix = f"\n{START_MARKER}\n{guidance.strip()}\n{END_MARKER}\n"
    prefix = (content.rstrip() + "\n") if content.strip() else ""
    write_text_if_changed(agents, prefix + suffix.lstrip("\n") if not prefix else prefix + suffix)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for installing Unreal Antigravity Bridge into a project."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, help="Path to target .uproject file")
    parser.add_argument("--port", type=int, default=8000, help="Unreal MCP listening port (default 8000)")
    parser.add_argument(
        "--no-autostart",
        action="store_true",
        help="Do not alter WindowsEditor Unreal MCP auto-start INI settings",
    )
    args = parser.parse_args(argv)
    if not 1024 <= args.port <= 65535:
        parser.error("--port must be between 1024 and 65535")
    uproject = Path(args.project).expanduser().resolve()
    if not uproject.is_file() or uproject.suffix.lower() != ".uproject":
        parser.error("--project must point to an existing .uproject file")

    bundle = resolve_bundle_root()
    if not (bundle / "plugin.json").exists():
        parser.error("Run this installer from an Unreal Antigravity Bridge checkout or plugin bundle")

    project_dir = uproject.parent
    print(f"Installing Antigravity <-> Unreal integration for: {uproject}")
    try:
        guard_installation(project_dir, args.port, bundle)
        install_plugin_files(project_dir, args.port, bundle=bundle)
        merge_antigravity_mcp(project_dir, args.port)
        merge_agent_guidance(project_dir, bundle=bundle)
        configure_loopback(project_dir)
        if not args.no_autostart:
            enable_autostart(project_dir, args.port)
        enable_project_plugins(uproject)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print("Installed Antigravity plugin bundle (.agents/plugins/unreal-antigravity-bridge),")
    print("workspace MCP config (.agents/mcp_config.json), and AGENTS.md guidance.")
    print("Run `python scripts/doctor.py --project <path.uproject> --engine <UE_root>` after launch.")
    print(f"SECURITY: keep port {args.port} bound to 127.0.0.1; commit/back up before bulk edits.")
    return 0


_SYNC_EXCLUDED = {"__pycache__", "Binaries", "Intermediate", "Saved", ".git", ".venv"}


def _collect_plugin_tree_hashes(root: Path, *, include_src: bool = True) -> dict[str, str]:
    """Collect normalized SHA-256 checksums across plugin bundle artifacts under *root*."""
    hashes: dict[str, str] = {}
    if not root.is_dir():
        return hashes
    for fname in (
        *BUNDLE_FILES,
        "scripts/antigravity_hook.py",
        "scripts/inspection_gateway.py",
        "scripts/build_world_state.ps1",
    ):
        p = root / fname
        if p.is_file():
            hashes[fname] = hashlib.sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    dirs = list(BUNDLE_DIRS) + (["src/unreal_antigravity_bridge"] if include_src else [])
    for folder in dirs:
        base = root / folder
        if not base.is_dir():
            continue
        for item in sorted(base.rglob("*")):
            rel = item.relative_to(root)
            if any(part in _SYNC_EXCLUDED for part in rel.parts) or item.suffix == ".pyc":
                continue
            if item.is_file():
                hashes[rel.as_posix()] = hashlib.sha256(item.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
    return hashes


def detect_plugin_file_locks(
    target_dir: Path,
    *,
    process_rows: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Detect active Windows processes referencing *target_dir* or plugin gateway scripts."""
    norm_target = str(target_dir.resolve()).lower().replace("/", "\\")
    rows = process_rows
    if rows is None:
        cmd = (
            "$rows = @(Get-CimInstance Win32_Process | ForEach-Object { "
            "[pscustomobject]@{ProcessId=$_.ProcessId;Name=$_.Name;ExecutablePath=$_.ExecutablePath;CommandLine=$_.CommandLine} "
            "}); ConvertTo-Json -InputObject $rows -Compress"
        )
        try:
            proc = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd],
                capture_output=True,
                text=True,
                timeout=15,
                check=True,
            )
            parsed = json.loads((proc.stdout or "").strip() or "[]")
            rows = [parsed] if isinstance(parsed, dict) else (parsed if isinstance(parsed, list) else [])
        except (OSError, subprocess.SubprocessError, ValueError):
            rows = []

    locks: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        cmdline = str(row.get("CommandLine") or "")
        exe = str(row.get("ExecutablePath") or "")
        norm_cmd = cmdline.lower().replace("/", "\\")
        norm_exe = exe.lower().replace("/", "\\")
        # Ignore this inspection subshell itself if spawned just to list processes.
        if "Get-CimInstance Win32_Process" in cmdline:
            continue
        if (
            norm_target in norm_cmd
            or norm_target in norm_exe
            or ("inspection_gateway.py" in norm_cmd and PLUGIN_NAME in norm_cmd)
        ):
            locks.append(
                {
                    "pid": row.get("ProcessId"),
                    "name": row.get("Name"),
                    "executable": exe,
                    "command_line": cmdline,
                }
            )
    return locks


def verify_plugin_parity(source_root: Path, installed_root: Path) -> dict[str, Any]:
    """Compare SHA-256 digests of distributable plugin files between *source_root* and *installed_root*."""
    src_hashes = _collect_plugin_tree_hashes(source_root)
    dst_hashes = _collect_plugin_tree_hashes(installed_root)
    missing = sorted(k for k in src_hashes if k not in dst_hashes)
    extra = sorted(k for k in dst_hashes if k not in src_hashes)
    mismatched = sorted(k for k in src_hashes if k in dst_hashes and src_hashes[k] != dst_hashes[k])
    matching = len(src_hashes) - len(missing) - len(mismatched)
    return {
        "in_sync": not missing and not mismatched and not extra,
        "total_source_files": len(src_hashes),
        "matching_files": matching,
        "missing_in_installed": missing,
        "mismatched": mismatched,
        "extra_in_installed": extra,
    }


def safe_update_plugin(
    source_root: Path,
    installed_root: Path,
    *,
    process_rows: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Preflight Windows file locks before updating *installed_root* and verify post-copy parity."""
    locks = detect_plugin_file_locks(installed_root, process_rows=process_rows)
    if locks:
        return {
            "status": "blocked_by_lock",
            "installed_root": str(installed_root),
            "locking_processes": locks,
            "remediation": [
                "Close or disconnect active inspection_gateway.py / Antigravity MCP sessions holding plugin files.",
                "Re-run plugin update or `agy plugin install <bundle>` once locks are released.",
            ],
        }

    src_hashes = _collect_plugin_tree_hashes(source_root)
    installed_root.mkdir(parents=True, exist_ok=True)
    updated_count = 0
    for rel_posix in sorted(src_hashes):
        src_file = source_root / rel_posix
        dst_file = installed_root / rel_posix
        dst_file.parent.mkdir(parents=True, exist_ok=True)
        if (
            not dst_file.exists()
            or hashlib.sha256(dst_file.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            != src_hashes[rel_posix]
        ):
            shutil.copy2(src_file, dst_file)
            updated_count += 1
    parity = verify_plugin_parity(source_root, installed_root)
    return {
        "status": "updated" if parity["in_sync"] else "incomplete",
        "updated_files": updated_count,
        "parity": parity,
    }
