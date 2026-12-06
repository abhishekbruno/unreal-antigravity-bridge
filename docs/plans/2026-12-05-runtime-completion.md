# Runtime completion plan

Authority: the 2026-12-05 renewed master directive explicitly resumes testing and
requires continuing toward all gates. The â‚¹0 additional operating budget persists.
Baseline: consolidated branch arc/01-runtime-certification at b3ddfdf.

## Decisions

Reuse the existing package, transaction machinery, native MCP client and tests.
Do not reopen completed unrelated-history reconciliation. Native installation has
now succeeded outside the read-only sandbox; no ACL/security setting was changed.
Default gateway remains inspection-only. Write access must come from a reviewed,
immutable exact-operation plan, not tool annotations, free-form prompts or a
blanket allow-mutation flag. Persist uncertain dispatches and prohibit replay.

## Ordered work

1. Complete native plugin configuration and document actual activation evidence.
2. Add bounded plan-authorized gateway mutations with project/engine identity,
   expected-level checks, exclusive locks, durable intent and replay refusal.
   Test mismatched digests, altered arguments, wrong identity/level, duplicates,
   interrupted writes and unapproved generic/destructive operations first.
3. Exercise discovered scene/material operations through that boundary in the
   disposable project; save/reopen and verify exact resulting state.
4. Verify existing indexing/dependencies, Blueprint generation and gameplay core
   progressively; implement only gaps demonstrated by actual native schemas.
5. Complete recovery/security/production benchmarks and package reproducibly.
   Keep unsupported/unverified features disabled; never certify absent evidence.

## Progress ledger

- 2026-12-06 later: native Antigravity MCP read and SessionStart context passed.
  Native world-state automation passed. Live SQLite incremental indexing passed.
  Proximity-door Blueprint compiled/saved and rotated 90 degrees on actual PIE
  pawn entry. Fixed event-category DSL generation and false authoring evidence.
- Ruling: the full gameplay acceptance fixture will reuse DefaultPawn movement,
  native Blueprint graphs and engine basic shapes in the disposable test project.
  Use three proximity objectives, a damage obstacle, health, win/loss, restart and
  visible instructions/status. No downloaded assets, external services or new
  runtime dependencies. Validate real state transitions, not just log keywords.


- 2026-12-06: User authorized testing. Full suite 307 passed, Ruff clean. Live guarded
  spawn, transform/material, save/reload, PIE startup/shutdown and clean logs passed.
  Antigravity read-only inference attempt timed out; skill/hooks still unverified.
  Earlier entries below record previous states, not current blockers.

- Latest: missing .NET Framework 4.8 SDK installed with user authorization. Native
  extension compiled and installed; real MCP discovery and read-only world state
  confirmed. Updated native Antigravity bundle installed, enabled and read-only by
  default. No tests ran; mutation/recovery and gameplay acceptance remain open.

- Native strict validation passed on prepared current bundle.
- Native install passed: 5 skills, 3 rules, 1 MCP server, 1 hook group; disabled
  until the three local configuration variables are supplied.
- No paid inference, API credentials, cloud hosting or billing changes introduced.
- Subsequent native configuration completed; plugin listing reports enabled.
- Added source for the optional native world-state toolset, strict gateway consumer,
  version 2 postcondition checks and operator-only reconciliation. Compilation is
  blocked by the missing .NET Framework SDK dependency; no native binary installed.
  Python lint passes. Regression and native automation cases added but not run.
- Review of `76c1813` found map-only snapshot coverage and unsafe partial-plan
  continuation. Source now blocks unknown world coverage and requires reconciliation
  after dispatch. Native World properties do not expose streaming-level state, so
  scene writes remain unsupported on the inspected runtime pending a native read
  capability and postcondition reconciliation. Added regression cases are unrun.


## Gameplay acceptance implementation steps (2026-12-06)

Design decision: a fixed native Blueprint arena at world X=5000..6300 in the
existing disposable single-package map. Reuse DefaultPawn movement and engine
basic shapes. Three beacon zones, central damage zone, exit, health/score/state,
R restart, and persistent on-screen instructions/status. No external assets.
The existing proximity door is a separate interaction benchmark.

- [x] Add fixed graph generator and strict acceptance boolean contract in
  `automation/arena_benchmark.py`, with failing-then-passing unit checks.
- [ ] Create/compile/save isolated arena Blueprint through discovered native tools;
  keep per-operation journal and refuse overwrite/replay of uncertain creation.
- [ ] Construct floor/walls/beacons/hazard/exit/manager through exact scene plans;
  save/reopen, check native world coverage and fixture state.
- [ ] In PIE read the real player and game-manager state. Verify movement,
  damage/loss/reset, objective progress/win/reset, visible UI and clean shutdown.
- [ ] Reopen editor to prove saved assets and repeat critical runtime checks.
- [ ] Run full regression, security/recovery and packaging/install/removal gates;
  final review, truthful documentation and reproducible uncertified/RC artifact
  depending on actual remaining gates. No automatic publication.

Live working artifacts and logs are under
`D:/work/bridge-antigravity/live-verification/runtime-2026-12-06/`.
