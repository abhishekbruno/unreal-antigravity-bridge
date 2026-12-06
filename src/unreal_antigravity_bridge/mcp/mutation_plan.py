"""Operator-approved exact scene operations with durable, non-replayable intent.

The digest must be supplied by the operator at process launch, never via MCP.
Changing an operation requires a new approval. Generic execution and destructive
tools are deliberately outside this initial scene-only authorization surface.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import shutil
from pathlib import Path
from typing import Any

from unreal_antigravity_bridge.errors import MCPError
from unreal_antigravity_bridge.locking import AssetLock
from unreal_antigravity_bridge.mcp.client import content, verify_project
from unreal_antigravity_bridge.mcp.plan_assertions import validate_assertions, verify_assertions
from unreal_antigravity_bridge.mcp.session import validate_inputs
from unreal_antigravity_bridge.mcp.world_state import inspect_world, lifecycle

SCENE = "editor_toolset.toolsets.scene.SceneTools"
ACTOR = "editor_toolset.toolsets.actor.ActorTools"
ASSET = "editor_toolset.toolsets.asset.AssetTools"
OBJECT = "editor_toolset.toolsets.object.ObjectTools"
CAPABILITIES = {
    (SCENE, "add_to_scene_from_asset"),
    (SCENE, "add_to_scene_from_class"),
    (ACTOR, "set_actor_transform"),
    (ACTOR, "set_label"),
    (OBJECT, "set_properties"),
    (ASSET, "save_assets"),
}


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


class MutationPlan:
    """Sequential scene-only grants bound to project, engine, level and digest."""

    def __init__(
        self,
        path: Path,
        digest: str,
        project: Path,
        engine: Path,
        *,
        approved_world: dict[str, str] | None = None,
    ):
        with path.open("rb") as handle:
            raw = handle.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024 or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise MCPError("Invalid or oversized approved plan")
        if not hmac.compare_digest(hashlib.sha256(raw).hexdigest(), digest):
            raise MCPError("Plan differs from the operator-approved digest")
        data = json.loads(raw)
        if (
            not isinstance(data, dict)
            or type(data.get("version")) is not int
            or data.get("version") not in (1, 2)
        ):
            raise MCPError("Unsupported mutation plan")
        self.project, self.engine = Path(project).resolve(), Path(engine).resolve()
        verify_project(data.get("project"), self.project)
        verify_project(data.get("engine"), self.engine)
        self.level = data.get("level")
        if not isinstance(self.level, str) or not re.fullmatch(r"/Game/[A-Za-z0-9_/]+", self.level):
            raise MCPError("Plan requires a task-owned saved /Game/ level")
        self.operations = data.get("operations")
        if not isinstance(self.operations, list) or not 1 <= len(self.operations) <= 100:
            raise MCPError("Plan must contain 1 to 100 exact operations")
        for operation in self.operations:
            self._validate_operation(operation)
        self.postconditions = (
            validate_assertions(data.get("postconditions"), len(self.operations), self.level)
            if data["version"] == 2
            else None
        )
        self.digest = digest
        self.approved_world = dict(approved_world) if approved_world is not None else None
        self.directory = self.project.parent / "Saved" / "AntigravityBridge" / "Approvals"
        if not self.directory.resolve().is_relative_to(self.project.parent):
            raise MCPError("Approval directory escapes the selected project")
        self.journal = self.directory / (digest + ".json")

    def _validate_operation(self, op: Any) -> None:
        if not isinstance(op, dict) or set(op) != {"toolset_name", "tool_name", "arguments"}:
            raise MCPError("Invalid approved operation")
        if not isinstance(op["toolset_name"], str) or not isinstance(op["tool_name"], str):
            raise MCPError("Invalid capability name")
        capability = (op["toolset_name"], op["tool_name"])
        if capability not in CAPABILITIES or not isinstance(op["arguments"], dict):
            raise MCPError("Capability is not eligible for scene authorization")
        args = op["arguments"]
        canonical(args)  # Reject non-finite values before approval is used.
        if capability[0] == SCENE and args.get("parent") is not None:
            raise MCPError("Parented spawns are not supported by single-level scene authorization")
        if capability == (ASSET, "save_assets"):
            if args.get("asset_paths") != [self.level]:
                raise MCPError("Only the approved level may be saved")
        elif capability[0] in {ACTOR, OBJECT}:
            target = args.get("actor" if capability[0] == ACTOR else "instance")
            if not isinstance(target, dict) or set(target) != {"refPath"}:
                raise MCPError("Mutation requires an explicit task-level object")
            prefix = self.level + "." + self.level.rsplit("/", 1)[-1] + ":PersistentLevel."
            ref = target["refPath"]
            if (
                not isinstance(ref, str)
                or not ref.startswith(prefix)
                or any(x in ref for x in ("..", "\\", "\x00"))
            ):
                raise MCPError("Mutation target is outside the approved level")

    def inspect_journal(self) -> dict[str, Any] | None:
        """Read-only inspection of this plan's durable execution journal and snapshot status."""
        if not self.journal.is_file():
            return None
        state = json.loads(self.journal.read_text(encoding="utf-8"))
        snapshot = self.directory / (self.digest + ".umap.snapshot")
        if isinstance(state, dict):
            return {
                **state,
                "snapshot_exists": snapshot.is_file(),
            }
        return None

    def _record(self, state: dict[str, Any]) -> None:
        temp = self.journal.with_suffix(".tmp")
        with temp.open("w", encoding="utf-8") as handle:
            json.dump(state, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, self.journal)

    def _world(self, session: Any, state: dict[str, Any]) -> dict[str, Any]:
        session.verify_identity(self.project, self.engine)
        world = inspect_world(session, self.level)
        if self.approved_world is not None and self.approved_world != lifecycle(world):
            raise MCPError("Editor/world differs from the human-reviewed approval")
        if state.get("world") is not None and state["world"] != lifecycle(world):
            raise MCPError("Editor/world changed; approval requires a new reviewed plan")
        return world

    def reconcile(self, session: Any) -> dict[str, Any]:
        """Verify returned edits without replaying them; never resolve uncertain dispatches."""
        with AssetLock(self.directory, str(self.project)):
            if self.postconditions is None or not self.journal.is_file():
                raise MCPError("Reconciliation requires a version 2 plan and an existing journal")
            state = json.loads(self.journal.read_text(encoding="utf-8"))
            if not isinstance(state, dict) or state.get("digest") != self.digest:
                raise MCPError("Invalid reconciliation journal")
            index = state.get("next")
            if (
                state.get("status") != "requires_reconciliation"
                or state.get("last_result") != "returned_unverified"
                or type(index) is not int
                or not 1 <= index <= len(self.operations)
                or not isinstance(state.get("world"), dict)
            ):
                raise MCPError("Uncertain or legacy journal cannot be reconciled automatically")
            self._world(session, state)
            verify_assertions(session, self.postconditions[:index], state.get("results"), self.level)
            self._world(session, state)
            state.update(
                status="complete" if index == len(self.operations) else "ready",
                last_result="postconditions_verified",
            )
            self._record(state)
            return state

    def execute(self, session: Any, operation: dict[str, Any]) -> Any:
        """Dispatch once; uncertain outcomes remain blocked for reconciliation."""
        with AssetLock(self.directory, str(self.project)):
            state = {"digest": self.digest, "next": 0, "status": "ready"}
            if self.journal.exists():
                state = json.loads(self.journal.read_text(encoding="utf-8"))
            if (
                not isinstance(state, dict)
                or state.get("digest") != self.digest
                or state.get("status") != "ready"
            ):
                raise MCPError("Approval journal requires operator reconciliation")
            index = state.get("next")
            if type(index) is not int or not 0 <= index < len(self.operations):
                raise MCPError("No remaining approved operation")
            references = state.setdefault("results", [])
            if not isinstance(references, list) or len(references) != index:
                raise MCPError("Result journal requires reconciliation")
            if canonical(operation) != canonical(self.operations[index]):
                raise MCPError("Call does not match the next approved operation")
            if index and (
                self.postconditions is None
                or state.get("last_result") != "postconditions_verified"
                or not isinstance(state.get("world"), dict)
            ):
                raise MCPError("Prior operation requires scene-state reconciliation")
            world = self._world(session, state)
            if index:
                verify_assertions(session, self.postconditions[:index], state.get("results"), self.level)
                self._world(session, state)
            state["world"] = lifecycle(world)
            _, schema = session.tool(operation["toolset_name"], operation["tool_name"])
            validate_inputs(schema["inputSchema"], operation["arguments"])
            if index == 0:
                if world["dirtyPackages"]:
                    raise MCPError("Approved level must be clean before snapshot")
                if session.invoke("AssetTools", "is_dirty", asset_path=self.level) is not False:
                    raise MCPError(
                        "Save or reconcile existing level changes before starting an approved plan"
                    )
                saved_map = (
                    self.project.parent / "Content" / (self.level.removeprefix("/Game/") + ".umap")
                ).resolve()
                if not saved_map.is_relative_to(self.project.parent) or not saved_map.is_file():
                    raise MCPError("Approved level has no safe on-disk snapshot source")
                snapshot = self.directory / (self.digest + ".umap.snapshot")
                # Exclusive creation prevents overwriting recovery evidence from
                # a previous interrupted start, even if its journal is absent.
                with saved_map.open("rb") as source, snapshot.open("xb") as target:
                    shutil.copyfileobj(source, target)
                    target.flush()
                    os.fsync(target.fileno())
            state["status"] = "dispatched"
            self._record(state)
            result = session.client.call("call_tool", operation)
            returned = content(result)
            if isinstance(returned, dict) and "returnValue" in returned:
                returned = returned["returnValue"]
            references.append(
                returned if isinstance(returned, dict) and set(returned) == {"refPath"} else None
            )
            # Do not equate a successful transport with verified scene state.
            state.update(next=index + 1, status="requires_reconciliation", last_result="returned_unverified")
            self._record(state)
            return result
