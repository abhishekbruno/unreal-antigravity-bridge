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

*(PARTIAL: Phases B, C & Phase E implementation complete offline (`356 passed`) with unified `WorkflowOrchestrator`, guarded `bootstrap_level`/`set_startup_map`, and Phase E `MaterialInstanceTools`/`$result` scoping. Live interactive execution of Phases D–G awaits closing Antigravity to reinstall/reload the updated plugin bundle against `Cube.uproject` on `127.0.0.1:51022`. See [runtime checkpoint](docs/integration/RUNTIME_CHECKPOINT.md) and [directive matrix](docs/integration/ARC_DIRECTIVE_MATRIX.md).)*

- [x] **Unified Orchestrator & Guarded Level Bootstrap (`orchestrator.py`, `bootstrap_level`, `set_startup_map`):** Implemented unified lifecycle/dispatch orchestration, free loopback port selection, `AntigravityWorldState` binary compatibility check, human-approved Basic level creation/save/startup-map configuration, and Phase E multi-op `MaterialInstanceTools`/`$result` scoping (`356 passed` offline).
- [ ] **Live Antigravity Plugin Verification:** Reinstall updated bundle after closing host locks and verify `bootstrap_level`, `set_startup_map`, `hooks.json`, and `InspectionGateway` inside a live Antigravity runtime on Windows 10/11 (`@pytest.mark.live_antigravity`).
- [ ] **Live Unreal Editor 5.8 / 5.9 Acceptance:** Execute Phases D–G benchmarks (5-cube pyramid, Phase E environment/material/lighting, Phase F interactive door + playable arena, PIE & persistence verification) against `Cube.uproject` and UE 5.8+ (`@pytest.mark.live_unreal`).
- [x] **Main Integration:** PR #1 merged as `da9b9f8`; `arc/01-runtime-certification` continues from that merge. The merge does not close the live acceptance gate.

---

## ARC 02 — Read-Only Telemetry, Controlled Activation & Windows Optimization Skills

- [ ] **Read-Only Windows Resource Preflight:** Implement non-destructive telemetry (`Win32_OperatingSystem` memory/commit headroom, `nvidia-smi` GPU telemetry, NTFS free space, `netsh wlan` diagnostics) under `optimization/`.
- [ ] **Multi-Instance Port Routing & Guarded Mutation Review:** Safe loopback port allocation across concurrent editors and explicit maintainer signoff on any guarded write surface.
- [ ] **Executable Windows Optimization Skills:** Approval-gated, audit-logged, reversible operations for `windows-memory`, `windows-storage`, `windows-network`, `windows-performance`, and `windows-optimizer`.
- [ ] **Expanded Blueprint & Gameplay DSL:** Additional validated Blueprint node/pin types and five-star gameplay acceptance automation.
