# Five-Star Collection Game Benchmark
## Windows 10/11 Gameplay Acceptance Specification

**Benchmark ID:** `bench-game-five-star-v1`  
**Target Platform:** Windows 10 & Windows 11 (`x86_64` / `arm64`)  
**Target Engines:** Unreal Engine 5.8+  
**Agent Runtime:** Google Antigravity

---

## 1. Overview & Objective

The **Five-Star Collection Game Benchmark** defines objective gameplay acceptance criteria for agent-driven Unreal Engine development over loopback MCP.

The target prompt is:
> *"Build a small Unreal game in this project. Let me move with WASD/controller, collect five stars to open a gate, show my score, provide completion feedback, and let me restart the game with state reset. Playtest it before and after the fifth pickup."*

---

## 2. Core Gameplay Requirements

| Requirement ID | Name | Description | Verification Method |
| :--- | :--- | :--- | :--- |
| **REQ-MOVE** | Character Movement | Player character moves in 3D space with collision enabled via standard WASD/thumbstick axes. | Telemetry / PIE Input |
| **REQ-STAR** | 5 Collectible Stars | Exactly 5 distinct collectible actors placed in the map with collision triggers. | Scene Outliner / Asset Count |
| **REQ-SCORE** | Score Tracking | On overlap, each star increments the player's score counter (`Score = 1..5`) and disappears. | GameState / Log Telemetry |
| **REQ-GATE** | Gate Unlock Mechanic | A barrier/gate actor remains closed for 0–4 pickups and transitions to open upon pickup #5. | Actor Property / Transform Check |
| **REQ-FEED** | Completion Feedback | Audio cue, visual message, or particle effect triggered when the 5th star is gathered. | HUD / Screen Message Log |
| **REQ-REST** | Game Restart & Reset | Restarting (via key press or level reload) restores score to 0, respawns all 5 stars, and closes the gate. | State Readback after reload |

---

## 3. Automated Test Harness

Evaluate acceptance criteria using `scripts/playtest.py` alongside `acceptance.json`:

```powershell
python scripts/playtest.py run --project "C:\Path\To\Game.uproject" --duration 15
```

---

## 4. Phase 01 Verification Status

| Test Criterion | Windows 10/11 | Notes |
| :--- | :--- | :--- |
| **Harness Specification** | **READY** | Defined in `acceptance.json` and `automation/playtest.py` |
| **Mocked/Offline PIE Regression** | **PASS (Mocked)** | Verified against mocked MCP fixtures and synthetic logs in Phase 01 |
| **Live Editor Asset Creation** | **NOT RUN (Phase 02)** | Requires physical Windows UE 5.8+ Editor session |
| **Live PIE Execution & Readback** | **NOT RUN (Phase 02)** | Scheduled for ARC 01 Phase 02 acceptance |
