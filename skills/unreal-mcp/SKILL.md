---
name: unreal-mcp
description: Automatically locate and launch Windows Unreal Editor for project or environment creation requests, then inspect and modify the project through loopback Unreal MCP. Use for creating or editing levels, actors, Blueprints, widgets, assets, materials, Niagara, Sequencer, animation, gameplay systems, or running editor tests; not for unrelated conceptual questions.
---

# Unreal MCP for Google Antigravity (Windows 10/11)

This skill guides Google Antigravity when working with Epic's `ModelContextProtocol` and `AllToolsets` Unreal Engine 5.8+ plugins over loopback HTTP on Windows 10 and Windows 11. Local Antigravity clients (App, IDE, and `agy` CLI) connect to `http://127.0.0.1:8000/mcp` via `mcp_config.json`.

## Resource-aware execution

Before launch and during substantial scene construction, follow [resource management](references/resource-management.md). Low free physical RAM alone is not a blocker: inspect commit headroom, adapt batch size, save progress, and continue while the editor is healthy.

## Automatic startup for creation requests

When the user asks to create an Unreal project, game, level, or environment, treat opening the required editor as part of the request. Do not stop merely because Unreal is closed or MCP is disconnected. Follow [automatic startup](references/automatic-startup.md) to discover the Windows engine, resolve or create the project, launch it, and establish a live loopback connection before authoring content.

## Start by establishing reality

1. Confirm `unreal-mcp` is connected on `127.0.0.1`. If missing, perform [automatic startup](references/automatic-startup.md) first; use [setup](references/setup.md) for remaining Antigravity configuration. Never pretend tools ran.
2. Discover available toolsets. Versions differ: recent servers may expose `list_toolsets`, `describe_toolsets`, `describe_tools`, and `call_tool`; prior builds expose `describe_toolset` instead. Inspect live schemas rather than assuming tool or parameter names.
3. Verify project identity before mutations using `WindowsPlatformAdapter` and `UnrealSession` so the open `UnrealEditor.exe` PID, port owner, and `.uproject` match the intended project.
4. Perform one read-only tool call to validate the editor is live (e.g., listing actors or logs).

## Operator-reviewed scene mutations

- Default direct `call_tool` mutations stay denied by `InspectionGateway`; never bypass the stdio gateway with direct HTTP URLs.
- Check cleanliness first via `get_world_status`. If the editor is on a new project's `/Temp/Untitled*` map (`single_package: false`, no dirty `/Game/` edits), call `bootstrap_level` with an unused `/Game/...` path so the operator can approve creating, saving, and loading a clean non-World-Partition Basic level (plus optional startup map config). If unsaved `/Game/...` level edits exist, call `resolve_dirty_level` so the local Windows operator can explicitly choose Save, Discard & Reload, or Cancel (never save or discard silently).
- Run bounded multi-operation scene creation under one explicit human review: `propose_scene_plan` -> `request_plan_review` -> `execute_scene_plan` (using `get_scene_proposal` to inspect status and `reconcile_scene_plan` for returned-unverified reconciliation if interrupted cleanly, or `set_startup_map` to configure Project Maps explicitly). Keep readback postconditions for every operation.

## Automatic saving and recovery

Save task-owned assets and levels after creation and each coherent build stage without waiting for a manual save request. Verify package dirty state and disk persistence. For an untitled active level, use Save Current Level As to preserve it under a unique `/Game/Recovery/` name before switching maps. Do not discard it or disable `EditorStateGuard`. Preserve all unrelated packages and avoid blanket Save All. After a successful build, reload the map, verify expected actors and assets, and set the project startup map when appropriate. Use `AutoSaveManager`, `EditorStateGuard`, and `LevelTransaction` with real project paths and task-owned package lists.

## Create and edit

- Inspect before changing. Use dynamic toolset discovery and inspect discovered JSON schemas before calling tools.
- Treat tool outputs as authority: never claim a Blueprint compiled, a mesh imported, or a level saved unless the live call succeeded.
- Issue sequential calls rather than overlapping mutations against the same editor state; Unreal tool calls execute on the game thread.
- Use standard Unreal naming and `/Game/...` folders (`BP_`, `WBP_`, `M_`, `MI_`, `SM_`).
- For bulk or risky changes, make a Git commit or backup first. Ask before deleting or replacing significant existing content.
- Distinguish clearly between mocked/local unit tests and live Unreal Editor verification.

## Setup, operations, and level transitions

- See [setup](references/setup.md) for Windows Antigravity plugin and per-project MCP setup.
- See [operations](references/operations.md) for recovery, toolset discovery, multi-editor ports, and loopback security.
- Use `EditorStateGuard` and `LevelTransaction` with `UnrealSession` when switching maps: duplicate/create -> save exact task-owned package -> verify clean -> guarded load -> verify active level -> reconcile actors -> save exact packages -> verify. Never call `save_assets` with an empty array, and never discard dirty startup maps.

### Locally enabled automatic cube creation

If the configured project has an operator-owned Saved/AntigravityBridge/automatic-cube.json policy for the active clean level, use propose_scene_plan, request_plan_review, then execute_scene_plan. A matching plan returns authorization=local_cube_policy without a dialog. Use exactly: spawn the engine cube, create a new BasicShapeMaterial instance under /Game/Materials or /Game/BridgeCertification, set its Color via $result:1, assign OverrideMaterials via $result:1 on $result:0.StaticMeshComponent0, then save [level, material package]. Include per-step readback and final is_dirty=false checks for both packages. Other plans require normal review. Stop on dirty work.

### Verify persistence after creating and saving

When a scene plan ends by saving its level, execute_scene_plan automatically
reopens that exact level if native checks confirm it is clean and PIE is stopped.
Report the returned persistence status and reopened flag. If verification is
blocked or fails, report it separately from the completed save. Do not replay the
creation plan or save or discard other work to force a reload. A level reopen
verifies the saved scene and its material reference, but may reuse cached assets.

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
