---
name: unreal-game
description: Create, edit, and develop Unreal Engine 5.8+ games from natural-language requests on Windows 10 and Windows 11 in Google Antigravity.
---

# Unreal Game Development Workflow (Windows)

Treat a user prompt to build or modify a game as authorization to implement the playable loop in the selected Windows Unreal Engine 5.8+ project.

## 1. Verify Active Editor and Project Connection

Before mutating any project assets, verify that `UnrealEditor.exe` is open and serving the intended `.uproject` over loopback MCP:

```powershell
python scripts/editor_lifecycle.py status --project "C:\Path\To\Game.uproject"
```

If no editor is running yet:

```powershell
python scripts/editor_lifecycle.py doctor --project "C:\Path\To\Game.uproject" --engine "C:\Program Files\Epic Games\UE_5.8"
python scripts/editor_lifecycle.py launch --project "C:\Path\To\Game.uproject"
```

## 2. Retrieve Project Intelligence and Context

Prefer the local SQLite + FTS5 project index and compact digests over whole-editor rescans:

```powershell
# Index project assets, actors, and Blueprints locally
python scripts/project_index.py --project "C:\Path\To\Game.uproject" --engine "C:\Program Files\Epic Games\UE_5.8" --db data\project_index.sqlite

# Generate compact project context digest (~1,400 tokens)
python scripts/generate_project_digest.py --db data\project_index.sqlite --output reports\project_digest.md

# Search for reusable gameplay assets (characters, meshes, sounds)
python scripts/query_project_index.py --db data\project_index.sqlite --query "Character"
python scripts/query_project_index.py --db data\project_index.sqlite --type "StaticMesh"
```

## 3. Plan Gameplay Implementation

Design a playable loop with observable pass criteria:
- **Player Input & Pawn:** Movement, camera control, and action bindings.
- **Spawn Point & Level:** Place `PlayerStart` safely grounded in the level.
- **Objectives & Collectibles:** Actors with trigger collision volumes, state counters, and UI/feedback.
- **Win / Fail & Restart Path:** Clear observable completion state and level reset without editor restart.

## 4. Execute Authorized Asset Mutations

- Keep authored assets under `/Game/` (e.g., `/Game/Gameplay/`, `/Game/Maps/`). Never mutate `/Engine/` templates.
- Analyze asset blast radius before modifying shared levels or Blueprints:
  ```powershell
  python scripts/project_dependencies.py --project "C:\Path\To\Game.uproject" --engine "C:\Program Files\Epic Games\UE_5.8" --asset "/Game/Maps/MainLevel" --impact
  ```
- Validate declarative Blueprint specifications cleanly before guarded creation:
  ```powershell
  python scripts/blueprint_mutation.py --mode dry-run --cube
  ```
- Use `EditorStateGuard`, `LevelTransaction`, and `AutoSaveManager` to protect unsaved work and verify disk persistence.

## 5. Verify and Playtest

1. Inspect live actor/object properties via native MCP toolsets (`ObjectTools`, `ActorTools`, `SceneTools`).
2. Verify Blueprint compilation and asset persistence via `unreal_antigravity_bridge.blueprint.verify` and `unreal_antigravity_bridge.blueprint.parser`.
3. Run bounded Play-In-Editor testing (`unreal-playtest` skill):
   ```powershell
   python scripts/playtest.py run --project "C:\Path\To\Game.uproject" --engine "C:\Epic\UE_5.8" --endpoint "http://127.0.0.1:8234/mcp" --duration 10
   ```
4. Report exact observed outcomes, asset paths, and log verification evidence.
