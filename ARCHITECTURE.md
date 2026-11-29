# Architecture — Unreal Antigravity Bridge

**Phase:** ARC 01 — Phase 01 (Foundation & Source Migration)  
**Operating Systems:** Windows 10 & Windows 11 exclusively (`x86_64` / `arm64`)  
**Target Engines:** Unreal Engine `5.8+` (`5.8`, `5.9` with `ModelContextProtocol`, `AllToolsets`, `ToolsetRegistry`)  
**Agent Platform:** Google Antigravity (App, IDE, `agy` CLI)

---

## 1. High-Level System Architecture

```text
+------------------------------------------------------------------------------+
|                  Google Antigravity (App / IDE / agy CLI)                    |
|  - plugin.json (Native Manifest)        - mcp_config.json (Loopback MCP)     |
|  - hooks.json (SessionStart Python)     - rules/AGENTS.md & rules/*.md       |
|  - skills/*/SKILL.md (Progressive Disclosure Skills)                         |
+--------------------------------------+---------------------------------------+
                                       |
                   Loopback Streamable HTTP / SSE (127.0.0.1:8000/mcp)
                   + Local CLI Invocation (uab / scripts/*.py)
                                       |
                                       v
+------------------------------------------------------------------------------+
|            unreal_antigravity_bridge (Typed Python Package, Win10/11)        |
|                                                                              |
|  [windows/]           WindowsPlatformAdapter, Epic/Registry/Dat discovery,   |
|                       loopback netstat + CIM Win32_Process identity guard    |
|  [mcp/]               Loopback-only JSON-RPC 2.0 Client, UnrealSession,      |
|                       dynamic toolset loader, schema & identity verification |
|  [project/]           create, configure, install, doctor, lifecycle CLI      |
|  [intelligence/]      inspector, Tarjan SCC dependencies, SQLite+FTS5 index, |
|                       deterministic query, token-budgeted context digest     |
|  [blueprint/]         S-expr AST parser, bounded spec, codegen, verify, lock |
|  [automation/]        EditorStateGuard, AutoSaveManager, LevelTransaction,   |
|                       GameplayAutomationEngine, Playtest PIE runner          |
|  [antigravity/]       ~/.gemini/config & .agents/ installer, hook handlers   |
|  [optimization/]      Phase 01 typed boundaries ONLY (no system mutations)   |
+--------------------------------------+---------------------------------------+
                                       |
                                       v
+------------------------------------------------------------------------------+
|                       Unreal Engine Editor (Win64)                           |
|  - ModelContextProtocol Native Plugin (Loopback HTTPServer + JSON-RPC 2.0)   |
|  - ToolsetRegistry + AllToolsets (Dynamic toolsets & call_tool dispatch)     |
+------------------------------------------------------------------------------+
```

---

## 2. Package Layout & Module Responsibilities

### 2.1 `src/unreal_antigravity_bridge/`

| Subpackage | Core Modules | Responsibility |
| :--- | :--- | :--- |
| `errors.py` | Exception hierarchy | Structured typed errors (`BridgeError`, `MCPError`, `SecurityViolationError`, `IdentityVerificationError`, `PlatformNotSupportedError`, `UnrealConfigurationError`, `SpecValidationError`, `TransactionError`, `GameplayAutomationError`, `OptimizationNotImplementedError`). |
| `windows/` | `adapter.py`, `process_guard.py` | Enforces Windows 10/11 (`win32`) exclusively; discovers Unreal Engine via Epic `.item` manifests, `LauncherInstalled.dat`, `HKCU\Software\Epic Games\Unreal Engine\Builds`, `.uproject` relative paths, and standard drives; verifies listening socket is strictly loopback and owned by authentic `UnrealEditor.exe` for the exact `.uproject`; maintains critical Windows process allow/deny protections. |
| `mcp/` | `client.py`, `session.py` | Pure standard-library Streamable HTTP & SSE client (`urllib.request`, `NoRedirect`, proxy bypass, explicit timeouts, bounded retry policy); dynamic toolset loading (`list_toolsets`, `describe_toolset`, `describe_toolsets`/`describe_tools` fallback); strict JSON input validation; two-factor identity verification (`WindowsPlatformAdapter` + `LogsToolset.GetLogEntries`). |
| `project/` | `configure.py`, `install.py`, `doctor.py`, `lifecycle.py` | `.uproject` creation (`create`) and plugin enablement, backed-up INI management with `guard_listener_overrides`, Antigravity `.agents/mcp_config.json` and plugin staging (`install.py`), Windows + Antigravity preflight diagnostics (`doctor.py`), and unified CLI (`detect`, `create`, `prepare`, `launch`, `connect`, `doctor`, `status`, `uninstall`). |
| `intelligence/` | `inspector.py`, `dependencies.py`, `index.py`, `query.py`, `digest.py` | Read-only project inspection, Tarjan SCC dependency graph & blast radius, SQLite + FTS5 persistent cache with incremental `mtime` updates, sub-10ms deterministic context retrieval, and token-budgeted Markdown digests. |
| `blueprint/` | `parser.py`, `spec.py`, `codegen.py`, `verify.py`, `mutation.py` | S-expression DSL tokenizer & AST visitor, bounded Actor Blueprint spec validation, deterministic DSL emission, semantic verification, and `AssetLock` + journaled guarded mutations confined to `/Game/AntigravityBridgeTests/` and `/Game/ARC02_Tests/`. |
| `automation/` | `state_guard.py`, `auto_save.py`, `level_transaction.py`, `playtest.py`, `gameplay.py`, `live_test.py` | Non-destructive save-before-load level transitions, PIE guards, automated entity persistence verification, Windows `Saved/Logs` PIE telemetry harvesting, 8-stage `GameplayAutomationEngine` with bounded `ErrorRecoveryManager`, and isolated `live_test` verification. |
| `antigravity/` | `config.py`, `hooks.py` | Native Antigravity `.agents/` and `~/.gemini/config/` resolution, `mcp_config.json` / `plugin.json` validation helpers, and Windows Python `SessionStart` / `PreToolUse` hook handlers using Antigravity's camelCase JSON contract. |
| `optimization/` | `contracts.py`, `windows_optimizer.py`, `windows_memory.py`, `windows_storage.py`, `windows_network.py`, `windows_performance.py` | **Phase 01 architectural boundaries only.** Typed protocols, immutable safety guardrails, audit/rollback schema definitions, and explicit `OptimizationNotImplementedError` gates. |

