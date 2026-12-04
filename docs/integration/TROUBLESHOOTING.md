# Troubleshooting Guide — Unreal Antigravity Bridge (Windows 10/11)

---

## 1. Port 8000 Collision or Multiple Editors Running

**Symptom:** `ConnectionError: Port 8000 is already in use.`  
**Resolution:**
1. Inspect the listening PID and identity:
   ```powershell
   python scripts/editor_lifecycle.py status --project "C:\Path\To\Game.uproject" --engine "C:\Program Files\Epic Games\UE_5.8" --port 8000
   ```
2. If running a second Unreal project concurrently, configure a separate loopback port (`8100`):
   ```powershell
   python scripts/install.py --project "C:\Path\To\SecondGame.uproject" --port 8100
   python scripts/editor_lifecycle.py launch --project "C:\Path\To\SecondGame.uproject" --port 8100
   ```

---

## 2. Loopback Listener Security Guard Violation

**Symptom:** `ValueError: Unsafe DefaultBindAddress in ListenerOverrides section` or `SecurityViolationError: Non-loopback Unreal MCP binding detected`  
**Cause:** `Config\DefaultEngine.ini` or an active listener bound `[HTTPServer.Listeners]` to `0.0.0.0`, `::`, or a non-loopback address. Because Unreal's native MCP server has no authentication, non-loopback bindings are rejected by design.  
**Resolution:**
Set strictly loopback bindings in `Config\DefaultEngine.ini`:
```ini
[HTTPServer.Listeners]
DefaultBindAddress=127.0.0.1
ListenerOverrides=(Port=8000,BindAddress="127.0.0.1")
```

---

## 3. Game Descriptor Missing Required Unreal Plugins

**Symptom:** Missing `ModelContextProtocol` or `AllToolsets` in `.uproject`, or `list_toolsets` returns empty results.  
**Resolution:**
1. Confirm the installed UE 5.8+ build includes the `ModelContextProtocol` and `AllToolsets` plugins.
2. Re-run `python scripts/install.py --project "C:\Path\To\Game.uproject"` and restart Unreal Editor so newly enabled plugins load.

---

## 4. Antigravity Plugin / Hook Issues on Windows

**Symptom:** `validate_plugin.py` warns or `SessionStart` hook does not inject project context.  
**Resolution:**
1. Run strict validation:
   ```powershell
   python scripts/validate_plugin.py --strict
   ```
2. Verify `python` is on Windows `PATH` (`where.exe python`) and `hooks.json` remains at plugin root (`hooks.json`, not `hooks/hooks.json`).
3. Keep the shipped `command` + `args` stdio gateway configuration. Supply
   `UNREAL_PROJECT`, `UNREAL_ENGINE`, and `UNREAL_ENDPOINT` in native plugin settings.
   Do not substitute a direct `serverUrl`; it bypasses the inspection gateway.
4. A staged `.agents/plugins` directory is not proof of native plugin installation.
   If installation fails during the destination rename with `Access is denied`,
   record the failure and inspect permissions/locks without changing security
   controls. Native activation remains pending; see [runtime checkpoint](RUNTIME_CHECKPOINT.md).

---

## 5. Offline / Unverified Optimization Boundaries

**Symptom:** `OptimizationNotImplementedError` raised when calling `execute_action(...)` on `windows-optimizer`, `windows-memory`, `windows-storage`, `windows-network`, or `windows-performance`.  
**Cause:** Expected behavior in **ARC 01 Phase 01**. Only typed boundaries and safety invariants exist in this phase; live telemetry and approval-gated optimizations arrive in later phases.
