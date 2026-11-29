# Automatic Unreal Startup (Windows 10/11)

Use this workflow when a creation request requires Unreal Editor and there is no verified loopback MCP connection. Opening the editor and creating a fresh project are authorized by a request to create a project; do not ask for redundant permission.

## Discover before asking

- Inspect available Unreal MCP tools, running `UnrealEditor.exe` process command lines (via CIM `Win32_Process`), the current workspace for `.uproject` files, and any project path already provided in the conversation.
- Discover installed Windows engines via `WindowsPlatformAdapter` (checking `C:/ProgramData/Epic/UnrealEngineLauncher/LauncherInstalled.dat`, Epic `.item` manifests, `HKCU\Software\Epic Games\Unreal Engine\Builds`, `.uproject` relative associations, and standard Windows drives). Validate `Engine/Binaries/Win64/UnrealEditor.exe` and `Engine/Build/Build.version`.
- Prefer the engine associated with an existing project. Never silently upgrade its `EngineAssociation`. If multiple existing projects remain equally plausible, ask which one while continuing read-only engine discovery.

## Resolve or create the project

- Reuse the user's specified project or the unambiguous active workspace project for requests to add content. For an explicit new-project request, create a fresh project using `python scripts/editor_lifecycle.py create --project <path.uproject> --engine <UE_root>`.
- When no project exists and the request asks for a scene/game/environment, choose a descriptive folder under `%USERPROFILE%\Documents\Unreal Projects`, announce that choice, and proceed without overwriting an existing folder.
- Check that `ModelContextProtocol` and `AllToolsets` exist in the chosen Unreal Engine installation before enabling them. Back up `.uproject` and INI files before modification (`scripts/install.py --project <path.uproject>` creates timestamped backups automatically and configures `127.0.0.1` auto-start).
- If native MCP plugins are absent from the installed Unreal build, report the exact engine version limitation rather than substituting an unverified server.

## Launch and verify

- Reuse an editor already running the intended project. Do not start duplicate instances or close another editor with possible unsaved work.
- Launch `UnrealEditor.exe` with the absolute `.uproject` path, `-ModelContextProtocolStartServer`, `-ModelContextProtocolPort=<port>`, and `-ini:Engine:[HTTPServer.Listeners]:DefaultBindAddress=127.0.0.1`. Keep the Unreal Editor interactive and visible.
- Allow bounded waiting intervals (up to ~5 minutes for shader compilation or cold startup), checking `Saved/Logs` if startup stalls.
- Confirm both loopback TCP listener ownership (`127.0.0.1`) and MCP handshake + read-only actor query before authoring assets.
- If Antigravity needs to reload workspace `.agents/mcp_config.json` or staged plugins to expose tools directly inside chat, inform the user clearly while continuing via CLI if appropriate.