### 2.2 Backward-Compatible `scripts/` Wrappers
Each script in `scripts/` (e.g., `editor_lifecycle.py`, `doctor.py`, `install.py`, `playtest.py`, `antigravity_hook.py`, `validate_plugin.py`) is a thin wrapper delegating directly to `unreal_antigravity_bridge` with automatic `src/` fallback when executed directly from a repository checkout without editable installation.

---

## 3. Native Google Antigravity Integration

Verified against official Antigravity documentation (`plugins.md`, `build-plugins.md`, `skills.md`, `mcp.md`, `hooks.md`, `rules.md`, `ide/workflows.md`, `migration/workflows-to-skills.md`):

- **Manifest (`plugin.json`):** Uses official `https://antigravity.google/schemas/v1/plugin.json` schema (`name: "unreal-antigravity-bridge"`, `displayName: "Unreal Engine Bridge"` compliant with Antigravity naming guidelines, `version`, `description`, `logo: "assets/logo.svg"`, `suggestedPrompts` up to 3, `license`, `keywords`; zero unknown top-level properties).
- **MCP (`mcp_config.json`):** Declares `mcpServers.unreal-mcp` with `"serverUrl": "http://127.0.0.1:8000/mcp"` and `"timeoutSeconds": 180` (Streamable HTTP over loopback; leverages Antigravity's default lazy tool loading alongside Unreal's `bEnableToolSearch` for token efficiency).
- **Lifecycle Hooks (`hooks.json`):** Placed directly at `<plugin-root>/hooks.json`. Defines `SessionStart` using a flat handler array invoking `python scripts/antigravity_hook.py session-start` (pure Windows Python, zero `bash` dependency), plus `PreToolUse` on `run_command` invoking `python scripts/antigravity_hook.py pre-tool-use` to enforce loopback-only `--endpoint` flags.
- **Rules (`rules/`):**
  - `rules/AGENTS.md`: Always-on plugin rule (plain Markdown, no frontmatter, < 24 KB) enforcing reality checks, loopback-only safety, project identity checks, and non-destructive editing.
  - `rules/unreal-windows-safety.md`: `model_decision` rule guarding `.uproject`, `Config/*.ini`, and Windows resource management.
- **Skills (`skills/<name>/SKILL.md`) & Workflows Decision:**
  - Official Antigravity documentation deprecates legacy single-file IDE workflows (`.agents/workflows/*.md`) in favor of modular **Agent Skills** (`SKILL.md`, `references/`, `scripts/`), while reserving "Dynamic Workflows" for runtime Python multi-agent orchestration.
  - All Unreal procedures are therefore packaged as modular skills (`unreal-mcp`, `unreal-game`, `unreal-playtest`, `create-toolset`, `unreal-skill`) with matching folder/frontmatter `name` keys.

---

## 4. Windows Optimization Architecture (Phase 01 Module Boundaries)

Section 7 prepares clean module boundaries under `src/unreal_antigravity_bridge/optimization/` for five future executable Windows skills, grounded in `skills/unreal-mcp/references/resource-management.md`:

| Future Skill Name | Python Boundary Module | Planned Capabilities (Future Phases) | Phase 01 Enforcement |
| :--- | :--- | :--- | :--- |
| `windows-optimizer` | `windows_optimizer.py` | Coordinates resource preflight, approval gates, audit logs, and rollback plans across subsystems. | Boundary protocols & policy checks only; execution raises `OptimizationNotImplementedError`. |
| `windows-memory` | `windows_memory.py` | `Win32_OperatingSystem` physical/commit RAM analysis and safe non-critical helper cleanup (never bulk-killing by RAM rank or using working-set trimmers). | Critical process protection list enforced; execution disabled in Phase 01. |
| `windows-storage` | `windows_storage.py` | Safe disk-space inspection and approval-gated recovery of reversible caches (`DerivedDataCache`/temp logs with rollback/audit). | Boundary contracts only; zero disk deletions in Phase 01. |
| `windows-network` | `windows_network.py` | `netsh wlan show interfaces` diagnostics and reversible adapter tuning; explicitly isolates local loopback MCP (`127.0.0.1`) from Wi-Fi quality. | Boundary contracts only; zero adapter/DNS/route mutations in Phase 01. |
| `windows-performance` | `windows_performance.py` | CPU/GPU (`nvidia-smi` when available) telemetry and Unreal resource preflight checks before editor launch or PIE. | Boundary contracts only; zero process priority/power plan mutations in Phase 01. |
