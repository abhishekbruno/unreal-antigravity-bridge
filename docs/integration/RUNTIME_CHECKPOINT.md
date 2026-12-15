# Current checkpoint — 2026-12-07

Status: PARTIAL / UNCERTIFIED. This entry supersedes the historical entries below.

- Baseline inspected: `080c60e`, branch `arc/01-runtime-certification`.
- Fixed material-plan reconciliation to admit only exact packages returned by
  completed prior creation steps. Future targets, unrelated dirty packages,
  mismatched creation results and existing material assets remain blocked.
- Regression: 360 passed in 14.56 seconds. Ruff lint and format checks passed;
  strict plugin validation has zero errors/warnings; pip check passed.
- These are local/mock results, not live material or gameplay certification.
- Resumed Cube.uproject with UE 5.8 (PID 21636), verified process/project identity,
  native MCP discovery and read-only world state at 127.0.0.1:51022. Active level
  /Temp/Untitled_1 is clean, with PIE stopped; not yet single-package eligible.
- Corrected 122-file plugin package installed successfully through native agy CLI.
  Two independent builds have identical SHA-256:
  b05972fb9a0e36a7da8a685269d15b54400f2806e23dbbc11e05b6011cc2be49.
  Installed stdio gateway exposes 13 tools. Actual human bootstrap approval passed.
- Human-approved five-cube plan (6 operations) and material plan (4 operations)
  both completed through the installed guarded stdio gateway. Exact labels,
  transforms, material color/assignment and saved state survived a real map reload.
- Native Antigravity inference verified the updated tools, clean world and completed
  material proposal (conversation f4108d8e-41f2-4476-a3e1-b83211fd3978).
- Arena fixture reopened in the original BridgeVerification project without saving
  it. Startup, damage, loss and clean shutdown passed. Runtime RestartRequested
  property is not writable through ObjectTools; keyboard restart acceptance pending.
  A second PIE session is active for actual player input verification.
- Earlier cube benchmark evidence records completed execution and no map save:
  `live-verification/cube-operator-approval-20261206/cube-verification.json`
  (relative to the parent workspace). The older pending-approval entry below is
  historical and must not be used to replay the plan.
- Remaining gates: full human-playable arena acceptance, clean-room
  installation/removal and certification. No paid services or remote publication.

---

# Latest interactive operator review checkpoint — 2026-12-06

Completed source implementation of interactive native operator review, decoupled
execution/reconciliation, and explicit dirty-level resolution (`operator_review.py`,
`review_window.py`, `inspection_gateway.py`, `mutation_plan.py`, `plan_assertions.py`,
`mcp_config.json`, `skills/unreal-mcp/SKILL.md`).

- Offline validation: `339 passed` (`pytest -q`), `ruff check` clean,
  `ruff format --check` clean (108 files), `pip check` clean,
  `validate_plugin.py --strict` valid (`0` errors, `0` warnings), Windows Tk modal
  smoke check passed, deterministic source archive built (`uab-0.1.0.zip`).
- Live read-only UE 5.8.4 stdio check (`scripts/inspection_gateway.py --operator-review`
  against `127.0.0.1:51021`): exposed all 8 review/lifecycle tools (`<= 20` chars),
  reported `ARC01_TestLevel` as dirty (`world_clean: false`), denied direct `call_tool`
  mutation, and rejected model-supplied `"approved": true` with `-32602`.
- Reinstall & 5-cube benchmark blockers:
  1. `agy.exe plugin install` returned exit 1 (`The process cannot access the file because
     it is being used by another process`) while active Antigravity `language_server.exe`
     / `agy.exe --hub` child `python.exe` gateway processes held handles in
     `~/.gemini/config/plugins/unreal-antigravity-bridge/`. Closing
     Antigravity (or those child gateways) before running `agy plugin install` and
     reopening Antigravity is required so the installed native plugin activates with
     `--operator-review`.
  2. Live UE 5.8.4 `ARC01_TestLevel` remains dirty (from earlier unsaved cube edits).
     After plugin reload, `resolve_dirty_level` -> operator Save/Discard click ->
     `propose_scene_plan` -> single `request_plan_review` click -> `execute_scene_plan`
     + readback verification completes the 5-cube pyramid acceptance benchmark.

---

# Latest priority: explicit cube operator approval — 2026-12-06

User redirected work to the native creation workflow and requires approval before
cube mutation. Other gameplay work is deferred. Editor was stopped; launched the
requested project/map and verified clean world. Fresh Antigravity list_toolsets,
describe_toolset and get_current_level succeeded. Reinstalled current guarded
plugin; default remains read-only. Full suite: 316 passed; Ruff clean, 143 files.

