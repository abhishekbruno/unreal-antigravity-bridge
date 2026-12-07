"""Strict consumer of the optional native, read-only world-state toolset."""

from typing import Any

from unreal_antigravity_bridge.errors import MCPError

WORLD_TOOLSET = "AntigravityWorldState.BridgeWorldStateToolset"


def inspect_world(
    session: Any, level: str, *, allowed_dirty_assets: frozenset[str] = frozenset()
) -> dict[str, Any]:
    """Require proven single-package coverage, stopped PIE and no unrelated dirtiness."""
    try:
        state = session.invoke(WORLD_TOOLSET, "GetWorldState")
    except MCPError as exc:
        raise MCPError("Native world-state capability unavailable; scene writes disabled") from exc
    if (
        not isinstance(state, dict)
        or type(state.get("schemaVersion")) is not int
        or state["schemaVersion"] != 1
    ):
        raise MCPError("Unknown native world-state contract")
    if any(
        not isinstance(state.get(key), str) or not state[key] for key in ("editorSession", "worldInstance")
    ):
        raise MCPError("Native world lifecycle identity unavailable")
    if (
        state.get("level") != level
        or state.get("pieRunning") is not False
        or state.get("singlePackage") is not True
        or state.get("loadedLevels") != [level]
        or type(state.get("streamingLevelCount")) is not int
        or state["streamingLevelCount"] != 0
    ):
        raise MCPError("Unsafe or unknown world coverage; scene writes disabled")
    dirty = state.get("dirtyPackages")
    if not isinstance(dirty, list) or any(
        not isinstance(p, str) or (p != level and p not in allowed_dirty_assets) for p in dirty
    ):
        raise MCPError("Unrelated dirty packages or unknown package state")
    return state


def lifecycle(state: dict[str, Any]) -> dict[str, str]:
    """Stable only during the lifetime of this loaded editor world."""
    return {key: state[key] for key in ("editorSession", "worldInstance", "level")}
