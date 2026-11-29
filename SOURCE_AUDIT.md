# Source Audit Report — ARC 01 Phase 01

**Audit Date:** 2026-11-29  
**Target Platform:** Windows 10 & Windows 11 (x86_64 / arm64)  
**Target Agent Runtime:** Google Antigravity (App, IDE, CLI)  
**Primary Foundation:** `unreal-codex-bridge-main`  
**Secondary References:** `unreal-engine-skills-for-claude-code-plugin-main`, `bridge-main`

---

## 1. Archive Integrity & SHA-256 Duplicate Detection

All three supplied archives were hashed intact prior to extraction into a read-only scratch directory (`scratch/upstream/`). Original source archives were never modified.

| Uploaded Archive | Logical Repository | Size (Bytes) | Zip Entries | Regular Files | Python Files (LOC) | SHA-256 Digest |
| :--- | :--- | ---: | ---: | ---: | ---: | :--- |
| `unreal-codex-bridge-main_(3).zip` | `unreal-codex-bridge-main` | 299,364 | 137 | 111 | 53 (10,764) | `1f07fe79e4701798f88287918a7331f224381a2eaa466afe339b27fec51e2ebe` |
| `bridge-main_(1).zip` | `bridge-main` | 25,380 | 30 | 15 | 3 (596) | `696f7ac9e326616f659626a9b3a1a398ae994d1004cda087f472af29a2510a79` |
| `unreal-engine-skills-for-claude-code-plugin-main_(1).zip` | `unreal-engine-skills-for-claude-code-plugin-main` | 31,256 | 20 | 12 | 0 (0) | `d32e4642fe1e890e91799b676209bdab2a16ba0e94ef802407fe0a3d08b2358a` |

### Duplicate Detection Findings

1. **Archive-Level Duplicates:** **None.** All three supplied `.zip` archives produce distinct SHA-256 digests.
2. **File-Level Cross-Repository Duplicates (SHA-256 across all 138 extracted files):**
   - `5b337be051359edc...` (1,073 bytes): MIT License (`Copyright (c) 2026 Epic Games, Inc.`) is byte-identical across:
     - `unreal-codex-bridge-main/LICENSE`
     - `bridge-main/plugins/gpt-astra-unreal/LICENSE`
     - `unreal-engine-skills-for-claude-code-plugin-main/LICENSE`
   - `50bade8288f51b32...` (926 bytes): `unreal-codex-bridge-main/AGENTS.md` and `unreal-codex-bridge-main/AGENTS.unreal-codex.md` are byte-identical.
3. **Sibling Workspace Note:** An existing directory `d:\work\unreal-codex-mcp-integration` is present adjacent to the active workspace (`d:\work\bridge-antigravity`); it shares `README.md` (`d865f5647c68...`) with `unreal-codex-bridge-main` and differs on line endings/local edits across other files. It was not modified.

---

## 2. Repository Architecture, Dependencies, Skills, Scripts & Licenses

### 2.1 `unreal-codex-bridge-main` (Primary Implementation Foundation)

- **License:** MIT (`Copyright (c) 2026 Epic Games, Inc.` + community contributors).
- **Runtime Dependencies:** Python 3.10+ standard library only (`tomli>=2.0.0` optional fallback for Python 3.10 via `scripts/compat_toml.py`). Zero third-party PyPI dependencies required at runtime.
- **Directory Breakdown (111 files):**
  - `scripts/` (29 files): `auto_save_manager.py`, `blueprint_codegen.py`, `blueprint_mutation.py`, `blueprint_parser.py`, `blueprint_spec.py`, `blueprint_verify.py`, `bridge_mcp.py`, `compat_toml.py`, `configure.py`, `doctor.py`, `editor_lifecycle.py`, `editor_state_guard.py`, `gameplay_automation.py`, `generate_project_digest.py`, `inspect_project.py`, `install.py`, `level_transaction.py`, `live_test.py`, `playtest.py`, `project_dependencies.py`, `project_index.py`, `query_project_index.py`, `unreal_session.py`, `validate_macos.py`, and `platform_adapter/` (`__init__.py`, `base.py`, `detect.py`, `macos.py`, `windows.py`).
  - `skills/` (9 files across 5 skills): `unreal-mcp` (`SKILL.md` + 4 references including `resource-management.md`), `unreal-game`, `unreal-playtest`, `create-toolset`, `unreal-skill`.
  - `tests/` (25 files: 24 `test_*.py` modules + `fixtures/phase3-native-graph.json`).
  - `docs/` (29 files): ARC 01/02 reports, audits, plans, research, and integration guides (`INSTALL_MACOS.md`, `INSTALL_WINDOWS.md`, `CROSS_PLATFORM_*`, `TROUBLESHOOTING.md`).
  - `benchmarks/` (2 files): `five_star_game/README.md`, `five_star_game/acceptance.json`.
  - `templates/` (3 files): `config.toml.example`, `DefaultEngine.ini.example`, `DefaultEditorPerProjectUserSettings.ini.example`.
  - `reports/` (3 files): Static JSON/Markdown snapshot dumps (`asset_dependencies.json`, `project_digest.md`, `project_intelligence.json`) from a private local test project.
  - Root/Codex packaging (9 files): `.codex-plugin/plugin.json`, `.agents/plugins/marketplace.json`, `.mcp.json`, `plugin.json`, `mcp.json`, `AGENTS.md`, `AGENTS.unreal-codex.md`, `.github/workflows/ci.yml`, `.gitignore`.

