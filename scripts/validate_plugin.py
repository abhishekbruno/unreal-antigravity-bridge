"""Validate native Antigravity plugin manifest, MCP config, hooks, rules, and skills."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    """Validate an Antigravity plugin directory and emit JSON diagnostics."""
    src_dir = Path(__file__).resolve().parents[1] / "src"
    if str(src_dir) not in sys.path:
        sys.path.insert(0, str(src_dir))
    from unreal_antigravity_bridge.antigravity.config import validate_plugin_bundle

    default_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--plugin-dir",
        type=Path,
        default=default_root,
        help="Path to plugin root directory (default: repository root)",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Treat warnings as validation failures",
    )
    args = parser.parse_args(argv)

    result = validate_plugin_bundle(args.plugin_dir)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if not result["valid"]:
        return 1
    if args.strict and result.get("warnings"):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
