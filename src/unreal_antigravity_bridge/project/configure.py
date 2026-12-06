"""Backed-up Unreal project, INI, and Antigravity MCP configuration."""

from __future__ import annotations

import argparse
import ipaddress
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from unreal_antigravity_bridge.antigravity.config import matching_mcp_servers, mcp_config_content
from unreal_antigravity_bridge.mcp.client import validate_endpoint


def read(path: Path) -> str:
    """Read UTF-8 text (stripping BOM if present) or return ``''`` if absent."""
    return path.read_bytes().decode("utf-8-sig") if path.exists() else ""


def backup(path: Path | str) -> Path | None:
    """Create a timestamped backup copy of *path* and return its :class:`Path`."""
    target = Path(path)
    if target.exists():
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        backup_path = target.with_name(target.name + ".backup-" + stamp)
        shutil.copy2(target, backup_path)
        return backup_path
    return None


def is_valid_loopback_host(host: str | None) -> bool:
    """Return True if *host* is strictly an RFC loopback address or ``localhost``."""
    if not host or not isinstance(host, str):
        return False
    clean = host.strip().strip('"').strip("'").lower()
    if clean == "localhost":
        return True
    if clean in ("any", "0.0.0.0", "::", "*", ""):
        return False
    try:
        return ipaddress.ip_address(clean).is_loopback
    except ValueError:
        return False


def parse_listener_override(entry: str) -> dict[str, str]:
    """Parse Unreal sub-object syntax like ``(Port=8000,BindAddress=\"127.0.0.1\")``."""
    content = entry.strip()
    if content.startswith("(") and content.endswith(")"):
        content = content[1:-1]
    tokens = [t.strip() for t in re.split(r',(?=(?:[^"]*"[^"]*")*[^"]*$)', content) if t.strip()]
    params: dict[str, str] = {}
    for token in tokens:
        if "=" in token:
            k, v = token.split("=", 1)
            key = k.strip().casefold()
            if key in params:
                raise ValueError("Duplicate case-insensitive listener parameter: " + key)
            params[key] = v.strip().strip('"').strip("'")
    return params


def guard_listener_overrides(paths: list[Path | str], target_port: int) -> None:
    """Inspect Unreal INI files for ``HTTPServer.Listeners`` and reject non-loopback or conflicting overrides."""
    target_port_int = int(target_port)
    seen_bindings: dict[int, str] = {}

    for raw_path in paths:
        path = Path(raw_path)
        if not path.exists():
            continue
        text = read(path)
        if not text:
            continue

        in_section = False
        for line_num, line in enumerate(text.splitlines(), start=1):
            line_str = line.strip()
            if not line_str or line_str.startswith(";") or line_str.startswith("#"):
                continue
            if line_str.startswith("[") and line_str.endswith("]"):
                section_name = line_str[1:-1].strip()
                in_section = section_name.lower() == "httpserver.listeners"
                continue

            if in_section and "=" in line_str:
                key, val = line_str.split("=", 1)
                key_clean = key.strip().lstrip("+-.~").strip()
                val_clean = val.strip()

                if key_clean.lower() == "defaultbindaddress":
                    bind_val = val_clean.strip('"').strip("'")
                    if not is_valid_loopback_host(bind_val):
                        raise ValueError(
                            f"Unsafe DefaultBindAddress in ListenerOverrides section ({path.name}:{line_num}): {bind_val}"
                        )

                if key_clean.lower() == "listeneroverrides":
                    params = parse_listener_override(val_clean)
                    port_val = params.get("port")
                    if port_val is not None:
                        try:
                            port_int = int(port_val)
                        except ValueError as exc:
                            raise ValueError(
                                f"Malformed Port in ListenerOverrides ({path.name}:{line_num}): {port_val}"
                            ) from exc

                        if port_int == target_port_int:
                            bind_addr = params.get("bindaddress")
                            if bind_addr is None:
                                raise ValueError(
                                    f"ListenerOverrides for port {target_port_int} missing BindAddress ({path.name}:{line_num})"
                                )
                            if not is_valid_loopback_host(bind_addr):
                                raise ValueError(
                                    f"Unsafe public/non-loopback ListenerOverrides on port {target_port_int} ({path.name}:{line_num}): BindAddress={bind_addr}"
                                )
                            norm_addr = bind_addr.lower()
                            if (
                                target_port_int in seen_bindings
                                and seen_bindings[target_port_int] != norm_addr
                            ):
                                raise ValueError(
                                    f"Conflicting ListenerOverrides for port {target_port_int}: {seen_bindings[target_port_int]} vs {norm_addr}"
                                )
                            seen_bindings[target_port_int] = norm_addr


