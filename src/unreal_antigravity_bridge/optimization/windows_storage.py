"""Module boundary for the future ``windows-storage`` skill."""

from __future__ import annotations

from unreal_antigravity_bridge.optimization.contracts import (
    ApprovalRequirement,
    BaseOptimizationModule,
    OptimizationActionSpec,
    RollbackPlan,
)


class WindowsStorageBoundary(BaseOptimizationModule):
    """Typed boundary for disk-space analysis and safe Unreal/Windows cleanup."""

    module_name = "windows-storage"
    skill_name = "windows-storage"
    phase_implemented = False
    supported_capabilities = (
        "Measure free NTFS space for Unreal Engine, DDC, Intermediate, and Windows temp",
        "Classify safely rebuildable Unreal caches while protecting Saved games and unsaved maps",
        "Enforce explicit user confirmation and recycle/backup policies before file deletion",
    )

    def list_planned_actions(self) -> tuple[OptimizationActionSpec, ...]:
        """Return planned actions for disk-space diagnostics and safe recovery."""
        return (
            OptimizationActionSpec(
                action_id="storage.inventory_reclaimable_space",
                module=self.module_name,
                description=(
                    "Scan project Intermediate, DerivedDataCache, Saved/Logs, and user temp sizes "
                    "without deleting any files."
                ),
                modifies_system=False,
                approval=ApprovalRequirement(
                    required=False,
                    risk_level="read_only",
                    privilege="standard_user",
                    reason="Read-only filesystem size reporting.",
                ),
                rollback=RollbackPlan(
                    reversible=True,
                    strategy="No files modified or deleted.",
                    snapshot_required=False,
                ),
            ),
            OptimizationActionSpec(
                action_id="storage.reclaim_approved_caches",
                module=self.module_name,
                description=(
                    "Move explicitly approved DerivedDataCache or Intermediate caches after verifying "
                    "the project is closed and clean."
                ),
                modifies_system=True,
                approval=ApprovalRequirement(
                    required=True,
                    risk_level="high",
                    privilege="standard_user",
                    reason="Destructive disk cleanup requires project identity check and approval.",
                    blocked_policies=("unapproved_destructive_cleanup",),
                ),
                rollback=RollbackPlan(
                    reversible=True,
                    strategy=(
                        "Stage deletions through Windows Recycle Bin or pre-clean backup manifest; "
                        "UE Intermediate/DDC can also be regenerated cleanly."
                    ),
                    restore_steps=(
                        "Restore files from Recycle Bin or staging manifest if needed",
                        "Verify .uproject integrity before reopening Editor",
                    ),
                    snapshot_required=True,
                ),
            ),
        )
