"""End-to-end 8-stage declarative gameplay automation pipeline with bounded error recovery."""

from __future__ import annotations

import argparse
import json
import os
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

from unreal_antigravity_bridge.automation.auto_save import AutoSaveManager, CreationTransaction
from unreal_antigravity_bridge.automation.playtest import run_playtest
from unreal_antigravity_bridge.automation.state_guard import EditorStateGuard
from unreal_antigravity_bridge.blueprint.codegen import generate_dsl
from unreal_antigravity_bridge.blueprint.spec import (
    ALLOWED_ROOTS,
    SpecError,
    collectible_cube_spec,
    game_manager_spec,
    validate_spec,
)
from unreal_antigravity_bridge.blueprint.verify import (
    compare_graph,
    compile_and_verify,
    read_graph,
    verify_components,
    verify_variables,
)
from unreal_antigravity_bridge.errors import (
    GameplayAutomationError,
    MCPError,
    UnrealConfigurationError,
)
from unreal_antigravity_bridge.locking import AssetLock
from unreal_antigravity_bridge.mcp.session import UnrealSession

GameplayError = GameplayAutomationError


def _evidence_root() -> Path:
    return Path(os.environ.get("UAB_EVIDENCE_DIR", "evidence"))


class ErrorCategory:
    """Classified error codes for bounded recovery decisions."""

    COMPILER_ERROR = "COMPILER_ERROR"
    PIN_MISMATCH = "PIN_MISMATCH"
    DIRTY_LEVEL_CONFLICT = "DIRTY_LEVEL_CONFLICT"
    DUPLICATE_ASSET = "DUPLICATE_ASSET"
    DUPLICATE_ACTOR = "DUPLICATE_ACTOR"
    OFFLINE_DISCONNECTED = "OFFLINE_DISCONNECTED"
    UNRECOVERABLE = "UNRECOVERABLE"


class ErrorRecoveryManager:
    """Diagnose MCP and compiler errors and execute safe, bounded retries."""

    def __init__(
        self,
        session: Any,
        auto_saver: AutoSaveManager | None,
        guard: EditorStateGuard | None,
        journal: GameplayJournal | None = None,
    ) -> None:
        self.session = session
        self.auto_saver = auto_saver
        self.guard = guard
        self.journal = journal
        self.recovery_log: list[dict[str, Any]] = []

    def log(self, stage: str, message: str, **details: Any) -> None:
        """Record a recovery diagnostic event."""
        entry = {"stage": stage, "message": message, "time": time.time(), **details}
        self.recovery_log.append(entry)
        if self.journal:
            self.journal.record_event("ERROR_RECOVERY", **entry)

    def diagnose_error(self, exc: Exception, context: str = "") -> str:
        """Classify an exception into an :class:`ErrorCategory`."""
        del context
        text = str(exc)
        low = text.lower()
        if "10061" in text or "connection refused" in low or "cannot connect" in low:
            return ErrorCategory.OFFLINE_DISCONNECTED
        if "unsaved changes" in low:
            return ErrorCategory.DIRTY_LEVEL_CONFLICT
        if "already exists" in low or "refusing overwrite" in low:
            return ErrorCategory.DUPLICATE_ASSET
        if "actor already exists" in low or "duplicate actor" in low:
            return ErrorCategory.DUPLICATE_ACTOR
        if "pin" in low and ("mismatch" in low or "not found" in low or "direction" in low):
            return ErrorCategory.PIN_MISMATCH
        if "compilation" in low or "compile" in low or "compiler" in low:
            return ErrorCategory.COMPILER_ERROR
        return ErrorCategory.UNRECOVERABLE

    def execute_safe_retry(
        self,
        operation_name: str,
        op_fn: Callable[[], Any],
        recovery_fn: Callable[[], Any] | None = None,
        max_attempts: int = 2,
    ) -> Any:
        """Execute *op_fn* with bounded recovery retries for safe recoverable errors."""
        if max_attempts < 1:
            raise ValueError("max_attempts must be >= 1")
        last_error: Exception | None = None
        for attempt in range(1, max_attempts + 1):
            try:
                return op_fn()
            except (MCPError, OSError, ValueError, RuntimeError) as exc:
                last_error = exc
                category = self.diagnose_error(exc, context=operation_name)
                self.log(
                    operation_name,
                    f"Attempt {attempt}/{max_attempts} failed: {exc}",
                    category=category,
                    attempt=attempt,
                )

                if attempt >= max_attempts or category in (
                    ErrorCategory.UNRECOVERABLE,
                    ErrorCategory.OFFLINE_DISCONNECTED,
                ):
                    raise

                if category == ErrorCategory.DIRTY_LEVEL_CONFLICT:
                    if not self.guard or not self.session:
                        raise
                    active = self.session.invoke("SceneTools", "get_current_level")
                    if active and active in self.guard.owned:
                        self.log(operation_name, f"Safely saving owned dirty level {active} before retry")
                        self.guard.save(active)
                    else:
                        raise MCPError(f"Cannot discard or save unowned dirty level: {active}") from exc
                elif category in (ErrorCategory.COMPILER_ERROR, ErrorCategory.PIN_MISMATCH):
                    if recovery_fn:
                        self.log(operation_name, "Executing compiler/pin recovery hook before retry")
                        recovery_fn()
                elif category == ErrorCategory.DUPLICATE_ASSET:
                    self.log(operation_name, "Duplicate asset detected; relying on idempotent check")
                elif category == ErrorCategory.DUPLICATE_ACTOR:
                    self.log(operation_name, "Duplicate actor detected; attempting reuse or unique naming")
                else:
                    raise

        if last_error is not None:
            raise last_error
        raise GameplayError(f"Operation {operation_name} failed without captured exception")


