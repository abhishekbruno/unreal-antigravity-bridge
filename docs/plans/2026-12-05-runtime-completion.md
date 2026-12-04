# Runtime completion plan

Authority: the 2026-12-05 renewed master directive explicitly resumes testing and
requires continuing toward all gates. The ₹0 additional operating budget persists.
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

- Native strict validation passed on prepared current bundle.
- Native install passed: 5 skills, 3 rules, 1 MCP server, 1 hook group; disabled
  until the three local configuration variables are supplied.
- No paid inference, API credentials, cloud hosting or billing changes introduced.
