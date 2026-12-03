# Functional Parity Audit — Upstream Sources vs. `unreal-antigravity-bridge`

**Branch:** `arc/01-phase-01-windows-migration`  
**Audit Date:** 2026-11-29  
**Upstream Foundations Audited:**
1. `unreal-codex-bridge-main` (Primary foundation)
2. `bridge-main` (Secondary engineering reference)
3. `unreal-engine-skills-for-claude-code-plugin-main` (Secondary engineering reference)

---

## 1. Subsystem Capability & Parity Matrix

| Capability Domain | Upstream Origin | Migrated Module / Script | Parity Status | Notes / Enhancements |
| :--- | :--- | :--- | :--- | :--- |
| **Windows Engine Discovery** | `unreal-codex-bridge-main` (`platform_adapter/windows.py`) | [`windows/adapter.py`](src/unreal_antigravity_bridge/windows/adapter.py) | **ENHANCED** | Added Epic `LauncherInstalled.dat`, `HKCU\Software\Epic Games\Unreal Engine\Builds`, Windows backslash `EngineAssociation` resolution, and wildcard socket rejection (`SecurityViolationError`). |
| **Project Creation (`create`)** | `bridge-main` (`scripts/editor.py`) | [`project/lifecycle.py`](src/unreal_antigravity_bridge/project/lifecycle.py) (`create_project`) | **PORTED & FIXED** | Fixed Windows backslash bug in relative `EngineAssociation`; adds `TargetAllowList: ["Editor"]` cleanly; validates empty target dir. |
| **Editor Lifecycle CLI** | `unreal-codex-bridge-main` (`editor_lifecycle.py`) + `bridge-main` | [`project/lifecycle.py`](src/unreal_antigravity_bridge/project/lifecycle.py), [`scripts/editor_lifecycle.py`](scripts/editor_lifecycle.py) | **ENHANCED** | Unified `detect`, `create`, `prepare`, `launch`, `connect`, `doctor`, `status`, `uninstall`; supports `agy` CLI detection (optional) without Codex requirement. |
| **Native MCP Client** | `unreal-codex-bridge-main` (`bridge_mcp.py`) | [`mcp/client.py`](src/unreal_antigravity_bridge/mcp/client.py) | **PRESERVED** | Stdlib HTTP/SSE JSON-RPC 2.0, loopback-only validation, `NoRedirect`, proxy bypass, canonical Windows `verify_project`. |
| **Dynamic Tool Discovery & Identity** | `unreal-codex-bridge-main` (`unreal_session.py`) | [`mcp/session.py`](src/unreal_antigravity_bridge/mcp/session.py) | **ENHANCED** | Supports both UE 5.8 `describe_toolset` and UE 5.9 `describe_toolsets`/`describe_tools` variants + two-factor `Win32_Process` + `LogsToolset` check. |
| **Configuration & Installer** | `unreal-codex-bridge-main` (`configure.py`, `install.py`) | [`project/configure.py`](src/unreal_antigravity_bridge/project/configure.py), [`project/install.py`](src/unreal_antigravity_bridge/project/install.py) | **ADAPTED (ANTIGRAVITY)** | Replaced `.codex/config.toml` & Codex marketplace writes with `.agents/mcp_config.json`, staged Antigravity bundle (`.agents/plugins/unreal-antigravity-bridge/`), and Windows-safe backups; fixed `B023` closure bug in `ini_content`. |
| **Preflight Diagnostics (`doctor`)** | `unreal-codex-bridge-main` (`doctor.py`) | [`project/doctor.py`](src/unreal_antigravity_bridge/project/doctor.py) | **ENHANCED** | Added UE `5.9` support alongside `5.8`, checks Antigravity `mcp_config.json` across workspace/plugin/global scopes, removed `codex` CLI blocker. |
| **Asset Dependency Graph** | `unreal-codex-bridge-main` (`project_dependencies.py`) | [`intelligence/dependencies.py`](src/unreal_antigravity_bridge/intelligence/dependencies.py) | **PRESERVED** | Full Tarjan SCC cycle detection, topological ordering, and blast-radius analysis. |
| **Project Intelligence & Index** | `unreal-codex-bridge-main` (`inspect_project.py`, `project_index.py`, `query_project_index.py`, `generate_project_digest.py`) | [`intelligence/`](src/unreal_antigravity_bridge/intelligence/__init__.py) (`inspector`, `index`, `query`, `digest`) | **PRESERVED & FIXED** | Full SQLite+FTS5 schema, `mtime` incremental indexing, multi-tier deterministic search, token-budgeted digests; restored runtime property error resilience in `inspector.py`. |
| **Blueprint AST & Authoring** | `unreal-codex-bridge-main` (`blueprint_*.py`) | [`blueprint/`](src/unreal_antigravity_bridge/blueprint/__init__.py) (`parser`, `spec`, `codegen`, `verify`, `mutation`), [`locking.py`](src/unreal_antigravity_bridge/locking.py) | **PRESERVED & REFACTORED** | Extracted `AssetLock` into `locking.py` to remove package circular dependency; removed hardcoded private paths; switched test roots to `/Game/AntigravityBridgeTests/Blueprints/`. |
| **Level Transactions, State Guard & Auto-Save** | `unreal-codex-bridge-main` (`editor_state_guard.py`, `auto_save_manager.py`, `level_transaction.py`) | [`automation/`](src/unreal_antigravity_bridge/automation/__init__.py) (`state_guard`, `auto_save`, `level_transaction`) | **PRESERVED** | Complete package extraction, OFPA support, dirty startup-map preservation, PIE mutation locks, and rollback/resume semantics. |
| **Gameplay Automation & PIE Playtest** | `unreal-codex-bridge-main` (`gameplay_automation.py`, `playtest.py`, `live_test.py`) | [`automation/`](src/unreal_antigravity_bridge/automation/__init__.py) (`gameplay`, `playtest`, `live_test`) | **PRESERVED** | 8-stage pipeline with bounded `ErrorRecoveryManager`, `PIEState` telemetry log parser, `live_test` isolated to `/Game/AntigravityBridgeTests/ARC01_TestLevel`. |
| **Antigravity Plugin, Hooks & Rules** | `unreal-engine-skills-for-claude-code-plugin-main` (`SessionStart` pattern) + Official Antigravity docs | [`plugin.json`](plugin.json), [`mcp_config.json`](mcp_config.json), [`hooks.json`](hooks.json), [`antigravity/`](src/unreal_antigravity_bridge/antigravity/__init__.py), [`rules/`](rules/AGENTS.md), [`skills/`](skills/unreal-mcp/SKILL.md) | **NEW / ADAPTED** | Windows-native Python `SessionStart` + `PreToolUse` hooks (zero `bash`), official schema-validated manifests/handlers, 5 skills cleanly stripped of Codex/Claude/macOS text. |
| **Windows Optimization Boundaries** | `unreal-codex-bridge-main` (`resource-management.md`) | [`optimization/`](src/unreal_antigravity_bridge/optimization/__init__.py) | **NEW (PHASE-GATED)** | 5 typed non-mutating boundary modules (`windows-optimizer`, `windows-memory`, `windows-storage`, `windows-network`, `windows-performance`) gated behind `OptimizationNotImplementedError`. |

