"""Unified end-to-end orchestration layer coordinating lifecycle, intelligence,
guarded scene/Blueprint/gameplay execution, bounded recovery, and persistence checks.
"""

from __future__ import annotations

import hashlib
import json
import ntpath
import re
import shutil
import socket
import time
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from unreal_antigravity_bridge.antigravity.config import antigravity_global_dir
from unreal_antigravity_bridge.automation.game_spec import (
    build_arena_geometry_plan,
    build_game_blueprint_specs,
    build_ui_review_proposal,
    validate_game_dependencies,
    validate_game_spec,
)
from unreal_antigravity_bridge.automation.gameplay import GameplayAutomationEngine
from unreal_antigravity_bridge.automation.playtest import run_playtest
from unreal_antigravity_bridge.blueprint import mutation as blueprint_mutation
from unreal_antigravity_bridge.blueprint.spec import validate_blueprint_spec
from unreal_antigravity_bridge.errors import MCPError
from unreal_antigravity_bridge.intelligence.dependencies import AssetDependencyGraph
from unreal_antigravity_bridge.intelligence.index import build_project_index
from unreal_antigravity_bridge.intelligence.inspector import run_inspection
from unreal_antigravity_bridge.mcp.client import validate_endpoint
from unreal_antigravity_bridge.mcp.operator_review import OperatorReview
from unreal_antigravity_bridge.mcp.session import UnrealSession
from unreal_antigravity_bridge.mcp.world_state import inspect_world
from unreal_antigravity_bridge.project import configure, install, lifecycle
from unreal_antigravity_bridge.windows.adapter import WindowsPlatformAdapter, get_platform_adapter


@dataclass(frozen=True)
class TaskIntent:
    """Deterministic classification of a natural-language Unreal task."""

    primary: str
    capabilities: tuple[str, ...]
    requires_editor: bool
    mutates_scene: bool
    mutates_blueprints: bool
    runs_playtest: bool


def classify_intent(prompt: str) -> TaskIntent:
    """Classify user intent deterministically using zero external APIs."""
    low = prompt.lower()
    caps: list[str] = []
    if any(k in low for k in ("recover", "reconcile", "rollback", "repair", "fix bug")):
        caps.append("recover")
    if any(k in low for k in ("init", "create project", "bootstrap", "startup map", "new level")):
        caps.append("bootstrap")
    if any(k in low for k in ("index", "dependency", "dependencies", "digest", "audit", "inspect")):
        caps.append("inspect")
    if any(k in low for k in ("material", "light", "mesh", "cube", "pyramid", "village", "scene", "level")):
        caps.append("scene")
    if any(k in low for k in ("blueprint", "door", "node", "graph", "compile")):
        caps.append("blueprint")
    if any(k in low for k in ("gameplay", "combat", "enemy", "health", "collectible", "ui", "game", "arena")):
        caps.append("gameplay")
    if any(k in low for k in ("playtest", "pie", "play in editor", "smoke")):
        caps.append("playtest")
    if not caps:
        caps.append("inspect")

    priority = ("recover", "gameplay", "blueprint", "scene", "bootstrap", "playtest", "inspect")
    primary = next((item for item in priority if item in caps), caps[0])
    return TaskIntent(
        primary=primary,
        capabilities=tuple(dict.fromkeys(caps)),
        requires_editor=True,
        mutates_scene=any(k in caps for k in ("bootstrap", "scene", "gameplay")),
        mutates_blueprints=any(k in caps for k in ("blueprint", "gameplay")),
        runs_playtest=any(k in caps for k in ("playtest", "gameplay")),
    )


