"""Windows-exclusive platform detection tests for Unreal Antigravity Bridge."""

from __future__ import annotations

import platform
import unittest
from unittest.mock import patch

from unreal_antigravity_bridge.errors import PlatformNotSupportedError
from unreal_antigravity_bridge.windows import (
    WindowsAdapter,
    WindowsPlatformAdapter,
    detect_system,
    get_platform_adapter,
)


class TestPlatformDetection(unittest.TestCase):
    """Verify Windows 10/11 exclusivity and rejection of non-Windows OS targets."""

    def test_detect_system_windows_10_and_11(self) -> None:
        with (
            patch.object(platform, "system", return_value="Windows"),
            patch.object(platform, "release", return_value="11"),
        ):
            self.assertEqual(detect_system(), "windows")
        with (
            patch.object(platform, "system", return_value="Windows"),
            patch.object(platform, "release", return_value="10"),
        ):
            self.assertEqual(detect_system(), "windows")

    def test_rejects_legacy_windows(self) -> None:
        with (
            patch.object(platform, "system", return_value="Windows"),
            patch.object(platform, "release", return_value="8.1"),
            self.assertRaises(PlatformNotSupportedError),
        ):
            detect_system()

    def test_rejects_darwin(self) -> None:
        with (
            patch.object(platform, "system", return_value="Darwin"),
            self.assertRaises(PlatformNotSupportedError),
        ):
            detect_system()

    def test_rejects_linux(self) -> None:
        with (
            patch.object(platform, "system", return_value="Linux"),
            self.assertRaises(PlatformNotSupportedError),
        ):
            detect_system()

    def test_get_platform_adapter_windows_and_rejections(self) -> None:
        win = get_platform_adapter(force_platform="windows")
        self.assertIsInstance(win, WindowsPlatformAdapter)
        self.assertIs(WindowsAdapter, WindowsPlatformAdapter)
        self.assertEqual(win.name, "windows")

        for unsupported in ("macos", "darwin", "linux", "solaris"):
            with self.subTest(platform=unsupported), self.assertRaises(PlatformNotSupportedError):
                get_platform_adapter(force_platform=unsupported)

    def test_current_windows_adapter_loads(self) -> None:
        adapter = get_platform_adapter()
        self.assertEqual(adapter.name, "windows")
        self.assertIn(adapter.detect_architecture(), ("x86_64", "arm64", "amd64"))