### 2.2 `unreal-engine-skills-for-claude-code-plugin-main` (Secondary Reference)

- **License:** MIT (`Copyright (c) 2026 Epic Games, Inc.`, author `Thomas Mansencal <thomas.mansencal@epicgames.com>`).
- **Dependencies:** Requires Unreal Editor (`ModelContextProtocol` + `AllToolsets`), optional `unreal_mcp_proxy`, and `bash` on `PATH` (Git Bash/WSL on Windows) for its hook.
- **Contents (12 files):**
  - `.claude-plugin/plugin.json` (Claude Code manifest, v3.1.2).
  - `hooks/hooks.json` + `hooks/unreal-context.sh` (`SessionStart` hook walking upward from `$PWD` to detect `*.uproject` or `GenerateProjectFiles.*`, reporting project type and `.mcp.json` status via Claude-specific `hookSpecificOutput` JSON).
  - `skills/` (5 files across 3 skills): `unreal-mcp` (`SKILL.md`, `references/setup.md`, `references/operations.md`), `create-toolset/SKILL.md`, `unreal-skill/SKILL.md`.
  - `README.md`, `LICENSE`, `CODEOWNERS`, `.gitignore`.
- **Tests:** None (`0` automated tests).

### 2.3 `bridge-main` (Secondary Reference)

- **License:** Apache License 2.0 (`Copyright 2026 Rijin Reji`) for root tooling; `plugins/gpt-astra-unreal/LICENSE` is MIT (`Copyright (c) 2026 Epic Games, Inc.`) for adapted Epic skills (`rev 0e27bde2b55c5d3f6948532f4296aaa3654d8f4b`).
- **Dependencies:** Python >=3.11 + `uv` inline PEP 723 dependencies (`mcp==1.30.0`, `psutil==7.2.2`, transitive `httpx`) for `live.py`.
- **Contents (15 files):**
  - `plugins/gpt-astra-unreal/.codex-plugin/plugin.json`, `.mcp.json`, `LICENSE`.
  - `plugins/gpt-astra-unreal/skills/unreal-game/SKILL.md` + `scripts/editor.py` (macOS project `create`, `prepare`, `doctor`, `launch`) + `scripts/live.py` (macOS `/usr/sbin/lsof` + `psutil` identity verification + async `mcp` client).
  - `Playground/` (4 files): Sample `.uproject` + `.codex/config.toml` + `Build/Mac/...` + `Config/DefaultEditorPerProjectUserSettings.ini`.
  - `.agents/plugins/marketplace.json`, `tests/test_plugin.py` (13 unit tests), `README.md`, `LICENSE`, `.gitignore`.

---

## 3. Baseline Test Counts & Lint Findings

Executed on Windows 11 (`Python 3.12.10`, `pytest 8.4.2`, `ruff 0.17.6`, `mcp 2.3.0`, `psutil 7.2.2`).

| Repository | `unittest` Baseline | `pytest` Baseline | `ruff check` Baseline | Key Observations |
| :--- | :--- | :--- | :--- | :--- |
| `unreal-codex-bridge-main` | **225 passed / 0 failed** (7.852s, 24 modules) | **227 passed / 0 failed, 2 warnings** (8.30s) | **486 errors** (`101 UP006`, `75 BLE001`, `61 F401`, `51 I001`, `45 S110`, etc.) | Pytest collects imported helper `test_cube_spec` as 2 extra tests emitting `PytestReturnNotNoneWarning`. All 225 tests use mocked/local HTTP fixtures (zero live UE tests run). |
| `bridge-main` | **6 passed / 7 failed** (13 tests) | **6 passed / 7 failed** (5.72s) | **6 errors** (`3 I001`, `1 BLE001`, `1 SIM117`, `1 TRY004`) | `test_create_and_resolve_source_association` fails on Windows backslashes (`.\..\..\Source Build` vs `../../Source Build`). 6 `ProtocolTests` fail with `not enough values to unpack (expected 3, got 2)` due to `mcp==2.3.0` API drift vs pinned `mcp==1.30.0`, plus `/usr/sbin/lsof` macOS coupling. |
| `unreal-engine-skills-for-claude-code-plugin-main` | N/A (0 tests) | N/A (0 tests) | N/A (0 Python files) | No automated test suite; bash-only hook unsupported on native Windows PowerShell/CMD. |