---

## 2. Intentional Removals (Out-of-Scope Platform & Legacy Client Code)

- **Removed macOS / Linux Code & Docs:** `platform_adapter/macos.py`, `validate_macos.py`, `test_macos_adapter.py`, `INSTALL_MACOS.md`, cross-platform CI `macos-*` jobs, `bridge-main/Playground/Build/Mac/`, `/usr/sbin/lsof`, and `~/Library/Logs/Unreal Engine/` fallbacks.
- **Removed OpenAI Codex & Claude Code Client Bindings:** `.codex-plugin/plugin.json`, `.claude-plugin/plugin.json`, `.mcp.json`, `mcp.json`, root `AGENTS.md`, `AGENTS.unreal-codex.md`, `.agents/plugins/marketplace.json`, `templates/config.toml.example`, `resolve_codex_binary`, `codex_content`, `merge_codex_config`, and `hooks/unreal-context.sh` (`bash` + `${CLAUDE_PLUGIN_ROOT}`).

---

## 3. CLI Compatibility Summary

All 13 cross-cutting Unreal CLI entrypoints from `unreal-codex-bridge-main/scripts/` remain runnable via `python scripts/<name>.py`, plus 2 native Antigravity CLI scripts ([`scripts/antigravity_hook.py`](scripts/antigravity_hook.py), [`scripts/validate_plugin.py`](scripts/validate_plugin.py)) and 4 installed console scripts (`unreal-antigravity-bridge`, `uab-doctor`, `uab-install`, `uab-playtest`).
