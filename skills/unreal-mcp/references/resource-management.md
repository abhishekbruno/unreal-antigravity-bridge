# Resource Management for Unreal Creation (Windows 10/11)

This reference defines the operational policies that ground the `unreal_antigravity_bridge.optimization` module boundaries (`windows-optimizer`, `windows-memory`, `windows-storage`, `windows-network`, `windows-performance`). In ARC 01 Phase 01, automatic OS-mutating optimizations remain disabled; inspect metrics carefully and obtain explicit user approval before any future host changes.

## Measure and continue

- On Windows, evaluate `Win32_OperatingSystem` free physical memory, available commit headroom, Unreal Editor / `ShaderCompileWorker.exe` working sets, responsiveness, and optional GPU VRAM via `nvidia-smi` (missing GPU telemetry is not a failure).
- Low free physical RAM alone is not a failure or blocker while commit capacity and editor responsiveness remain healthy. Adapt with smaller sequential batches, reusable materials, primitive proxies, instanced meshes, and checkpoint saves rather than aborting.
- Discover supported native tools before temporarily toggling viewport realtime/scalability settings; record original settings and restore them cleanly. Never silent-degrade requested final deliverable quality.
- If commit exhaustion or allocation errors occur, stop adding load, inspect `Saved/Logs`, save responsive packages, and report concrete blockers rather than force-closing an editor with unsaved work.

## Safe process boundaries

- Inspect process identity, command line, and ownership before suggesting cleanup. Never bulk-kill processes by RAM rank.
- Strictly preserve critical Windows processes (`System`, `csrss.exe`, `lsass.exe`, `svchost.exe`, `dwm.exe`, `explorer.exe`), Windows Defender / security services (`MsMpEng.exe`, `SecurityHealthService.exe`), Google Antigravity (`Antigravity.exe`, `agy.exe`), active browsers/user sessions, drivers, and Unreal Editor instances.
- Do not disable antivirus software, Windows Defender, pagefiles, or OS protections, and never use memory-cleaner or forced working-set trimming tools.

## Network diagnosis and loopback isolation

- Local Unreal MCP communicates strictly over loopback (`127.0.0.1`) and does not depend on Wi-Fi signal strength.
- For future diagnostics (`netsh wlan show interfaces`, adapter status, routes), do not fabricate metrics when disconnected, do not claim profile priority or interface metrics strengthen radio signal, and never disable Windows Firewall or adapters as an Unreal optimization.
