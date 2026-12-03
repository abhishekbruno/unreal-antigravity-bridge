"""Tests for ARC 01 Phase 01 Windows optimization module boundaries and safety gates."""

from __future__ import annotations

import unittest

from unreal_antigravity_bridge.errors import (
    OptimizationNotImplementedError,
    SecurityViolationError,
)
from unreal_antigravity_bridge.optimization import (
    OPTIMIZATION_MODULE_CLASSES,
    RESOURCE_MANAGEMENT_REFERENCE,
    OptimizationModule,
    get_optimization_registry,
)
from unreal_antigravity_bridge.windows.process_guard import (
    CRITICAL_WINDOWS_PROCESSES,
    is_critical_windows_process,
)


class TestOptimizationBoundaries(unittest.TestCase):
    """Ensure Phase 01 optimization modules stay read-only contracts with strict safety gates."""

    EXPECTED_MODULES = (
        "windows-optimizer",
        "windows-memory",
        "windows-storage",
        "windows-network",
        "windows-performance",
    )

    def test_all_five_module_boundaries_registered(self) -> None:
        registry = get_optimization_registry()
        self.assertEqual(set(registry), set(self.EXPECTED_MODULES))
        self.assertEqual(set(OPTIMIZATION_MODULE_CLASSES), set(self.EXPECTED_MODULES))

        for name, mod in registry.items():
            self.assertIsInstance(mod, OptimizationModule)
            self.assertEqual(mod.module_name, name)
            self.assertFalse(mod.phase_implemented)

            boundary = mod.describe_boundary()
            self.assertEqual(boundary["reference_doc"], RESOURCE_MANAGEMENT_REFERENCE)
            self.assertFalse(boundary["phase_implemented"])
            self.assertGreaterEqual(len(boundary["planned_actions"]), 2)

            preflight = mod.preflight_contract()
            self.assertEqual(preflight.status, "boundary_only")
            self.assertEqual(preflight.module, name)

    def test_every_action_is_phase_01_gated_and_never_executes(self) -> None:
        registry = get_optimization_registry()
        for mod in registry.values():
            for action in mod.list_planned_actions():
                with (
                    self.subTest(module=mod.module_name, action=action.action_id),
                    self.assertRaises(OptimizationNotImplementedError),
                ):
                    mod.execute_action(action.action_id, approved=True, dry_run=False)

    def test_critical_windows_processes_and_security_policies_blocked(self) -> None:
        for proc in (
            "System",
            "csrss.exe",
            "lsass.exe",
            "svchost.exe",
            "explorer.exe",
            "MsMpEng.exe",
            "SecurityHealthService.exe",
            "Antigravity.exe",
            "agy.exe",
            "UnrealEditor.exe",
        ):
            self.assertIn(proc.lower(), CRITICAL_WINDOWS_PROCESSES)
            self.assertTrue(is_critical_windows_process(proc))

        memory_mod = get_optimization_registry()["windows-memory"]
        with self.assertRaises(SecurityViolationError):
            memory_mod.execute_action(
                "memory.close_approved_noncritical_app",
                approved=True,
                dry_run=False,
                target_process="MsMpEng.exe",
            )
        with self.assertRaises(SecurityViolationError):
            memory_mod.execute_action(
                "memory.close_approved_noncritical_app",
                approved=True,
                dry_run=False,
                target_process="UnrealEditor.exe",
            )

        network_mod = get_optimization_registry()["windows-network"]
        for forbidden in ("disable_defender", "disable_antivirus", "disable_firewall", "bypass_uac"):
            with self.assertRaises(SecurityViolationError):
                network_mod.execute_action(forbidden, approved=True, dry_run=False)
