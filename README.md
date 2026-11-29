# Unreal Antigravity Bridge

**Status:** ARC 01 — Phase 01 (Foundation & Source Migration)  
**Target OS:** Windows 10 & Windows 11 (`x86_64` / `arm64`) exclusively  
**Target Engine:** Unreal Engine `5.8+` (`ModelContextProtocol`, `AllToolsets`, `ToolsetRegistry`)  
**Target Agent Platform:** Google Antigravity (App, IDE, and `agy` CLI)

A Windows-exclusive Unreal Engine plugin and Python control bridge connecting Google Antigravity to Unreal Editor's native Model Context Protocol (`ModelContextProtocol`) and `AllToolsets` plugins. Adapted from `unreal-codex-bridge-main` (primary foundation), `unreal-engine-skills-for-claude-code-plugin-main`, and `bridge-main`.

---

## Key Capabilities Preserved

- **Windows Engine Discovery & Project Creation:** Multi-source UE 5.8+ discovery (`LauncherInstalled.dat`, Epic Launcher `.item` manifests, `HKCU\Software\Epic Games\Unreal Engine\Builds`, standard directories) and `.uproject` creation/plugin enablement.
- **Editor Lifecycle Management:** Unified Windows CLI (`detect`, `create`, `prepare`, `launch`, `connect`, `doctor`, `status`, `uninstall`).
- **Loopback-Enforced Native MCP Client & Two-Factor Identity:** Pure standard-library Streamable HTTP/SSE JSON-RPC 2.0 client enforcing loopback (`127.0.0.1` / `localhost` / `::1`) and verifying both Windows TCP listener ownership (`UnrealEditor.exe` + canonical `.uproject`) and `LogsToolset.GetLogEntries` startup identity.
- **Project Intelligence & Dependency Graph:** Read-only scene/asset inspection, Tarjan SCC circular reference detection, blast-radius queries, persistent SQLite + FTS5 index, sub-10ms context lookup, and token-budgeted project digests.
- **Blueprint Authoring, Transactions & Auto-Save:** S-expression AST parser, bounded declarative Actor Blueprint specs, deterministic DSL codegen, `AssetLock`-guarded mutations, `EditorStateGuard`, `LevelTransaction`, and centralized `AutoSaveManager`.
- **Gameplay Automation & PIE Playtesting:** 8-stage declarative gameplay pipeline with `ErrorRecoveryManager` and Play-In-Editor (`PIEState`) log telemetry verification.
- **Native Antigravity Packaging:** Official `plugin.json`, `mcp_config.json`, Windows Python `hooks.json` (`SessionStart`), `rules/AGENTS.md`, and modular `skills/`.
- **Windows Optimization Module Boundaries:** Phase 01 typed policy and interface boundaries for future `windows-optimizer`, `windows-memory`, `windows-storage`, `windows-network`, and `windows-performance` skills (system-changing execution disabled in Phase 01).

---

## Installation (Windows 10 / 11)

### 1. Install the Python Package

```powershell
python -m pip install --no-build-isolation -e .
```

Python 3.11+ uses the standard library only. Python 3.10 automatically uses `tomli>=2.0.0`.

### 2. Install as an Antigravity Plugin

Validate the native Antigravity plugin bundle (`plugin.json`, `mcp_config.json`, `hooks.json`, `rules/`, `skills/`) cleanly:

```powershell
python scripts/validate_plugin.py --strict
```

Install into a Windows Unreal project workspace (`.agents/plugins/unreal-antigravity-bridge` + `.agents/mcp_config.json` + bounded `AGENTS.md` rules) using the bundled installer:

```powershell
python scripts/install.py --project "C:\Projects\MyGame\MyGame.uproject"
```

See [docs/integration/INSTALL_WINDOWS.md](docs/integration/INSTALL_WINDOWS.md) for complete setup instructions.

---

## Quick Verification

```powershell
# Run Windows lifecycle & preflight checks
python scripts/editor_lifecycle.py detect
python scripts/doctor.py --project "C:\Projects\MyGame\MyGame.uproject" --engine "C:\Epic\UE_5.8"

# Run offline regression tests, lint, formatting, and plugin validation
pytest -v
ruff check src scripts tests
ruff format --check src scripts tests
python scripts/validate_plugin.py --strict
```

---

## Security & Scope

- Localhost-only MCP (`127.0.0.1` / `localhost` / `::1`) with HTTP redirect rejection and INI listener override guards.
- Two-factor Windows editor process identity verification before mutations.
- No external AI API keys, no credential collection, no automatic destructive operations, and no system-changing Windows optimizer execution in Phase 01.
- See [SECURITY.md](SECURITY.md) and [docs/SECURITY_ASSESSMENT.md](docs/SECURITY_ASSESSMENT.md).

---

## Documentation Index

- [SOURCE_AUDIT.md](SOURCE_AUDIT.md) — SHA-256 duplicate analysis, baseline test runs, and upstream defect audit
- [ARCHITECTURE.md](ARCHITECTURE.md) — Package architecture, Antigravity plugin structure, and Windows optimization boundaries
- [ROADMAP.md](ROADMAP.md) — ARC 01 & ARC 02 milestones
- [ARC_STATUS.md](ARC_STATUS.md) — Current Phase 01 acceptance status
- [docs/MIGRATION_REPORT.md](docs/MIGRATION_REPORT.md) — Phase 01 migration summary
- [docs/SECURITY_ASSESSMENT.md](docs/SECURITY_ASSESSMENT.md) — Security findings and controls verification
- [docs/TEST_EXECUTION_LOG.md](docs/TEST_EXECUTION_LOG.md) — Baseline vs migrated verification logs
- [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) — Preserved MIT and Apache-2.0 upstream notices