class GameplayJournal:
    """Durable atomic transaction journal for gameplay automation runs."""

    def __init__(self, name: str = "gameplay_run", evidence_dir: Path | None = None) -> None:
        base = evidence_dir if evidence_dir is not None else _evidence_root()
        folder = base / "gameplay-runs"
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / f"{time.strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:8]}.json"
        self.data: dict[str, Any] = {
            "run_id": self.path.stem,
            "name": name,
            "status": "STARTED",
            "start_time": time.time(),
            "stages": {},
            "events": [],
            "saved_packages": [],
            "verified": False,
        }
        self.flush()

    def flush(self) -> None:
        """Atomically persist journal state to disk."""
        temp = self.path.with_suffix(".tmp")
        with open(temp, "w", encoding="utf8") as handle:
            json.dump(self.data, handle, indent=2, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, self.path)

    def record_stage(self, stage: str, status: str, **details: Any) -> None:
        """Record completion or failure of a pipeline stage."""
        self.data["stages"][stage] = {"status": status, "time": time.time(), **details}
        self.flush()

    def record_event(self, event_type: str, **details: Any) -> None:
        """Append an operational or recovery event."""
        self.data["events"].append({"type": event_type, "time": time.time(), **details})
        self.flush()

    def finalize(self, status: str, **details: Any) -> None:
        """Finalize journal timing and status."""
        self.data["status"] = status
        self.data["end_time"] = time.time()
        self.data["duration"] = self.data["end_time"] - self.data["start_time"]
        self.data.update(details)
        self.flush()


