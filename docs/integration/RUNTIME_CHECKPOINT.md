# ARC 01 runtime certification checkpoint

Updated 2026-12-05 (Asia/Calcutta). Status: **PARTIAL**.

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
