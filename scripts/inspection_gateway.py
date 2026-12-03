"""Launch the packaged read-only Unreal MCP gateway from a plugin checkout."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from unreal_antigravity_bridge.mcp.inspection_gateway import main

if __name__ == "__main__":
    raise SystemExit(main())