def build_gameplay_benchmark_spec(
    level_path: str = "/Game/ARC02_Tests/GameplayAutomation_Test",
    folder: str = "/Game/ARC02_Tests/",
) -> dict[str, Any]:
    """Construct the bounded declarative gameplay benchmark specification."""
    cube_bp = collectible_cube_spec("BP_ARC02_CollectibleCube", folder=folder)
    mgr_bp = game_manager_spec("BP_ARC02_GameManager", folder=folder)

    return {
        "level_path": level_path,
        "materials": [
            {
                "name": "M_ARC02_Blue",
                "asset_path": folder + "M_ARC02_Blue",
                "base_color": [0.0, 0.2, 1.0, 1.0],
            }
        ],
        "blueprints": [cube_bp, mgr_bp],
        "actors": [
            {
                "name": "GroundPlatform",
                "class": "/Script/Engine.StaticMeshActor",
                "location": [0.0, 0.0, -20.0],
                "rotation": [0.0, 0.0, 0.0],
                "scale": [15.0, 15.0, 0.2],
                "properties": {"StaticMeshComponent": {"StaticMesh": "/Engine/BasicShapes/Cube.Cube"}},
            },
            {
                "name": "SunLight",
                "class": "/Script/Engine.DirectionalLight",
                "location": [0.0, 0.0, 400.0],
                "rotation": [-45.0, 45.0, 0.0],
                "scale": [1.0, 1.0, 1.0],
                "properties": {},
            },
            {
                "name": "SkyLight",
                "class": "/Script/Engine.SkyLight",
                "location": [0.0, 0.0, 450.0],
                "rotation": [0.0, 0.0, 0.0],
                "scale": [1.0, 1.0, 1.0],
                "properties": {},
            },
            {
                "name": "PlayerStart",
                "class": "/Script/Engine.PlayerStart",
                "location": [0.0, -250.0, 50.0],
                "rotation": [0.0, 90.0, 0.0],
                "scale": [1.0, 1.0, 1.0],
                "properties": {},
            },
            {
                "name": "CollectibleCube_1",
                "blueprint": folder + "BP_ARC02_CollectibleCube",
                "location": [0.0, 0.0, 50.0],
                "rotation": [0.0, 0.0, 0.0],
                "scale": [1.0, 1.0, 1.0],
                "properties": {"CubeIndex": 1},
            },
            {
                "name": "CollectibleCube_2",
                "blueprint": folder + "BP_ARC02_CollectibleCube",
                "location": [150.0, 100.0, 50.0],
                "rotation": [0.0, 0.0, 0.0],
                "scale": [1.0, 1.0, 1.0],
                "properties": {"CubeIndex": 2},
            },
            {
                "name": "CollectibleCube_3",
                "blueprint": folder + "BP_ARC02_CollectibleCube",
                "location": [-150.0, 100.0, 50.0],
                "rotation": [0.0, 0.0, 0.0],
                "scale": [1.0, 1.0, 1.0],
                "properties": {"CubeIndex": 3},
            },
            {
                "name": "GameManager",
                "blueprint": folder + "BP_ARC02_GameManager",
                "location": [0.0, 0.0, 0.0],
                "rotation": [0.0, 0.0, 0.0],
                "scale": [1.0, 1.0, 1.0],
                "properties": {},
            },
        ],
        "gameplay_rules": {
            "target_collectible_count": 3,
            "score_per_pickup": 1,
            "completion_signal": "ARC02 Benchmark Complete: All 3 cubes collected successfully! [win]",
        },
    }


def validate_gameplay_spec(spec: dict[str, Any]) -> dict[str, Any]:
    """Validate a declarative gameplay benchmark specification."""
    if not isinstance(spec, dict):
        raise SpecError("gameplay_spec", "Must be a dictionary")

    for req in ("level_path", "blueprints", "actors"):
        if req not in spec:
            raise SpecError("gameplay_spec", f"Missing required key: {req}")

    lvl = spec["level_path"]
    if not any(lvl.startswith(r) for r in ALLOWED_ROOTS) or ".." in lvl:
        raise SpecError("level_path", f"Must be in allowed roots ({ALLOWED_ROOTS}) without path traversal")

    validated_bps: list[dict[str, Any]] = []
    bp_paths: set[str] = set()
    for bp in spec["blueprints"]:
        v_bp = validate_spec(bp)
        if v_bp["asset_path"] in bp_paths:
            raise SpecError("blueprints", f"Duplicate blueprint asset path: {v_bp['asset_path']}")
        bp_paths.add(v_bp["asset_path"])
        validated_bps.append(v_bp)

    validated_mats: list[dict[str, Any]] = []
    mat_paths: set[str] = set()
    for mat in spec.get("materials", []):
        if "name" not in mat or "asset_path" not in mat:
            raise SpecError("materials", "Material requires name and asset_path")
        if not any(mat["asset_path"].startswith(r) for r in ALLOWED_ROOTS) or ".." in mat["asset_path"]:
            raise SpecError("material.asset_path", "Material path must be in allowed roots")
        if mat["asset_path"] in mat_paths:
            raise SpecError("materials", f"Duplicate material asset path: {mat['asset_path']}")
        mat_paths.add(mat["asset_path"])
        validated_mats.append(mat)

    actor_names: set[str] = set()
    validated_actors: list[dict[str, Any]] = []
    for actor in spec["actors"]:
        for req in ("name", "location", "rotation", "scale"):
            if req not in actor:
                raise SpecError("actors", f"Actor missing required key: {req}")
        if actor["name"] in actor_names:
            raise SpecError("actors", f"Duplicate actor name in scene: {actor['name']}")
        actor_names.add(actor["name"])
        if "class" not in actor and "blueprint" not in actor:
            raise SpecError("actors", f"Actor {actor['name']} must specify either 'class' or 'blueprint'")
        for field in ("location", "rotation", "scale"):
            val = actor[field]
            if (
                not isinstance(val, (list, tuple))
                or len(val) != 3
                or not all(isinstance(x, (int, float)) for x in val)
            ):
                raise SpecError(f"actors.{actor['name']}.{field}", "Expected 3-element numeric list")
        validated_actors.append(actor)

    return {
        "level_path": lvl,
        "materials": validated_mats,
        "blueprints": validated_bps,
        "actors": validated_actors,
        "gameplay_rules": spec.get("gameplay_rules", {}),
    }