---

## 4. Platform-Specific, Codex-Specific & Claude-Specific Coupling Map

### 4.1 Codex-Specific Components (Removed in Migration)
- `unreal-codex-bridge-main/.codex-plugin/plugin.json`, `.mcp.json`, `plugin.json`, `mcp.json`, `.agents/plugins/marketplace.json`, `AGENTS.md`, `AGENTS.unreal-codex.md`, `templates/config.toml.example`.
- `scripts/install.py`: Hardcodes `.codex-plugins/unreal-codex`, `.codex/config.toml` TOML injection, Codex marketplace schema, and omits `unreal-game` / `unreal-playtest` skills.
- `scripts/configure.py`: Writes `.codex/config.toml`.
- `scripts/doctor.py` & `scripts/platform_adapter/windows.py`: Requires `codex.cmd` / `codex.exe` on `PATH` and shells out to `codex mcp list --json` (`BLOCKED` whenever Codex CLI is absent).
- `scripts/editor_lifecycle.py`: `cmd_uninstall` edits `.codex/config.toml`.
- `skills/*`, `docs/*`, `benchmarks/*`: Prompt instructions referencing OpenAI Codex, ChatGPT desktop, and `@agentclientprotocol/codex-acp`.

### 4.2 Claude-Specific Components (Reference Only / Adapted)
- `unreal-engine-skills-for-claude-code-plugin-main/.claude-plugin/plugin.json`, `hooks/hooks.json` (`${CLAUDE_PLUGIN_ROOT}`, Claude `hookSpecificOutput` envelope), `hooks/unreal-context.sh` (`bash` shell dependency), and `ModelContextProtocol.GenerateClientConfig ClaudeCode` guidance.

### 4.3 macOS & Linux-Specific Components (Removed in Migration)
- `unreal-codex-bridge-main/scripts/platform_adapter/macos.py`, `scripts/validate_macos.py`, `tests/test_macos_adapter.py`.
- `scripts/platform_adapter/detect.py` & `base.py`: `Darwin` / `MacOSAdapter` factory branching and Xcode toolchain abstractions.
- `scripts/doctor.py`: `sys.platform == 'darwin'` and `UnrealEditor.app/Contents/MacOS/UnrealEditor` checks.
- `scripts/unreal_session.py`: `Darwin` `lsof` / `ps` listener inspection and `posixpath` macOS binary checks.
- `scripts/playtest.py`: `~/Library/Logs/Unreal Engine/...` macOS log path fallback.
- `.github/workflows/ci.yml`: `macos-latest` and `macos-15` matrix jobs + `validate_macos.py` step.
- `docs/integration/INSTALL_MACOS.md`, `CROSS_PLATFORM_ARCHITECTURE.md`, `CROSS_PLATFORM_TEST_RESULTS.md`, `research/CROSS_PLATFORM_INTEGRATION_RESEARCH.md`, macOS targets in `benchmarks/five_star_game/acceptance.json`.
- `bridge-main/Playground/Build/Mac/` and `/Users/Shared/Epic Games` / `/usr/sbin/lsof` in `editor.py` and `live.py`.

---

## 5. Existing Failures, Inconsistencies & Security/Hygiene Defects Found Upstream

1. **Hardcoded Private Local Machine Paths in Source & Tracked Reports:**
   - `unreal-codex-bridge-main/scripts/blueprint_mutation.py` lines 18–19 hardcode `DEFAULT_PROJECT = Path('D:/newpproject/UnrealCodexTest/UnrealCodexTest.uproject')` and `DEFAULT_ENGINE = Path('D:/UE_5.8')`.
   - `unreal-codex-bridge-main/scripts/gameplay_automation.py` lines 348–349 hardcode `'D:/newpproject/Test 1/textcube/textcube.uproject'`.
   - `unreal-codex-bridge-main/reports/` (`project_intelligence.json`, `project_digest.md`, `asset_dependencies.json`) and `docs/audits/ARC01_FUNCTIONAL_AUDIT.md`, `docs/ARC02_TEST_RESULTS.md`, `docs/ARC02_PERFORMANCE_REPORT.md` contain private local project paths and machine dumps.
   - `unreal-codex-bridge-main/tests/test_workflows.py` line 35 embeds a machine-specific user path in a test fixture string.
