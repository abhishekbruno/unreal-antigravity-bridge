# Persistent operator review plan

Goal: proposal -> visible human review -> exact guarded execution -> verification,
without manual digest copying or per-plan gateway restarts. Windows/Python stdlib,
SQLite, existing authenticated Antigravity and localhost Unreal only. Budget INR 0.

Architecture decision: use a native local Windows approval window (Tk bundled with
Python), independent of the model and MCP request arguments. Do not guess an
Antigravity-specific approval callback or trust an `approved` boolean. Existing
default inspection gateway stays read-only. Operator review mode is explicit opt-in.

- [ ] Add local immutable proposals and SQLite lifecycle. A proposal is never an
  approval. Freeze bytes/digest, validate against existing MutationPlan, scope to the
  selected project/engine, and use unique proposal IDs with durable status.
- [ ] Before review, verify clean single-package world and session identity. Display
  complete plan, digest, selected project, level and explicit save-operation count.
  Approve requires a human click; Reject, close, timeout and UI failure deny.
- [ ] Recheck digest and editor/world after approval. Dispatch only the frozen plan
  through MutationPlan, reconciling each returned operation. Unknown outcome, prior
  consumed journal, altered proposal and duplicate review cannot replay edits.
- [ ] Add opt-in MCP proposal/review tools. No MCP tool grants approval, and no
  approval flag is accepted. Keep old exact-plan launcher and default reads intact.
- [ ] Tests first: reject/no edits, expired/changed-world/changed-file denial,
  successful exact sequence, duplicate and uncertain-dispatch refusal, and default
  read-only gateway isolation. Native operator interaction remains a separate gate.

Scope: this is a native Windows review window, not an embedded Antigravity panel.
The same-user OS/desktop is trusted, as with the existing operator CLI. No claim of
protection against a compromised local user account or forged OS input is made.

Cube benchmark passed via actual Antigravity native MCP. Its map must remain
unsaved. Do not run new scene mutations on that dirty map or silently save/reload it.