Existing Antigravity_Test_Cube is at (0,0,150), scale (1,1,1). Proposed plan preserves
it by label rename, then creates the requested new cube at (0,0,200), scale (2,2,2).
NOT approved, registered or executed. No save authorized.
Digest: f31c61785e4e9a94e38f3232758ffc70cb0236e489343ed755e378892908e3d0.
Review and exact commands: D:/work/bridge-antigravity/live-verification/cube-operator-approval-20261206/OPERATOR_REVIEW.md.
Phase 1 PASS; phase 2 PARTIAL PASS; phase 3 BLOCKED pending explicit approval;
phase 4 PARTIAL PASS, investigation only.

Previous arena Blueprint compiled/saved; arena scene and labels completed their
plans before this priority change. Gameplay state acceptance is not yet run.

---

# Additional live gates — 2026-12-06

- Antigravity native inference successfully called the installed inspection gateway
  and returned the exact active level. Session-only permission allowed that gateway's
  `call_tool`; no global permission change or skip-permissions flag was used.
  Evidence: `antigravity-native-read-scoped.json` in the local evidence directory.
  Permission syntax verified against https://antigravity.google/docs/cli-permissions.
- A fresh Antigravity session including the disposable project directory received
  the expected SessionStart hook context. Evidence: `antigravity-hook-context.json`.
- Native Unreal automation: `Antigravity.WorldState.ReadDoesNotModifyWorld` passed,
  1/1, no errors/warnings. Evidence: `native-world-state-test.json`.
- SQLite live indexing: 1 map, 17 actors, 11 dependency links; second scan skipped
  unchanged map. Timings 3.711s / 3.584s. Evidence: `index-evidence.json`.
- Blueprint authoring smoke compiled/saved. Its previous success report incorrectly
  equated cached `load_asset` with disk reload/runtime. Fixed with a failing-then-passing
  regression; authoring now reports `editor_readback_verified` only.
- Added a proximity-door specification using discovered native rotation node id.
  Live benchmark exposed lost overlap-event category in DSL generation. Fixed with
  regression; repaired only the isolated empty failed graph, preserving the journal.
  Native vector readback uses lowercase fields; corrected benchmark expectation.
- Door and cube compile/save verified. Initial stationary overlap did not execute
  the door event. Actual PIE pawn movement out and into trigger changed door yaw
  0 -> 89.99999999999999 degrees; stopped PIE verified. Evidence:
  `blueprint-compiled-saved-evidence.json`, `door-runtime-state-evidence.json`.
- Native `get_node_type_pins` discovery dirtied the inspected smoke Blueprint; graph
  was reverified before saving. This tool is NOT in the read-only gateway allowlist.
- Latest targeted tests: 32 authoring/door checks and 18 evidence/mutation checks
  passed (overlapping subsets). Full 307 result below predates latest Blueprint fixes.
- Gameplay remains incomplete; door disk persistence still needs restart verification.

---

# Latest verification — 2026-12-06

- User explicitly authorized resuming local regression, security and gameplay tests.
- Full suite: **307 passed in 14.80s**. Ruff check passed; 139 files formatted.
- Fixed corrupt result-journal validation to run before dispatch; four regressions
  first failed, then passed as part of the full suite.
- Real UE 5.8.4: digest-bound cube spawn/save and transform/material/save plans each
  reconciled successfully. Reload changed the native world identity; exact transform
  and DefaultMaterial assignment persisted. All world packages clean after reload.
- Explicit PIE start and stop verified; no runtime errors or warnings in the bounded
  session. **Gameplay acceptance false**: this fixture is not the complete game.
- Local evidence: `D:/work/bridge-antigravity/live-verification/runtime-2026-12-06/`
  (`spawn-evidence.json`, `transform-material-evidence.json`, exact plans and scripts).
- Existing Antigravity trial account reports 100% weekly/five-hour quota. Native CLI
  read-only skill/MCP check reached inference but timed out after 50s; activation and
  hooks remain unverified. Conversation: `82d36e1b-0e40-45ff-926e-6bf718e8d1a0`.
- No API keys, paid inference endpoints, billing changes, remote push or release.
- Older entries below are historical; their no-test restriction is superseded.

---

# ARC 01 runtime certification checkpoint

Updated 2026-12-06 (Asia/Calcutta). Status: **PARTIAL**.

## Release hardening continuation

- Added deterministic source-only ZIP packaging with hashes and an explicit
  UNCERTIFIED manifest. Antigravity strict ZIP validation succeeded on the second
  prepared archive; archive content hashes matched. This is packaging evidence,
  not regression, recovery or gameplay certification.
