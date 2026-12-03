"""Conservative preflight dirtiness and PIE state guards for Unreal Editor mutations."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

from unreal_antigravity_bridge.errors import MCPError


class EditorStateGuard:
    """Enforce task-owned ``/Game/`` package allowlists and non-destructive level transitions."""

    def __init__(
        self,
        session: Any,
        project: Path | str,
        engine: Path | str,
        owned: Iterable[str],
    ) -> None:
        self.session = session
        self.project = Path(project)
        self.engine = Path(engine)
        self.owned: frozenset[str] = frozenset(owned)
        if not self.owned or any(not p.startswith("/Game/") or ".." in p for p in self.owned):
            raise ValueError("Explicit /Game/ task-owned package paths required")

    def authorize(self, path: str) -> frozenset[str]:
        """Authorize an additional ``/Game/...`` package path for this task."""
        if not path.startswith("/Game/") or ".." in path:
            raise ValueError("Explicit /Game/ task-owned package paths required")
        self.owned = frozenset(self.owned | {path})
        return self.owned

    def inspect(self, target: str) -> dict[str, Any]:
        """Verify identity, ensure PIE is stopped, and inspect dirtiness of tracked packages."""
        session = self.session
        identity = session.verify_identity(self.project, self.engine)
        if target not in self.owned:
            raise MCPError("Target is not authorized for this task")
        if session.invoke("EditorAppToolset", "IsPIERunning") is not False:
            raise MCPError("PIE running or unknown; transition blocked")
        active = session.invoke("SceneTools", "get_current_level")
        if not active:
            raise MCPError("Active level unknown")
        dirty: dict[str, bool] = {}
        for path in sorted(self.owned | {active}):
            if session.invoke("AssetTools", "exists", path=path) or path == active:
                value = session.invoke("AssetTools", "is_dirty", asset_path=path)
                if type(value) is not bool:
                    raise MCPError("Dirty state unknown: " + path)
                dirty[path] = value
        return {
            "identity": identity,
            "active_level": active,
            "dirty": dirty,
            "coverage": "Named packages only; external actor/sublevel dirtiness is not proven",
        }

    def save(self, path: str) -> None:
        """Save an authorized package and assert it is no longer dirty."""
        self.inspect(path)
        if self.session.invoke("AssetTools", "save_assets", asset_paths=[path]) is not True:
            raise MCPError("Save failed: " + path)
        if self.session.invoke("AssetTools", "is_dirty", asset_path=path) is not False:
            raise MCPError("Package remains dirty: " + path)

    def transition(self, target: str, complete_world_state_verified: bool = False) -> dict[str, Any]:
        """Guard a level transition so unrelated dirty startup maps are never discarded."""
        state = self.inspect(target)
        active = state["active_level"]
        if state["dirty"].get(active):
            if active not in self.owned:
                raise MCPError("Unrelated dirty active level; preserve it before switching: " + active)
            self.save(active)
        if not complete_world_state_verified:
            raise MCPError("Complete world dirty-state verification required before unloading a level")
        if state["dirty"].get(target):
            self.save(target)
        return state
