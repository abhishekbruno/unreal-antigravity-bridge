"""Unit tests for the Windows 10/11 platform adapter, discovery, and loopback security."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from unreal_antigravity_bridge.errors import SecurityViolationError
from unreal_antigravity_bridge.windows.adapter import WindowsPlatformAdapter


class TestWindowsAdapter(unittest.TestCase):
    """Validate Windows engine discovery, loopback socket guards, and Antigravity detection."""

    def setUp(self) -> None:
        self.adapter = WindowsPlatformAdapter()

    def test_detect_os_and_architecture(self) -> None:
        with patch("platform.machine", return_value="AMD64"):
            self.assertEqual(self.adapter.detect_architecture(), "x86_64")
        with patch("platform.machine", return_value="ARM64"):
            self.assertEqual(self.adapter.detect_architecture(), "arm64")
        info = self.adapter.detect_os()
        self.assertEqual(info["platform"], "windows")

    def test_windows_engine_discovery_epic_manifests_and_launcher_dat(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            mock_engine_a = tmp / "UE_5.8"
            (mock_engine_a / "Engine" / "Binaries" / "Win64").mkdir(parents=True)
            (mock_engine_a / "Engine" / "Build").mkdir(parents=True)
            (mock_engine_a / "Engine" / "Binaries" / "Win64" / "UnrealEditor.exe").touch()
            (mock_engine_a / "Engine" / "Build" / "Build.version").write_text(
                json.dumps({"MajorVersion": 5, "MinorVersion": 8, "PatchVersion": 4}),
                encoding="utf-8",
            )

            mock_engine_b = tmp / "UE_5.9"
            (mock_engine_b / "Engine" / "Binaries" / "Win64").mkdir(parents=True)
            (mock_engine_b / "Engine" / "Build").mkdir(parents=True)
            (mock_engine_b / "Engine" / "Binaries" / "Win64" / "UnrealEditor.exe").touch()
            (mock_engine_b / "Engine" / "Build" / "Build.version").write_text(
                json.dumps({"MajorVersion": 5, "MinorVersion": 9, "PatchVersion": 0}),
                encoding="utf-8",
            )

            manifests = tmp / "Epic" / "EpicGamesLauncher" / "Data" / "Manifests"
            manifests.mkdir(parents=True)
            (manifests / "UE58.item").write_text(
                json.dumps(
                    {
                        "AppName": "UE_5.8",
                        "AppVersionString": "5.8.4",
                        "InstallLocation": str(mock_engine_a),
                    }
                ),
                encoding="utf-8",
            )

            launcher_dat = tmp / "Epic" / "UnrealEngineLauncher" / "LauncherInstalled.dat"
            launcher_dat.parent.mkdir(parents=True)
            launcher_dat.write_text(
                json.dumps(
                    {
                        "InstallationList": [
                            {
                                "AppName": "UE_5.9",
                                "AppVersion": "5.9.0",
                                "InstallLocation": str(mock_engine_b),
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )

            with (
                patch.dict(os.environ, {"ProgramData": str(tmp)}),
                patch.object(self.adapter, "_discover_registry_builds", return_value={}),
            ):
                results = self.adapter.discover_engine_installations()
            by_source = {r["source"]: r["path"] for r in results}
            self.assertEqual(by_source.get("epic_launcher_manifest"), mock_engine_a.resolve())
            self.assertEqual(by_source.get("launcher_installed_dat"), mock_engine_b.resolve())

    def test_resolve_associated_engine_with_windows_backslashes(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            engine = root / "SourceBuild"
            (engine / "Engine" / "Build").mkdir(parents=True)
            (engine / "Engine" / "Build" / "Build.version").write_text("{}", encoding="utf-8")
            proj_dir = root / "Games" / "Demo"
            proj_dir.mkdir(parents=True)
            uproject = proj_dir / "Demo.uproject"
            uproject.write_text("{}", encoding="utf-8")

            resolved = self.adapter.resolve_associated_engine(uproject, r".\..\..\SourceBuild")
            self.assertEqual(resolved, engine.resolve())

    def test_resolve_antigravity_cli(self) -> None:
        with patch("shutil.which") as mock_which:
            mock_which.side_effect = lambda name: (
                r"C:\Program Files\Antigravity\agy.cmd" if name == "agy.cmd" else None
            )
            found = self.adapter.resolve_antigravity_cli()
            self.assertIsNotNone(found)

    def test_resolve_editor_executable(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            engine = Path(tmpdir) / "UE_5.8"
            exe = self.adapter.resolve_editor_executable(engine)
            self.assertEqual(exe, engine.resolve() / "Engine" / "Binaries" / "Win64" / "UnrealEditor.exe")

    def test_inspect_port_owner_loopback_and_wildcard_rejection(self) -> None:
        mock_netstat = "  TCP    127.0.0.1:8000         0.0.0.0:0              LISTENING       12345\r\n"
        with patch("subprocess.check_output", return_value=mock_netstat):
            owner_pid = self.adapter.inspect_port_owner(8000)
            self.assertEqual(owner_pid, 12345)

        unsafe_netstat = "  TCP    0.0.0.0:8000           0.0.0.0:0              LISTENING       9999\r\n"
        with (
            patch("subprocess.check_output", return_value=unsafe_netstat),
            self.assertRaises(SecurityViolationError),
        ):
            self.adapter.inspect_port_owner(8000)

    def test_verify_project_identity_matches_exact_project_and_engine(self) -> None:
        proj = Path(r"C:\Projects\MyGame\MyGame.uproject")
        engine = Path(r"C:\Epic\UE_5.8")
        netstat_out = "  TCP    127.0.0.1:8000         0.0.0.0:0              LISTENING       1234\r\n"

        good_proc = json.dumps(
            {
                "ProcessId": 1234,
                "ExecutablePath": r"C:\Epic\UE_5.8\Engine\Binaries\Win64\UnrealEditor.exe",
                "CommandLine": r'"C:\Epic\UE_5.8\Engine\Binaries\Win64\UnrealEditor.exe" "C:\Projects\MyGame\MyGame.uproject"',
            }
        )
        with (
            patch("subprocess.check_output", return_value=netstat_out),
            patch("subprocess.run", return_value=MagicMock(returncode=0, stdout=good_proc)),
        ):
            self.assertTrue(self.adapter.verify_project_identity(8000, proj, engine))

        bad_proj = json.dumps(
            {
                "ProcessId": 1234,
                "ExecutablePath": r"C:\Epic\UE_5.8\Engine\Binaries\Win64\UnrealEditor.exe",
                "CommandLine": r'"C:\Projects\Other\Other.uproject"',
            }
        )
        with (
            patch("subprocess.check_output", return_value=netstat_out),
            patch("subprocess.run", return_value=MagicMock(returncode=0, stdout=bad_proj)),
        ):
            self.assertFalse(self.adapter.verify_project_identity(8000, proj, engine))

        rel_proj = json.dumps(
            {
                "ProcessId": 1234,
                "ExecutablePath": r"C:\Epic\UE_5.8\Engine\Binaries\Win64\UnrealEditor.exe",
                "CommandLine": r"UnrealEditor.exe MyGame.uproject",
            }
        )
        with (
            patch("subprocess.check_output", return_value=netstat_out),
            patch("subprocess.run", return_value=MagicMock(returncode=0, stdout=rel_proj)),
        ):
            self.assertFalse(self.adapter.verify_project_identity(8000, proj, engine))

    def test_launch_editor_enforces_loopback_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            engine = tmp / "UE_5.8"
            (engine / "Engine" / "Binaries" / "Win64").mkdir(parents=True)
            (engine / "Engine" / "Binaries" / "Win64" / "UnrealEditor.exe").touch()
            uproject = tmp / "Game.uproject"
            uproject.write_text('{"FileVersion": 3}', encoding="utf-8")

            with (
                patch.object(self.adapter, "is_port_in_use", return_value=False),
                patch("subprocess.Popen", return_value=MagicMock(pid=7788)) as mock_popen,
            ):
                res = self.adapter.launch_editor(uproject, engine, port=8123)
            self.assertEqual(res["pid"], 7788)
            cmd = mock_popen.call_args[0][0]
            self.assertIn("-ModelContextProtocolStartServer", cmd)
            self.assertIn("-ModelContextProtocolPort=8123", cmd)
            self.assertIn("-ini:Engine:[HTTPServer.Listeners]:DefaultBindAddress=127.0.0.1", cmd)
