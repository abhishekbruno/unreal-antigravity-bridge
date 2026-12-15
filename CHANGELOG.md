# Changelog

All notable changes to **Unreal Antigravity Bridge** will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

- Validate game specifications and prepare arena geometry, Blueprint, and UI proposals for guarded execution and readback.
- Harden runtime orchestration, gateway installation, and MCP transport while preserving loopback, project identity, and operator authorization checks.
- Require the opened Antigravity workspace to contain the target project and generated outputs. Retain the operator-owned, narrowly scoped cube policy and post-save persistence reporting.
- Exercise rejected Windows optimization actions through the optimizer's guarded execution entry point in the security certification suite.

## [0.1.0] - 2026-12-03

### Added
- Windows 10/11-exclusive package architecture under `src/unreal_antigravity_bridge/` (`windows/`, `mcp/`, `antigravity/`, `project/`, `intelligence/`, `blueprint/`, `automation/`, `optimization/`), shared `errors.py`, and `locking.py`.
- Fail-closed, read-only stdio MCP `InspectionGateway` (`src/unreal_antigravity_bridge/mcp/inspection_gateway.py` and `scripts/inspection_gateway.py`) enforcing allowlisted read/meta tools (`READ_TOOLS`, `META_TOOLS`), per-call project identity checks, and loopback-only endpoints.
- Official Antigravity plugin packaging (`plugin.json`, `mcp_config.json`, `hooks.json` with `SessionStart` and loopback `PreToolUse` guards, `rules/AGENTS.md`, `rules/unreal-windows-safety.md`, `rules/zero-cost.md`, and 5 Windows-adapted skills).
- Phase 01 non-mutating optimization boundary contracts (`windows-optimizer`, `windows-memory`, `windows-storage`, `windows-network`, `windows-performance`) gated behind `OptimizationNotImplementedError` and `CRITICAL_WINDOWS_PROCESSES`.
- Project creation (`create_project`), `LauncherInstalled.dat` and `HKCU` Registry engine discovery, bundled `~/.gemini/bin/agy.exe` detection, and strict bundle validator (`scripts/validate_plugin.py`).
- Branch consolidation on `integration/unified-main` preserving upstream git commit history and tags (`v0.1.0-alpha.1`, `v0.1.0-alpha.2`) via an audited `ours` merge (`9d5e77c`) over legacy `origin/main` (`a601d85`), bringing the offline regression suite to 246 tests.

### Changed
- Tightened Windows TCP port ownership inspection (`inspect_port_owner`) to reject wildcard/non-loopback bindings (`SecurityViolationError`) and restored runtime property error resilience in `intelligence/inspector.py`.
- Updated `merge_antigravity_mcp()` to preserve configured command gateways (custom `variables`, `disabled` state, `args`, sibling servers) byte-for-byte on reinstall while upgrading insecure legacy direct-HTTP entries with backups.
- Updated CI (`.github/workflows/ci.yml`) to `workflow_dispatch` on `[self-hosted, Windows]` in compliance with `rules/zero-cost.md`.

### Removed
- Consolidated duplicate `core/`, `adapters/`, and legacy `scripts/platform_adapter/` packages into `src/unreal_antigravity_bridge/`.
- Removed macOS/Linux adapters (`macos.py`, `validate_macos.py`, `test_macos_adapter.py`), OpenAI Codex / Claude Code client bindings (`.codex-plugin/`, `.claude-plugin/`, `config.toml.example`), and the unguarded `scripts/mcp_stdio_bridge.py` forwarder.

---

## [0.1.0-alpha.2] - 2026-11-24 (Legacy `origin/main` History Preserved)

### Added
- Initial native Google Antigravity plugin packaging (`plugin.json`), logo (`assets/logo.svg`), Streamable HTTP MCP config, `SessionStart` hook contract, developer guides, and `155` unit tests on legacy `origin/main` (`a601d85`).

### Removed
- Removed legacy `.codex-plugin/`, `.agents/plugins/marketplace.json`, and `AGENTS.unreal-codex.md` on legacy `origin/main`.

## [0.1.0-alpha.1] - 2026-11-24 (Legacy `origin/main` History Preserved)

### Added
- Initial client-independent engineering core and `148` baseline unit tests on legacy `origin/main` (`76fb593`).
