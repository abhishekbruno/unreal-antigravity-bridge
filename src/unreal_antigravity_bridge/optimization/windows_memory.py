"""Module boundary for the future ``windows-memory`` skill."""

from __future__ import annotations

from unreal_antigravity_bridge.optimization.contracts import (
    ApprovalRequirement,
    BaseOptimizationModule,
    OptimizationActionSpec,
    RollbackPlan,
)


class WindowsMemoryBoundary(BaseOptimizationModule):
    """Typed boundary for Windows RAM analysis and safe non-critical process triage."""

    module_name = "windows-memory"
    skill_name = "windows-memory"
    phase_implemented = False
    supported_capabilities = (
        "RAM and commit-charge budget analysis for Unreal Editor and ShaderCompileWorker",
        "Non-critical user process working-set triage with critical process allowlist protection",
        "Pagefile headroom advisory without kernel or AV interference",
    )

    def list_planned_actions(self) -> tuple[OptimizationActionSpec, ...]:
        """Return planned actions for RAM analysis and safe process management."""
        return (
            OptimizationActionSpec(
                action_id="memory.analyze_ram_pressure",
                module=self.module_name,
                description=(
                    "Inspect physical RAM, available commit charge, and top user-space memory "
                    "consumers prior to Unreal Engine sessions."
                ),
                modifies_system=False,
                approval=ApprovalRequirement(
                    required=False,
                    risk_level="read_only",
                    privilege="standard_user",
                    reason="Read-only memory telemetry contract.",
                ),
                rollback=RollbackPlan(
                    reversible=True,
                    strategy="No system state changes performed.",
                    snapshot_required=False,
                ),
            ),
            OptimizationActionSpec(
                action_id="memory.close_approved_noncritical_app",
                module=self.module_name,
                description=(
                    "Gracefully close a user-approved, non-critical background application "
                    "outside CRITICAL_WINDOWS_PROCESSES."
                ),
                modifies_system=True,
                approval=ApprovalRequirement(
                    required=True,
                    risk_level="moderate",
                    privilege="standard_user",
                    reason="Requires explicit user approval per target PID and process name.",
                    blocked_policies=("terminate_critical_process",),
                ),
                rollback=RollbackPlan(
                    reversible=True,
                    strategy="Record executable command line in audit log for relaunch.",
                    restore_steps=("Relaunch closed user application from recorded path",),
                    snapshot_required=True,
                ),
            ),
        )
