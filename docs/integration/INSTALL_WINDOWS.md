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

## 2. Install Python Package

From a PowerShell prompt inside the repository root:

```powershell
# With the build dependencies already installed, avoid external package access.
python -m pip install --no-index --no-build-isolation --no-deps -e .
```

Python 3.10 additionally needs the free MIT-licensed `tomli` package available
locally. Development dependencies are optional. No API key, cloud database,
hosting subscription or paid inference service is required. Follow
[the zero-cost policy](../../rules/zero-cost.md).

## 3. Stage the Project Integration

Choose the intended project and a loopback port after inspecting its configuration
and listener ownership. The port below is an example, not an auto-discovered value:

```powershell
python scripts/install.py --project "C:\Path\To\YourGame.uproject" --port 8234
```

This command:
- Creates a timestamped backup when changing the `.uproject` descriptor. Preserve
  existing project configuration separately before setup; do not assume every INI
  write has a backup.
- Enables `ModelContextProtocol` and `AllToolsets` in your `.uproject`.
- Configures `Saved\Config\WindowsEditor\EditorPerProjectUserSettings.ini` for MCP
  auto-start on the selected port. Separately ensure `[HTTPServer.Listeners]` in
  `Config\DefaultEngine.ini` binds to `127.0.0.1`; auto-start is not a binding guard.
- Stages `<ProjectRoot>\.agents\plugins\unreal-antigravity-bridge\`.
- Stages a disabled stdio inspection gateway in `<ProjectRoot>\.agents\mcp_config.json`.
  The gateway requires explicit project, engine and endpoint configuration.
  An existing configured command registration is preserved on reinstall.
- Appends bounded Unreal rules into `<ProjectRoot>\AGENTS.md`.

Staging these files does **not** prove native installation or activation. Do not
replace the gateway with a direct `serverUrl` to make connection easier: that
bypasses the gateway's project-identity and capability enforcement.

## 4. Native Antigravity Installation

Use the existing `agy` installation. If it is not on PATH, the bundled Windows
location observed on this workstation is `$HOME\.gemini\bin\agy.exe`.

```powershell
& "$HOME\.gemini\bin\agy.exe" plugin install "C:\Path\To\unreal-antigravity-bridge"
```

The distributed plugin declares three configuration variables and remains off
until configured in Antigravity's plugin settings:

| Variable | Required value |
| --- | --- |
| `UNREAL_PROJECT` | Absolute path to the intended existing `.uproject` |
| `UNREAL_ENGINE` | Installed engine root containing `Engine/Build/Build.version` |
| `UNREAL_ENDPOINT` | Actual loopback HTTP endpoint discovered for that editor |

These values are local paths and an endpoint, not authentication credentials.
The gateway permits only its explicit read-only allowlist. Native mutations,
generic execution and unknown capabilities are denied.

An `Access is denied` error during the install destination rename leaves native
activation unverified. Do not change ACLs or security settings as an automatic
workaround. See [the current checkpoint](RUNTIME_CHECKPOINT.md).

## 5. Optional Runtime Verification — Only When Authorized

The commands below perform runtime checks. They were **not run** in the
2026-12-05 continuation under the user's no-test instruction. Confirm the actual
port instead of relying on CLI defaults before using them.

```powershell
# Detect installed Windows Unreal Engines and projects
python scripts/editor_lifecycle.py detect

# Run Windows & Antigravity preflight checks
python scripts/doctor.py --project "C:\Path\To\YourGame.uproject" --engine "C:\Program Files\Epic Games\UE_5.8" --endpoint "http://127.0.0.1:8234/mcp"

# Launch Unreal Editor with explicit loopback MCP enforcement
python scripts/editor_lifecycle.py launch --project "C:\Path\To\YourGame.uproject" --port 8234

# Verify running PID, loopback listener, and live project identity
python scripts/editor_lifecycle.py status --project "C:\Path\To\YourGame.uproject" --engine "C:\Program Files\Epic Games\UE_5.8" --port 8234
```

## 6. Multi-Project Isolation

When opening multiple Unreal projects concurrently on Windows, assign each project a distinct loopback port (`--port 8100`, etc.) so Antigravity connects to the exact intended Editor PID and `.uproject`.
