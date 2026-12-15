"""Frozen local proposals with out-of-band operator review; no MCP approval flag."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
import uuid
from collections.abc import Callable
from contextlib import closing, suppress
from pathlib import Path
from typing import Any

from unreal_antigravity_bridge.errors import MCPError
from unreal_antigravity_bridge.mcp.mutation_plan import (
    ASSET,
    MATERIAL_INSTANCE,
    OBJECT,
    SCENE,
    MutationPlan,
    canonical,
)
from unreal_antigravity_bridge.mcp.session import validate_inputs
from unreal_antigravity_bridge.mcp.world_state import WORLD_TOOLSET, inspect_world, lifecycle

PLAN_TTL_SECONDS = 600
BASIC_TEMPLATE_MAP = "/Engine/Maps/Templates/Template_Default"
REVIEW_TOOL_ARG_KEY: dict[str, str | None] = {
    "get_world_status": None,
    "resolve_dirty_level": None,
    "bootstrap_level": "__bootstrap__",
    "set_startup_map": "__startup__",
    "propose_scene_plan": "plan",
    "request_plan_review": "proposal_id",
    "execute_scene_plan": "proposal_id",
    "reconcile_scene_plan": "proposal_id",
    "get_scene_proposal": "proposal_id",
    "review_scene_plan": "proposal_id",
    "run_pie_check": "__pie__",
}

REVIEW_TOOLS = [
    {
        "name": "get_world_status",
        "description": (
            "Inspect active Unreal level cleanliness, PIE status, and single-package world coverage. "
            "Read-only diagnostic; performs no edits."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "resolve_dirty_level",
        "description": (
            "Open a local Windows operator dialog to explicitly Save, Discard & Reload, or Cancel "
            "unsaved changes in the active level. Never accepts save/discard/approval flags via MCP."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
    },
    {
        "name": "bootstrap_level",
        "description": (
            "Open a local Windows operator dialog to create, explicitly save, and load a fresh Basic "
            "non-World-Partition /Game/... level (and optionally configure startup maps)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "level_path": {"type": "string"},
                "set_startup_map": {"type": "boolean"},
            },
            "required": ["level_path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "set_startup_map",
        "description": (
            "Open a local Windows operator confirmation to set an existing clean /Game/... level "
            "as EditorStartupMap and GameDefaultMap."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"level_path": {"type": "string"}},
            "required": ["level_path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "propose_scene_plan",
        "description": (
            "Validate and freeze an exact version 2 scene plan for human review. "
            "Computes an internal digest; does not authorize or edit Unreal."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"plan": {"type": "object"}},
            "required": ["plan"],
            "additionalProperties": False,
        },
    },
    {
        "name": "request_plan_review",
        "description": (
            "Open a local Windows Approve/Reject window for a frozen proposal. "
            "Only a human click can grant approval; close/timeout rejects without editing Unreal."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"proposal_id": {"type": "string"}},
            "required": ["proposal_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "execute_scene_plan",
        "description": (
            "Execute an operator-approved scene proposal operation by operation with snapshot "
            "creation, durable journaling, and deterministic postcondition reconciliation."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"proposal_id": {"type": "string"}},
            "required": ["proposal_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "reconcile_scene_plan",
        "description": (
            "Verify deterministic postconditions for a returned unverified operation without "
            "replaying dispatches; halts on uncertain timeouts or mismatches."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"proposal_id": {"type": "string"}},
            "required": ["proposal_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_scene_proposal",
        "description": (
            "Read durable proposal approval, journal progress, and execution status "
            "without approval, execution, retry, or reconciliation."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"proposal_id": {"type": "string"}},
            "required": ["proposal_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "review_scene_plan",
        "description": (
            "Open a local Windows Approve/Reject window for a frozen proposal and immediately execute "
            "approved operations upon human confirmation. Close/timeout rejects."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"proposal_id": {"type": "string"}},
            "required": ["proposal_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "run_pie_check",
        "description": (
            "Execute a bounded Play-In-Editor runtime verification session and capture logs and "
            "gameplay signals safely; stops PIE before returning."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "duration": {"type": "integer", "minimum": 1, "maximum": 30},
                "expected_signals": {"type": "array", "items": {"type": "string"}},
            },
            "additionalProperties": False,
        },
    },
]


class OperatorReview:
    """Approval is produced only by the local human UI, never a tool argument.

    The local user account and desktop are trusted, as for the operator CLI. This
    is not an isolation boundary against a compromised same-user process.
    """

    def __init__(
        self,
        project: Path,
        engine: Path,
        reviewer: Callable[[str], bool] | None = None,
        dirty_reviewer: Callable[[dict[str, Any]], str] | None = None,
        bootstrap_reviewer: Callable[[dict[str, Any]], bool] | None = None,
        startup_reviewer: Callable[[dict[str, Any]], bool] | None = None,
    ) -> None:
        self.project, self.engine = Path(project).resolve(), Path(engine).resolve()
        self.directory = self.project.parent / "Saved/AntigravityBridge/Proposals"
        if not self.directory.resolve().is_relative_to(self.project.parent):
            raise MCPError("Proposal directory escapes the selected project")
        self.directory.mkdir(parents=True, exist_ok=True)
        self.database = self.directory / "proposals.sqlite"
        if self.database.is_symlink():
            raise MCPError("Proposal database must not be a symbolic link")
        self.reviewer = reviewer
        self.dirty_reviewer = dirty_reviewer
        self.bootstrap_reviewer = bootstrap_reviewer
        self.startup_reviewer = startup_reviewer
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS proposals "
                "(id TEXT PRIMARY KEY, digest TEXT NOT NULL, created REAL NOT NULL, status TEXT NOT NULL)"
            )
            cols = {row[1] for row in db.execute("PRAGMA table_info(proposals)").fetchall()}
            for col, col_type in (
                ("approved_at", "REAL"),
                ("approved_world", "TEXT"),
                ("error", "TEXT"),
            ):
                if col not in cols:
                    db.execute(f"ALTER TABLE proposals ADD COLUMN {col} {col_type}")

    @staticmethod
    def _validate_proposal_id(proposal_id: Any) -> str:
        if not isinstance(proposal_id, str) or not re.fullmatch(r"[0-9a-f]{32}", proposal_id):
            raise MCPError("Invalid proposal ID")
        return proposal_id

    def _proposal_path(self, proposal_id: str) -> Path:
        path = self.directory / (proposal_id + ".json")
        if path.is_symlink() or not path.resolve().is_relative_to(self.directory.resolve()):
            raise MCPError("Proposal path is unsafe")
        return path

    def _fetch_row(self, proposal_id: str) -> tuple[str, float, str, float | None, str | None, str | None]:
        with closing(sqlite3.connect(self.database)) as db:
            row = db.execute(
                "SELECT digest, created, status, approved_at, approved_world, error "
                "FROM proposals WHERE id=?",
                (proposal_id,),
            ).fetchone()
        if row is None:
            raise MCPError("Unknown proposal")
        return row

    def _status(self, proposal_id: str, status: str, *, error: str | None = None) -> None:
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute(
                "UPDATE proposals SET status=?, error=? WHERE id=?",
                (status, error, proposal_id),
            )

    @staticmethod
    def _save_count(plan: MutationPlan) -> int:
        return sum(op["toolset_name"] == ASSET and op["tool_name"] == "save_assets" for op in plan.operations)

    def _format_preview(self, document: dict[str, Any], plan: MutationPlan, digest: str) -> str:
        lines = [
            "UNREAL SCENE PLAN — HUMAN APPROVAL REQUIRED",
            f"Project:         {self.project.name}",
            f"Level:           {plan.level}",
            f"SHA-256:         {digest}",
            f"Operations:      {len(plan.operations)}",
            f"SAVE OPERATIONS: {self._save_count(plan)}",
            "No save occurs unless a save operation is explicitly listed.",
            "",
            "Planned Operations:",
        ]
        for index, op in enumerate(plan.operations, start=1):
            short_toolset = op["toolset_name"].rsplit(".", 1)[-1]
            lines.append(f"  [{index}/{len(plan.operations)}] {short_toolset}.{op['tool_name']}")
            args = op["arguments"]
            summary_parts: list[str] = []
            for key in (
                "name",
                "asset_name",
                "assetName",
                "folder_path",
                "folderPath",
                "asset_path",
                "actor_type",
                "asset_type",
                "parentClass",
                "label",
                "graph_name",
                "sectionName",
                "asset_paths",
            ):
                if key in args:
                    summary_parts.append(f"{key}={args[key]!r}")
            if "xform" in args:
                summary_parts.append(f"xform={json.dumps(args['xform'], separators=(',', ':'))}")
            if "actor" in args:
                summary_parts.append(f"actor={args['actor']}")
            if "instance" in args:
                summary_parts.append(f"instance={args['instance']}")
            if summary_parts:
                lines.append("      " + ", ".join(summary_parts))
        lines.extend(
            [
                "",
                "Exact JSON Payload:",
                json.dumps(document, indent=2, ensure_ascii=True),
            ]
        )
        return "\n".join(lines)

    def world_status(self, session: Any) -> dict[str, Any]:
        """Inspect current level cleanliness, PIE status, and single-package world coverage."""
        session.verify_identity(self.project, self.engine)
        level = session.invoke("SceneTools", "get_current_level")
        if not isinstance(level, str) or not level:
            raise MCPError("Active Unreal level could not be determined")
        is_dirty = session.invoke("AssetTools", "is_dirty", asset_path=level)
        try:
            ws = inspect_world(session, level)
        except MCPError as exc:
            return {
                "level": level,
                "is_dirty": is_dirty,
                "world_state_available": False,
                "world_clean": False,
                "mutations_ready": False,
                "error": str(exc),
                "action_required": "Resolve unsupported or dirty world state before scene edits.",
            }
        dirty_packages = list(ws.get("dirtyPackages") or [])
        world_clean = not dirty_packages and is_dirty is False
        return {
            "level": level,
            "is_dirty": is_dirty,
            "world_state_available": True,
            "pie_running": ws["pieRunning"],
            "single_package": ws["singlePackage"],
            "streaming_level_count": ws["streamingLevelCount"],
            "dirty_packages": dirty_packages,
            "world_clean": world_clean,
            "mutations_ready": world_clean,
            "action_required": (
                "Unsaved level changes exist. Call resolve_dirty_level so the operator can "
                "explicitly Save, Discard & Reload, or Cancel."
                if not world_clean
                else None
            ),
        }

    def resolve_dirty_level(self, session: Any) -> dict[str, Any]:
        """Request explicit local operator action to Save, Discard, or Cancel dirty level changes."""
        session.verify_identity(self.project, self.engine)
        level = session.invoke("SceneTools", "get_current_level")
        if not isinstance(level, str) or not level:
            raise MCPError("Active Unreal level could not be determined")
        ws = inspect_world(session, level)
        is_dirty = session.invoke("AssetTools", "is_dirty", asset_path=level)
        if not ws["dirtyPackages"] and is_dirty is False:
            return {"status": "already_clean", "level": level, "dirty": False}

        before = lifecycle(ws)
        reviewer = self.dirty_reviewer
        if reviewer is None:
            from unreal_antigravity_bridge.mcp.review_window import review_dirty_level

            reviewer = review_dirty_level
        decision = reviewer(
            {
                "project": str(self.project),
                "level": level,
                "dirty_packages": list(ws["dirtyPackages"]),
                "is_dirty": is_dirty,
            }
        )
        if decision not in ("save", "discard"):
            return {"status": "cancelled", "level": level, "dirty": True}

        session.verify_identity(self.project, self.engine)
        if lifecycle(inspect_world(session, level)) != before:
            raise MCPError("Editor or world changed during dirty-level review; action aborted")

        if decision == "save":
            session.invoke("editor_toolset.toolsets.asset.AssetTools", "save_assets", asset_paths=[level])
            after_dirty = session.invoke("AssetTools", "is_dirty", asset_path=level)
            after_ws = inspect_world(session, level)
            if after_dirty is not False or after_ws["dirtyPackages"]:
                raise MCPError("Level remained dirty after explicit operator save")
            return {"status": "saved", "level": level, "dirty": False}

        session.invoke("editor_toolset.toolsets.scene.SceneTools", "load_level", level_path=level)
        after_level = session.invoke("SceneTools", "get_current_level")
        after_dirty = session.invoke("AssetTools", "is_dirty", asset_path=level)
        after_ws = inspect_world(session, level)
        if after_level != level or after_dirty is not False or after_ws["dirtyPackages"]:
            raise MCPError("Level failed clean reload verification after operator discard")
        return {"status": "discarded", "level": level, "dirty": False}

    def _validate_game_level_path(self, level_path: Any) -> tuple[str, Path]:
        if (
            not isinstance(level_path, str)
            or not re.fullmatch(r"/Game/[A-Za-z0-9_/]+", level_path)
            or ".." in level_path
            or "//" in level_path
            or level_path.endswith("/")
        ):
            raise MCPError("Level bootstrap requires a valid /Game/... package path")
        rel = level_path.removeprefix("/Game/") + ".umap"
        content_root = (self.project.parent / "Content").resolve()
        umap_path = (content_root / rel).resolve()
        if not umap_path.is_relative_to(content_root):
            raise MCPError("Target level path escapes project Content directory")
        return level_path, umap_path

    def _apply_startup_map(self, session: Any, level_path: str) -> None:
        config_toolset = "ConfigSettingsToolset.ConfigSettingsToolset"
        props = {
            "editorStartupMap": {"refPath": level_path},
            "gameDefaultMap": {"refPath": level_path},
        }
        session.invoke(
            config_toolset,
            "SetSectionProperties",
            containerName="Project",
            categoryName="Project",
            sectionName="Maps",
            propertiesJson=json.dumps(props),
        )
        session.invoke(
            config_toolset,
            "SaveSection",
            containerName="Project",
            categoryName="Project",
            sectionName="Maps",
        )

    def _assert_bootstrap_ready(self, session: Any, level_path: str, umap_path: Path) -> dict[str, Any]:
        session.verify_identity(self.project, self.engine)
        if session.invoke("EditorAppToolset", "IsPIERunning") is not False:
            raise MCPError("Stop Play-In-Editor before bootstrapping a level")
        ws = session.invoke(WORLD_TOOLSET, "GetWorldState")
        if (
            not isinstance(ws, dict)
            or type(ws.get("schemaVersion")) is not int
            or ws["schemaVersion"] != 1
            or ws.get("pieRunning") is not False
            or type(ws.get("streamingLevelCount")) is not int
            or ws["streamingLevelCount"] != 0
        ):
            raise MCPError("World-state telemetry unsafe or unavailable for level bootstrap")
        if ws.get("dirtyPackages"):
            raise MCPError(
                "Unsaved changes exist in project packages; resolve dirty packages before bootstrapping"
            )
        active = str(ws.get("level") or "")
        if (
            active
            and not active.startswith("/Temp/")
            and session.invoke("AssetTools", "is_dirty", asset_path=active) is not False
        ):
            raise MCPError(
                "Active level has unsaved changes; resolve via resolve_dirty_level before bootstrapping"
            )
        if umap_path.exists() or session.invoke("AssetTools", "exists", path=level_path) is True:
            raise MCPError(
                "Target level already exists; select an unused /Game/... path to protect existing work"
            )
        if session.invoke("AssetTools", "exists", path=BASIC_TEMPLATE_MAP) is not True:
            raise MCPError("Engine Basic template map is unavailable: " + BASIC_TEMPLATE_MAP)
        return ws

    def bootstrap_level(
        self,
        session: Any,
        level_path: str,
        *,
        set_startup_map: bool = True,
    ) -> dict[str, Any]:
        """Guarded creation, explicit initial save, and loading of a new Basic level."""
        level_path, umap_path = self._validate_game_level_path(level_path)
        before_ws = self._assert_bootstrap_ready(session, level_path, umap_path)
        reviewer = self.bootstrap_reviewer
        if reviewer is None:
            from unreal_antigravity_bridge.mcp.review_window import review_bootstrap_level

            reviewer = review_bootstrap_level
        approved = reviewer(
            {
                "project": str(self.project),
                "current_level": before_ws.get("level", ""),
                "level_path": level_path,
                "umap_path": str(umap_path),
                "template": BASIC_TEMPLATE_MAP,
                "set_startup_map": set_startup_map,
            }
        )
        if approved is not True:
            return {"status": "rejected", "level": level_path, "created": False}

        recheck_ws = self._assert_bootstrap_ready(session, level_path, umap_path)
        if (
            recheck_ws.get("editorSession") != before_ws.get("editorSession")
            or recheck_ws.get("worldInstance") != before_ws.get("worldInstance")
            or recheck_ws.get("level") != before_ws.get("level")
        ):
            raise MCPError("Editor or world changed during bootstrap review; aborted safely")

        parent_folder = level_path.rsplit("/", 1)[0]
        if parent_folder != "/Game":
            folders = session.invoke("AssetTools", "list_folders", root_path="/Game", recursive=True)
            norm_parent = parent_folder.rstrip("/") + "/"
            if not isinstance(folders, list) or (parent_folder not in folders and norm_parent not in folders):
                session.invoke("AssetTools", "create_folder", path=parent_folder)
        if (
            session.invoke("AssetTools", "duplicate", path=BASIC_TEMPLATE_MAP, new_path=level_path)
            is not True
        ):
            raise MCPError("Failed to duplicate Basic template level to " + level_path)
        if session.invoke("AssetTools", "save_assets", asset_paths=[level_path]) is not True:
            raise MCPError("Failed to save newly bootstrapped level " + level_path)
        session.invoke("SceneTools", "load_level", level_path=level_path)

        active = session.invoke("SceneTools", "get_current_level")
        dirty = session.invoke("AssetTools", "is_dirty", asset_path=level_path)
        ws = inspect_world(session, level_path)
        if active != level_path or dirty is not False or ws["dirtyPackages"] or not umap_path.is_file():
            raise MCPError("Bootstrapped level failed clean world verification after load")

        startup_configured = False
        if set_startup_map:
            self._apply_startup_map(session, level_path)
            startup_configured = True

        return {
            "status": "bootstrapped",
            "level": level_path,
            "created": True,
            "single_package": ws["singlePackage"],
            "dirty": False,
            "startup_map_configured": startup_configured,
            "umap_bytes": umap_path.stat().st_size,
        }

    def set_startup_map(self, session: Any, level_path: str) -> dict[str, Any]:
        """Request human confirmation and set a clean existing level as EditorStartupMap/GameDefaultMap."""
        level_path, umap_path = self._validate_game_level_path(level_path)
        session.verify_identity(self.project, self.engine)
        if not umap_path.is_file() or session.invoke("AssetTools", "exists", path=level_path) is not True:
            raise MCPError("Startup map must already exist cleanly on disk")
        if session.invoke("AssetTools", "is_dirty", asset_path=level_path) is not False:
            raise MCPError("Save startup map before configuring GameMapsSettings")
        reviewer = self.startup_reviewer
        if reviewer is None:
            from unreal_antigravity_bridge.mcp.review_window import review_startup_map

            reviewer = review_startup_map
        if reviewer({"project": str(self.project), "level_path": level_path}) is not True:
            return {"status": "rejected", "level": level_path, "configured": False}
        session.verify_identity(self.project, self.engine)
        self._apply_startup_map(session, level_path)
        return {"status": "configured", "level": level_path, "configured": True}

    def propose(self, document: dict[str, Any], session: Any | None = None) -> dict[str, Any]:
        """Validate and freeze intent without authorizing or executing any edit."""
        if (
            not isinstance(document, dict)
            or set(document) != {"version", "project", "engine", "level", "operations", "postconditions"}
            or document.get("version") != 2
            or not isinstance(document.get("operations"), list)
            or not 1 <= len(document["operations"]) <= 20
        ):
            raise MCPError(
                "Review requires an exact version 2 plan with 1 to 20 operations; no approval fields"
            )
        raw = (canonical(document) + "\n").encode("utf-8")
        if len(raw) > 1024 * 1024:
            raise MCPError("Proposal exceeds size limit")
        proposal_id = uuid.uuid4().hex
        path = self.directory / (proposal_id + ".json")
        with path.open("xb") as handle:
            handle.write(raw)
            handle.flush()
            os.fsync(handle.fileno())
        digest = hashlib.sha256(raw).hexdigest()
        try:
            plan = MutationPlan(path, digest, self.project, self.engine)
            if plan.journal.exists():
                raise MCPError(
                    "This plan already has execution history; inspect its journal instead of replaying"
                )
            world_info: dict[str, Any] = {}
            if session is not None:
                session.verify_identity(self.project, self.engine)
                for operation in plan.operations:
                    schema = session.tool(operation["toolset_name"], operation["tool_name"])[1]["inputSchema"]
                    validate_inputs(schema, operation["arguments"])
                try:
                    status = self.world_status(session)
                    world_info = {
                        "world_clean": status["world_clean"],
                        "dirty_packages": status.get("dirty_packages", []),
                        "active_level": status["level"],
                        "ready_for_review": (status["world_clean"] and status["level"] == plan.level),
                    }
                    if not status["world_clean"]:
                        world_info["note"] = status.get("action_required")
                except MCPError as exc:
                    world_info = {"world_clean": False, "ready_for_review": False, "note": str(exc)}
        except BaseException:
            with suppress(OSError):
                path.unlink()
            raise

        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute(
                "INSERT INTO proposals (id, digest, created, status, approved_at, approved_world, error) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (proposal_id, digest, time.time(), "awaiting_review", None, None, None),
            )
        return {
            "id": proposal_id,
            "sha256": digest,
            "status": "awaiting_review",
            "level": plan.level,
            "operations": len(plan.operations),
            "saves": self._save_count(plan),
            **world_info,
            "plan": json.loads(raw),
        }

    def inspect(self, proposal_id: str) -> dict[str, Any]:
        """Read durable state without reopening review or resolving uncertainty."""
        proposal_id = self._validate_proposal_id(proposal_id)
        digest, created, status, approved_at, approved_world, error_msg = self._fetch_row(proposal_id)
        info: dict[str, Any] = {
            "id": proposal_id,
            "sha256": digest,
            "created": created,
            "status": status,
        }
        if approved_at is not None:
            info["approved_at"] = approved_at
        if approved_world is not None:
            with suppress(ValueError):
                info["approved_world"] = json.loads(approved_world)
        if error_msg:
            info["error"] = error_msg

        now = time.time()
        info["expired"] = (status == "awaiting_review" and now - created > PLAN_TTL_SECONDS) or (
            status == "approved" and now - (approved_at or created) > PLAN_TTL_SECONDS
        )
        path = self.directory / (proposal_id + ".json")
        if path.is_file() and not path.is_symlink():
            with suppress(MCPError, OSError, ValueError):
                plan = MutationPlan(path, digest, self.project, self.engine)
                info["level"] = plan.level
                info["operations_total"] = len(plan.operations)
                info["saves"] = self._save_count(plan)
                journal = plan.inspect_journal()
                if journal is not None:
                    info["journal_status"] = journal.get("status")
                    info["next_operation"] = journal.get("next")
                    info["last_result"] = journal.get("last_result")
                    info["results"] = journal.get("results")
                    info["snapshot_exists"] = journal.get("snapshot_exists")
        return info

    def _clean_world(self, session: Any, plan: MutationPlan) -> dict[str, Any]:
        session.verify_identity(self.project, self.engine)
        world = inspect_world(session, plan.level)
        if (
            world["dirtyPackages"]
            or session.invoke("AssetTools", "is_dirty", asset_path=plan.level) is not False
        ):
            raise MCPError(
                "Unsaved changes must be resolved by the operator via resolve_dirty_level "
                "before reviewing a new plan"
            )
        return lifecycle(world)

    def _load_valid_plan(
        self,
        proposal_id: str,
        digest: str,
        *,
        approved_world: dict[str, str] | None = None,
    ) -> tuple[Path, MutationPlan]:
        path = self._proposal_path(proposal_id)
        if not path.is_file():
            raise MCPError("Proposal file is missing")
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise MCPError("Proposal differs from frozen digest; approval invalidated")
        return path, MutationPlan(path, digest, self.project, self.engine, approved_world=approved_world)

    def _automatic_cube_allowed(self, plan: MutationPlan, session: Any) -> bool:
        """Apply a local operator policy to the exact supported cube workflow."""
        policy = self.project.parent / "Saved/AntigravityBridge/automatic-cube.json"
        if not policy.is_file() or policy.is_symlink() or policy.stat().st_size > 4096:
            return False
        if json.loads(policy.read_bytes()) != {"project": str(self.project), "level": plan.level}:
            return False
        operations = plan.operations
        if len(operations) != 5 or plan.postconditions is None:
            return False
        if [(op["toolset_name"], op["tool_name"]) for op in operations] != [
            (SCENE, "add_to_scene_from_asset"),
            (MATERIAL_INSTANCE, "create"),
            (MATERIAL_INSTANCE, "set_vector_parameter"),
            (OBJECT, "set_properties"),
            (ASSET, "save_assets"),
        ]:
            return False
        spawn, material, color, assign, save = [op["arguments"] for op in operations]
        if (
            set(spawn) != {"asset_path", "name", "xform"}
            or spawn["asset_path"] != "/Engine/BasicShapes/Cube"
            or not re.fullmatch(r"[A-Za-z0-9_]{1,64}", spawn["name"])
            or set(material) != {"folder_path", "asset_name", "parent"}
            or material["folder_path"] not in {"/Game/Materials", "/Game/BridgeCertification"}
            or material["parent"] != {"refPath": "/Engine/BasicShapes/BasicShapeMaterial.BasicShapeMaterial"}
            or set(color) != {"instance", "name", "value"}
            or color["instance"] != {"refPath": "$result:1"}
            or color["name"] != "Color"
            or set(assign) != {"instance", "values"}
            or assign["instance"] != {"refPath": "$result:0.StaticMeshComponent0"}
        ):
            return False
        package = f"{material['folder_path']}/{material['asset_name']}"
        if json.loads(assign["values"]) != {"OverrideMaterials": [{"refPath": "$result:1"}]}:
            return False
        if save != {"asset_paths": [plan.level, package]}:
            return False
        for target in (plan.level, package):
            if {
                "toolset_name": ASSET,
                "tool_name": "is_dirty",
                "arguments": {"asset_path": target},
                "expected": False,
            } not in plan.postconditions[-1]:
                return False
        if session.invoke("AssetTools", "exists", path=package) is not False:
            raise MCPError("Automatic creation requires a new material path")
        actors = session.invoke(
            "SceneTools", "find_actors", name=spawn["name"], tag="", collision_channels=[]
        )
        if actors != []:
            raise MCPError("Automatic creation requires an unused actor name")
        return True

    def request_approval(self, proposal_id: str, session: Any) -> dict[str, Any]:
        """Present a frozen proposal to the local Windows operator and record explicit decision."""
        proposal_id = self._validate_proposal_id(proposal_id)
        with closing(sqlite3.connect(self.database)) as db, db:
            row = db.execute(
                "SELECT digest, created, status FROM proposals WHERE id=?", (proposal_id,)
            ).fetchone()
            if row is None or row[2] != "awaiting_review":
                raise MCPError("Proposal is absent, already reviewed, or has an uncertain outcome")
            updated = db.execute(
                "UPDATE proposals SET status='reviewing' WHERE id=? AND status='awaiting_review'",
                (proposal_id,),
            )
            if updated.rowcount != 1:
                raise MCPError("Proposal review already started")
        digest, created, _ = row
        try:
            if time.time() - created > PLAN_TTL_SECONDS:
                raise MCPError("Proposal expired; prepare a fresh proposal")
            path = self._proposal_path(proposal_id)
            plan = MutationPlan(path, digest, self.project, self.engine)
            if plan.journal.exists():
                raise MCPError("Plan has prior execution history; replay refused")
            before = self._clean_world(session, plan)
            for operation in plan.operations:
                schema = session.tool(operation["toolset_name"], operation["tool_name"])[1]["inputSchema"]
                validate_inputs(schema, operation["arguments"])
            document = json.loads(path.read_bytes())
            preview = self._format_preview(document, plan, digest)
            reviewer = self.reviewer
            if reviewer is None:
                from unreal_antigravity_bridge.mcp.review_window import review_plan

                reviewer = review_plan
            automatic = self._automatic_cube_allowed(plan, session)
            if not automatic and reviewer(preview) is not True:
                self._status(proposal_id, "rejected")
                return {"id": proposal_id, "sha256": digest, "status": "rejected", "executed": 0}
            if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                raise MCPError("Proposal changed during review; approval invalidated")
            if time.time() - created > PLAN_TTL_SECONDS or self._clean_world(session, plan) != before:
                raise MCPError("Approval expired or editor/world changed during review")
            approved_at = time.time()
            with closing(sqlite3.connect(self.database)) as db, db:
                db.execute(
                    "UPDATE proposals SET status='approved', approved_at=?, approved_world=?, error=NULL "
                    "WHERE id=?",
                    (approved_at, json.dumps(before), proposal_id),
                )
            return {
                "id": proposal_id,
                "sha256": digest,
                "status": "approved",
                "approved_at": approved_at,
                "authorization": "local_cube_policy" if automatic else "human_review",
                "level": plan.level,
                "operations": len(plan.operations),
                "saves": self._save_count(plan),
            }
        except BaseException as exc:
            self._status(proposal_id, "blocked", error=str(exc) or exc.__class__.__name__)
            raise

    def _verify_after_save(self, session: Any, plan: MutationPlan, journal: dict[str, Any]) -> dict[str, Any]:
        """Reload the clean saved level and repeat the plan's readback checks."""
        from unreal_antigravity_bridge.mcp.plan_assertions import verify_assertions

        save = plan.operations[-1]
        if (
            save["toolset_name"] != ASSET
            or save["tool_name"] != "save_assets"
            or plan.level not in save["arguments"]["asset_paths"]
        ):
            return {"status": "not_applicable", "reopened": False}
        reopened = False
        try:
            before = self._clean_world(session, plan)
            if before != journal.get("world"):
                raise MCPError("World changed after save")
            session.invoke("SceneTools", "load_level", level_path=plan.level)
            after = self._clean_world(session, plan)
            reopened = (
                after["editorSession"] == before["editorSession"]
                and after["worldInstance"] != before["worldInstance"]
            )
            if not reopened:
                raise MCPError("A new instance of the saved level was not verified")
            verify_assertions(
                session,
                plan.postconditions,
                journal["results"],
                plan.level,
                allowed_assets=plan._created_assets,
            )
        except (MCPError, OSError, ValueError, KeyError) as exc:
            return {"status": "unverified", "reopened": reopened, "reason": str(exc)}
        return {"status": "verified", "reopened": True}

    def execute_approved(self, proposal_id: str, session: Any) -> dict[str, Any]:
        """Execute an approved proposal step-by-step with per-op validation and reconciliation."""
        proposal_id = self._validate_proposal_id(proposal_id)
        with closing(sqlite3.connect(self.database)) as db, db:
            row = db.execute(
                "SELECT digest, created, status, approved_at, approved_world FROM proposals WHERE id=?",
                (proposal_id,),
            ).fetchone()
            if row is None or row[2] != "approved":
                raise MCPError("Proposal is not in operator-approved state")
            updated = db.execute(
                "UPDATE proposals SET status='approved_executing' WHERE id=? AND status='approved'",
                (proposal_id,),
            )
            if updated.rowcount != 1:
                raise MCPError("Proposal execution already in progress")

        digest, created, _, approved_at, approved_world_raw = row
        plan: MutationPlan | None = None
        try:
            now = time.time()
            if (approved_at is None and now - created > PLAN_TTL_SECONDS) or (
                approved_at is not None and now - approved_at > PLAN_TTL_SECONDS
            ):
                raise MCPError("Approval expired; prepare and review a fresh proposal")
            if not approved_world_raw:
                raise MCPError("Approved world snapshot missing; execution refused")
            approved_world = json.loads(approved_world_raw)
            if not isinstance(approved_world, dict):
                raise MCPError("Invalid approved world metadata")
            _, plan = self._load_valid_plan(proposal_id, digest, approved_world=approved_world)

            journal = plan.inspect_journal()
            start_idx = 0
            if journal is not None:
                if (
                    journal.get("status") != "ready"
                    or journal.get("last_result") != "postconditions_verified"
                    or type(journal.get("next")) is not int
                    or not 0 <= journal["next"] < len(plan.operations)
                ):
                    raise MCPError("Approval journal requires operator reconciliation")
                start_idx = journal["next"]

            if start_idx == 0:
                if self._clean_world(session, plan) != approved_world:
                    raise MCPError("Editor/world changed before approved execution; execution refused")
            elif lifecycle(plan._world(session, journal)) != approved_world:
                raise MCPError("Editor/world changed after prior step; execution refused")

            results = []
            steps = []
            last_reconciled: dict[str, Any] = {}
            for idx in range(start_idx, len(plan.operations)):
                operation = plan.operations[idx]
                op_result = plan.execute(session, operation)
                last_reconciled = plan.reconcile(session)
                results.append(op_result)
                journal_refs = last_reconciled.get("results")
                ref = (
                    journal_refs[idx] if isinstance(journal_refs, list) and idx < len(journal_refs) else None
                )
                steps.append(
                    {
                        "index": idx,
                        "toolset_name": operation["toolset_name"],
                        "tool_name": operation["tool_name"],
                        "reconciled": last_reconciled.get("last_result"),
                        "result_ref": ref,
                    }
                )
            self._status(proposal_id, "complete", error=None)
            return {
                "id": proposal_id,
                "sha256": digest,
                "status": "complete",
                "executed": len(results),
                "total_operations": len(plan.operations),
                "steps": steps,
                "results": results,
                "journal_results": last_reconciled.get("results", []),
                "persistence": self._verify_after_save(session, plan, last_reconciled),
            }
        except BaseException as exc:
            next_status = "blocked"
            if plan is not None:
                with suppress(OSError, ValueError):
                    journal = plan.inspect_journal()
                    if journal and journal.get("status") == "requires_reconciliation":
                        next_status = "requires_reconciliation"
            self._status(proposal_id, next_status, error=str(exc) or exc.__class__.__name__)
            raise

    def reconcile_proposal(self, proposal_id: str, session: Any) -> dict[str, Any]:
        """Reconcile deterministic returned operations via Unreal reads without replaying edits."""
        proposal_id = self._validate_proposal_id(proposal_id)
        with closing(sqlite3.connect(self.database)) as db, db:
            row = db.execute(
                "SELECT digest, status, approved_world FROM proposals WHERE id=?",
                (proposal_id,),
            ).fetchone()
            if row is None or row[1] not in ("requires_reconciliation", "approved_executing"):
                raise MCPError(
                    "Proposal is not awaiting deterministic reconciliation; blocked or uncertain "
                    "plans require fresh operator review"
                )
            updated = db.execute(
                "UPDATE proposals SET status='reconciling' WHERE id=? AND status IN ('requires_reconciliation', 'approved_executing')",
                (proposal_id,),
            )
            if updated.rowcount != 1:
                raise MCPError("Proposal reconciliation already running")

        digest, _, approved_world_raw = row
        try:
            approved_world = json.loads(approved_world_raw) if approved_world_raw else None
            if not isinstance(approved_world, dict):
                raise MCPError("Approved world lifecycle missing for reconciliation")
            _, plan = self._load_valid_plan(proposal_id, digest, approved_world=approved_world)
            state = plan.reconcile(session)
            final_status = "complete" if state.get("status") == "complete" else "approved"
            self._status(proposal_id, final_status, error=None)
            return {
                "id": proposal_id,
                "sha256": digest,
                "status": final_status,
                "journal_status": state.get("status"),
                "next_operation": state.get("next"),
                "total_operations": len(plan.operations),
                "last_result": state.get("last_result"),
                "results": state.get("results", []),
            }
        except BaseException as exc:
            self._status(proposal_id, "blocked", error=str(exc) or exc.__class__.__name__)
            raise

    def review_and_execute(self, proposal_id: str, session: Any) -> dict[str, Any]:
        """Ask the human, recheck the frozen state, then execute/reconcile once."""
        approval = self.request_approval(proposal_id, session)
        if approval.get("status") != "approved":
            return approval
        return self.execute_approved(proposal_id, session)

    def run_pie_check(
        self,
        session: Any,
        *,
        duration: int = 5,
        expected_signals: list[str] | None = None,
    ) -> dict[str, Any]:
        """Run a bounded PIE check and collect gameplay logs without leaving PIE running."""
        if isinstance(duration, bool) or type(duration) is not int or not 1 <= duration <= 30:
            raise MCPError("PIE verification duration must be an integer between 1 and 30 seconds")
        session.verify_identity(self.project, self.engine)
        if session.invoke("EditorAppToolset", "IsPIERunning") is not False:
            raise MCPError("Play-In-Editor is already running or its state is unknown")
        from unreal_antigravity_bridge.automation.playtest import run_playtest

        report = run_playtest(
            self.project,
            endpoint=session.client.endpoint,
            duration=duration,
            engine=self.engine,
        )
        matched_signals: list[str] = []
        if expected_signals:
            events = "\n".join(report.get("log_telemetry", {}).get("gameplay_events", []))
            entries = "\n".join(report.get("log_telemetry", {}).get("entries", []))
            combined = events + "\n" + entries
            matched_signals = [sig for sig in expected_signals if sig in combined]
        report["matched_expected_signals"] = matched_signals
        return report
