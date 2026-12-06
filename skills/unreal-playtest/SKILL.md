---
name: unreal-playtest
description: Execute, monitor, and evaluate Play-In-Editor (PIE) gameplay sessions in Unreal Engine 5.8+ on Windows 10 and Windows 11.
---

# Unreal Play-In-Editor (PIE) Testing Workflow

This skill guides Google Antigravity through automated and semi-automated Play-In-Editor (PIE) verification of Unreal Engine 5.8+ games on Windows.

## 1. Pre-Flight Verification

Before launching a playtest session:
1. **Project Identity & Loopback Health:** Confirm the target Windows `UnrealEditor.exe` PID and `.uproject` identity match via `UnrealSession`.
2. **Target Map & Compilation Preflight:** Confirm the active level is loaded/saved cleanly and Blueprints/code compile without errors.
3. **Player Start Presence:** Verify at least one `PlayerStart` actor exists with valid collision placement.

## 2. Executing a Playtest Session

Use the playtest CLI runner:

```powershell
# Start a 10-second playtest session and capture Windows Saved/Logs telemetry
python scripts/playtest.py run --project "C:\Path\To\Game.uproject" --engine "C:\Epic\UE_5.8" --endpoint "http://127.0.0.1:8234/mcp" --duration 10
```

## 3. Telemetry and State Observation

During and after the PIE session:
- **Runtime Log Scanning:** Inspect `<ProjectRoot>/Saved/Logs/*.log` for script errors, `Blueprint Runtime Error`, assertion failures, or expected gameplay logs.
- **Property Reflection:** Read back gameplay state (`Score`, `IsCollected`, `CurrentScore`) via MCP object inspection tools.
- **Restart Verification:** Confirm reloading the level resets initial state cleanly.

## 4. Reporting Standards & Honesty

- Never claim gameplay passes solely because PIE launched without crashing.
- Separate **Automated Verification** (log assertions, reflected state, compiler checks) from **Manual Verification Required** (game feel, camera responsiveness, visual polish).
- Include exact duration, observed log evidence, and explicit unverified scope.
