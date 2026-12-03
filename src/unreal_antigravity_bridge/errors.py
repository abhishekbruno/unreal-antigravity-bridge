"""Structured error hierarchy for Unreal Antigravity Bridge."""

from __future__ import annotations


class BridgeError(RuntimeError):
    """Base exception for all Unreal Antigravity Bridge errors."""

    def __init__(self, message: str, *, code: str = "BRIDGE_ERROR") -> None:
        self.code = code
        super().__init__(message)


class PlatformNotSupportedError(BridgeError):
    """Raised when invoked on an operating system other than Windows 10/11."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="PLATFORM_NOT_SUPPORTED")


class MCPError(BridgeError):
    """Raised on MCP transport, JSON-RPC, schema validation, or tool execution failures."""

    def __init__(self, message: str, *, code: str = "MCP_ERROR") -> None:
        super().__init__(message, code=code)


class SecurityViolationError(MCPError):
    """Raised when loopback, listener, path, or privilege security invariants are violated."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="SECURITY_VIOLATION")


class IdentityVerificationError(MCPError):
    """Raised when two-factor Unreal Editor process or log identity verification fails."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="IDENTITY_VERIFICATION_FAILED")


class UnrealConfigurationError(BridgeError):
    """Raised when .uproject, engine installation, or INI configuration is invalid."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="UNREAL_CONFIGURATION_ERROR")


class SpecValidationError(ValueError):
    """Raised when a declarative Blueprint or gameplay specification fails validation."""

    def __init__(self, path: str, message: str) -> None:
        self.errors = [{"path": path, "message": message}]
        super().__init__(f"{path}: {message}")


class TransactionError(MCPError):
    """Raised when guarded level or entity creation transactions cannot proceed safely."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="TRANSACTION_ERROR")


class GameplayAutomationError(BridgeError):
    """Raised when the automated gameplay pipeline encounters an unrecoverable failure."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="GAMEPLAY_AUTOMATION_ERROR")


class OptimizationNotImplementedError(BridgeError, NotImplementedError):
    """Raised when a Phase 01 optimization boundary is called for system-changing execution."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="OPTIMIZATION_PHASE_GATED")
