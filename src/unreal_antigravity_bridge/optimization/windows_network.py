"""Module boundary for the future ``windows-network`` skill."""

from __future__ import annotations

from unreal_antigravity_bridge.optimization.contracts import (
    ApprovalRequirement,
    BaseOptimizationModule,
    OptimizationActionSpec,
    RollbackPlan,
)


class WindowsNetworkBoundary(BaseOptimizationModule):
    """Typed boundary for Windows Wi-Fi diagnostics and network optimization contracts."""

    module_name = "windows-network"
    skill_name = "windows-network"
    phase_implemented = False
    supported_capabilities = (
        "Wi-Fi signal, PHY rate, DNS latency, and packet-loss diagnostics",
        "Loopback integrity verification preserving 127.0.0.1-only Unreal MCP transport",
        "Advisory adapter/QoS recommendations without disabling Windows Firewall",
    )

    def list_planned_actions(self) -> tuple[OptimizationActionSpec, ...]:
        """Return planned actions for Wi-Fi diagnostics and safe network tuning."""
        return (
            OptimizationActionSpec(
                action_id="network.wifi_and_loopback_diagnostics",
                module=self.module_name,
                description=(
                    "Collect read-only Wi-Fi interface quality metrics and verify loopback "
                    "isolation for Unreal MCP ports."
                ),
                modifies_system=False,
                approval=ApprovalRequirement(
                    required=False,
                    risk_level="read_only",
                    privilege="standard_user",
                    reason="Read-only network interface diagnostics.",
                ),
                rollback=RollbackPlan(
                    reversible=True,
                    strategy="No adapter or firewall settings changed.",
                    snapshot_required=False,
                ),
            ),
            OptimizationActionSpec(
                action_id="network.apply_approved_dns_or_qos_profile",
                module=self.module_name,
                description=(
                    "Apply an explicitly approved, reversible adapter QoS or DNS setting without "
                    "disabling Windows Defender Firewall."
                ),
                modifies_system=True,
                approval=ApprovalRequirement(
                    required=True,
                    risk_level="moderate",
                    privilege="explicit_elevation_required",
                    reason="Requires explicit user approval and standard backup of prior config.",
                    blocked_policies=("disable_firewall", "disable_antivirus"),
                ),
                rollback=RollbackPlan(
                    reversible=True,
                    strategy="Snapshot previous adapter DNS/QoS settings before change.",
                    restore_steps=("Re-apply snapshotted adapter configuration via PowerShell",),
                    snapshot_required=True,
                ),
            ),
        )
