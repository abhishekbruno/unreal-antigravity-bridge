# Windows 10 & Windows 11 Installation Guide — Unreal Antigravity Bridge

**Supported OS:** Windows 10 / Windows 11 (`x86_64`, `arm64`)  
**Supported Engines:** Unreal Engine 5.8+ (`ModelContextProtocol` + `AllToolsets`)  
**Agent Client:** Google Antigravity (App, IDE, `agy` CLI)

---

## 1. Prerequisites

1. **Python 3.10+** installed (`python --version` in PowerShell). Standard library only for runtime operations (`tomli` needed only on Python 3.10).
2. **Unreal Engine 5.8+** installed via Epic Games Launcher or source build (`Engine\Binaries\Win64\UnrealEditor.exe`).
3. **Google Antigravity** (App, IDE, or CLI) installed on Windows.
4. *(Optional for development/tests)* `pytest>=8.0` and `ruff>=0.15`.

## 2. Install Python Package & Verify Import

From a PowerShell prompt inside the repository root:

```powershell
# Standard editable install (or include dev tools with .[dev])
python -m pip install -e ".[dev]"

# Verify installation and Antigravity plugin bundle
python -c "import unreal_antigravity_bridge; print(unreal_antigravity_bridge.__version__)"
python scripts/validate_plugin.py --strict
```

## 3. Configure an Unreal Engine Project

Run the idempotent Windows installer against your target `.uproject` (default loopback port `8000`):

```powershell
python scripts/install.py --project "C:\Path\To\YourGame.uproject" --port 8000
```

This command safely:
- Creates timestamped backups before editing `.uproject` or INI files.
- Enables `ModelContextProtocol` and `AllToolsets` in your `.uproject`.
- Configures `Saved\Config\WindowsEditor\EditorPerProjectUserSettings.ini` for loopback auto-start (`bAutoStartServer=True`, `ServerPortNumber=8000`, `ServerUrlPath=/mcp`).
- Stages `<ProjectRoot>\.agents\plugins\unreal-antigravity-bridge\`.
- Merges `unreal-mcp` (`http://127.0.0.1:8000/mcp`) into `<ProjectRoot>\.agents\mcp_config.json`.
- Appends bounded Unreal rules into `<ProjectRoot>\AGENTS.md`.

## 4. Preflight Diagnostics & Editor Launch

```powershell
# Detect installed Windows Unreal Engines and projects
python scripts/editor_lifecycle.py detect

# Run Windows & Antigravity preflight checks
python scripts/doctor.py --project "C:\Path\To\YourGame.uproject" --engine "C:\Program Files\Epic Games\UE_5.8"

# Launch Unreal Editor with explicit loopback MCP enforcement
python scripts/editor_lifecycle.py launch --project "C:\Path\To\YourGame.uproject" --port 8000

# Verify running PID, loopback listener, and live project identity
python scripts/editor_lifecycle.py status --project "C:\Path\To\YourGame.uproject" --engine "C:\Program Files\Epic Games\UE_5.8"
```

## 5. Multi-Project Isolation

When opening multiple Unreal projects concurrently on Windows, assign each project a distinct loopback port (`--port 8100`, etc.) so Antigravity connects to the exact intended Editor PID and `.uproject`.
