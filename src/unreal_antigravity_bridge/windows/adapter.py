"""Windows 10/11-exclusive platform adapter for Unreal Engine and Google Antigravity."""

from __future__ import annotations

import ipaddress
import json
import ntpath
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any

from unreal_antigravity_bridge.errors import (
    PlatformNotSupportedError,
    SecurityViolationError,
    UnrealConfigurationError,
)


def detect_system() -> str:
    """Verify the host OS is Windows 10 or Windows 11 and return ``'windows'``."""
    sys_name = platform.system().lower()
    if sys_name != "windows":
        raise PlatformNotSupportedError(
            "Unreal Antigravity Bridge supports Windows 10 and Windows 11 exclusively. "
            f"Detected unsupported system: {platform.system()!r}"
        )
    if sys.platform == "win32":
        release = platform.release().strip()
        if release and release not in {"10", "11"}:
            try:
                major = int(release.split(".")[0])
            except ValueError:
                major = 0
            if major < 10:
                raise PlatformNotSupportedError(
                    f"Windows 10 or Windows 11 is required. Detected Windows release: {release!r}"
                )
    return "windows"


class WindowsPlatformAdapter:
    """Platform adapter for Windows 10 and Windows 11 operating systems."""

    @property
    def name(self) -> str:
        """Return canonical platform identifier ``'windows'``."""
        return "windows"

    def detect_os(self) -> dict[str, str]:
        """Return Windows operating system metadata."""
        return {
            "platform": "windows",
            "system": platform.system(),
            "release": platform.release(),
            "version": platform.version(),
            "machine": platform.machine(),
        }

    def detect_architecture(self) -> str:
        """Return normalized CPU architecture (``'x86_64'`` or ``'arm64'``)."""
        mach = platform.machine().lower()
        if mach in ("amd64", "x86_64"):
            return "x86_64"
        if mach in ("arm64", "aarch64"):
            return "arm64"
        return mach

    def parse_uproject_descriptor(self, project_path: Path | str) -> dict[str, Any]:
        """Parse and validate a ``.uproject`` JSON descriptor."""
        path = Path(project_path).resolve()
        if not path.is_file() or path.suffix.lower() != ".uproject":
            raise UnrealConfigurationError(f"Project descriptor not found or invalid extension: {path}")
        raw = path.read_bytes().decode("utf-8-sig")
        data = json.loads(raw)
        if not isinstance(data, dict) or not isinstance(data.get("FileVersion"), int):
            raise UnrealConfigurationError(f"Invalid Unreal project descriptor format: {path}")
        return data

    def resolve_associated_engine(self, project_path: Path, association: str) -> Path | None:
        """Resolve relative or registry-mapped ``EngineAssociation`` from a ``.uproject``."""
        if not association:
            return None
        clean_assoc = association.replace("\\", "/")
        if "/" in clean_assoc:
            candidate = (project_path.parent / clean_assoc).resolve()
            if (candidate / "Engine/Build/Build.version").is_file():
                return candidate
        if sys.platform == "win32":
            reg_engines = self._discover_registry_builds()
            if association in reg_engines:
                return reg_engines[association]
        return None

    def _discover_registry_builds(self) -> dict[str, Path]:
        """Read custom Unreal Engine build mappings from HKCU registry on Windows."""
        builds: dict[str, Path] = {}
        if sys.platform != "win32":
            return builds
        try:
            import winreg

            key_path = r"Software\Epic Games\Unreal Engine\Builds"
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
                index = 0
                while True:
                    try:
                        name, value, _ = winreg.EnumValue(key, index)
                        index += 1
                    except OSError:
                        break
                    if isinstance(value, str) and value.strip():
                        cand = Path(value).resolve()
                        if (cand / "Engine/Build/Build.version").is_file():
                            builds[name] = cand
        except OSError:
            pass
        return builds

    def discover_engine_installations(self) -> list[dict[str, Any]]:
        """Discover installed Unreal Engine 5.8+ installations on Windows."""
        found: list[dict[str, Any]] = []
        seen_roots: set[Path] = set()
        program_data = Path(os.environ.get("PROGRAMDATA", "C:/ProgramData"))

        # 1. Epic Games Launcher item manifests
        manifest_dir = program_data / "Epic" / "EpicGamesLauncher" / "Data" / "Manifests"
        if manifest_dir.is_dir():
            for item in sorted(manifest_dir.glob("*.item")):
                try:
                    data = json.loads(item.read_bytes().decode("utf-8-sig"))
                    app_name = str(data.get("AppName", ""))
                    loc = data.get("InstallLocation")
                    if loc and ("UE_" in app_name or "UnrealEngine" in app_name):
                        engine_path = Path(loc).resolve()
                        if (
                            engine_path not in seen_roots
                            and (engine_path / "Engine/Build/Build.version").is_file()
                        ):
                            seen_roots.add(engine_path)
                            found.append(
                                {
                                    "version": data.get("AppVersionString", app_name),
                                    "path": engine_path,
                                    "source": "epic_launcher_manifest",
                                }
                            )
                except (OSError, ValueError):
                    continue

        # 2. Epic Games Launcher LauncherInstalled.dat
        launcher_dat = program_data / "Epic" / "UnrealEngineLauncher" / "LauncherInstalled.dat"
        if launcher_dat.is_file():
            try:
                dat = json.loads(launcher_dat.read_bytes().decode("utf-8-sig"))
                for entry in dat.get("InstallationList", []):
                    if not isinstance(entry, dict):
                        continue
                    app_name = str(entry.get("AppName", ""))
                    loc = entry.get("InstallLocation")
                    if loc and ("UE_" in app_name or "UnrealEngine" in app_name):
                        engine_path = Path(loc).resolve()
                        if (
                            engine_path not in seen_roots
                            and (engine_path / "Engine/Build/Build.version").is_file()
                        ):
                            seen_roots.add(engine_path)
                            found.append(
                                {
                                    "version": entry.get("AppVersion", app_name),
                                    "path": engine_path,
                                    "source": "launcher_installed_dat",
                                }
                            )
            except (OSError, ValueError):
                pass

        # 3. HKCU Registry custom engine builds
        for reg_key, reg_path in self._discover_registry_builds().items():
            if reg_path not in seen_roots:
                seen_roots.add(reg_path)
                found.append(
                    {
                        "version": reg_path.name or reg_key,
                        "path": reg_path,
                        "source": "windows_registry_builds",
                    }
                )

        # 4. Standard installation directories across common drives
        for drive in ("C", "D", "E"):
            candidates = [
                Path(f"{drive}:/UE_5.8"),
                Path(f"{drive}:/UE_5.9"),
                Path(f"{drive}:/Program Files/Epic Games/UE_5.8"),
                Path(f"{drive}:/Program Files/Epic Games/UE_5.9"),
            ]
            for cand in candidates:
                cand_res = cand.resolve()
                if cand_res not in seen_roots and (cand_res / "Engine/Build/Build.version").is_file():
                    seen_roots.add(cand_res)
                    found.append(
                        {
                            "version": cand_res.name,
                            "path": cand_res,
                            "source": "standard_directory",
                        }
                    )

        return found

    def resolve_engine_root(
        self,
        explicit_engine: Path | str | None = None,
        project_path: Path | str | None = None,
    ) -> Path:
        """Resolve an Unreal Engine root directory from CLI flags, env, .uproject, or discovery."""
        if explicit_engine:
            explicit_path = Path(explicit_engine).resolve()
            if (explicit_path / "Engine/Build/Build.version").is_file():
                return explicit_path
            raise FileNotFoundError(
                f"Specified engine path does not contain Engine/Build/Build.version: {explicit_path}"
            )

        env_root = os.environ.get("UE_ENGINE_ROOT")
        if env_root:
            env_path = Path(env_root).resolve()
            if (env_path / "Engine/Build/Build.version").is_file():
                return env_path

        if project_path:
            proj = Path(project_path).resolve()
            try:
                data = self.parse_uproject_descriptor(proj)
                assoc = str(data.get("EngineAssociation", ""))
                associated = self.resolve_associated_engine(proj, assoc)
                if associated:
                    return associated
            except (OSError, ValueError, UnrealConfigurationError):
                pass

        installs = self.discover_engine_installations()
        if installs:
            return Path(installs[0]["path"])

        raise FileNotFoundError(
            "Could not discover an installed Unreal Engine root on Windows. Specify --engine explicitly."
        )

    def resolve_editor_executable(self, engine_root: Path | str) -> Path:
        """Return ``Engine/Binaries/Win64/UnrealEditor.exe`` beneath *engine_root*."""
        root = Path(engine_root)
        if os.name == "nt":
            root = root.resolve()
        return root / "Engine/Binaries/Win64/UnrealEditor.exe"

    def resolve_antigravity_cli(self) -> Path | None:
        """Locate the Antigravity CLI executable (``agy``) on Windows if installed."""
        for candidate_name in ("agy.cmd", "agy.exe", "agy"):
            found = shutil.which(candidate_name)
            if found:
                path = Path(found)
                return path.resolve() if os.name == "nt" else path

        bundled = Path.home() / ".gemini" / "bin" / "agy.exe"
        if bundled.is_file():
            return bundled.resolve()

        localappdata = os.environ.get("LOCALAPPDATA")
        if localappdata:
            for rel in ("Programs/Antigravity/bin/agy.cmd", "Programs/Antigravity/agy.exe"):
                cand = Path(localappdata) / rel
                if cand.is_file():
                    return cand

        return None

    def inspect_port_owner(self, port: int) -> int | None:
        """Return the PID owning a loopback TCP listener on *port*, rejecting wildcards.

        Returns ``None`` if no loopback listener is present. Raises
        :class:`SecurityViolationError` if a non-loopback or wildcard listener binds *port*.
        """
        try:
            output = subprocess.check_output(
                ["netstat", "-ano", "-p", "tcp"],
                text=True,
                stderr=subprocess.DEVNULL,
                timeout=10,
            )
        except (OSError, subprocess.SubprocessError):
            return None

        line_re = re.compile(r"^\s*TCP\s+(\S+):(\d+)\s+\S+\s+LISTENING\s+(\d+)\s*$", re.IGNORECASE)
        loopback_pids: set[int] = set()
        for line in output.splitlines():
            match = line_re.match(line)
            if not match:
                continue
            raw_addr, raw_port, raw_pid = match.group(1), int(match.group(2)), int(match.group(3))
            if raw_port != int(port):
                continue
            clean_addr = raw_addr.strip("[]")
            try:
                is_loopback = ipaddress.ip_address(clean_addr).is_loopback
            except ValueError:
                is_loopback = False
            if not is_loopback:
                raise SecurityViolationError(
                    f"Refusing non-loopback listener {raw_addr} on Unreal MCP port {port}"
                )
            loopback_pids.add(raw_pid)

        if len(loopback_pids) != 1:
            return None
        return next(iter(loopback_pids))

    def find_running_editor_processes(self) -> list[dict[str, Any]]:
        """Query running ``UnrealEditor.exe`` processes via Windows CIM."""
        processes: list[dict[str, Any]] = []
        ps_cmd = (
            "Get-CimInstance Win32_Process -Filter \"Name = 'UnrealEditor.exe'\" | "
            "Select-Object ProcessId, ExecutablePath, CommandLine | ConvertTo-Json -Compress"
        )
        try:
            res = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps_cmd],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if res.returncode == 0 and res.stdout.strip() and res.stdout.strip() != "null":
                items = json.loads(res.stdout.strip())
                if isinstance(items, dict):
                    items = [items]
                if isinstance(items, list):
                    for item in items:
                        if isinstance(item, dict):
                            processes.append(
                                {
                                    "pid": item.get("ProcessId"),
                                    "executable": item.get("ExecutablePath"),
                                    "cmdline": item.get("CommandLine", ""),
                                }
                            )
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
        return processes

    def verify_project_identity(
        self,
        port: int,
        project_path: Path | str,
        engine_root: Path | str | None = None,
    ) -> bool:
        """Verify that the loopback listener on *port* is an authentic UnrealEditor.exe for *project_path*."""
        try:
            pid = self.inspect_port_owner(port)
        except SecurityViolationError:
            return False
        if not pid:
            return False

        proj_path = Path(project_path)
        if os.name == "nt":
            proj_path = proj_path.resolve()

        ps_cmd = (
            f'Get-CimInstance Win32_Process -Filter "ProcessId = {int(pid)}" | '
            "Select-Object ProcessId, ExecutablePath, CommandLine | ConvertTo-Json -Compress"
        )
        try:
            res = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps_cmd],
                capture_output=True,
                text=True,
                timeout=10,
            )
            if res.returncode != 0 or not res.stdout.strip():
                return False
            data = json.loads(res.stdout.strip())
            if not isinstance(data, dict):
                return False

            exe_raw = str(data.get("ExecutablePath") or "")
            cmdline = str(data.get("CommandLine") or "")

            norm_exe = exe_raw.replace("\\", "/").rstrip("/").lower()
            if Path(norm_exe).name != "unrealeditor.exe":
                return False

            if engine_root:
                expected_bin = self.resolve_editor_executable(Path(engine_root))
                norm_expected = str(expected_bin).replace("\\", "/").rstrip("/").lower()
                if norm_exe != norm_expected:
                    return False

            paths = re.findall(r'"([^"\r\n]+\.uproject)"|([^\s"]+\.uproject)', cmdline, re.I)
            if len(paths) != 1:
                return False

            project_arg = paths[0][0] or paths[0][1]
            if not ntpath.isabs(project_arg) or not ntpath.splitdrive(project_arg)[0]:
                return False

            return ntpath.normcase(ntpath.normpath(project_arg)) == ntpath.normcase(
                ntpath.normpath(str(proj_path))
            )
        except (OSError, subprocess.SubprocessError, ValueError):
            return False

    def check_toolchain_prerequisites(self) -> dict[str, Any]:
        """Check MSVC ``cl.exe`` and Visual Studio Installer availability on Windows."""
        result: dict[str, Any] = {"has_compiler": False, "compiler_path": None, "details": []}
        cl_path = shutil.which("cl.exe")
        if cl_path:
            result["has_compiler"] = True
            result["compiler_path"] = str(Path(cl_path).resolve())
            result["details"].append("MSVC cl.exe detected on PATH.")

        program_files_x86 = os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)")
        vswhere = Path(program_files_x86) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
        if vswhere.is_file():
            result["details"].append("Visual Studio Installer (vswhere) present.")

        return result

    def is_port_in_use(self, port: int, host: str = "127.0.0.1") -> bool:
        """Check if a loopback TCP port is accepting connections."""
        clean = host.strip().lower()
        if clean != "localhost":
            try:
                if not ipaddress.ip_address(clean).is_loopback:
                    raise SecurityViolationError(f"Refusing non-loopback port probe host: {host!r}")
            except ValueError as exc:
                raise SecurityViolationError(f"Refusing invalid port probe host: {host!r}") from exc
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(1.0)
            return sock.connect_ex((host, port)) == 0

    def launch_editor(
        self,
        project_path: Path | str,
        engine_root: Path | str,
        port: int = 8000,
        extra_args: list[str] | None = None,
    ) -> dict[str, Any]:
        """Launch UnrealEditor.exe with loopback-enforced MCP arguments."""
        proj = Path(project_path).resolve()
        engine = Path(engine_root).resolve()
        editor_exe = self.resolve_editor_executable(engine)

        if not editor_exe.is_file():
            raise FileNotFoundError(f"Unreal Editor executable not found: {editor_exe}")

        if self.is_port_in_use(port):
            raise ConnectionError(
                f"Port {port} is already in use. Specify a free port or inspect the active editor."
            )

        cmd = [
            str(editor_exe),
            str(proj),
            "-ModelContextProtocolStartServer",
            f"-ModelContextProtocolPort={int(port)}",
            "-ini:Engine:[HTTPServer.Listeners]:DefaultBindAddress=127.0.0.1",
        ]
        if extra_args:
            cmd.extend(extra_args)

        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )

        return {
            "status": "launched",
            "pid": proc.pid,
            "executable": str(editor_exe),
            "project": str(proj),
            "port": int(port),
            "engine": str(engine),
        }


WindowsAdapter = WindowsPlatformAdapter


def get_platform_adapter(force_platform: str | None = None) -> WindowsPlatformAdapter:
    """Return the Windows 10/11 platform adapter, rejecting non-Windows targets."""
    if force_platform is not None:
        if force_platform.lower() != "windows":
            raise PlatformNotSupportedError(
                f"Unsupported platform specified: {force_platform!r}. Only 'windows' is supported."
            )
    else:
        detect_system()
    return WindowsPlatformAdapter()
