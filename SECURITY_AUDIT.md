# Security Audit — ARC 01 Live-Verification Stabilization

**Repository:** `unreal-antigravity-bridge` (`arc/01-live-verification`)  
**Audit Date:** 2026-12-03  
**Outcome:** **PASS** (Static, Loopback, Identity, Gateway Allowlist, Process-Guard, Cost & Hygiene Controls Verified)

---

## 1. Attack Surface & Threat Model Review

Epic Games' native `ModelContextProtocol` HTTP server inside Unreal Editor does not implement built-in authentication. All security controls are centered on strict local isolation, process authenticity, non-destructive editing, and safe boundaries for future Windows resource automation.

---

## 2. Verified Security Controls

### 2.1 Loopback Network Restrictions
- **Client Validation ([`mcp/client.py`](src/unreal_antigravity_bridge/mcp/client.py)):** `validate_endpoint()` allows plain `http://` targeting only `localhost` or IP literals passing `ipaddress.ip_address(...).is_loopback` (`127.0.0.1`, `::1`), while rejecting URLs with credentials, query strings, or fragments. `_NoRedirect` blocks `3xx` redirects to remote hosts, and `ProxyHandler({})` bypasses HTTP proxy environment variables.
- **INI Listener Guards ([`project/configure.py`](src/unreal_antigravity_bridge/project/configure.py)):** `guard_listener_overrides()` inspects `[HTTPServer.Listeners]` in Unreal INI configs and rejects `0.0.0.0`, `::`, `any`, `*`, missing `BindAddress`, malformed ports, and conflicting overrides.
- **Socket Ownership Check ([`windows/adapter.py`](src/unreal_antigravity_bridge/windows/adapter.py)):** `inspect_port_owner()` validates TCP listeners via `netstat -ano -p tcp` and raises `SecurityViolationError` if any non-loopback or wildcard listener binds the target MCP port.
- **Hook Command Enforcement ([`antigravity/hooks.py`](src/unreal_antigravity_bridge/antigravity/hooks.py)):** `PreToolUse` intercepts `run_command` invocations containing `--endpoint` flags and returns `{"decision": "deny", ...}` for non-loopback endpoints.
- **Bundled MCP Config & Fail-Closed Inspection Gateway ([`mcp_config.json`](mcp_config.json), [`mcp/inspection_gateway.py`](src/unreal_antigravity_bridge/mcp/inspection_gateway.py)):** Replaced direct mutable HTTP `serverUrl` exposure in the plugin manifest with a fail-closed `stdio` gateway prompting explicitly for `UNREAL_PROJECT`, `UNREAL_ENGINE`, and `UNREAL_ENDPOINT` via Antigravity `variables`. `InspectionGateway` rejects pre-initialization requests (`-32000`), invalid protocol versions (`-32602`), JSON-RPC notifications without IDs, non-loopback `--endpoint` values before opening network connections, and all mutable/unknown tools (`READ_TOOLS` + `META_TOOLS` allowlist only), while staging workspace copies as `"disabled": True` until configured by the operator.
- **Reinstall Config Preservation ([`project/install.py`](src/unreal_antigravity_bridge/project/install.py)):** Re-running `merge_antigravity_mcp()` preserves already-configured `command` gateways, custom `variables`, `disabled` state, and sibling MCP servers cleanly while upgrading insecure legacy direct-HTTP `serverUrl` entries with timestamped backups.

### 2.2 Two-Factor Project Identity & Anti-Spoofing
- **Process Layer ([`windows/adapter.py`](src/unreal_antigravity_bridge/windows/adapter.py), [`mcp/session.py`](src/unreal_antigravity_bridge/mcp/session.py)):** Confirms the loopback port owner via `Win32_Process` CIM query (`Get-CimInstance`), verifying the exact `UnrealEditor.exe` executable path beneath the expected engine root AND a single canonical absolute Windows `.uproject` path (`ntpath.normcase`/`normpath` + `splitdrive`). Relative `.uproject` arguments and wrong-directory duplicates are rejected (`IdentityVerificationError`).
- **Session Layer (`LogsToolset.GetLogEntries`):** Verifies the active session game name and verified UE `5.8.`/`5.9.` engine version before permitting mutating transactions.

### 2.3 Critical Windows Process & Security Service Protection
- **[`windows/process_guard.py`](src/unreal_antigravity_bridge/windows/process_guard.py):** `CRITICAL_WINDOWS_PROCESSES` protects Windows kernel/session services (`system`, `smss.exe`, `csrss.exe`, `wininit.exe`, `services.exe`, `lsass.exe`, `svchost.exe`, `dwm.exe`, `explorer.exe`), Defender/security components (`msmpeng.exe`, `securityhealthservice.exe`, `nissrv.exe`), Google Antigravity (`antigravity.exe`, `agy.exe`), and Unreal processes (`unrealeditor.exe`, `shadercompileworker.exe`, etc.).
- **[`optimization/contracts.py`](src/unreal_antigravity_bridge/optimization/contracts.py):** Enforces `assert_process_target_allowed()` and `assert_operation_policy_allowed()` (`FORBIDDEN_SECURITY_OPERATIONS` blocks `disable_defender`, `disable_antivirus`, `disable_firewall`, `terminate_critical_process`, `collect_credentials`, `bypass_uac`, `unapproved_destructive_cleanup`) with `SecurityViolationError`. All planned actions also raise `OptimizationNotImplementedError` in ARC 01.

### 2.4 Destructive-Operation, Credential & Secret Controls
- **No Destructive Auto-Runs:** Level transitions (`EditorStateGuard`, `LevelTransaction`), auto-saves (`AutoSaveManager`), Blueprint mutations (`AssetLock`, `Journal`), and `.uproject`/`.ini`/Antigravity config edits create timestamped `.backup-*` copies, protect dirty startup maps, refuse PIE-active mutations, and isolate test writes to `/Game/AntigravityBridgeTests/` and `/Game/ARC02_Tests/`.
- **Zero External AI Keys / Zero Credentials / Zero-Cost Compliance:** No third-party LLM SDKs (`openai`, `anthropic`, `google.generativeai`, `google.genai`, `vertexai`), API keys, cloud databases, paid quota fallbacks, or automatic hosted CI triggers exist (`rules/zero-cost.md` enforced; `.github/workflows/ci.yml` uses `workflow_dispatch` on `[self-hosted, Windows]`).
- **Secret, Hygiene & Cost Scan:** Automated check returned **`COST_AND_HYGIENE_ERRORS: 0`** (`0` secrets, `0` `.env` files, `0` uncommitted build/cache artifacts, `0` leaked private paths).

---

## 3. Residual Risk & Recommendations for Merge / Phase 02 Live Testing

- **Local Same-User Port Access:** Because Unreal's native MCP server does not require authentication, keep Unreal Editor port binding restricted to `127.0.0.1` on trusted single-user Windows workstations and assign unique loopback ports per concurrent project.
- **Live Antigravity Hook Verification:** Validate `PreToolUse` and `SessionStart` execution inside a live Windows Antigravity host (`App`/`IDE`/`agy`) once installed on the target test host.
