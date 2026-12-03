# ARC 01 Phase 01 — Migration Report

**Project:** `unreal-antigravity-bridge`  
**Phase:** ARC 01 — Phase 01: Foundation & Source Migration  
**Date:** 2026-11-29  

---

## 1. Migration Overview

`unreal-antigravity-bridge` was migrated from three untouched read-only upstream archives into a standalone, Windows 10/11-exclusive Python package and native Google Antigravity plugin:

1. **Primary Foundation:** `unreal-codex-bridge-main` (MIT) — MCP transport/session, project intelligence, dependency graph, Blueprint DSL/mutation/verification, auto-save, level transactions, gameplay automation, playtest telemetry, Windows adapter core.
2. **Secondary Reference:** `unreal-engine-skills-for-claude-code-plugin-main` (MIT, Epic Games) — Epic skill baseline and `SessionStart` Unreal workspace detection design (re-implemented in pure Windows Python without `bash`).
3. **Secondary Reference:** `bridge-main` (Apache-2.0 root + MIT Epic plugin) — `create` `.uproject` generator with POSIX-normalized relative `EngineAssociation`, `TargetAllowList: ["Editor"]` plugin configuration, and five-star gameplay requirements structure.

---

## 2. Structural & Architecture Changes

- **Clean Package Architecture (`src/unreal_antigravity_bridge/`):** Replaced flat `scripts/` + `sys.path` manipulation with PEP 621 modular subpackages (`windows/`, `mcp/`, `antigravity/`, `project/`, `intelligence/`, `blueprint/`, `automation/`, `optimization/`) plus shared `errors.py`, `locking.py`, and `compat_toml.py`.
- **Backward-Compatible CLI Entrypoints (`scripts/`):** Created 13 thin Unreal CLI wrappers + 2 Antigravity native CLIs (`antigravity_hook.py`, `validate_plugin.py`) plus PEP 621 console scripts (`unreal-antigravity-bridge`, `uab-doctor`, `uab-install`, `uab-playtest`).
- **Windows-Exclusive Refactor:** Removed `platform_adapter/macos.py`, `validate_macos.py`, `test_macos_adapter.py`, `INSTALL_MACOS.md`, cross-platform docs/CI `macos-*` runners, `Darwin`/`Linux` branches, and macOS Playwright/lsof references.
- **Native Antigravity Packaging:** Replaced `.codex-plugin/`, `.mcp.json`, root `mcp.json`, root `AGENTS.md`, `templates/config.toml.example`, and `.codex/config.toml` logic with Antigravity-native `plugin.json` (`https://antigravity.google/schemas/v1/plugin.json`), `mcp_config.json`, root `hooks.json`, `rules/AGENTS.md` (<24 KB, no frontmatter), `rules/unreal-windows-safety.md` (`trigger: model_decision`), `assets/logo.svg`, and 5 migrated `skills/`.
- **Phase 01 Optimization Boundaries:** Added typed interfaces and safety policy guards under `optimization/` for future `windows-optimizer`, `windows-memory`, `windows-storage`, `windows-network`, and `windows-performance` skills without executing any OS mutations.

---

## 3. Defects Repaired During Migration

1. **Wildcard Socket Exposure (`windows/adapter.py::inspect_port_owner`):** Upstream `netstat` parsing failed to reject non-loopback/wildcard listeners (`0.0.0.0` / `::`); repaired to enforce strict `ipaddress.is_loopback` and raise `SecurityViolationError`.
2. **Engine Discovery Completeness (`windows/adapter.py`):** Added Epic `LauncherInstalled.dat` and Windows `HKCU\Software\Epic Games\Unreal Engine\Builds` registry discovery alongside `.item` manifests and standard drives, plus POSIX-normalized Windows backslash handling in `resolve_associated_engine`.
3. **UE 5.9 Compatibility (`project/doctor.py`, `mcp/session.py`):** Expanded supported engines to `(5, 8)` and `(5, 9)` and supported both `describe_toolset` and UE 5.9 `describe_toolsets`/`describe_tools` meta-tools.
4. **Hardcoded Private Machine Paths (`blueprint/mutation.py`, `automation/gameplay.py`, `tests/`):** Eliminated upstream private local paths (`D:/newpproject/...`, user-home fixtures, repo-local report dumps), parameterized evidence output via `UAB_EVIDENCE_DIR`, and moved test Blueprint/level roots to `/Game/AntigravityBridgeTests/`.
5. **Pytest Helper Collection Warnings:** Aliased imported `test_cube_spec as make_test_cube_spec` in `test_blueprint_authoring.py` and `test_blueprint_mutation.py`, eliminating upstream `PytestReturnNotNoneWarning`.
6. **Circular Package Dependency (`locking.py`):** Extracted `AssetLock` into `unreal_antigravity_bridge.locking` to break the `blueprint <-> automation` package initialization cycle across arbitrary import order.
7. **Scene Inspection Error Resilience (`intelligence/inspector.py`):** Restored `RuntimeError`, `KeyError`, and `TypeError` catches during optional actor/asset/Blueprint property queries.
8. **INI Key Substitution Closure Bug (`project/configure.py`):** Bound `key`/`value` loop variables explicitly inside regex substitution lambdas (`B023`), plus fixed `--duration` flag mismatches in `skills/unreal-game/SKILL.md`.

---

## 4. Upstream vs. Migrated Test Delta

- **Upstream `unreal-codex-bridge-main` (`unittest`):** 225 passed (`pytest`: 227 passed with 2 helper warnings); `ruff check`: 486 errors.
- **Migrated `unreal-antigravity-bridge` (`pytest -v`):** **212 passed / 0 failed / 0 warnings**; `ruff check`: **0 errors**; `ruff format --check`: **0 diffs**.
- **Delta Accounting (`225 -> 212`, net `-13`):**
  - `-15` macOS adapter tests removed (`test_macos_adapter.py`)
  - `-8` OpenAI Codex CLI / TOML / legacy check tests removed or consolidated (`test_configure.py` `-1`, `test_diagnostics.py` `-4`, `test_install.py` `-2`, `test_windows_adapter.py` `-1`)
  - `+10` new Windows + Antigravity + optimization boundary tests added (`+6` `test_antigravity_integration.py`, `+3` `test_optimization_boundaries.py`, `+1` `create_project` test in `test_editor_lifecycle.py`)