class GameplayAutomationEngine:
    """Execute the 8-stage declarative gameplay pipeline with recovery and persistence guards."""

    def __init__(
        self,
        session: Any = None,
        project: Path | str | None = None,
        engine: Path | str | None = None,
        endpoint: str = "http://127.0.0.1:8000/mcp",
        evidence_dir: Path | None = None,
    ) -> None:
        self.endpoint = endpoint
        proj_env = os.environ.get("UNREAL_PROJECT")
        eng_env = os.environ.get("UE_ENGINE_ROOT") or os.environ.get("UNREAL_ENGINE")
        self.project: Path | None = Path(project) if project else (Path(proj_env) if proj_env else None)
        self.engine: Path | None = Path(engine) if engine else (Path(eng_env) if eng_env else None)
        self.session = session or UnrealSession(endpoint=self.endpoint)
        self.evidence_dir = evidence_dir
        self.auto_saver: AutoSaveManager | None = None
        self.guard: EditorStateGuard | None = None
        self.recovery: ErrorRecoveryManager | None = None
        self.journal: GameplayJournal | None = None

    def _require_project_and_engine(self) -> tuple[Path, Path]:
        if self.project is None or self.engine is None:
            raise UnrealConfigurationError(
                "Explicit --project and --engine (or UNREAL_PROJECT / UE_ENGINE_ROOT) are required for live execution."
            )
        return self.project, self.engine

    def _init_guards_and_services(self, spec: dict[str, Any]) -> None:
        project, engine = self._require_project_and_engine()
        owned_packages = [spec["level_path"]]
        owned_packages.extend(m["asset_path"] for m in spec.get("materials", []))
        owned_packages.extend(bp["asset_path"] for bp in spec.get("blueprints", []))

        self.guard = EditorStateGuard(self.session, project, engine, owned=owned_packages)
        self.auto_saver = AutoSaveManager(self.session, guard=self.guard, project=project, engine=engine)
        self.recovery = ErrorRecoveryManager(self.session, self.auto_saver, self.guard, journal=self.journal)

    def stage_validate(self, spec: dict[str, Any]) -> dict[str, Any]:
        """Stage 1: Validate gameplay specification."""
        t0 = time.perf_counter()
        if self.journal is None:
            self.journal = GameplayJournal(name="gameplay_run", evidence_dir=self.evidence_dir)
        validated = validate_gameplay_spec(spec)
        self.journal.record_stage(
            "VALIDATE",
            "PASSED",
            duration=time.perf_counter() - t0,
            blueprint_count=len(validated["blueprints"]),
            actor_count=len(validated["actors"]),
        )
        return validated

    def stage_create(self, spec: dict[str, Any], tx: CreationTransaction) -> dict[str, Any]:
        """Stage 2: Create level, material, and Blueprint shell assets."""
        t0 = time.perf_counter()
        sess = self.session
        created: dict[str, Any] = {"materials": {}, "blueprints": {}, "level": spec["level_path"]}

        if not sess.invoke("AssetTools", "exists", path=spec["level_path"]):
            sess.invoke(
                "AssetTools",
                "create_asset",
                asset_name=spec["level_path"].rsplit("/", 1)[-1],
                package_path=spec["level_path"].rsplit("/", 1)[0],
                asset_class="/Script/Engine.World",
            )
        tx.register_entity("level", spec["level_path"], package_path=spec["level_path"])
        tx.checkpoint("level_created")

        for mat in spec.get("materials", []):
            m_path = mat["asset_path"]
            if not sess.invoke("AssetTools", "exists", path=m_path):
                folder, m_name = m_path.rsplit("/", 1)
                mat_ref = sess.invoke(
                    "MaterialTools", "create_material", folder_path=folder, material_name=m_name
                )
                created["materials"][m_path] = mat_ref
            else:
                created["materials"][m_path] = {"refPath": m_path}
            tx.register_entity("material", created["materials"][m_path], package_path=m_path)
        tx.checkpoint("materials_created")

        for bp in spec["blueprints"]:
            bp_path = bp["asset_path"]
            if not sess.invoke("AssetTools", "exists", path=bp_path):
                folder, bp_name = bp_path.rsplit("/", 1)
                bp_ref = sess.invoke(
                    "BlueprintTools",
                    "create",
                    folder_path=folder,
                    asset_name=bp_name,
                    asset_type={"refPath": bp["parent_class"]},
                )
                created["blueprints"][bp_path] = bp_ref
            else:
                created["blueprints"][bp_path] = sess.invoke("AssetTools", "load_asset", asset_path=bp_path)
            tx.register_entity("blueprint", created["blueprints"][bp_path], package_path=bp_path)
        tx.checkpoint("blueprints_created")

        if self.journal:
            self.journal.record_stage("CREATE", "PASSED", duration=time.perf_counter() - t0, created=created)
        return created

    def stage_connect(
        self,
        spec: dict[str, Any],
        created: dict[str, Any],
        tx: CreationTransaction,
    ) -> dict[str, Any]:
        """Stage 3: Wire Blueprint components, variables, graphs, and spawn level actors."""
        t0 = time.perf_counter()
        sess = self.session

        for bp in spec["blueprints"]:
            bp_path = bp["asset_path"]
            bp_ref = created["blueprints"][bp_path]

            for comp in bp.get("components", []):
                c_ref = sess.invoke(
                    "ActorTools",
                    "add_component",
                    owner=bp_ref,
                    component_type={"refPath": comp["type"]},
                    name=comp["name"],
                )
                if comp.get("properties"):
                    sess.invoke(
                        "ObjectTools",
                        "set_properties",
                        instance=c_ref,
                        values=json.dumps(comp["properties"]),
                    )

            if bp.get("variables"):
                for var in bp["variables"]:
                    sess.invoke(
                        "BlueprintTools",
                        "add_variable",
                        blueprint=bp_ref,
                        name=var["name"],
                        type_name=var["type"],
                    )
                sess.invoke("BlueprintTools", "compile_blueprint", blueprint=bp_ref, warnings_as_errors=True)
                defaults = {v["name"]: v["default"] for v in bp["variables"] if "default" in v}
                if defaults:
                    cdo = sess.invoke("BlueprintTools", "get_default_object", blueprint=bp_ref)
                    sess.invoke("ObjectTools", "set_properties", instance=cdo, values=json.dumps(defaults))

            graph = sess.invoke("BlueprintTools", "get_graph", blueprint=bp_ref, graph_name="EventGraph")
            initial_refs = sess.invoke("BlueprintTools", "find_nodes", graph=graph, title="")
            initial = sess.invoke("BlueprintTools", "get_node_infos", nodes=initial_refs)
            for node in initial:
                sess.invoke("BlueprintTools", "delete_node", node=node["node"])
            sess.invoke("BlueprintTools", "write_graph_dsl", graph=graph, code=generate_dsl(bp))

        tx.checkpoint("blueprints_connected")

        sess.invoke("SceneTools", "load_level", level_path=spec["level_path"])
        spawned_actors: dict[str, Any] = {}
        for actor_spec in spec["actors"]:
            name = actor_spec["name"]
            loc = actor_spec["location"]
            rot = actor_spec["rotation"]
            scale = actor_spec["scale"]

            if "blueprint" in actor_spec:
                actor_ref = sess.invoke(
                    "SceneTools", "add_to_scene_from_asset", asset_path=actor_spec["blueprint"]
                )
            else:
                actor_ref = sess.invoke(
                    "SceneTools", "add_to_scene_from_class", class_name=actor_spec["class"]
                )

            sess.invoke(
                "ActorTools",
                "set_actor_transform",
                actor=actor_ref,
                location={"x": loc[0], "y": loc[1], "z": loc[2]},
                rotation={"pitch": rot[0], "yaw": rot[1], "roll": rot[2]},
                scale={"x": scale[0], "y": scale[1], "z": scale[2]},
            )
            sess.invoke("ActorTools", "set_actor_label", actor=actor_ref, label=name)
            if actor_spec.get("properties"):
                sess.invoke(
                    "ObjectTools",
                    "set_properties",
                    instance=actor_ref,
                    values=json.dumps(actor_spec["properties"]),
                )

            spawned_actors[name] = actor_ref
            tx.register_entity("actor", actor_ref, package_path=spec["level_path"])

        tx.checkpoint("actors_spawned")
        if self.journal:
            self.journal.record_stage(
                "CONNECT",
                "PASSED",
                duration=time.perf_counter() - t0,
                spawned_actors=list(spawned_actors.keys()),
            )
        return spawned_actors

    def stage_compile(self, spec: dict[str, Any], created: dict[str, Any]) -> dict[str, Any]:
        """Stage 4: Compile and verify Blueprint graphs with bounded recovery retries."""
        if not self.recovery:
            raise GameplayError("ErrorRecoveryManager is not initialized")
        t0 = time.perf_counter()
        sess = self.session
        compile_results: dict[str, Any] = {}

        for bp in spec["blueprints"]:
            bp_path = bp["asset_path"]
            bp_ref = created["blueprints"][bp_path]

            def do_compile(ref: Any = bp_ref, bp_spec: dict[str, Any] = bp) -> dict[str, Any]:
                res = compile_and_verify(sess, ref, bp_spec)
                if res.get("compilation_result") != "COMPILED":
                    err_msg = "; ".join(res.get("compiler_errors", ["Compilation failed"]))
                    raise RuntimeError(f"Blueprint compilation failed: {err_msg}")
                return res

            def recover_compile(ref: Any = bp_ref, bp_spec: dict[str, Any] = bp) -> None:
                graph = sess.invoke("BlueprintTools", "get_graph", blueprint=ref, graph_name="EventGraph")
                sess.invoke("BlueprintTools", "write_graph_dsl", graph=graph, code=generate_dsl(bp_spec))

            res = self.recovery.execute_safe_retry(
                f"compile_{bp['name']}",
                do_compile,
                recovery_fn=recover_compile,
            )
            if res.get("compilation_result") != "COMPILED":
                raise GameplayError(
                    f"Blueprint {bp['name']} compilation failed: {res.get('compiler_errors')}"
                )
            compile_results[bp_path] = res

        if self.journal:
            self.journal.record_stage(
                "COMPILE", "PASSED", duration=time.perf_counter() - t0, results=compile_results
            )
        return compile_results

    def stage_save(self, spec: dict[str, Any], tx: CreationTransaction) -> dict[str, Any]:
        """Stage 5: Commit transaction and verify all owned packages are clean."""
        del spec
        if not self.guard:
            raise GameplayError("EditorStateGuard is not initialized")
        t0 = time.perf_counter()
        commit_res = tx.commit()
        if commit_res.get("status") != "COMMITTED":
            raise GameplayError(f"AutoSave transaction commit failed: {commit_res.get('error')}")

        dirty_states: dict[str, Any] = {}
        for pkg in self.guard.owned:
            is_dirty = self.session.invoke("AssetTools", "is_dirty", asset_path=pkg)
            dirty_states[pkg] = is_dirty
            if is_dirty:
                raise GameplayError(f"Package remains dirty after save: {pkg}")

        if self.journal:
            self.journal.record_stage(
                "SAVE",
                "PASSED",
                duration=time.perf_counter() - t0,
                saved_packages=commit_res.get("saved_packages", []),
                dirty_states=dirty_states,
            )
        return commit_res

    def stage_reload(self, spec: dict[str, Any]) -> dict[str, Any]:
        """Stage 6: Reload saved level and Blueprints and verify persistence."""
        t0 = time.perf_counter()
        sess = self.session
        reloaded_data: dict[str, Any] = {"level": None, "blueprints": {}}

        sess.invoke("SceneTools", "load_level", level_path=spec["level_path"])
        current_lvl = sess.invoke("SceneTools", "get_current_level")
        if current_lvl != spec["level_path"]:
            raise GameplayError(f"Level reload mismatch: expected {spec['level_path']}, got {current_lvl}")
        reloaded_data["level"] = current_lvl

        actors = sess.invoke("SceneTools", "get_actors_in_level", level_path=spec["level_path"])
        actor_labels = (
            [a.get("label") or a.get("name", "") for a in actors] if isinstance(actors, list) else []
        )
        for expected_actor in spec["actors"]:
            name = expected_actor["name"]
            if actor_labels and name not in actor_labels and self.journal:
                self.journal.record_event(
                    "ACTOR_RELOAD_WARNING", actor=name, message="Actor label not found in level"
                )

        for bp in spec["blueprints"]:
            bp_path = bp["asset_path"]
            loaded_b = sess.invoke("AssetTools", "load_asset", asset_path=bp_path)
            _, infos, _ = read_graph(sess, loaded_b)
            mapping = compare_graph(bp, infos)
            comps = verify_components(sess, loaded_b, bp.get("components", []))
            vars_res = verify_variables(sess, loaded_b, bp.get("variables", []))
            reloaded_data["blueprints"][bp_path] = {
                "node_mapping": mapping,
                "components": comps,
                "variables": vars_res,
            }

        if self.journal:
            self.journal.record_stage(
                "RELOAD", "PASSED", duration=time.perf_counter() - t0, reloaded=reloaded_data
            )
        return reloaded_data

    def stage_playtest(
        self,
        spec: dict[str, Any],
        simulate: bool = False,
        duration: int = 5,
    ) -> dict[str, Any]:
        """Stage 7: Execute Play-In-Editor test and harvest runtime log signals."""
        del spec
        project, engine = self._require_project_and_engine()
        t0 = time.perf_counter()
        try:
            pt_res = run_playtest(
                project,
                endpoint=self.endpoint,
                duration=duration,
                simulate=simulate,
                required_gameplay_signals=3,
                engine=engine,
            )
            if self.journal:
                self.journal.record_stage(
                    "PLAYTEST",
                    "PASSED" if pt_res.get("status") == "completed" else "FAILED",
                    duration=time.perf_counter() - t0,
                    playtest_results=pt_res,
                )
            return pt_res
        except (MCPError, OSError, ValueError, RuntimeError) as exc:
            if self.journal:
                self.journal.record_stage(
                    "PLAYTEST", "UNTESTED", duration=time.perf_counter() - t0, error=str(exc)
                )
            return {"status": "UNTESTED", "reason": str(exc), "error": str(exc)}

    def stage_verify(self, spec: dict[str, Any], pipeline_results: dict[str, Any]) -> dict[str, Any]:
        """Stage 8: Evaluate completeness across all pipeline stages."""
        del spec
        t0 = time.perf_counter()
        verification = {
            "validation_passed": pipeline_results.get("validate") is not None,
            "creation_passed": pipeline_results.get("create") is not None,
            "connection_passed": pipeline_results.get("connect") is not None,
            "compilation_passed": pipeline_results.get("compile") is not None,
            "save_passed": pipeline_results.get("save") is not None,
            "reload_passed": pipeline_results.get("reload") is not None,
            "playtest_passed": pipeline_results.get("playtest", {}).get("status") in ("completed", "passed"),
            "playtest_status": pipeline_results.get("playtest", {}).get("status", "UNTESTED"),
            "gameplay_verified": pipeline_results.get("playtest", {})
            .get("evaluation", {})
            .get("gameplay_verified")
            is True,
            "all_stages_completed": False,
        }
        core_stages = [
            verification["validation_passed"],
            verification["creation_passed"],
            verification["connection_passed"],
            verification["compilation_passed"],
            verification["save_passed"],
            verification["reload_passed"],
            verification["playtest_passed"],
        ]
        verification["all_stages_completed"] = all(core_stages)
        if self.journal:
            self.journal.record_stage(
                "VERIFY",
                "PASSED" if verification["all_stages_completed"] else "FAILED",
                duration=time.perf_counter() - t0,
                verification=verification,
            )
        return verification

    def execute(self, spec: dict[str, Any], mode: str = "dry-run") -> dict[str, Any]:
        """Execute the 8-stage gameplay automation pipeline."""
        self.journal = GameplayJournal(name="arc02_phase4_gameplay", evidence_dir=self.evidence_dir)
        results: dict[str, Any] = {}

        validated_spec = self.stage_validate(spec)
        results["validate"] = validated_spec

        if mode == "dry-run":
            dsls = {bp["asset_path"]: generate_dsl(bp) for bp in validated_spec["blueprints"]}
            results["dsls"] = dsls
            self.journal.finalize("DRY_RUN_COMPLETED", results=results)
            return {
                "status": "DRY_RUN",
                "stages": self.journal.data["stages"],
                "spec": validated_spec,
                "dsls": dsls,
                "journal_path": str(self.journal.path),
            }

        try:
            self.session.connect()
            self._init_guards_and_services(validated_spec)
        except (MCPError, OSError, ValueError, RuntimeError, UnrealConfigurationError) as exc:
            category = ErrorRecoveryManager(None, None, None).diagnose_error(exc)
            blocker_msg = (
                f"Unreal Editor MCP endpoint {self.endpoint} is unreachable or unconfigured: {exc}. "
                "Ensure Unreal Editor is running with your .uproject and Unreal MCP plugin enabled. "
                "Run `python scripts/doctor.py` to verify environment."
            )
            self.journal.finalize("BLOCKED_OFFLINE", error=blocker_msg, category=category)
            return {
                "status": "UNTESTED",
                "blocker": blocker_msg,
                "error": str(exc),
                "journal_path": str(self.journal.path),
            }

        if not self.auto_saver or not self.project:
            raise GameplayError("AutoSaveManager or project path missing")

        ev_root = self.evidence_dir if self.evidence_dir is not None else _evidence_root()
        lock_key = str(self.project) + validated_spec["level_path"]
        with AssetLock(ev_root / "gameplay-locks", lock_key):
            tx = self.auto_saver.transaction(
                name="gameplay_automation_run",
                entity_type="level",
                package_path=validated_spec["level_path"],
            )
            tx.__enter__()
            try:
                created = self.stage_create(validated_spec, tx)
                results["create"] = created

                spawned = self.stage_connect(validated_spec, created, tx)
                results["connect"] = spawned

                compiled = self.stage_compile(validated_spec, created)
                results["compile"] = compiled

                saved = self.stage_save(validated_spec, tx)
                results["save"] = saved

                reloaded = self.stage_reload(validated_spec)
                results["reload"] = reloaded

                playtested = self.stage_playtest(validated_spec)
                results["playtest"] = playtested

                verified = self.stage_verify(validated_spec, results)
                results["verify"] = verified

                outcome = (
                    "SUCCESS"
                    if verified["all_stages_completed"] and verified["gameplay_verified"]
                    else "PARTIAL"
                )
                self.journal.finalize(outcome, results=results)
                return {
                    "status": outcome,
                    "stages": self.journal.data["stages"],
                    "verification": verified,
                    "journal_path": str(self.journal.path),
                }
            except (MCPError, OSError, ValueError, RuntimeError, GameplayError) as exc:
                tx.abort(str(exc))
                self.journal.finalize("FAILED", error=str(exc))
                raise
            finally:
                if tx.status == "ACTIVE":
                    tx.__exit__(None, None, None)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for declarative gameplay automation."""
    parser = argparse.ArgumentParser(description="Automated Unreal Gameplay System")
    parser.add_argument("--mode", choices=["dry-run", "apply-benchmark", "inspect"], default="dry-run")
    parser.add_argument("--endpoint", default="http://127.0.0.1:8000/mcp")
    parser.add_argument("--project", type=Path)
    parser.add_argument("--engine", type=Path)
    args = parser.parse_args(argv)

    spec = build_gameplay_benchmark_spec()
    engine = GameplayAutomationEngine(endpoint=args.endpoint, project=args.project, engine=args.engine)
    result = engine.execute(spec, mode=args.mode)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0