def _source_tree_hashes(source_dir: Path) -> dict[str, str]:
    if not source_dir.is_dir():
        return {}
    return {
        p.relative_to(source_dir).as_posix(): hashlib.sha256(
            p.read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest()
        for p in sorted(source_dir.rglob("*"))
        if p.is_file()
    }


def _modules_build_id(modules_file: Path) -> str | None:
    if not modules_file.is_file():
        return None
    try:
        data = json.loads(modules_file.read_bytes().decode("utf-8-sig"))
    except (OSError, ValueError):
        return None
    build_id = data.get("BuildId")
    return build_id if isinstance(build_id, str) and build_id else None


class WorkflowOrchestrator:
    """Coordinate Windows Unreal project lifecycle, MCP identity, review, authoring, and verification."""

    def __init__(
        self,
        adapter: WindowsPlatformAdapter | None = None,
        bundle_root: Path | None = None,
    ) -> None:
        self.adapter = adapter or get_platform_adapter()
        self.bundle_root = (bundle_root or install.resolve_bundle_root()).resolve()

    def discover_or_initialize_project(
        self,
        project_path: Path | str,
        *,
        engine_root: Path | str | None = None,
    ) -> dict[str, Any]:
        """Resolve an existing project cleanly or create a fresh .uproject with Unreal MCP enabled."""
        proj = Path(project_path).expanduser().resolve()
        engine = self.adapter.resolve_engine_root(engine_root, proj if proj.is_file() else None)
        created = False
        if not proj.exists():
            lifecycle.create_project(proj, engine)
            created = True
        desc = self.adapter.parse_uproject_descriptor(proj)
        updated_desc = configure.plugin_content(json.dumps(desc, indent=2) + "\n")
        if updated_desc != proj.read_bytes().decode("utf-8-sig"):
            configure.write_backed_up(proj, updated_desc)
        install.configure_loopback(proj.parent)
        return {
            "project": str(proj),
            "engine": str(engine),
            "created": created,
            "status": "initialized" if created else "discovered",
        }

    def sync_world_state_plugin(
        self,
        project_path: Path | str,
        engine_root: Path | str,
        *,
        donor_projects: Iterable[Path | str] = (),
    ) -> dict[str, Any]:
        """Reuse an engine-compatible compiled AntigravityWorldState binary safely when available."""
        proj = Path(project_path).expanduser().resolve()
        engine = Path(engine_root).expanduser().resolve()
        repo_plugin = self.bundle_root / "unreal" / "AntigravityWorldState"
        repo_src_hashes = _source_tree_hashes(repo_plugin / "Source")
        engine_build_id = _modules_build_id(engine / "Engine/Binaries/Win64/UnrealEditor.modules")
        target_plugin = proj.parent / "Plugins" / "AntigravityWorldState"

        def _is_compatible(candidate_plugin: Path) -> tuple[bool, str | None]:
            dll = candidate_plugin / "Binaries/Win64/UnrealEditor-AntigravityWorldState.dll"
            mod_file = candidate_plugin / "Binaries/Win64/UnrealEditor.modules"
            if not dll.is_file() or not mod_file.is_file():
                return False, None
            build_id = _modules_build_id(mod_file)
            if not build_id or (engine_build_id and build_id != engine_build_id):
                return False, build_id
            if repo_src_hashes and _source_tree_hashes(candidate_plugin / "Source") != repo_src_hashes:
                return False, build_id
            return True, build_id

        def _enable_in_uproject() -> None:
            raw = proj.read_bytes().decode("utf-8-sig")
            data = json.loads(raw)
            plugins = data.setdefault("Plugins", [])
            entry = next(
                (p for p in plugins if isinstance(p, dict) and p.get("Name") == "AntigravityWorldState"), None
            )
            if entry is None:
                plugins.append(
                    {"Name": "AntigravityWorldState", "Enabled": True, "TargetAllowList": ["Editor"]}
                )
            elif entry.get("Enabled") is not True:
                entry["Enabled"] = True
            else:
                return
            configure.write_backed_up(proj, json.dumps(data, indent=2) + "\n")

        compat, current_build_id = _is_compatible(target_plugin)
        if compat:
            _enable_in_uproject()
            return {
                "status": "already_compatible",
                "plugin": str(target_plugin),
                "build_id": current_build_id,
            }

        candidates: list[Path] = [Path(d).expanduser().resolve() for d in donor_projects]
        if proj.parent.parent.is_dir():
            for sibling in sorted(proj.parent.parent.iterdir()):
                if sibling.is_dir() and sibling.resolve() != proj.parent:
                    candidates.append(sibling)

        for root in candidates:
            donor = (
                root / "Plugins" / "AntigravityWorldState" if root.name != "AntigravityWorldState" else root
            )
            ok, build_id = _is_compatible(donor)
            if not ok:
                continue
            shutil.copytree(
                donor,
                target_plugin,
                dirs_exist_ok=True,
                ignore=shutil.ignore_patterns("Intermediate", "__pycache__"),
            )
            _enable_in_uproject()
            return {
                "status": "reused",
                "donor": str(donor),
                "plugin": str(target_plugin),
                "build_id": build_id,
            }

        return {
            "status": "build_required",
            "script": str(self.bundle_root / "scripts/build_world_state.ps1"),
            "engine_build_id": engine_build_id,
        }

    def allocate_loopback_port(
        self,
        preferred_port: int = 8000,
        *,
        exclude: Iterable[int] = (),
    ) -> int:
        """Select a free loopback TCP port without colliding with active Unreal listeners."""
        excluded = set(int(p) for p in exclude)
        for port in range(int(preferred_port), min(65535, int(preferred_port) + 200)):
            if port in excluded or self.adapter.is_port_in_use(port):
                continue
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                try:
                    sock.bind(("127.0.0.1", port))
                    return port
                except OSError:
                    continue
        raise RuntimeError(f"No free loopback port available starting at {preferred_port}")

    def find_project_editor(
        self,
        project_path: Path | str,
        engine_root: Path | str | None = None,
    ) -> dict[str, Any] | None:
        """Locate an already-running UnrealEditor.exe matching *project_path* (no duplicates)."""
        proj = Path(project_path).expanduser().resolve()
        expected_exe = (
            self.adapter.resolve_editor_executable(Path(engine_root).resolve()) if engine_root else None
        )
        for proc in self.adapter.find_running_editor_processes():
            cmdline = str(proc.get("cmdline") or "")
            exe = str(proc.get("executable") or "")
            if expected_exe and ntpath.normcase(ntpath.normpath(exe)) != ntpath.normcase(
                ntpath.normpath(str(expected_exe))
            ):
                continue
            matches = re.findall(r'"([^"\r\n]+\.uproject)"|([^\s"]+\.uproject)', cmdline, re.I)
            if len(matches) != 1:
                continue
            found_proj = matches[0][0] or matches[0][1]
            if ntpath.normcase(ntpath.normpath(found_proj)) == ntpath.normcase(ntpath.normpath(str(proj))):
                port_match = re.search(r"-ModelContextProtocolPort=(\d+)", cmdline, re.I)
                port = int(port_match.group(1)) if port_match else self._read_configured_port(proj.parent)
                return {**proc, "port": port}
        return None

    @staticmethod
    def _read_configured_port(project_root: Path) -> int | None:
        for rel in (
            "Saved/Config/WindowsEditor/EditorPerProjectUserSettings.ini",
            "Config/DefaultEditorPerProjectUserSettings.ini",
        ):
            path = project_root / rel
            if path.is_file():
                m = re.search(r"(?m)^ServerPortNumber\s*=\s*(\d+)", configure.read(path))
                if m:
                    return int(m.group(1))
        return None

    def ensure_editor_session(
        self,
        project_path: Path | str,
        engine_root: Path | str | None = None,
        *,
        preferred_port: int = 8000,
        wait_timeout: float = 90.0,
    ) -> dict[str, Any]:
        """Connect to existing matching editor or launch once on a free loopback port cleanly."""
        proj = Path(project_path).expanduser().resolve()
        engine = self.adapter.resolve_engine_root(engine_root, proj)
        running = self.find_project_editor(proj, engine)
        launched = False
        if running and running.get("port"):
            port = int(running["port"])
        else:
            port = self.allocate_loopback_port(preferred_port)
            install.configure_loopback(proj.parent)
            install.enable_autostart(proj.parent, port)
            self.adapter.launch_editor(proj, engine, port=port)
            launched = True

        endpoint = f"http://127.0.0.1:{port}/mcp"
        deadline = time.monotonic() + max(1.0, wait_timeout)
        last_error: str | None = None
        while time.monotonic() < deadline:
            if self.adapter.is_port_in_use(port) and self.adapter.verify_project_identity(port, proj, engine):
                session = UnrealSession(endpoint, timeout=30, auto_save=False)
                try:
                    session.connect()
                    session.verify_identity(proj, engine)
                    return {
                        "status": "connected",
                        "launched": launched,
                        "reused_existing": not launched,
                        "project": str(proj),
                        "engine": str(engine),
                        "port": port,
                        "endpoint": endpoint,
                        "toolsets": len(session.names),
                    }
                except (MCPError, OSError, ValueError) as exc:
                    last_error = str(exc)
            time.sleep(1.0)
        raise ConnectionError(f"Timed out waiting for Unreal MCP identity on {endpoint}: {last_error}")

    def rebind_gateway(
        self,
        project_path: Path | str,
        engine_root: Path | str,
        endpoint: str,
        *,
        update_antigravity_config: bool = False,
    ) -> dict[str, Any]:
        """Rebind in-process UnrealSession/OperatorReview cleanly and optionally update Antigravity config."""
        validate_endpoint(endpoint)
        proj = Path(project_path).expanduser().resolve()
        engine = Path(engine_root).expanduser().resolve()
        if not proj.is_file() or proj.suffix.lower() != ".uproject":
            raise ValueError(f"Expected existing .uproject: {proj}")
        if not (engine / "Engine/Build/Build.version").is_file():
            raise ValueError(f"Expected valid engine root: {engine}")

        session = UnrealSession(endpoint, timeout=30, auto_save=False)
        review = OperatorReview(proj, engine)
        result: dict[str, Any] = {
            "status": "rebound_in_process",
            "project": str(proj),
            "engine": str(engine),
            "endpoint": endpoint,
            "session": session,
            "operator_review": review,
            "requires_host_reload": False,
        }
        if update_antigravity_config:
            cfg_path = antigravity_global_dir() / "config.json"
            raw = cfg_path.read_bytes().decode("utf-8-sig") if cfg_path.is_file() else "{}"
            data = json.loads(raw) if raw.strip() else {}
            plugins = data.setdefault("plugins", {})
            plugin_entry = plugins.setdefault("unreal-antigravity-bridge", {"enabled": True})
            mcp = plugin_entry.setdefault("mcp", {})
            srv = mcp.setdefault("unreal-antigravity-bridge_unreal-mcp", {})
            srv["variables"] = {
                "UNREAL_PROJECT": str(proj),
                "UNREAL_ENGINE": str(engine),
                "UNREAL_ENDPOINT": endpoint,
            }
            backup = configure.write_backed_up(cfg_path, json.dumps(data, indent=2, ensure_ascii=False))
            result.update(
                config_path=str(cfg_path),
                config_backup=backup,
                requires_host_reload=True,
                host_note=(
                    "Antigravity spawns plugin stdio children with launch variables; reload the "
                    "Antigravity MCP host/session to apply updated config.json variables to the native server."
                ),
            )
        return result

    @staticmethod
    def choose_unused_level(
        session: Any,
        project_path: Path | str,
        base_level: str = "/Game/Antigravity/MainLevel",
    ) -> str:
        """Select a non-colliding /Game/... level package path."""
        proj_parent = Path(project_path).expanduser().resolve().parent
        for idx in range(1000):
            cand = base_level if idx == 0 else f"{base_level}_{idx:03d}"
            rel = cand.removeprefix("/Game/") + ".umap"
            disk_exists = (proj_parent / "Content" / rel).exists()
            unreal_exists = session.invoke("AssetTools", "exists", path=cand) is True
            if not disk_exists and not unreal_exists:
                return cand
        raise MCPError("No unused /Game/ level path available")

    def ensure_saved_level(
        self,
        session: Any,
        review_broker: OperatorReview,
        project_path: Path | str,
        target_level: str | None = None,
        *,
        set_startup_map: bool = True,
    ) -> dict[str, Any]:
        """Ensure an active clean single-package /Game/ level, bootstrapping or prompting safely if needed."""
        status = review_broker.world_status(session)
        level = str(status.get("level") or "")
        if status.get("world_clean") and level.startswith("/Game/"):
            return {"status": "ready", "level": level}
        if level.startswith("/Game/") and status.get("dirty_packages"):
            return review_broker.resolve_dirty_level(session)
        chosen = target_level or self.choose_unused_level(session, project_path)
        return review_broker.bootstrap_level(session, chosen, set_startup_map=set_startup_map)

    @staticmethod
    def index_project(project_path: Path | str, engine_root: Path | str, endpoint: str) -> dict[str, Any]:
        """Run project intelligence scan, SQLite FTS5 indexing, and SCC dependency check."""
        proj = Path(project_path).expanduser().resolve()
        engine = Path(engine_root).expanduser().resolve()
        base = proj.parent / "Saved" / "AntigravityBridge" / "Intelligence"
        base.mkdir(parents=True, exist_ok=True)
        intelligence = run_inspection(
            project_path=proj,
            engine_path=engine,
            endpoint=endpoint,
            output_path=base / "project_intelligence.json",
            actor_limit=25,
            asset_limit=100,
            blueprint_limit=25,
            include_component_classes=False,
        )
        session = UnrealSession(endpoint=endpoint, timeout=30, auto_save=False)
        session.connect(full=False)
        session.verify_identity(proj, engine)
        index_stats = build_project_index(
            session=session,
            project_path=proj,
            engine_path=engine,
            db_path=str(base / "project-index.sqlite"),
            actor_limit=40,
            include_component_classes=False,
        )
        graph = AssetDependencyGraph()
        graph.build_from_session(session, root_folder="/Game")
        graph_data = graph.to_dict()
        return {
            "project": intelligence.get("project", {}).get("name"),
            "assets": intelligence.get("assets", {}).get("total_assets_found", 0),
            "actors": intelligence.get("scene", {}).get("total_actors_found", 0),
            "cycles": graph_data.get("statistics", {}).get("cycles_detected", 0),
            "index": index_stats,
        }

    @staticmethod
    def run_guarded_scene_plan(
        review_broker: OperatorReview,
        session: Any,
        document: dict[str, Any],
    ) -> dict[str, Any]:
        """Prepare, obtain one human approval, and execute/reconcile a multi-op scene plan."""
        proposal = review_broker.propose(document, session=session)
        approval = review_broker.request_approval(proposal["id"], session)
        if approval.get("status") != "approved":
            return approval
        return review_broker.execute_approved(proposal["id"], session)

    @staticmethod
    def bounded_recover(review_broker: OperatorReview, proposal_id: str, session: Any) -> dict[str, Any]:
        """Automatically reconcile deterministic results; halt cleanly on ambiguous timeouts."""
        state = review_broker.inspect(proposal_id)
        if (
            state.get("status") == "requires_reconciliation"
            or state.get("journal_status") == "requires_reconciliation"
        ):
            return review_broker.reconcile_proposal(proposal_id, session)
        return {
            "id": proposal_id,
            "status": "halted_for_operator",
            "reason": state.get("error") or f"Proposal state {state.get('status')!r} requires manual review",
            "proposal": state,
        }

    @staticmethod
    def dispatch_blueprint(
        project_path: Path | str,
        engine_root: Path | str,
        endpoint: str,
        spec: dict[str, Any],
        *,
        mode: str = "apply-test",
        allowed_roots: tuple[str, ...] | None = None,
        output_dir: Path | str | None = None,
        max_correction_attempts: int = 2,
        correction_callback: Any = None,
    ) -> dict[str, Any]:
        """Validate, generate DSL, compile, and verify a Blueprint spec via guarded Blueprint mutation."""
        validated = validate_blueprint_spec(spec, allowed_roots=allowed_roots)
        proj = Path(project_path).expanduser().resolve()
        out = Path(output_dir) if output_dir else proj.parent / "Saved" / "AntigravityBridge" / "Blueprints"
        return blueprint_mutation.run(
            validated,
            mode=mode,
            project=proj,
            engine=Path(engine_root).expanduser().resolve(),
            endpoint=endpoint,
            evidence_dir=out,
            allowed_roots=allowed_roots,
            max_correction_attempts=max_correction_attempts,
            correction_callback=correction_callback,
        )

    @staticmethod
    def dispatch_playtest(
        project_path: Path | str,
        engine_root: Path | str,
        endpoint: str,
        *,
        duration: int = 10,
    ) -> dict[str, Any]:
        """Run a bounded PIE verification session cleanly."""
        return run_playtest(
            Path(project_path).expanduser().resolve(),
            endpoint,
            duration=duration,
            engine=Path(engine_root).expanduser().resolve(),
        )

    @staticmethod
    def dispatch_gameplay(
        project_path: Path | str,
        engine_root: Path | str,
        endpoint: str,
        spec: dict[str, Any],
        *,
        simulate: bool = False,
        duration: int = 15,
    ) -> dict[str, Any]:
        """Run the 8-stage declarative gameplay pipeline cleanly."""
        engine_obj = GameplayAutomationEngine(
            endpoint=endpoint,
            project=Path(project_path).expanduser().resolve(),
            engine=Path(engine_root).expanduser().resolve(),
        )
        return engine_obj.run_pipeline(spec, simulate=simulate, duration=duration)

    @staticmethod
    def verify_persistence(
        session: Any,
        project_path: Path | str,
        engine_root: Path | str,
        level_path: str,
        *,
        expected_labels: Iterable[str] = (),
    ) -> dict[str, Any]:
        """Verify clean saved single-package world state, non-empty .umap on disk, and expected actor labels."""
        proj = Path(project_path).expanduser().resolve()
        session.verify_identity(proj, Path(engine_root).expanduser().resolve())
        ws = inspect_world(session, level_path)
        if (
            ws["dirtyPackages"]
            or session.invoke("AssetTools", "is_dirty", asset_path=level_path) is not False
        ):
            raise MCPError("Level has unsaved changes after expected save: " + level_path)
        umap = proj.parent / "Content" / (level_path.removeprefix("/Game/") + ".umap")
        if not umap.is_file() or umap.stat().st_size == 0:
            raise MCPError("Persisted .umap missing on disk: " + level_path)
        missing: list[str] = []
        if expected_labels:
            actors = session.invoke("SceneTools", "find_actors", name="", tag="", collision_channels=[])
            found_labels: set[str] = set()
            if isinstance(actors, list):
                for actor in actors:
                    if isinstance(actor, dict) and actor.get("refPath"):
                        lbl = session.invoke("ActorTools", "get_label", actor=actor)
                        if isinstance(lbl, str):
                            found_labels.add(lbl)
            missing = [label for label in expected_labels if label not in found_labels]
        if missing:
            raise MCPError("Expected actors missing or duplicated after verification: " + ", ".join(missing))
        return {
            "status": "verified",
            "level": level_path,
            "umap_bytes": umap.stat().st_size,
            "verified_labels": list(expected_labels),
        }

    @staticmethod
    def plan_game(
        spec: dict[str, Any],
        project: Path,
        engine: Path,
    ) -> dict[str, Any]:
        """Validate a GameSpec and produce dependency-ordered Blueprint specs plus guarded review batches."""
        validated = validate_game_spec(spec)
        deps = validate_game_dependencies(validated)
        bp_specs = build_game_blueprint_specs(validated)
        arena_plan = build_arena_geometry_plan(
            validated, project=str(Path(project).resolve()), engine=str(Path(engine).resolve())
        )
        ui_plan = build_ui_review_proposal(
            validated, project=str(Path(project).resolve()), engine=str(Path(engine).resolve())
        )
        return {
            "spec": validated,
            "dependencies": deps,
            "blueprint_specs": bp_specs,
            "review_plans": {
                "arena_geometry": arena_plan,
                "hud_widget": ui_plan,
            },
        }

    @staticmethod
    def plan_game(
        spec: dict[str, Any],
        project: Path | str,
        engine: Path | str,
    ) -> dict[str, Any]:
        """Validate a structured GameSpec and build bounded Blueprint, UI, and arena proposals."""
        validated = validate_game_spec(spec)
        proj_str = str(Path(project).resolve())
        eng_str = str(Path(engine).resolve())
        return {
            "spec": validated,
            "blueprint_specs": build_game_blueprint_specs(validated),
            "ui_proposal": build_ui_review_proposal(validated, project=proj_str, engine=eng_str),
            "arena_proposal": build_arena_geometry_plan(validated, project=proj_str, engine=eng_str),
        }

    @classmethod
    def dispatch_game(
        cls,
        project: Path | str,
        engine: Path | str,
        endpoint: str,
        spec: dict[str, Any],
        *,
        mode: str = "dry-run",
    ) -> dict[str, Any]:
        """Validate and dry-run or author the ordered Blueprint subsystems for a GameSpec."""
        plan = cls.plan_game(spec, project, engine)
        blueprint_results = [
            cls.dispatch_blueprint(
                project,
                engine,
                endpoint,
                bp_spec,
                mode=mode,
                allowed_roots=(plan["spec"]["folder"],),
            )
            for bp_spec in plan["blueprint_specs"]
        ]
        return {
            "status": "DRY_RUN"
            if mode == "dry-run"
            else ("SUCCESS" if all(r.get("status") == "SUCCESS" for r in blueprint_results) else "FAILED"),
            "title": plan["spec"]["title"],
            "level": plan["spec"]["level"],
            "blueprints": blueprint_results,
            "ui_proposal": plan["ui_proposal"],
            "arena_proposal": plan["arena_proposal"],
        }
