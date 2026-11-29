# Roadmap — Unreal Antigravity Bridge

## ARC 01 — Phase 01: Foundation & Source Migration (Current Phase)

- [x] **Source Audit (`SOURCE_AUDIT.md`):** SHA-256 archive & file duplicate check, baseline test execution, license inventory, platform/agent coupling audit.
- [x] **Repository Initialization:** Clean Git repo (`unreal-antigravity-bridge`), governance docs, preserved third-party notices, PEP 621 `pyproject.toml`.
- [x] **Windows-Exclusive Migration:** Remove macOS/Linux adapters, scripts, CI jobs, and docs; harden `WindowsPlatformAdapter` (Epic manifests, `LauncherInstalled.dat`, HKCU registry, loopback-verified port ownership + CIM identity).
- [x] **Unreal Functionality Preservation:** Preserve MCP client/session, engine discovery, project creation, lifecycle CLI, project intelligence SQLite/FTS5 index, Tarjan dependency graph, Blueprint AST/spec/codegen/verify/mutation, auto-save, level transactions, gameplay automation, and PIE testing.
- [x] **Antigravity Integration Preparation:** Native `plugin.json`, `mcp_config.json`, `hooks.json` (Windows Python `SessionStart`), `rules/AGENTS.md`, `rules/unreal-windows-safety.md`, and modular `skills/`.
- [x] **Windows Optimization Boundaries:** Typed module contracts & safety policy boundaries for `windows-optimizer`, `windows-memory`, `windows-storage`, `windows-network`, and `windows-performance` (no system-changing execution in Phase 01).
- [x] **CI & Verification:** Windows-only GitHub Actions (`windows-latest`), Ruff lint & format, pytest regression suite, secret/compatibility checks.

---

## ARC 01 — Phase 02: Live Antigravity & Unreal Verification + Read-Only Telemetry

- [ ] **Live Antigravity Plugin Verification:** Verify `mcp_config.json`, `hooks.json`, and plugin loading inside a live Antigravity runtime on Windows 10/11.
- [ ] **Live Unreal Editor 5.8 / 5.9 Acceptance:** Execute live `doctor`, `live_test`, `inspect_project`, and `playtest` end-to-end against a physical UE 5.8+ installation on Windows.
- [ ] **Multi-Instance Port Routing:** Safe loopback port allocation and discovery across concurrent Unreal Editor instances.
- [ ] **Read-Only Windows Resource Preflight:** Implement non-destructive telemetry collection (read-only `Win32_OperatingSystem` memory/commit headroom, `nvidia-smi` GPU telemetry, disk space inspection, `netsh wlan` diagnostics) under `optimization/`.

---

## ARC 02 — Windows Optimization Skills & Advanced Unreal Workflows

- [ ] **Executable Windows Optimization Skills:** Implement approval-gated, audit-logged, reversible operations for `windows-memory`, `windows-storage`, `windows-network`, `windows-performance`, and `windows-optimizer`.
- [ ] **UE 5.9 Toolset & ACP Alignment:** Support `describe_toolsets` / `describe_tools` meta-tool variants alongside `describe_toolset`.
- [ ] **Expanded Blueprint & Gameplay DSL:** Additional validated Blueprint node/pin types and five-star gameplay acceptance automation.
