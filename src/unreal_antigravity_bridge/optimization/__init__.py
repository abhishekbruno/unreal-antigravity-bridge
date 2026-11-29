"""Future Windows optimization module boundaries (contracts only in Phase 01)."""

from __future__ import annotations

from unreal_antigravity_bridge.optimization.contracts import (
    FORBIDDEN_SECURITY_OPERATIONS,
    RESOURCE_MANAGEMENT_REFERENCE,
    ApprovalRequirement,
    AuditEntry,
    BaseOptimizationModule,
    OptimizationActionSpec,
    OptimizationModule,
    PreflightCheckResult,
    PrivilegeRequirement,
    RiskLevel,
    RollbackPlan,
    assert_operation_policy_allowed,
    assert_process_target_allowed,
)
from unreal_antigravity_bridge.optimization.windows_memory import WindowsMemoryBoundary
from unreal_antigravity_bridge.optimization.windows_network import WindowsNetworkBoundary
from unreal_antigravity_bridge.optimization.windows_optimizer import WindowsOptimizerBoundary
from unreal_antigravity_bridge.optimization.windows_performance import (
    WindowsPerformanceBoundary,
)
from unreal_antigravity_bridge.optimization.windows_storage import WindowsStorageBoundary

OPTIMIZATION_MODULE_CLASSES: dict[str, type[BaseOptimizationModule]] = {
    "windows-optimizer": WindowsOptimizerBoundary,
    "windows-memory": WindowsMemoryBoundary,
    "windows-storage": WindowsStorageBoundary,
    "windows-network": WindowsNetworkBoundary,
    "windows-performance": WindowsPerformanceBoundary,
}


def get_optimization_registry() -> dict[str, BaseOptimizationModule]:
    """Instantiate and return all Windows optimization module boundary definitions."""
    return {name: cls() for name, cls in OPTIMIZATION_MODULE_CLASSES.items()}


__all__ = [
    "ApprovalRequirement",
    "AuditEntry",
    "BaseOptimizationModule",
    "FORBIDDEN_SECURITY_OPERATIONS",
    "OPTIMIZATION_MODULE_CLASSES",
    "OptimizationActionSpec",
    "OptimizationModule",
    "PreflightCheckResult",
    "PrivilegeRequirement",
    "RESOURCE_MANAGEMENT_REFERENCE",
    "RiskLevel",
    "RollbackPlan",
    "WindowsMemoryBoundary",
    "WindowsNetworkBoundary",
    "WindowsOptimizerBoundary",
    "WindowsPerformanceBoundary",
    "WindowsStorageBoundary",
    "assert_operation_policy_allowed",
    "assert_process_target_allowed",
    "get_optimization_registry",
]
