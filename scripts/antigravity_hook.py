"""Windows-native Antigravity lifecycle hook CLI wrapper."""

from __future__ import annotations

import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    """Run Antigravity ``SessionStart`` or ``PreToolUse`` hook handler."""
    src_dir = Path(__file__).resolve().parents[1] / "src"
    if str(src_dir) not in sys.path:
        sys.path.insert(0, str(src_dir))
    from unreal_antigravity_bridge.antigravity.hooks import run_hook_cli

    return run_hook_cli(argv)


if __name__ == "__main__":
    raise SystemExit(main())
