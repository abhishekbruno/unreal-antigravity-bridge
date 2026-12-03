# Security Policy & Boundary Specification

## 1. Threat Model & Localhost Trust Boundary

`unreal-antigravity-bridge` connects Google Antigravity (App, IDE, and `agy` CLI) to Epic Games' native `ModelContextProtocol` Unreal Editor plugin on Windows 10 and Windows 11.

**Epic's native Unreal MCP HTTP server has no built-in authentication.** It exposes privileged editor APIs (asset modification, level saving, Blueprint compilation, and optional editor Python scripting). Accordingly:

1. **Loopback-Only Enforcement:**
   - All transport endpoints (`bridge_mcp` / `unreal_antigravity_bridge.mcp.client`) strictly require `http://127.0.0.1:<port>/...`, `http://localhost:<port>/...`, or `http://[::1]:<port>/...`.
   - HTTP redirects (`3xx`), credentials in URLs, query parameters, fragments, wildcard bindings (`0.0.0.0`, `::`, `*`, `any`), and non-loopback listener overrides in `Config/DefaultEngine.ini` or `Config/DefaultEditorPerProjectUserSettings.ini` are **rejected before connection or mutation**.
2. **Two-Factor Project Identity Verification on Windows:**
   - Before executing editor mutations, `WindowsPlatformAdapter` and `UnrealSession` verify:
     1. **OS Port Ownership:** `Get-NetTCPConnection` / `netstat` confirms a single loopback listener on the target port owned by an authentic `UnrealEditor.exe` process under the expected Unreal Engine directory, with a single canonical `.uproject` path on its Win32 command line.
     2. **In-Session Startup Logs:** `LogsToolset.GetLogEntries` confirms the active editor instance matches the target project stem and verified UE 5.8+ build.
   - Fail closed: ambiguous listeners, spoofed executables, relative `.uproject` arguments, or mismatched projects abort immediately.
3. **No Additional AI API Keys & No Credential Collection:**
   - The bridge operates purely over local Antigravity MCP and standard library HTTP/JSON-RPC 2.0. It never requires, reads, transmits, or stores external LLM/AI API keys or user credentials.
4. **Non-Destructive & Unsaved Work Protection:**
   - `EditorStateGuard`, `LevelTransaction`, and `AutoSaveManager` prevent discarding unrelated dirty levels, refuse mutations during active Play-In-Editor (PIE) sessions, create timestamped backups (`*.backup-<timestamp>`) before editing `.uproject` or `.ini` files, and require explicit `/Game/...` task-owned package allowlists.
   - Automated tests and Blueprint DSL generators confine write targets to isolated test roots (`/Game/AntigravityBridgeTests/`, `/Game/ARC02_Tests/`).
5. **Windows System Safety Invariants (ARC 01 Phase 01 & Future Phases):**
   - No unnecessary Administrator / UAC elevation.
   - No termination of critical Windows processes (`System`, `smss.exe`, `csrss.exe`, `wininit.exe`, `services.exe`, `lsass.exe`, `svchost.exe`, `dwm.exe`, `explorer.exe`, `MsMpEng.exe`, `UnrealEditor.exe`, `Antigravity.exe`, etc.).
   - No disabling Windows Defender, Windows Firewall, pagefiles, or system memory protections.
   - Explicit user approval required for any future destructive or system-modifying action, backed by audit logging and rollback plans.
   - In ARC 01 Phase 01, system-changing Windows optimization operations are **architectural boundaries only** and are disabled/unimplemented.

## 2. Secret & Private Data Hygiene

- Never commit `.env` files, API keys, OAuth tokens, `.sqlite` caches, editor logs, or machine-specific local project reports.
- Run secret scanning and `git status` checks before every commit.

## 3. Reporting a Vulnerability

If you discover a security flaw (such as loopback bypass, command injection, path traversal, or process identity spoofing), open a private security report with reproduction steps and avoid exposing live project paths or credentials in public logs.
