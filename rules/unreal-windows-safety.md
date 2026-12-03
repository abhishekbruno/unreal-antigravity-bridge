---
trigger: model_decision
description: Apply strict Windows 10/11 security, Unreal Editor process protection, loopback MCP enforcement, and optimization phase-gate rules before modifying Windows or Unreal configuration.
---

# Windows & Unreal Editor Safety Gate

Enforce these mandatory invariants before running scripts or suggesting host/Unreal mutations:

1. **Loopback Isolation**: Verify `unreal-mcp` endpoints use `127.0.0.1` or `localhost` only. Never expose Unreal HTTPServer listeners on `0.0.0.0`, `[::]`, or external interfaces.
2. **Process Allowlist**: Never terminate critical Windows processes (`System`, `csrss.exe`, `lsass.exe`, `svchost.exe`, `dwm.exe`, `explorer.exe`), Windows Defender/security services (`MsMpEng.exe`, `SecurityHealthService.exe`), Google Antigravity (`Antigravity.exe`, `agy.exe`), or active Unreal processes without explicit user-verified shutdown flows.
3. **No Privilege Escalation or Security Weakening**: Never request unnecessary UAC administrator elevation, never collect credentials, and never disable Windows Defender, antivirus software, or Windows Firewall.
4. **Explicit Approval & Rollback**: Any future mutating Windows cleanup or configuration change must surface an `ApprovalRequirement` and `RollbackPlan` and stay strictly blocked behind `OptimizationNotImplementedError` in ARC 01 Phase 01.
5. **Project Identity Lock**: Reject mutations if the connected Unreal Editor instance does not match the expected `.uproject` identity hash and path.
