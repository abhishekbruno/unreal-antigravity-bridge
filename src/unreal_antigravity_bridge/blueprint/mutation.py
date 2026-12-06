"""Guarded creation of isolated test Blueprints through native Unreal MCP."""

from __future__ import annotations

import argparse
import json
import os
import time
import uuid
from contextlib import suppress
from pathlib import Path
from typing import Any

from unreal_antigravity_bridge.automation.auto_save import AutoSaveManager
from unreal_antigravity_bridge.automation.state_guard import EditorStateGuard
from unreal_antigravity_bridge.blueprint.codegen import generate_dsl
from unreal_antigravity_bridge.blueprint.spec import example_spec, test_cube_spec, validate_spec
from unreal_antigravity_bridge.blueprint.verify import (
    compare_graph,
    compile_and_verify,
    read_graph,
    verify_components,
    verify_variables,
)
from unreal_antigravity_bridge.errors import (
    IdentityVerificationError,
    MCPError,
    UnrealConfigurationError,
)
from unreal_antigravity_bridge.locking import AssetLock
from unreal_antigravity_bridge.mcp.session import UnrealSession


def _evidence_root() -> Path:
    return Path(os.environ.get("UAB_EVIDENCE_DIR", "evidence"))


class Journal:
    """Atomic, fsync-backed mutation journal for Blueprint creation."""

    def __init__(self, asset: str, evidence_dir: Path | None = None) -> None:
        base = evidence_dir if evidence_dir is not None else _evidence_root()
        folder = base / "blueprint-mutations"
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / (time.strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex + ".json")
        self.data: dict[str, Any] = {
            "asset_path": asset,
            "status": "STARTED",
            "steps": [],
            "save_status": "NOT_ATTEMPTED",
            "reload_verification": False,
            "runtime_verification": False,
            "editor_readback_verified": False,
            "atomic": False,
            "rollback_attempted": False,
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

    def step(self, stage: str, **details: Any) -> None:
        """Append a timestamped stage record and flush."""
        self.data["steps"].append({"stage": stage, "time": time.time(), **details})
        self.flush()


def identity(
    session: UnrealSession,
    project: Path | str | None = None,
    engine: Path | str | None = None,
) -> dict[str, Any]:
    """Verify two-factor UE 5.8+ editor identity before any Blueprint mutation."""
    proj_raw = project or os.environ.get("UNREAL_PROJECT")
    eng_raw = engine or os.environ.get("UNREAL_ENGINE") or os.environ.get("UE_ENGINE_ROOT")
    if not proj_raw or not eng_raw:
        raise UnrealConfigurationError(
            "Explicit --project and --engine (or UNREAL_PROJECT / UNREAL_ENGINE) are required for live mutations."
        )
    info = session.verify_identity(Path(proj_raw), Path(eng_raw))
    if not any(
        "Engine Version: 5.8." in line or "Engine Version: 5.9." in line for line in info["mcp_log_entries"]
    ):
        raise IdentityVerificationError("Exact UE 5.8+ identity required")
    return info


def run(
    spec: dict[str, Any],
    mode: str = "dry-run",
    session: UnrealSession | None = None,
    project: Path | str | None = None,
    engine: Path | str | None = None,
    endpoint: str | None = None,
    evidence_dir: Path | None = None,
) -> dict[str, Any]:
    """Validate, inspect, or guardedly create an isolated test Blueprint."""
    if mode not in ("inspect", "dry-run", "apply-test"):
        raise ValueError("Existing asset modification is disabled")

    start = time.perf_counter()
    validated = validate_spec(spec)
    validation_time = time.perf_counter() - start

    start = time.perf_counter()
    dsl = generate_dsl(validated)
    generation_time = time.perf_counter() - start

    result: dict[str, Any] = {
        "asset_path": validated["asset_path"],
        "dsl": dsl,
        "timings": {"validation": validation_time, "generation": generation_time},
    }

    if mode == "dry-run":
        return dict(result, status="DRY_RUN", editor_calls=0)

    proj_raw = project or os.environ.get("UNREAL_PROJECT")
    eng_raw = engine or os.environ.get("UNREAL_ENGINE") or os.environ.get("UE_ENGINE_ROOT")
    if not proj_raw or not eng_raw:
        raise UnrealConfigurationError(
            "Explicit --project and --engine (or UNREAL_PROJECT / UNREAL_ENGINE) are required for inspect/apply-test."
        )
    target_project = Path(proj_raw)
    target_engine = Path(eng_raw)

    ep = endpoint or os.environ.get("UNREAL_MCP_ENDPOINT", "http://127.0.0.1:8000/mcp")
    sess = session or UnrealSession(endpoint=ep)
    if session is None:
        sess.connect()

    ident = identity(sess, target_project, target_engine)
    for ts in ("BlueprintTools", "ActorTools", "AssetTools", "ObjectTools", "SceneTools", "EditorAppToolset"):
        sess.load_toolset(ts)

    guard = EditorStateGuard(sess, target_project, target_engine, owned=[validated["asset_path"]])
    auto_saver = AutoSaveManager(sess, guard=guard, project=target_project, engine=target_engine)

    if mode == "inspect":
        blueprint = sess.invoke("AssetTools", "load_asset", asset_path=validated["asset_path"])
        graph = sess.invoke("BlueprintTools", "get_graph", blueprint=blueprint, graph_name="EventGraph")
        refs = sess.invoke("BlueprintTools", "find_nodes", graph=graph, title="")
        infos = sess.invoke("BlueprintTools", "get_node_infos", nodes=refs)
        mapping = compare_graph(validated, infos)
        vars_res = verify_variables(sess, blueprint, validated.get("variables", []))
        comps_res = verify_components(sess, blueprint, validated.get("components", []))
        return dict(
            result,
            status="INSPECTED",
            node_mapping=mapping,
            variables=vars_res,
            components=comps_res,
        )

    ev_root = evidence_dir if evidence_dir is not None else _evidence_root()
    journal = Journal(validated["asset_path"], evidence_dir=ev_root)
    journal.data.update(result)
    lock_key = str(target_project) + validated["asset_path"]

    with AssetLock(ev_root / "blueprint-locks", lock_key):
        tx = auto_saver.transaction(
            name="blueprint_creation",
            entity_type="blueprint",
            package_path=validated["asset_path"],
        )
        tx.__enter__()
        try:
            journal.data["identity"] = ident
            guard_state = guard.inspect(validated["asset_path"])
            journal.step(
                "preflight_guard",
                active_level=guard_state["active_level"],
                dirty=guard_state["dirty"],
            )

            exists = sess.invoke("AssetTools", "exists", path=validated["asset_path"])
            journal.step("preflight", original_exists=exists)
            if exists is not False:
                raise ValueError("Asset exists or existence is uncertain; refusing overwrite")

            journal.step("create_intent")
            t_create = time.perf_counter()
            folder_path = validated["asset_path"].rsplit("/", 1)[0]
            bp_ref = sess.invoke(
                "BlueprintTools",
                "create",
                folder_path=folder_path,
                asset_name=validated["name"],
                asset_type={"refPath": validated["parent_class"]},
            )
            result["timings"]["creation"] = time.perf_counter() - t_create
            journal.data["created_asset"] = bp_ref
            journal.step("created", unsaved=True)

            loaded = sess.invoke("AssetTools", "load_asset", asset_path=validated["asset_path"])
            expected = validated["asset_path"] + "." + validated["name"]
            if bp_ref != {"refPath": expected} or loaded != bp_ref:
                raise ValueError("Created asset identity mismatch")

            if sess.invoke("BlueprintTools", "get_parent", blueprint=bp_ref) != {
                "refPath": validated["parent_class"]
            }:
                raise ValueError("Parent class mismatch")

            if validated.get("components"):
                journal.step("add_components_intent")
                t_comp = time.perf_counter()
                for comp in validated["components"]:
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
                result["timings"]["components"] = time.perf_counter() - t_comp
                journal.step("components_added", count=len(validated["components"]))
                tx.checkpoint("components_added")

            if validated.get("variables"):
                journal.step("add_variables_intent")
                t_var = time.perf_counter()
                for var in validated["variables"]:
                    sess.invoke(
                        "BlueprintTools",
                        "add_variable",
                        blueprint=bp_ref,
                        name=var["name"],
                        type_name=var["type"],
                    )
                sess.invoke("BlueprintTools", "compile_blueprint", blueprint=bp_ref, warnings_as_errors=True)
                defaults = {v["name"]: v["default"] for v in validated["variables"] if "default" in v}
                if defaults:
                    cdo = sess.invoke("BlueprintTools", "get_default_object", blueprint=bp_ref)
                    sess.invoke("ObjectTools", "set_properties", instance=cdo, values=json.dumps(defaults))
                result["timings"]["variables"] = time.perf_counter() - t_var
                journal.step("variables_added", count=len(validated["variables"]))
                tx.checkpoint("variables_added")

            graph = sess.invoke("BlueprintTools", "get_graph", blueprint=bp_ref, graph_name="EventGraph")
            initial_refs = sess.invoke("BlueprintTools", "find_nodes", graph=graph, title="")
            initial = sess.invoke("BlueprintTools", "get_node_infos", nodes=initial_refs)
            allowed_factory = {
                "AddEvent|EventBeginPlay",
                "AddEvent|EventTick",
                "AddEvent|Collision|EventActorBeginOverlap",
            }
            if len(initial) > 3 or any(
                n["type_id"] not in allowed_factory
                or any(p["connected_pins"] for p in n["input_pins"] + n["output_pins"])
                for n in initial
            ):
                raise ValueError("Unexpected factory graph; refusing cleanup")

            journal.step("factory_cleanup_intent")
            for node in initial:
                sess.invoke("BlueprintTools", "delete_node", node=node["node"])

            journal.step("graph_write_intent")
            t_graph = time.perf_counter()
            sess.invoke("BlueprintTools", "write_graph_dsl", graph=graph, code=dsl)
            result["timings"]["graph_application"] = time.perf_counter() - t_graph

            _, infos, readback = read_graph(sess, bp_ref)
            nopos = json.loads(json.dumps(validated))
            for node in nopos["graphs"][0]["nodes"]:
                node.pop("position", None)
            mapping = compare_graph(nopos, infos)
            for node in validated["graphs"][0]["nodes"]:
                if "position" in node:
                    sess.invoke(
                        "BlueprintTools",
                        "set_node_position",
                        node=mapping[node["id"]],
                        pos={"x": node["position"][0], "y": node["position"][1]},
                    )

            journal.step("graph_written", mapping=mapping, readback_dsl=readback)

            t_compile = time.perf_counter()
            verification = compile_and_verify(sess, bp_ref, validated)
            result["timings"]["compile_and_verification"] = time.perf_counter() - t_compile
            journal.data["verification"] = verification
            if verification["compilation_result"] != "COMPILED":
                raise RuntimeError(f"Compilation verification failed: {verification.get('compiler_errors')}")

            journal.step("save_intent")
            t_save = time.perf_counter()
            tx.commit()
            result["timings"]["save"] = time.perf_counter() - t_save
            journal.data["save_status"] = "SAVED"
            journal.step("saved", dirty=False)

            journal.step("reload_intent")
            t_reload = time.perf_counter()
            reloaded = sess.invoke("AssetTools", "load_asset", asset_path=validated["asset_path"])
            if reloaded != bp_ref:
                raise ValueError("Reloaded asset reference mismatch")

            _, reloaded_infos, _ = read_graph(sess, reloaded)
            reloaded_mapping = compare_graph(validated, reloaded_infos)
            persisted_comps = verify_components(sess, reloaded, validated.get("components", []))
            persisted_vars = verify_variables(sess, reloaded, validated.get("variables", []))

            result["timings"]["reload_verification"] = time.perf_counter() - t_reload
            journal.step(
                "reloaded_and_verified",
                reloaded_mapping=reloaded_mapping,
                persisted_components=persisted_comps,
                persisted_variables=persisted_vars,
            )

            journal.data["status"] = "SUCCESS"
            # load_asset can return the same cached UObject. This proves editor
            # readback, not a disk reload or execution of the Blueprint in PIE.
            journal.data["editor_readback_verified"] = True
            journal.data["dirty"] = False
            journal.data["reloaded_asset"] = reloaded
        except (MCPError, OSError, ValueError, RuntimeError) as exc:
            tx.abort(str(exc))
            journal.data["status"] = "FAILED"
            journal.data["error"] = str(exc)
            journal.data["write_outcome_uncertain"] = any(
                x["stage"].endswith("_intent") for x in journal.data["steps"]
            )
            with suppress(MCPError, OSError, ValueError):
                journal.data["dirty"] = sess.invoke(
                    "AssetTools", "is_dirty", asset_path=validated["asset_path"]
                )
        finally:
            if tx.status == "ACTIVE":
                tx.__exit__(None, None, None)
            journal.data["timings"] = result["timings"]
            journal.data["mcp_calls"] = (
                len(sess.client.transcript)
                if hasattr(sess, "client") and hasattr(sess.client, "transcript")
                else 0
            )
            journal.data["recovery"] = (
                "No automatic rollback. Inspect this exact asset. If discarded manually, "
                "verify absence/dirty state before retrying under a new name."
            )
            if hasattr(sess, "client") and hasattr(sess.client, "transcript"):
                journal.data["transcript"] = sess.client.transcript
            journal.flush()

    return dict(journal.data, journal_path=str(journal.path))


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for Blueprint validation and guarded creation."""
    parser = argparse.ArgumentParser(description="Guarded Blueprint Authoring & Verification")
    parser.add_argument("--mode", choices=["inspect", "dry-run", "apply-test"], default="dry-run")
    parser.add_argument("--spec", type=Path)
    parser.add_argument("--cube", action="store_true", help="Use test_cube_spec()")
    parser.add_argument("--project", type=Path)
    parser.add_argument("--engine", type=Path)
    parser.add_argument("--endpoint", default="http://127.0.0.1:8000/mcp")
    args = parser.parse_args(argv)

    if args.cube:
        spec = test_cube_spec()
    elif args.spec:
        spec = json.loads(args.spec.read_text(encoding="utf-8-sig"))
    else:
        spec = example_spec("BP_AntigravityBridge_Test_" + uuid.uuid4().hex[:12])

    result = run(spec, args.mode, project=args.project, engine=args.engine, endpoint=args.endpoint)
    print(json.dumps(result, indent=2, ensure_ascii=True))
    if result.get("status") in ("FAILED", "BLOCKED"):
        return 2
    return 0
