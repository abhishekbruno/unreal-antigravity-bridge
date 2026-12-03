"""Typed contracts and safety invariants for future Windows optimization modules.

ARC 01 Phase 01 defines module boundaries, approval requirements, rollback
schemas, and process/security guardrails only. System-changing optimization
operations are intentionally gated off and raise
:class:`OptimizationNotImplementedError`.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal, Protocol, runtime_checkable

from unreal_antigravity_bridge.errors import (
    OptimizationNotImplementedError,
    SecurityViolationError,
)
from unreal_antigravity_bridge.windows.process_guard import (
    CRITICAL_WINDOWS_PROCESSES,
    is_critical_windows_process,
)

RiskLevel = Literal["read_only", "low", "moderate", "high"]
PrivilegeRequirement = Literal["standard_user", "explicit_elevation_required"]

FORBIDDEN_SECURITY_OPERATIONS: frozenset[str] = frozenset(
    {
        "disable_defender",
        "disable_antivirus",
        "disable_firewall",
        "terminate_critical_process",
        "collect_credentials",
        "bypass_uac",
        "unapproved_destructive_cleanup",
    }
)

RESOURCE_MANAGEMENT_REFERENCE = "skills/unreal-mcp/references/resource-management.md"


@dataclass(frozen=True, slots=True)
class ApprovalRequirement:
    """Approval and privilege gate required before an optimization action runs."""

    required: bool
    risk_level: RiskLevel
    privilege: PrivilegeRequirement
    reason: str
    blocked_policies: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class RollbackPlan:
    """Reversibility contract attached to every planned optimization action."""

    reversible: bool
    strategy: str
    restore_steps: tuple[str, ...] = ()
    snapshot_required: bool = True


@dataclass(frozen=True, slots=True)
class OptimizationActionSpec:
    """Declarative specification of a future optimization capability."""

    action_id: str
    module: str
    description: str
    modifies_system: bool
    approval: ApprovalRequirement
    rollback: RollbackPlan


@dataclass(frozen=True, slots=True)
class AuditEntry:
    """Structured audit record emitted when an optimization gate is evaluated."""

    action_id: str
    module: str
    operation: str
    dry_run: bool
    approved: bool
    timestamp_utc: str
    details: dict[str, Any] = field(default_factory=dict)
    rollback_available: bool = True

    @classmethod
    def create(
        cls,
        *,
        action_id: str,
        module: str,
        operation: str,
        dry_run: bool,
        approved: bool,
        rollback_available: bool,
        details: dict[str, Any] | None = None,
    ) -> AuditEntry:
        """Construct a UTC-timestamped audit log entry."""
        return cls(
            action_id=action_id,
            module=module,
            operation=operation,
            dry_run=dry_run,
            approved=approved,
            timestamp_utc=datetime.now(timezone.utc).isoformat(),
            details=dict(details or {}),
            rollback_available=rollback_available,
        )


@dataclass(frozen=True, slots=True)
class PreflightCheckResult:
    """Typed boundary report returned by Phase 01 preflight contracts."""

    module: str
    skill_name: str
    status: Literal["boundary_only", "pass", "warn", "fail"]
    summary: str
    reference_doc: str = RESOURCE_MANAGEMENT_REFERENCE
    findings: tuple[str, ...] = ()
    recommendations: tuple[str, ...] = ()


def assert_process_target_allowed(process_name: str) -> None:
    """Reject any attempt to target a critical Windows, AV, IDE, or UE process."""
    normalized = process_name.strip().lower()
    if not normalized:
        raise SecurityViolationError("Process name must be non-empty.")
    if is_critical_windows_process(normalized):
        raise SecurityViolationError(f"Refusing to manage protected Windows/Unreal process: {process_name}")


def assert_operation_policy_allowed(operation_id: str) -> None:
    """Block prohibited security-weakening operations at the contract layer."""
    normalized = operation_id.strip().lower()
    if normalized in FORBIDDEN_SECURITY_OPERATIONS:
        raise SecurityViolationError(
            f"Operation '{operation_id}' violates mandatory Windows security policy."
        )


@runtime_checkable
class OptimizationModule(Protocol):
    """Protocol implemented by all Windows optimization boundary modules."""

    module_name: str
    skill_name: str
    phase_implemented: bool
    supported_capabilities: tuple[str, ...]
    safety_invariants: tuple[str, ...]

    def describe_boundary(self) -> dict[str, Any]:
        """Return a machine-readable description of the module boundary."""

    def list_planned_actions(self) -> tuple[OptimizationActionSpec, ...]:
        """List future actions without modifying system state."""

    def preflight_contract(self) -> PreflightCheckResult:
        """Return the Phase 01 preflight boundary specification."""

    def execute_action(
        self,
        action_id: str,
        *,
        approved: bool = False,
        dry_run: bool = True,
        target_process: str | None = None,
    ) -> AuditEntry:
        """Evaluate safety policies and gate execution behind future phases."""


class BaseOptimizationModule(ABC):
    """Base implementation enforcing ARC 01 Phase 01 non-execution invariants."""

    module_name: str = ""
    skill_name: str = ""
    phase_implemented: bool = False
    supported_capabilities: tuple[str, ...] = ()
    safety_invariants: tuple[str, ...] = (
        "No automatic system-changing operations in ARC 01 Phase 01",
        "No termination of critical Windows processes",
        "No disabling Windows Defender, antivirus, or Windows Firewall",
        "No unnecessary administrator privilege requests",
        "Explicit approval and rollback plan required for future mutating actions",
    )

    @abstractmethod
    def list_planned_actions(self) -> tuple[OptimizationActionSpec, ...]:
        """Return the planned optimization action specifications for this module."""

    def describe_boundary(self) -> dict[str, Any]:
        """Serialize module capability metadata and safety invariants."""
        actions = self.list_planned_actions()
        return {
            "module_name": self.module_name,
            "skill_name": self.skill_name,
            "phase_implemented": self.phase_implemented,
            "phase_gate": "ARC 01 Phase 01 (contract only; execution gated)",
            "supported_capabilities": list(self.supported_capabilities),
            "safety_invariants": list(self.safety_invariants),
            "protected_process_count": len(CRITICAL_WINDOWS_PROCESSES),
            "reference_doc": RESOURCE_MANAGEMENT_REFERENCE,
            "planned_actions": [
                {
                    "action_id": action.action_id,
                    "description": action.description,
                    "modifies_system": action.modifies_system,
                    "approval_required": action.approval.required,
                    "risk_level": action.approval.risk_level,
                    "privilege": action.approval.privilege,
                    "reversible": action.rollback.reversible,
                }
                for action in actions
            ],
        }

    def preflight_contract(self) -> PreflightCheckResult:
        """Return a static boundary preflight summary without querying or altering OS state."""
        return PreflightCheckResult(
            module=self.module_name,
            skill_name=self.skill_name,
            status="boundary_only",
            summary=(
                f"{self.module_name} is defined as a Phase 01 typed boundary; "
                "live system inspection and optimization are scheduled for future phases."
            ),
            findings=self.supported_capabilities,
            recommendations=self.safety_invariants,
        )

    def execute_action(
        self,
        action_id: str,
        *,
        approved: bool = False,
        dry_run: bool = True,
        target_process: str | None = None,
    ) -> AuditEntry:
        """Validate safety policies first, then block execution in Phase 01."""
        assert_operation_policy_allowed(action_id)
        if target_process is not None:
            assert_process_target_allowed(target_process)

        known_ids = {action.action_id for action in self.list_planned_actions()}
        if action_id not in known_ids:
            raise SecurityViolationError(
                f"Unknown or uncontracted action '{action_id}' for module '{self.module_name}'."
            )

        _ = AuditEntry.create(
            action_id=action_id,
            module=self.module_name,
            operation="phase_gate_check",
            dry_run=dry_run,
            approved=approved,
            rollback_available=True,
            details={"target_process": target_process, "status": "blocked_phase_01"},
        )
        raise OptimizationNotImplementedError(
            f"Optimization module '{self.module_name}' action '{action_id}' is gated in "
            "ARC 01 Phase 01; system-changing optimization operations are not implemented."
        )
