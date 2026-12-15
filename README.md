# Unreal Antigravity Bridge

- **Status:** ARC 01 Runtime Certification — native plugin installed; read-only world-state extension compiled and discovered in Unreal. Scene, Blueprint, gameplay and security acceptance remain incomplete. See [release readiness](docs/integration/RELEASE_READINESS.md) and [current checkpoint](docs/integration/RUNTIME_CHECKPOINT.md).
- **Target OS:** Windows 10 & Windows 11 (`x86_64` / `arm64`) exclusively
- **Target Engine:** Unreal Engine `5.8+` (`ModelContextProtocol`, `AllToolsets`, `ToolsetRegistry`)
- **Target Agent Platform:** Google Antigravity (App, IDE, and `agy` CLI)

A Windows-exclusive Unreal Engine plugin and Python control bridge connecting Google Antigravity to Unreal Editor's native Model Context Protocol (`ModelContextProtocol`) and `AllToolsets` plugins. Adapted from `unreal-codex-bridge-main` (primary foundation), `unreal-engine-skills-for-claude-code-plugin-main`, and `bridge-main`, with full git history preserved across legacy and Windows migration branches.

---

## Key Capabilities Preserved

- **Windows Engine Discovery & Project Creation:** Multi-source UE 5.8+ discovery (`LauncherInstalled.dat`, Epic Launcher `.item` manifests, `HKCU\Software\Epic Games\Unreal Engine\Builds`, `.uproject` associations, standard directories) and `.uproject` creation/plugin enablement.
- **Editor Lifecycle & CLI Detection:** Unified Windows CLI (`detect`, `create`, `prepare`, `launch`, `connect`, `doctor`, `status`, `uninstall`) plus optional `agy` discovery (`PATH`, `~/.gemini/bin/agy.exe`, `%LOCALAPPDATA%`).
- **Fail-Closed `InspectionGateway` & Two-Factor Identity:** Read-only stdio MCP gateway ([`inspection_gateway.py`](scripts/inspection_gateway.py)) enforcing `READ_TOOLS`/`META_TOOLS` allowlisting, loopback endpoints (`127.0.0.1` / `localhost` / `::1`), HTTP redirect refusal, and two-factor verification (`Win32_Process` command-line identity + `LogsToolset.GetLogEntries`).
- **Project Intelligence & Dependency Graph:** Read-only scene/asset inspection, Tarjan SCC circular reference detection, blast-radius queries, persistent SQLite + FTS5 index, sub-10ms context lookup, and token-budgeted project digests.
- **Blueprint Authoring, Transactions & Auto-Save:** S-expression AST parser, bounded declarative Actor Blueprint specs, deterministic DSL codegen, `AssetLock`-guarded mutations ([`locking.py`](src/unreal_antigravity_bridge/locking.py)), `EditorStateGuard`, `LevelTransaction`, and centralized `AutoSaveManager`.
- **Gameplay Automation & PIE Playtesting:** 8-stage declarative gameplay pipeline with `ErrorRecoveryManager` and Play-In-Editor (`PIEState`) log telemetry verification.
- **Native Antigravity Packaging & Zero-Cost Compliance:** Official `plugin.json`, `mcp_config.json`, Windows Python `hooks.json` (`SessionStart` + `PreToolUse`), `rules/AGENTS.md`, `rules/unreal-windows-safety.md`, `rules/zero-cost.md`, and 5 modular `skills/`.
- **Windows Optimization Module Boundaries:** Phase 01 non-mutating contracts (`windows-optimizer`, `windows-memory`, `windows-storage`, `windows-network`, `windows-performance`) gated behind `OptimizationNotImplementedError`.

---

## Installation (Windows 10 / 11)

### 1. Install the Python Package

```powershell
python -m pip install --no-build-isolation -e .
```

Python 3.11+ uses the standard library only. Python 3.10 automatically uses `tomli>=2.0.0`.

### 2. Validate & Configure for a Disposable Project

```powershell
# Strict native bundle check (manifest, MCP config, hooks, rules, skills)
python scripts/validate_plugin.py --strict

# Stage Antigravity bundle, safe disabled gateway entry, and WindowsEditor autostart INI
python scripts/install.py --project "C:\Projects\MyGame\MyGame.uproject"
```

