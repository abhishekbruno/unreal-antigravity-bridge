"""Module boundary for the future ``windows-performance`` skill."""

from __future__ import annotations

from unreal_antigravity_bridge.optimization.contracts import (
    ApprovalRequirement,
    BaseOptimizationModule,
    OptimizationActionSpec,
    RollbackPlan,
)


class WindowsPerformanceBoundary(BaseOptimizationModule):
    """Typed boundary for Windows CPU/GPU telemetry and Unreal Engine build tuning."""

    module_name = "windows-performance"
    skill_name = "windows-performance"
    phase_implemented = False
    supported_capabilities = (
        "CPU core utilization, thermal throttling, and GPU VRAM telemetry contracts",
        "ShaderCompileWorker concurrency & UnrealBuildTool worker budget recommendations",
        "Reversible Windows power plan recommendations without registry or AV tampering",
    )

    def list_planned_actions(self) -> tuple[OptimizationActionSpec, ...]:
        """Return planned actions for CPU/GPU monitoring and safe Unreal tuning."""
        return (
            OptimizationActionSpec(
                action_id="performance.collect_cpu_gpu_telemetry",
                module=self.module_name,
                description=(
                    "Read CPU core availability, GPU VRAM headroom, and active power scheme "
                    "before launching heavy Unreal shader compilation."
                ),
                modifies_system=False,
                approval=ApprovalRequirement(
                    required=False,
                    risk_level="read_only",
                    privilege="standard_user",
                    reason="Read-only performance monitoring boundary.",
                ),
                rollback=RollbackPlan(
                    reversible=True,
                    strategy="No power scheme or worker settings modified.",
                    snapshot_required=False,
                ),
            ),
            OptimizationActionSpec(
                action_id="performance.set_approved_power_plan",
                module=self.module_name,
                description=(
                    "Switch to a user-approved standard Windows power scheme during active UE work "
                    "and record the prior GUID for automatic restoration."
                ),
                modifies_system=True,
                approval=ApprovalRequirement(
                    required=True,
                    risk_level="low",
                    privilege="standard_user",
                    reason="Modifies active Windows power scheme GUID.",
                    blocked_policies=("disable_antivirus", "terminate_critical_process"),
                ),
                rollback=RollbackPlan(
                    reversible=True,
                    strategy="Store active powercfg GUID prior to switch and restore on demand.",
                    restore_steps=("Invoke powercfg /setactive <previous_guid>",),
                    snapshot_required=True,
                ),
            ),
        )
