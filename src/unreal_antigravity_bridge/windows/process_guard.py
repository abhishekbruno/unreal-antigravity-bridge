"""Windows process inspection, loopback listener verification, and critical process guards."""

from __future__ import annotations

import ipaddress
import json
import subprocess
from typing import Any

from unreal_antigravity_bridge.errors import MCPError, SecurityViolationError

CRITICAL_WINDOWS_PROCESSES: frozenset[str] = frozenset(
    {
        "system",
        "system idle process",
        "registry",
        "smss.exe",
        "csrss.exe",
        "wininit.exe",
        "services.exe",
        "lsass.exe",
        "lsm.exe",
        "svchost.exe",
        "fontdrvhost.exe",
        "dwm.exe",
        "winlogon.exe",
        "explorer.exe",
        "spoolsv.exe",
        "taskmgr.exe",
        "msmpeng.exe",
        "nissrv.exe",
        "mpdefendercoreservice.exe",
        "securityhealthservice.exe",
        "securityhealthsystray.exe",
        "antigravity.exe",
        "agy.exe",
        "unrealeditor.exe",
    }
)


def is_critical_windows_process(process_name: str) -> bool:
    """Return True if *process_name* belongs to the protected Windows/editor process set."""
    normalized = process_name.strip().rsplit("\\", 1)[-1].rsplit("/", 1)[-1].lower()
    return normalized in CRITICAL_WINDOWS_PROCESSES


def inspect_windows_port_listeners(port: int, *, timeout: int = 20) -> list[dict[str, Any]]:
    """Query Windows TCP listeners on *port* with Win32_Process details via PowerShell CIM.

    Refuses any non-loopback listener on *port* with :class:`SecurityViolationError`.
    """
    if not 1 <= int(port) <= 65535:
        raise ValueError(f"Invalid TCP port: {port}")

    command = (
        f"$connections = @(Get-NetTCPConnection -LocalPort {int(port)} -State Listen "
        "-ErrorAction SilentlyContinue); "
        "$rows = @($connections | ForEach-Object { "
        '$process = Get-CimInstance Win32_Process -Filter ("ProcessId=" + $_.OwningProcess); '
        "[pscustomobject]@{LocalAddress=$_.LocalAddress;ProcessId=$_.OwningProcess;"
        "ExecutablePath=$process.ExecutablePath;CommandLine=$process.CommandLine} "
        "}); "
        "ConvertTo-Json -InputObject $rows -Compress"
    )
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=True,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise MCPError(f"Failed to query Windows TCP listener on port {port}: {exc}") from exc

    raw = (result.stdout or "").strip()
    if not raw or raw == "null":
        raise MCPError("No local listener; open Unreal Editor and start MCP")

    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise MCPError(f"Malformed PowerShell listener output: {exc}") from exc

    rows: list[dict[str, Any]]
    if isinstance(parsed, dict):
        rows = [parsed]
    elif isinstance(parsed, list):
        rows = [item for item in parsed if isinstance(item, dict)]
    else:
        rows = []

    if not rows:
        raise MCPError("No local listener; open Unreal Editor and start MCP")

    for row in rows:
        addr = str(row.get("LocalAddress") or "").strip()
        try:
            is_loopback = ipaddress.ip_address(addr).is_loopback
        except ValueError:
            is_loopback = False
        if not is_loopback:
            raise SecurityViolationError(
                "MCP port has a non-loopback listener; refusing all editor operations"
            )

    if len({row.get("ProcessId") for row in rows}) != 1:
        raise MCPError("Multiple processes own this MCP port; project identity is ambiguous")

    return rows