See [docs/integration/INSTALL_WINDOWS.md](docs/integration/INSTALL_WINDOWS.md) for complete setup instructions.

---

## Verification & Live Runtime Boundaries

```powershell
# Windows preflight & environment detection
python scripts/editor_lifecycle.py detect
python scripts/doctor.py --project "C:\Projects\MyGame\MyGame.uproject" --engine "C:\Epic\UE_5.8"

# Offline regression suite, lint, format, dependency integrity, and bundle checks
pytest -q
ruff check src scripts tests
ruff format --check src scripts tests
python -m pip check
python scripts/validate_plugin.py --strict
```

**Explicit Live Integration Limitations:** Offline unit/regression suites (`246 passed`) rely on mocked Unreal MCP sessions, local loopback HTTP/SSE fixture servers, temp SQLite databases, and mocked Windows `netstat`/CIM outputs. End-to-end execution against a physical Windows Unreal Engine `5.8`/`5.9` Editor (`@pytest.mark.live_unreal`) and a live Antigravity runtime (`@pytest.mark.live_antigravity`) remains unexecuted until target host verification. CI (`.github/workflows/ci.yml`) is manually triggered (`workflow_dispatch`) on `[self-hosted, Windows]` only under `rules/zero-cost.md`.

---

## Security & Scope

- Localhost-only MCP (`127.0.0.1` / `localhost` / `::1`) with HTTP redirect refusal, INI listener override guards, and fail-closed `InspectionGateway` routing.
- Two-factor Windows editor process identity verification before mutations or read forwarding.
- Zero external AI APIs, zero billing/API keys, zero automatic destructive operations, and zero system-changing Windows optimizer execution.
- See [SECURITY.md](SECURITY.md), [SECURITY_AUDIT.md](SECURITY_AUDIT.md), and [docs/SECURITY_ASSESSMENT.md](docs/SECURITY_ASSESSMENT.md).

---

## Documentation Index

- [SOURCE_AUDIT.md](SOURCE_AUDIT.md) — SHA-256 archive & file duplicate analysis, upstream baselines, and defect audit
- [ARCHITECTURE.md](ARCHITECTURE.md) — Package layout, native Antigravity structure, and Windows optimization boundaries
- [FUNCTIONAL_PARITY.md](FUNCTIONAL_PARITY.md) — Subsystem capability comparison against upstream sources
- [ARC_STATUS.md](ARC_STATUS.md) — Current ARC 01 consolidation & verification status
- [VERIFICATION_REPORT.md](VERIFICATION_REPORT.md) — Detailed verification report
- [SECURITY_AUDIT.md](SECURITY_AUDIT.md) — Security controls, gateway enforcement, and zero-cost/hygiene audit
- [docs/TEST_EXECUTION_LOG.md](docs/TEST_EXECUTION_LOG.md) — Full test execution logs
- [ROADMAP.md](ROADMAP.md) — ARC 01 & ARC 02 milestones
- [CHANGELOG.md](CHANGELOG.md) — Consolidated release and migration history
- [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) — Preserved MIT and Apache-2.0 upstream notices

### Automatic cube creation for a dedicated test project

Automatic creation is disabled by default. To opt in, place
`Saved/AntigravityBridge/automatic-cube.json` in the selected Unreal project
directory. Set `project` to the resolved absolute .uproject path and `level`
to the saved level package, for example:

```json
{
  "project": "D:\\UnrealProjects\\Sandbox\\Sandbox.uproject",
  "level": "/Game/Automation/TestLevel"
}
```

Configure the same saved level as the Unreal Editor startup map. The policy
covers one built-in cube, a new material instance and color, its assignment,
and an explicit save of only those packages. The level must already be active
and clean. Other plans use operator review. Remove the local policy to disable
this mode. Keep this file out of shared source control.

After a plan saves its level, the gateway attempts a clean reopen and repeats
the plan readback. The result reports persistence separately from the completed
save. A level reopen may reuse cached material assets.
