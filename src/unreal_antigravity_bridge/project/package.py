"""Deterministic source-only Antigravity bundle; never publishes or certifies it."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import zipfile
from pathlib import Path

FILES = (
    "plugin.json",
    "mcp_config.json",
    "hooks.json",
    "LICENSE",
    "THIRD_PARTY_NOTICES.md",
    "README.md",
    "SECURITY.md",
    "CHANGELOG.md",
    "pyproject.toml",
    "SOURCE_AUDIT.md",
    "ARCHITECTURE.md",
    "FUNCTIONAL_PARITY.md",
    "ARC_STATUS.md",
    "VERIFICATION_REPORT.md",
    "SECURITY_AUDIT.md",
    "ROADMAP.md",
)
DIRECTORIES = ("src", "scripts", "rules", "skills", "templates", "assets", "unreal")
EXTENSIONS = {".py", ".ps1", ".md", ".json", ".svg", ".ini", ".example", ".h", ".cpp", ".cs", ".uplugin"}
EXCLUDED = {"__pycache__", "Binaries", "Intermediate", ".git", ".venv", "node_modules"}
DOCUMENTS = (
    "docs/integration/RELEASE_READINESS.md",
    "docs/integration/ARC_DIRECTIVE_MATRIX.md",
    "docs/integration/WORLD_STATE_RECOVERY.md",
    "docs/integration/BUILD_PREREQUISITES.md",
    "docs/integration/DISTRIBUTION.md",
    "docs/integration/INSTALL_WINDOWS.md",
    "docs/integration/TROUBLESHOOTING.md",
    "docs/integration/RUNTIME_CHECKPOINT.md",
    "docs/SECURITY_ASSESSMENT.md",
    "docs/TEST_EXECUTION_LOG.md",
)
SECRET = re.compile(
    rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|AIza[0-9A-Za-z_-]{35}|gh[pousr]_[0-9A-Za-z]{30,}"
)


def build_bundle(root: Path, output: Path) -> dict[str, object]:
    """Package allowlisted source with fixed ZIP metadata and a content manifest."""
    root = root.resolve(strict=True)
    paths = {root / name for name in FILES}
    for folder in DIRECTORIES:
        directory = root / folder
        if directory.is_symlink():
            raise ValueError("Package roots must not be symbolic links")
        for path in directory.rglob("*"):
            relative = path.relative_to(root)
            if any(part in EXCLUDED for part in relative.parts):
                continue
            if path.is_symlink():
                raise ValueError("Package contains a symbolic link: " + relative.as_posix())
            if path.is_file() and (path.suffix in EXTENSIONS or path.name in {"LICENSE", "NOTICE"}):
                paths.add(path)
    paths.update(root / name for name in DOCUMENTS)
    payloads = {}
    for path in sorted(paths):
        if not path.resolve(strict=True).is_relative_to(root) or path.is_symlink():
            raise ValueError("Package file escapes its source root")
        name = path.relative_to(root).as_posix()
        if any(part.lower().startswith((".env", "credentials", "secret")) for part in Path(name).parts):
            raise ValueError("Credential-like filename is not distributable: " + name)
        raw = path.read_bytes()
        if SECRET.search(raw):
            raise ValueError("Potential credential detected in " + name)
        # Normalize checkout line endings for byte-identical Windows/Linux source archives.
        payloads[name] = raw.replace(b"\r\n", b"\n")
    version = json.loads(payloads["plugin.json"])["version"]
    manifest = {
        "version": version,
        "status": "UNCERTIFIED",
        "tests_run_by_packager": False,
        "native_binaries_included": False,
        "files": {name: hashlib.sha256(raw).hexdigest() for name, raw in sorted(payloads.items())},
    }
    payloads["distribution-manifest.json"] = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode()
    output.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation protects earlier releases; never overwrite a package.
    with output.open("xb") as handle, zipfile.ZipFile(handle, "w", compression=zipfile.ZIP_STORED) as archive:
        for name, raw in sorted(payloads.items()):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, raw)
    return {
        "path": str(output.resolve()),
        "sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
        "files": len(payloads),
        "status": "UNCERTIFIED",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    print(json.dumps(build_bundle(args.root, args.output), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
