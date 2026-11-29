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
