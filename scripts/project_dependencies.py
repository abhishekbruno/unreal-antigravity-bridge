"""Thin Windows CLI wrapper for ``unreal_antigravity_bridge.intelligence.dependencies``."""

from __future__ import annotations

import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    """Delegate execution to ``unreal_antigravity_bridge.intelligence.dependencies.main`` with checkout ``src/`` fallback."""
    src_dir = Path(__file__).resolve().parents[1] / "src"
    if str(src_dir) not in sys.path:
        sys.path.insert(0, str(src_dir))
    from unreal_antigravity_bridge.intelligence.dependencies import main as _main

    return _main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
