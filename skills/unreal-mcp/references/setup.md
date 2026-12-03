# Set Up Unreal MCP and Google Antigravity (Windows 10/11)

## Project Installation (Recommended)

1. In Unreal Engine 5.8+ on Windows, enable **Unreal MCP** (`ModelContextProtocol`) and **All Toolsets** (`AllToolsets`), or let the installer enable them for you with a backup of your `.uproject`.
2. Run the Windows installer from a repository checkout or editable environment:
   ```powershell
   python scripts/install.py --project "C:\Path\To\YourGame.uproject" --port 8000
   ```
   This enables the required Unreal plugins cleanly (with timestamped backups), configures `Saved/Config/WindowsEditor/EditorPerProjectUserSettings.ini` to auto-start MCP on `127.0.0.1:8000/mcp`, writes `<ProjectRoot>/.agents/mcp_config.json`, stages `<ProjectRoot>/.agents/plugins/unreal-antigravity-bridge/`, and updates `<ProjectRoot>/AGENTS.md`.
3. Validate prerequisites before launching Unreal Editor:
   ```powershell
   python scripts/doctor.py --project "C:\Path\To\YourGame.uproject"
   ```
4. Launch the editor via CLI or Epic Games Launcher:
   ```powershell
   python scripts/editor_lifecycle.py launch --project "C:\Path\To\YourGame.uproject" --port 8000
   ```
5. Open your project in Google Antigravity (App, IDE, or CLI) and verify connection with a read-only actor or toolset query before editing assets.

## Global Plugin Installation

You can also validate and install the plugin bundle cleanly against Antigravity's customization root (`~/.gemini/config`) using `python scripts/validate_plugin.py` and copying/linking the validated plugin folder (excluding `.git`, `__pycache__`, and scratch directories).

## Multiple Projects / Ports

Assign each concurrent Unreal Editor instance a distinct loopback port via `-ModelContextProtocolPort=<port>` and matching `.agents/mcp_config.json` `serverUrl` (`http://127.0.0.1:<port>/mcp`). Always bind `127.0.0.1` only.
