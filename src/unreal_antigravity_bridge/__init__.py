"""Unreal Antigravity Bridge — Windows-exclusive Unreal Engine plugin & MCP control library."""

from __future__ import annotations

from unreal_antigravity_bridge.errors import (
    BridgeError,
    GameplayAutomationError,
    IdentityVerificationError,
    MCPError,
    OptimizationNotImplementedError,
    PlatformNotSupportedError,
    SecurityViolationError,
    SpecValidationError,
    TransactionError,
    UnrealConfigurationError,
)

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "BridgeError",
    "GameplayAutomationError",
    "IdentityVerificationError",
    "MCPError",
    "OptimizationNotImplementedError",
    "PlatformNotSupportedError",
    "SecurityViolationError",
    "SpecValidationError",
    "TransactionError",
    "UnrealConfigurationError",
]