- Removed installer direct-HTTP fallback; preflight now checks source gateway and
  project INIs before enabling MCP/autostart. Loopback changes have backups.
- Listener parameter matching is now case-insensitive and rejects duplicate aliases,
  matching the relevant Unreal parsing behavior without accepting ambiguous entries.
- Rejects parented spawns until their wider snapshot effects are supported.
- PIE now requires explicit engine/project identity, definite state transitions and
  no retry after an uncertain start. Gameplay pipeline does not report SUCCESS for
  failed or unverified gameplay. New regression cases remain unrun.
- Full-tree Ruff checks pass. Test-run permission is awaiting an explicit answer;
  all final acceptance gates remain open as listed in RELEASE_READINESS.md.

## Installation and successful native build

- User authorized installing the missing prerequisites. Microsoft's signed
  Visual Studio Installer added the .NET Framework 4.8 SDK; exit code 0, with
  header, library and registry registration confirmed. No reboot or paid service.
- Fixed the native error-reporting call to use the actual UE 5.8 signature.
  The local build completed successfully and produced the editor DLL.
- Installed into the disposable project's `Plugins/AntigravityWorldState` and
  backed up `.uproject` before enabling it. Binary SHA-256:
  `c97eda070033748ef5d212099bb1e605ba36f96110d6f1c08c93db2f5fc15800`.
- The earlier editor process was no longer running when checked; reopened its
  saved ARC01 map to load the installed extension. No running editor was killed.
- Added a repeatable local build script and dependency audit. Test runs remain
  paused.
- Native runtime discovery succeeded: `AntigravityWorldState.BridgeWorldStateToolset`
  advertises `GetWorldState`. Its real read-only result identifies the ARC01 map,
  reports single-package coverage, zero streaming levels, stopped PIE and an empty
  dirty-package list. The actual schema matches the Python consumer's field names.
  Evidence: sibling `live-verification/runtime-2026-12-05/native-world-state-activation.json`.
- Reinstalled the updated Antigravity bundle through `agy plugin install` (success;
  existing installation replaced). Native listing still reports enabled 0.1.0.
  Installed world-state and mutation-plan sources match the workspace. Build-script
  text also matches (line endings differ). Configuration retains the stdio gateway
  and supplies no approved mutation plan, so the default remains read-only.
- Full Antigravity-driven inference/skill/hook execution and mutation/reconciliation
  acceptance remain unverified. No test suite, PIE session or scene edit was run.

Build log: sibling `native-world-state-build-20261205/local-build-fixed.log`.
See [prerequisite audit](BUILD_PREREQUISITES.md). This supersedes the missing-SDK
blocker recorded in the historical sections below.

## Newest continuation — native capability and reconciliation implemented in source

- Added optional `unreal/AntigravityWorldState`: read-only native toolset reporting
  editor/world lifecycle identity, single-package coverage and dirty packages.
  Original C++ source uses installed Unreal APIs; engine files are unchanged.
- Replaced the unreadable World-property probe with a strict consumer of that
  toolset. Missing native support still refuses mutation.
- Added version 2 plans with digest-bound read postconditions and an operator-only
  `--reconcile-only` command. Reconciliation never dispatches edits. Restart,
  world replacement, failed postconditions and uncertain outcomes remain blocked.
  Assertions are rechecked before the next approved dispatch.
- Included optional native source and its license in staged Antigravity bundles;
  staging does not enable or install the editor extension.
- Added Python regression cases and a native read-only automation case. No tests
  ran. Targeted Python lint and diff whitespace checks passed.
- Attempted a local native build using existing tools. Unreal failed in the
  SwarmInterface dependency rules because no .NET Framework SDK 4.6+ installation
  was found, before extension compilation. MSVC is present. No new dependency,
  DLL installation, live scene mutation, inference or paid service was used.
- Build output is in the sibling `native-world-state-build-20261205` directory;
  the Unreal AutomationTool log records exit code 8. A briefly reported build
  accelerator listener had exited when checked; future builds must disable UBA.

Next build prerequisite: the free .NET Framework SDK required by this Unreal
installation. Then compile and inspect native discovery before any write use.
Live acceptance remains paused under the no-test-runs instruction. See
[contract and build notes](WORLD_STATE_RECOVERY.md) for limits and recovery usage.

## Latest continuation — supersedes earlier installation status below

- Started from `76c1813` on `arc/01-runtime-certification`; preserved existing work.
- Native installation and the three local variables are configured. A fresh native
  plugin listing confirms version 0.1.0 enabled. The installed bundle still uses
  the earlier read-only gateway; source edits have not been installed over it.
