# Roadmap — Unreal Antigravity Bridge

## ARC 01 — Foundation, Stabilization & Branch Consolidation

- [x] **Source Audit (`SOURCE_AUDIT.md`):** SHA-256 archive & file duplicate check, baseline test execution, license inventory, platform/agent coupling audit.
- [x] **Repository Initialization & Governance:** Clean PEP 621 `pyproject.toml`, governance docs, `CHANGELOG.md`, and preserved third-party notices (`MIT` + `Apache-2.0`).
- [x] **Windows-Exclusive Migration:** Removed macOS/Linux adapters, scripts, CI runners, and docs; hardened `WindowsPlatformAdapter` (Epic manifests, `LauncherInstalled.dat`, HKCU registry, `~/.gemini/bin/agy.exe` discovery, loopback-verified port ownership + Win32 CIM identity).
- [x] **Unreal Functionality Preservation:** Preserved MCP client/session (with UE `5.8` & `5.9` toolset discovery variants), `.uproject` creation, lifecycle CLI, project intelligence SQLite/FTS5 index, Tarjan dependency graph, Blueprint AST/spec/codegen/verify/mutation, auto-save, level transactions, gameplay automation, and PIE testing.
- [x] **Fail-Closed Antigravity Integration & Zero-Cost Policy:** Native `plugin.json`, guarded stdio `InspectionGateway` (`mcp_config.json`), Windows Python `hooks.json` (`SessionStart` + `PreToolUse`), `rules/AGENTS.md`, `rules/unreal-windows-safety.md`, `rules/zero-cost.md`, and 5 modular `skills/`.
- [x] **Windows Optimization Boundaries (Non-Mutating):** Typed contracts & policy guards for `windows-optimizer`, `windows-memory`, `windows-storage`, `windows-network`, and `windows-performance` (no system-changing execution).
- [x] **Branch Consolidation (`integration/unified-main`) & Offline CI Verification:** Preserved legacy `origin/main` (`a601d85`) history cleanly via `-s ours` merge while keeping the consolidated Windows-exclusive tree; verified `246` offline regression tests, Ruff lint/format, `pip check`, strict bundle checks, and `[self-hosted, Windows]` manual CI workflow.

---

## ARC 01 — Next Execution Gate: Live Antigravity & Unreal Host Acceptance

*(PARTIAL: historical UE 5.8.4 evidence recovered; current merged-branch certification and native Antigravity activation remain open. No tests are being run under the 2026-12-05 instruction. See [runtime checkpoint](docs/integration/RUNTIME_CHECKPOINT.md).)*

- [ ] **Live Antigravity Plugin Verification:** Verify `plugin.json`, `mcp_config.json`, `hooks.json`, and `InspectionGateway` activation inside a live Antigravity runtime on Windows 10/11 (`@pytest.mark.live_antigravity`).
- [ ] **Live Unreal Editor 5.8 / 5.9 Acceptance:** Execute live `doctor`, `InspectionGateway` read-only roundtrip, scene/asset inspection, and disposable PIE tests against a physical UE 5.8+ project (`@pytest.mark.live_unreal`).
- [x] **Main Integration:** PR #1 merged as `da9b9f8`; `arc/01-runtime-certification` continues from that merge. The merge does not close the live acceptance gate.

---

## ARC 02 — Read-Only Telemetry, Controlled Activation & Windows Optimization Skills

- [ ] **Read-Only Windows Resource Preflight:** Implement non-destructive telemetry (`Win32_OperatingSystem` memory/commit headroom, `nvidia-smi` GPU telemetry, NTFS free space, `netsh wlan` diagnostics) under `optimization/`.
- [ ] **Multi-Instance Port Routing & Guarded Mutation Review:** Safe loopback port allocation across concurrent editors and explicit maintainer signoff on any guarded write surface.
- [ ] **Executable Windows Optimization Skills:** Approval-gated, audit-logged, reversible operations for `windows-memory`, `windows-storage`, `windows-network`, `windows-performance`, and `windows-optimizer`.
- [ ] **Expanded Blueprint & Gameplay DSL:** Additional validated Blueprint node/pin types and five-star gameplay acceptance automation.
