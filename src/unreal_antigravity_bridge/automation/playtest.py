"""Windows Play-In-Editor (PIE) session runner and runtime log telemetry monitor."""

from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path
from typing import Any

from unreal_antigravity_bridge.errors import MCPError
from unreal_antigravity_bridge.mcp.client import Client, content
from unreal_antigravity_bridge.mcp.session import UnrealSession


class PIEState:
    """Explicit Play-In-Editor lifecycle states."""

    NOT_STARTED = "NOT_STARTED"
    START_REQUESTED = "START_REQUESTED"
    RUNNING = "RUNNING"
    STOP_REQUESTED = "STOP_REQUESTED"
    STOPPED = "STOPPED"
    FAILED = "FAILED"
    INDETERMINATE = "INDETERMINATE"


def find_project_log(project_path: Path | str) -> Path | None:
    """Locate the Windows Unreal project runtime log file under ``Saved/Logs``."""
    proj = Path(project_path).resolve()
    stem = proj.stem
    candidate = proj.parent / "Saved" / "Logs" / f"{stem}.log"
    if candidate.is_file():
        return candidate

    saved_logs = proj.parent / "Saved" / "Logs"
    if saved_logs.is_dir():
        logs = sorted(saved_logs.glob("*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
        if logs:
            return logs[0]

    return None


def inspect_log_telemetry(log_file: Path | None, start_offset: int = 0) -> dict[str, Any]:
    """Analyze log lines from *start_offset* for errors, warnings, and gameplay signals."""
    if not log_file or not log_file.is_file():
        return {"error": "Log file not found", "entries": []}

    entries: list[str] = []
    errors: list[str] = []
    warnings: list[str] = []
    gameplay_events: list[str] = []

    try:
        with log_file.open("r", encoding="utf-8", errors="replace") as handle:
            if start_offset > 0:
                handle.seek(start_offset)
            lines = handle.readlines()

        for line in lines:
            line_str = line.strip()
            if not line_str:
                continue
            entries.append(line_str)
            if (
                "Error:" in line_str
                or "Assertion failed" in line_str
                or "Blueprint Runtime Error" in line_str
            ):
                errors.append(line_str)
            elif "Warning:" in line_str:
                warnings.append(line_str)
            if "LogBlueprintUserMessages" in line_str or re.search(
                r"\bUAB_[A-Z0-9_]+\b|\b(star|stars|pickup|pickups|score|gate|checkpoint|win|gameover|collectible|collected|door|health|depleted|restarted)\b",
                line_str,
                re.IGNORECASE,
            ):
                gameplay_events.append(line_str)
    except OSError as exc:
        return {"error": f"Failed reading log: {exc}", "entries": []}

    return {
        "log_path": str(log_file),
        "total_lines": len(entries),
        "errors": errors,
        "warnings": warnings,
        "gameplay_events": gameplay_events,
    }


def query_pie_status(client: Client) -> bool | None:
    """Query live PIE state using ``EditorToolset.EditorAppToolset.IsPIERunning``."""
    try:
        res = client.call(
            "call_tool",
            {
                "toolset_name": "EditorToolset.EditorAppToolset",
                "tool_name": "IsPIERunning",
                "arguments": {},
            },
        )
        if isinstance(res, dict) and not res.get("isError"):
            cnt = content(res)
            if isinstance(cnt, dict) and "returnValue" in cnt:
                return cnt["returnValue"] if type(cnt["returnValue"]) is bool else None
            if isinstance(cnt, bool):
                return cnt
    except (MCPError, OSError, ValueError):
        pass
    return None


def run_playtest(
    project_path: Path | str,
    endpoint: str = "http://127.0.0.1:8000/mcp",
    duration: int = 5,
    timeout: int = 45,
    simulate: bool = False,
    required_gameplay_signals: int = 0,
    engine: Path | str | None = None,
) -> dict[str, Any]:
    """Execute a bounded Play-In-Editor session with explicit verification dimensions."""
    proj = Path(project_path).resolve()
    if engine is None:
        raise MCPError("An explicit engine root is required before PIE execution")
    identity_session = UnrealSession(endpoint, timeout=timeout, auto_save=False)
    identity_session.connect()
    identity_session.verify_identity(proj, Path(engine).resolve())
    log_file = find_project_log(proj)
    initial_offset = log_file.stat().st_size if (log_file and log_file.is_file()) else 0

    client = identity_session.client
    tools = {t["name"]: t for t in identity_session.top_tools}
    if query_pie_status(client) is not False:
        raise MCPError("PIE is already active or its state is unknown; no session was started")

    pie_state = PIEState.NOT_STARTED
    tool_invocation_successful = False
    pie_startup_verified = False
    stop_successful = False
    stop_failure_reason: str | None = None
    startup_failure_reason: str | None = None
    start_dispatched = False

    start_time = time.monotonic()

    if "call_tool" in tools:
        pie_state = PIEState.START_REQUESTED
        try:
            identity_session.verify_identity(proj, Path(engine).resolve())
            start_dispatched = True
            start_res = client.call(
                "call_tool",
                {
                    "toolset_name": "EditorToolset.EditorAppToolset",
                    "tool_name": "StartPIE",
                    "arguments": {
                        "options": {
                            "bSimulate": simulate,
                            "playMode": "PlayMode_InViewPort",
                            "warmupSeconds": 0.5,
                        }
                    },
                },
            )
            if isinstance(start_res, dict) and start_res.get("isError"):
                err_text = "Unknown error entering PIE"
                if isinstance(start_res.get("content"), list) and start_res["content"]:
                    err_text = start_res["content"][0].get("text", err_text)
                startup_failure_reason = f"StartPIE error: {err_text}"
                pie_state = PIEState.FAILED
            else:
                tool_invocation_successful = True
                running_status = query_pie_status(client)
                if running_status is False:
                    pie_state = PIEState.FAILED
                    startup_failure_reason = "Editor reported PIE not active after StartPIE completion"
                elif running_status is True:
                    pie_state = PIEState.RUNNING
                    pie_startup_verified = True
                else:
                    pie_state = PIEState.INDETERMINATE
                    startup_failure_reason = "PIE startup state is unknown"
        except (MCPError, OSError, ValueError) as exc:
            # An uncertain StartPIE may already have executed; never retry it.
            startup_failure_reason = f"PIE start outcome uncertain: {exc}"
            pie_state = PIEState.INDETERMINATE if start_dispatched else PIEState.FAILED
    else:
        startup_failure_reason = "Required call_tool not found in advertised MCP tools"
        pie_state = PIEState.FAILED

    try:
        if pie_state == PIEState.RUNNING:
            time.sleep(min(max(duration, 0), 30))
    finally:
        if pie_state in (PIEState.RUNNING, PIEState.START_REQUESTED, PIEState.INDETERMINATE):
            pie_state = PIEState.STOP_REQUESTED
            try:
                identity_session.verify_identity(proj, Path(engine).resolve())
                stop_res = client.call(
                    "call_tool",
                    {
                        "toolset_name": "EditorToolset.EditorAppToolset",
                        "tool_name": "StopPIE",
                        "arguments": {},
                    },
                )
                if isinstance(stop_res, dict) and stop_res.get("isError"):
                    stop_failure_reason = "StopPIE tool returned isError"
                    pie_state = PIEState.INDETERMINATE
                else:
                    final_status = query_pie_status(client)
                    if final_status is False:
                        pie_state = PIEState.STOPPED
                        stop_successful = True
                    else:
                        pie_state = PIEState.INDETERMINATE
                        stop_failure_reason = "PIE did not report a definite stopped state after StopPIE"
            except (MCPError, OSError, ValueError) as exc:
                stop_failure_reason = f"Failed to verify stopped PIE state: {exc}"
                pie_state = PIEState.INDETERMINATE

    elapsed = round(time.monotonic() - start_time, 2)
    telemetry = inspect_log_telemetry(log_file, initial_offset)

    runtime_log_available = bool(
        log_file and log_file.is_file() and telemetry.get("total_lines", 0) > 0 and "error" not in telemetry
    )
    no_runtime_errors = bool(runtime_log_available and len(telemetry.get("errors", [])) == 0)

    signals_count = len(telemetry.get("gameplay_events", []))
    if required_gameplay_signals > 0:
        gameplay_acceptance_passed = bool(signals_count >= required_gameplay_signals)
    else:
        gameplay_acceptance_passed = bool(signals_count > 0)

    clean_run = bool(
        pie_startup_verified
        and (pie_state == PIEState.STOPPED)
        and runtime_log_available
        and no_runtime_errors
    )
    gameplay_verified = bool(clean_run and gameplay_acceptance_passed)
    evidence_status = (
        "VERIFIED"
        if runtime_log_available
        else "UNAVAILABLE: No runtime log file or telemetry entries captured during session"
    )
    status = "completed" if (pie_startup_verified and pie_state == PIEState.STOPPED) else "failed"

    return {
        "status": status,
        "pie_state": pie_state,
        "project": str(proj),
        "duration_seconds": elapsed,
        "verification": {
            "successful_tool_invocation": tool_invocation_successful,
            "successful_pie_startup": pie_startup_verified,
            "runtime_log_available": runtime_log_available,
            "no_runtime_errors_detected": no_runtime_errors,
            "gameplay_acceptance_passed": gameplay_acceptance_passed,
            "stop_successful": stop_successful,
            "stop_failure_reason": stop_failure_reason,
            "startup_failure_reason": startup_failure_reason,
        },
        "evaluation": {
            "clean_run": clean_run,
            "gameplay_verified": gameplay_verified,
            "evidence_status": evidence_status,
            "errors_detected": len(telemetry.get("errors", [])),
            "warnings_detected": len(telemetry.get("warnings", [])),
            "gameplay_signals_found": signals_count,
        },
        "log_telemetry": telemetry,
    }


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for Windows Play-In-Editor test execution and log inspection."""
    parser = argparse.ArgumentParser(description="Windows Unreal Engine Play-In-Editor (PIE) test runner")
    parser.add_argument("action", choices=["run", "inspect_logs"], help="Playtest action to execute")
    parser.add_argument("--project", required=True, type=Path, help="Path to .uproject file")
    parser.add_argument("--endpoint", default="http://127.0.0.1:8000/mcp", help="MCP server endpoint")
    parser.add_argument("--engine", type=Path, help="Selected Unreal engine root; required for run")
    parser.add_argument("--duration", type=int, default=5, help="Playtest duration in seconds")
    parser.add_argument(
        "--simulate",
        action="store_true",
        help="Start in Simulate mode rather than player possession",
    )
    parser.add_argument("--require-signals", type=int, default=0, help="Required number of gameplay events")
    args = parser.parse_args(argv)

    if args.action == "inspect_logs":
        log_file = find_project_log(args.project)
        res = inspect_log_telemetry(log_file)
    else:
        if args.engine is None:
            parser.error("--engine is required for run")
        res = run_playtest(
            args.project,
            args.endpoint,
            engine=args.engine,
            duration=args.duration,
            simulate=args.simulate,
            required_gameplay_signals=args.require_signals,
        )

    print(json.dumps(res, indent=2))
    return 0 if res.get("status") == "completed" else 1