- Unreal and Antigravity are running. Read-only MCP inspection returns the saved
  ARC01 level. No scene edits or gameplay/test runs occurred in this continuation.
- Native `ObjectTools.list_properties` exposes only `thumbnailInfo` for the World;
  `get_properties(StreamingLevels)` fails as unreadable. The persistent Level
  exposes `bUseExternalActors` and `bUseActorFolders`, but these alone cannot prove
  that a `.umap` snapshot covers the complete world.
- Source now refuses mutation when that coverage is missing, unknown or includes
  external actors, folders or streaming levels. Current UE 5.8.4 therefore remains
  inspection-only. This is a safety restriction, not completed write support.
- After a dispatched operation, the durable journal requires reconciliation.
  Existing partially consumed `ready` journals are also refused. No automatic
  continuation after restart or same-process world reload is allowed.
- Added regression cases for missing/unknown coverage, external packages and
  partial-plan resumption. They have not been run. The recorded 258 passes apply
  only to the earlier source. Diff whitespace inspection passed.
- No inference, API keys, dependencies, billing changes or remote pushes were used.

Required next implementation: a native read capability for loaded/streaming levels,
external packages and world lifecycle identity, followed by postcondition-based
reconciliation. Do not delete journals or snapshots to bypass a refusal. Full
native skill/hook, scene, Blueprint, gameplay and packaging gates remain open.

## Historical checkpoint (retained for evidence provenance)

## Current repository state

The continuation began with a clean working tree on `arc/01-runtime-certification`,
commit `bc6393f`. Consolidation was merged in PR #1 (`da9b9f8`). The recorded
246-test result belongs to the prior verification pass and was not rerun.
The earlier gateway reinstall issue is already fixed in the consolidated source;
do not reapply the old patch or restart branch reconciliation.

## Existing evidence recovered

These files were read from the sibling `../live-verification/` directory. They
were produced during the 2026-12-03 session, before the current branch's final
stabilization. They prove those earlier observations, not current runtime state.

| Evidence file | Recorded result | Scope |
| --- | --- | --- |
| `connection.json` | MCP initialization, editor process/log identity, dynamic toolsets | Real UE 5.8.4, local Python client |
| `smoke.json` | Refused unsaved startup map | Safety guard, expected refusal |
| `smoke-saved-template.json` | PASS; cube verified after map save and reload; 51,402-byte map | Real scene persistence |
| `pie.json` | PIE start/stop; no captured interval errors/warnings; gameplay acceptance false | Runtime smoke only |
| `pie-explicit-state.json` | `before=false`, `running=true`, `after=false` | Explicit live PIE state |
| `gateway.json` | Initialize, level read, mutation denied | Local stdio gateway to real Unreal |

The startup editor exited during UI handling in the earlier session. A new editor
then opened the saved engine template before the successful persistence run.
The first refusal must not be described as a successful save or discarded evidence.

Native `agy` 1.5.20 strict validation passed in that session. Installation of the
configured disposable bundle failed at the final rename into the user's native
plugin directory with `Access is denied`. No native skill/hook activation was
established. On 2026-12-05, reading the filesystem confirmed that the expected
installed plugin directory is absent; no installation retry was performed.

## Work continued without tests

- Reconciled the checkpoint with existing live evidence and the completed merge.
- Corrected installation guidance to use the read-only stdio gateway, not direct
  HTTP registration that bypasses its identity and capability controls.
- Distinguished staging files from actual native installation and activation.
- Preserved the mandatory additional operating budget of ₹0.

No tests, validators, editor launches, MCP calls, inference, paid APIs, dependency
installs, billing changes, remote pushes, or permission changes ran in this
continuation. Reading JSON evidence does not constitute rerunning its checks.

## Remaining gate and resumption order

1. Diagnose the native install destination rename failure without taking ownership,
   changing ACLs, disabling security controls, or assuming administrative access.
2. Install through the native Antigravity plugin mechanism; staging `.agents` files
   alone is not evidence of native activation.
3. Configure `UNREAL_PROJECT`, `UNREAL_ENGINE`, and `UNREAL_ENDPOINT` with the intended
   local project, engine and discovered loopback endpoint. These are not API keys.
4. When test execution is authorized again, verify installation, skill/hook
   activation and the gateway read/deny path on the current merged commit.
5. Keep mutation disabled in `InspectionGateway`. A reviewed permission-enforcing
   write path and the remaining material/Blueprint/gameplay/persistence benchmarks
   are still required before full release certification or ARC advancement.

If available Antigravity free quota is exhausted, persist this checkpoint and stop.
Do not switch to paid inference or infer billing safety from a signed-in account.
