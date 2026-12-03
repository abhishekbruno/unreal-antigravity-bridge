"""Windows 10/11-exclusive platform adapter and process identity guards."""

from __future__ import annotations

from unreal_antigravity_bridge.windows.adapter import (
    WindowsAdapter,
    WindowsPlatformAdapter,
    detect_system,
    get_platform_adapter,
)
from unreal_antigravity_bridge.windows.process_guard import (
    CRITICAL_WINDOWS_PROCESSES,
    inspect_windows_port_listeners,
    is_critical_windows_process,
)

__all__ = [
    "CRITICAL_WINDOWS_PROCESSES",
    "WindowsAdapter",
    "WindowsPlatformAdapter",
    "detect_system",
    "get_platform_adapter",
    "inspect_windows_port_listeners",
    "is_critical_windows_process",
]
