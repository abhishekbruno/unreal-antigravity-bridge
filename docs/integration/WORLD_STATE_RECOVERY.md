# Native world-state and plan recovery

The optional `unreal/AntigravityWorldState` editor plugin adds one read-only native
tool: `AntigravityWorldState.BridgeWorldStateToolset.GetWorldState`. It uses the
existing ToolsetRegistry and local MCP server. No inference service, key, network
client or paid dependency is introduced. Source is covered by the repository MIT
license; Unreal Engine remains an existing host prerequisite under its own terms.

## Supported boundary

Writes require a single persistent, non-partitioned world, no streaming levels,
no external actors or actor folders, no externally packaged world subobjects and
no unrelated dirty packages. Unknown/missing fields fail closed. The initial map
must be saved and clean. A `.umap` snapshot is recovery evidence, not an automatic
rollback mechanism. Partitioned and multi-level worlds remain unsupported.

The plugin returns a random module-lifetime editor identifier and a random ID for
each live world object. IDs change after editor restart, module reload or world
replacement. These are lifecycle identifiers, not credentials. The bridge also
continues to verify the listening editor process and project logs.

## Build and installation

Build with `scripts/build_world_state.ps1 -EngineRoot <engine directory>
-OutputDirectory <new output directory>`. It uses the existing engine's local
UnrealBuildTool and explicitly disables remote UBA, XGE, FASTBuild and SNDBS. UE 5.8
still uses its UBA executor locally with detouring disabled. The script writes
a `compiled_not_tested` result containing the DLL hash on success. It does not run
tests, download dependencies or install the resulting plugin.
The local Unreal C++ build prerequisites are required; do not purchase or install
paid tooling. Copy the built plugin into the target project's `Plugins` directory
only after reviewing the build output. Back up `.uproject` before enabling the
plugin. Preserve dirty work before any editor restart. The bridge does not alter
the engine installation or enable remote Python execution.

Missing/unbuilt native support keeps mutation disabled. Native compilation and
runtime acceptance must be recorded separately; source presence is not evidence
of a functioning tool. Windows ARM64 remains uncertified.

## Version 2 plan contract

Version 1 plans remain one-dispatch-only. Version 2 adds `postconditions`, an array
with one nonempty assertion group per operation. Assertions have these exact keys:
`toolset_name`, `tool_name`, `arguments`, `expected`. Permitted reads are actor label,
actor transform, object properties and the approved map's dirty flag. Object reads
must target the approved level. Results use exact JSON comparison; property JSON
strings are decoded first. All earlier assertions must remain true, so plans must
not use assertions intentionally invalidated by later steps. Author assertions to
prove the intended effect, not merely an unrelated fact about the map.

After dispatch the journal becomes `requires_reconciliation`, even when transport
returns normally. Invoke the gateway entry point separately with the same project,
engine, endpoint, approved plan and digest plus `--reconcile-only`. This operator
command performs reads and updates the local journal; it cannot dispatch edits.
Reconciliation is not an MCP tool and cannot be requested by a model through MCP.

Reconciliation verifies lifecycle identity and every prior approved assertion.
It marks an intermediate step `ready` or the final step `complete`. Before the next
dispatch, those assertions and world identity are checked again. A timeout leaves
the journal `dispatched`; that uncertainty cannot be automatically reconciled or
replayed. A changed world also requires a new reviewed plan based on inspected
state. Keep the old journal and snapshot; never delete or edit them to bypass a
refusal.

This is not an atomic native transaction: checks and dispatch are separate MCP
calls. Do not concurrently edit the world while an approved plan is executing.
Live acceptance and regression tests remain necessary before release certification.

## Current build checkpoint — 2026-12-05

The missing .NET Framework 4.8 SDK has now been installed through Microsoft's
signed installer with user authorization (exit 0). The native extension compiled
and linked successfully with remote executors disabled after correcting the
UE 5.8 `RaiseScriptError` signature. The built plugin was copied into the disposable
project and enabled with a timestamped `.uproject` backup. No tests ran.
See [build prerequisite audit](BUILD_PREREQUISITES.md).

The reopened editor advertises the new toolset through native MCP. A read-only
activation check returned the documented field names and confirmed the disposable
ARC01 map is clean, single-package, not playing and has zero streaming levels.
The updated Antigravity bundle is installed and enabled with its default read-only
gateway. This establishes native discovery, not recovery or gameplay acceptance.

### Earlier failed attempt (historical)

The local BuildPlugin attempt stopped in Unreal's `SwarmInterface` rules before
compiling this extension: no .NET Framework SDK installation directory was found
(Unreal requires version 4.6 or newer). The existing MSVC toolchain was found.
No dependency was installed. No native DLL was produced or installed, and neither
the C++ automation case nor the Python regression cases were run.

Unreal's default build accelerator briefly reported a listener on all interfaces;
the failed build exited and no listener remained on its reported port. Future
builds must disable that accelerator or configure it for local-only execution.
The bridge itself adds no networking to this native module.
