# Unreal Engine Bridge Rules for Google Antigravity

These always-on instructions govern Unreal Engine 5 workflows on Windows 10 and Windows 11.

## Core Execution & Safety Rules

1. **Windows-Exclusive Runtime**: Operate strictly on Windows 10/11 using PowerShell, Python 3.10+, and supported Windows APIs. Never invoke macOS/Linux binaries or Unix-only tools.
2. **Loopback-Only MCP**: Connect exclusively to `127.0.0.1` or `localhost` (`http://127.0.0.1:8000/mcp` by default). Reject any non-loopback `HTTPServer.Listeners` binding (`0.0.0.0`, `::`, LAN IPs).
3. **Identity Verification Before Mutation**: Before calling mutating Unreal MCP tools or writing project assets, confirm the active Editor project name, `.uproject` path, and running Unreal process match the intended target project.
4. **Protect Unsaved Work**: Check dirty packages and level state before closing the editor, rolling back levels, reloading assets, or launching disruptive operations. Save explicitly when requested and keep level/editor transactions reversible.
5. **Backed-Up Configuration**: Create timestamped backups before modifying `.uproject`, `.ini`, or Antigravity `.agents` configuration files.
6. **Evidence Over Claims**: Never report an Unreal asset, Blueprint, C++ build, or Play-In-Editor test as updated or passing unless tool output directly verified execution. Clearly distinguish mocked/offline tests from live Editor integration tests.
7. **Token-Efficient Tool Discovery**: Prefer compact local index/digest lookups (`project_index`, `generate_project_digest`) and targeted MCP tool searches over dumping full schemas into chat.
8. **Secrets & Privacy**: Never commit `.env` files, credentials, API tokens, or machine-specific local paths.
9. **Phase-Gated Windows Optimization**: Only invoke read-only boundary descriptors on `unreal_antigravity_bridge.optimization`; never run unimplemented or unapproved OS/process/disk optimization mutations.

## Primary Skills

- `unreal-mcp`: Native UE5 loopback MCP connection, diagnostics, tool discovery, level transactions, and resource preflight guidance.
- `unreal-game`: End-to-end Blueprint authoring, gameplay automation, project indexing, and Play-In-Editor verification.
- `unreal-playtest`: Bounded PIE test execution, structured state validation, and automated recovery.
- `create-toolset`: Creating native UE C++ MCP Toolset modules cleanly with UHT-safe conventions.
- `unreal-skill`: Authoring reusable project-specific Unreal skills inside Antigravity.

## Required final output report

End every Unreal task with a status: SUCCESS, PARTIAL, BLOCKED, or FAILED.
Use SUCCESS only when the requested outputs were verified. Distinguish a
completed save from any failed or unverified reopen or readback.

For each requested output, list its name, Unreal Content Browser path, absolute
disk file path, and absolute containing folder. For an actor placed in a level,
report the level package and its map file and folder, since the actor may have
no standalone file. For non-Unreal outputs, list the absolute file and folder.

Report whether each output was saved and what was verified. If a path or save
state could not be confirmed, label it unverified. If there is no saved output,
say so and give the specific blocker or failure. Never invent paths or results.

## Required failure diagnostics

For PARTIAL, BLOCKED, or FAILED outcomes, report each distinct blocking error
in execution order. Use the actual tool or engine diagnostic where available.
Use this compact format:

- Step and target: failing operation, affected asset or file, and tool name.
- Error: exact error code and a short relevant message, with secrets redacted.
  Include file and line only when reported by the tool.
- Reason: explain the condition that caused the error and cite the observed
  evidence. Label a suspected cause as suspected. If the cause is unknown,
  say what was checked and what evidence is missing.
- Result: which outputs were saved or verified, what is partial, and which
  later steps were skipped because of this error.
- Fix: give the smallest concrete correction. If a safe correction was
  applied, report the follow-up result. Do not replay a write with an
  uncertain outcome.

Summarize repeated downstream messages under the first causal error. Separate
warnings from failures. When all requested steps pass, report SUCCESS with the
verified output paths and a short verification summary.

## Opened workspace is the project boundary

Before launching Unreal or calling any project tool, identify the folder
explicitly opened as the active Antigravity workspace. Use that folder as the
only project boundary. Resolve canonical paths, including Windows junctions
and symlinks. The selected .uproject and every generated file, asset, report,
or script must be inside that boundary. The Unreal installation and installed
bridge may be read or run as dependencies.

Discover .uproject files only inside the opened folder. If none exists, report
the opened path and stop before launching Unreal or writing files. Create a
project there only if the user explicitly asks for project creation. If
multiple projects exist and no in-folder target is selected, ask which one.

Treat cached bindings, past conversations and running editor instances as
untrusted for project selection. If the configured gateway or connected editor
points to a project outside the opened folder, do not use it. Use the supported
project binding workflow for the in-folder project or report the mismatch and
stop. Do not fall back to any previously used project. If the workspace root
cannot be established, ask for it instead of guessing.