2. **Duplicate & Conflicting Plugin Metadata in Primary Repo:**
   - `unreal-codex-bridge-main` ships conflicting root (`plugin.json`, `mcp.json`) and Codex (`.codex-plugin/plugin.json`, `.mcp.json`) manifests, while `install.py` targets `.codex-plugins/unreal-codex` and copies only 3 of the 5 skills.
3. **Windows Loopback Verification Gap in `windows.py` vs `unreal_session.py`:**
   - `unreal_session.py::listener_identity` properly rejects non-loopback `LocalAddress` bindings from `Get-NetTCPConnection`, whereas `platform_adapter/windows.py::inspect_port_owner` parses `netstat -ano` matching `0.0.0.0` / `[::]` without rejecting wildcard/non-loopback bindings.
   - `windows.py` engine discovery does not inspect `LauncherInstalled.dat` or `HKCU\Software\Epic Games\Unreal Engine\Builds`, even though `skills/unreal-mcp/references/automatic-startup.md` documents both.
4. **Engine Version Check Rigidity:**
   - `doctor.py::check_engine` rejects UE 5.9 (`!= (5, 8)`), contradicting `README.md` and `windows.py` UE 5.9 support.
5. **Missing Project Creation Capability in Primary Repo:**
   - `unreal-codex-bridge-main` supports `detect`, `prepare`, `launch`, `connect`, `doctor`, `status`, `uninstall`, whereas `.uproject` creation (`create`) exists only in `bridge-main/plugins/gpt-astra-unreal/skills/unreal-game/scripts/editor.py` (which itself fails its relative association test on Windows due to backslash paths).
6. **Stale Documentation & Test Side Effects:**
   - `docs/ARC_STATUS.md` in `unreal-codex-bridge-main` reports v3.0.0 / 163 tests / Phase 3 PAUSED while the codebase actually has 225 tests and Phase 3/4 modules implemented.
   - Running `test_gameplay_automation.py` writes untracked journal files into `evidence/gameplay-runs/` inside the repository tree.
7. **Lint & Packaging Debt:**
   - `unreal-codex-bridge-main` has no `pyproject.toml`, relies on `sys.path` mutation in `scripts/`, and exhibits 486 `ruff check` findings plus 2 pytest `PytestReturnNotNoneWarning` warnings.

---

## 6. Reusable Unreal Functionality Selected for Preservation

All core Unreal Engine capabilities from `unreal-codex-bridge-main` (augmented with `create` from `bridge-main` and the `SessionStart` project-context pattern from `unreal-engine-skills-for-claude-code-plugin-main`) are preserved and refactored into `src/unreal_antigravity_bridge/`:

- **Windows Engine & Project Layer:** Multi-source Windows UE 5.8+ discovery, `.uproject` creation & safe plugin enablement, backed-up INI configuration, loopback listener guards (`guard_listener_overrides`), editor launch & lifecycle CLI (`detect`, `create`, `prepare`, `launch`, `connect`, `doctor`, `status`, `uninstall`).
- **Native MCP & Identity:** Pure standard-library loopback Streamable HTTP/SSE JSON-RPC 2.0 client (`Client`), `UnrealSession` dynamic toolset discovery (`list_toolsets`, `describe_toolset` / UE 5.9 variants, `call_tool`), JSON schema validation, and two-factor Windows process + `LogsToolset` identity verification.
- **Project Intelligence & Dependency Graph:** Read-only scene/asset/Blueprint inspection, Tarjan's SCC cycle detection and blast-radius analysis, SQLite + FTS5 persistent project index with `mtime` incremental updates, sub-10ms deterministic retrieval, and token-budgeted project digests.
- **Blueprint Intelligence, Authoring & Safety:** S-expression DSL tokenizer/AST parser/cyclomatic complexity, bounded declarative Actor Blueprint spec validator, deterministic DSL codegen, `AssetLock` + durable journaled mutation, semantic verification, `EditorStateGuard`, `LevelTransaction`, `AutoSaveManager`, `GameplayAutomationEngine` with `ErrorRecoveryManager`, `playtest.py` PIE runner, and `live_test.py`.