def write_backed_up(path: Path, text: str) -> str | None:
    """Write *text* to *path* with a timestamped backup if bytes changed."""
    payload = text.encode("utf-8")
    if path.exists() and path.read_bytes() == payload:
        return None
    backup_path: Path | None = None
    if path.exists():
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        backup_path = path.with_name(path.name + ".backup-" + stamp)
        shutil.copy2(path, backup_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return str(backup_path) if backup_path else "new file"


def plugin_content(original: str) -> str:
    """Idempotently enable ``ModelContextProtocol`` and ``AllToolsets`` in ``.uproject`` JSON."""
    data = json.loads(original)
    entries = data.setdefault("Plugins", [])
    if not isinstance(entries, list) or any(not isinstance(p, dict) for p in entries):
        raise ValueError("Plugins must be an array of objects")
    changed = False
    for name in ("ModelContextProtocol", "AllToolsets", "ToolsetRegistry"):
        matches = [p for p in entries if p.get("Name") == name]
        if len(matches) > 1:
            raise ValueError("Duplicate plugin declaration: " + name)
        if matches:
            if matches[0].get("Enabled") is not True:
                matches[0]["Enabled"] = True
                changed = True
        elif name != "ToolsetRegistry":
            entries.append({"Name": name, "Enabled": True})
            changed = True
    return json.dumps(data, indent=2) + "\n" if changed else original


def endpoint_key(url: str) -> tuple[str, int, str]:
    """Return a canonical loopback endpoint comparison tuple."""
    parsed = urlsplit(validate_endpoint(url))
    return ("loopback", parsed.port or 80, parsed.path.rstrip("/"))


def matching_servers(document: dict[str, Any], endpoint: str) -> list[str]:
    """Match server entries in an Antigravity ``mcp_config.json`` document."""
    return matching_mcp_servers(document, endpoint)


def antigravity_mcp_content(original: str, endpoint: str) -> str:
    """Update Antigravity ``mcp_config.json`` with ``unreal-mcp`` preserving unrelated servers."""
    return mcp_config_content(original, endpoint)


def guarded_mcp_content(original: str, endpoint: str, project: Path, engine: Path) -> str:
    """Render an explicit selected-project stdio gateway instead of direct native HTTP."""
    validate_endpoint(endpoint)
    gateway = Path(__file__).resolve().parents[3] / "scripts/inspection_gateway.py"
    if not gateway.is_file():
        raise ValueError("Guarded gateway wrapper is missing; use a complete plugin bundle")
    data = json.loads(original) if original.strip() else {}
    if not isinstance(data, dict) or not isinstance(data.get("mcpServers", {}), dict):
        raise ValueError("Expected an MCP configuration object")
    data.setdefault("mcpServers", {})["unreal-mcp"] = {
        "command": "python",
        "args": [
            str(gateway),
            "--project",
            str(project.resolve()),
            "--engine",
            str(engine.resolve()),
            "--endpoint",
            endpoint,
        ],
    }
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def ini_content(original: str, section: str, settings: dict[str, str]) -> str:
    """Idempotently update an INI section while preserving unrelated sections and comments."""
    lines = original.splitlines(keepends=True)
    headers = [i for i, line in enumerate(lines) if line.strip() == "[" + section + "]"]
    if len(headers) > 1:
        raise ValueError("Duplicate INI section: " + section)
    if not headers:
        spacer = "\n" if original and not original.endswith("\n") else ""
        return (
            original + spacer + "\n[" + section + "]\n" + "".join(f"{k}={v}\n" for k, v in settings.items())
        )
    start = headers[0] + 1
    end = next((i for i in range(start, len(lines)) if lines[i].lstrip().startswith("[")), len(lines))
    body = "".join(lines[start:end])
    for key, value in settings.items():
        pattern = re.compile(r"(?m)^" + re.escape(key) + r"\s*=[^\r\n]*")
        if len(pattern.findall(body)) > 1:
            raise ValueError("Duplicate INI key: " + key)
        if pattern.search(body):
            body = pattern.sub(lambda _, k=key, v=value: k + "=" + v, body)
        else:
            body += ("" if not body or body.endswith("\n") else "\n") + key + "=" + value + "\n"
    return "".join(lines[:start]) + body + "".join(lines[end:])


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for previewing or applying backed-up Windows Unreal + Antigravity config."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--engine", type=Path, required=True)
    parser.add_argument("--endpoint", default="http://127.0.0.1:8000/mcp")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Without this flag, only preview planned file changes",
    )
    args = parser.parse_args(argv)

    try:
        from unreal_antigravity_bridge.project.doctor import check_engine

        check_engine(args.engine)
        project = args.project.resolve()
        if not project.is_file() or project.suffix.lower() != ".uproject":
            raise ValueError("Provide an existing .uproject")
        parsed = urlsplit(validate_endpoint(args.endpoint))
        root = project.parent
        cfg = root / ".agents" / "mcp_config.json"
        ini = root / "Config" / "DefaultEditorPerProjectUserSettings.ini"
        engine_ini = root / "Config" / "DefaultEngine.ini"
        guard_listener_overrides(
            list((root / "Config").rglob("*.ini")) + list((root / "Saved/Config").rglob("*.ini")),
            parsed.port or 80,
        )

        changes = {
            project: plugin_content(read(project)),
            cfg: guarded_mcp_content(read(cfg), args.endpoint, project, args.engine),
            ini: ini_content(
                read(ini),
                "/Script/ModelContextProtocolEngine.ModelContextProtocolSettings",
                {
                    "bAutoStartServer": "True",
                    "ServerPortNumber": str(parsed.port or 80),
                    "ServerUrlPath": parsed.path,
                },
            ),
            engine_ini: ini_content(
                read(engine_ini),
                "HTTPServer.Listeners",
                {"DefaultBindAddress": "127.0.0.1"},
            ),
        }
        for path, text in changes.items():
            if read(path) == text:
                print("UNCHANGED", path)
            elif args.apply:
                print("CHANGED", path, "backup:", write_backed_up(path, text))
            else:
                print("WOULD CHANGE", path)
        return 0
    except (OSError, ValueError) as exc:
        print("FAIL:", exc)
        return 1
