"""Guarded creation of isolated test Blueprints through native Unreal MCP."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
import uuid
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import Any

from unreal_antigravity_bridge.automation.auto_save import AutoSaveManager
from unreal_antigravity_bridge.automation.state_guard import EditorStateGuard
from unreal_antigravity_bridge.blueprint.codegen import generate_dsl, generate_program_dsl
from unreal_antigravity_bridge.blueprint.spec import (
    example_spec,
    test_cube_spec,
    validate_blueprint_spec,
    validate_spec,
)
from unreal_antigravity_bridge.blueprint.verify import (
    compare_graph,
    compile_and_verify,
    parse_compiler_diagnostics,
    read_graph,
    summarize_blueprint,
    verify_components,
    verify_dispatchers,
    verify_functions,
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


def _dsl_fingerprint(dsls: dict[str, str]) -> str:
    payload = json.dumps(dsls, sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _arrange_graph_nodes(sess: UnrealSession, graph_ref: Any) -> dict[str, Any]:
    try:
        nodes = sess.invoke("BlueprintTools", "find_nodes", graph=graph_ref, title="")
        if isinstance(nodes, list) and len(nodes) > 1:
            sess.invoke("BlueprintTools", "arrange_nodes", nodes=nodes)
            return {"arranged": True, "node_count": len(nodes)}
        return {"arranged": False, "reason": "single_or_empty_graph"}
    except (MCPError, OSError, ValueError, RuntimeError) as exc:
        return {"arranged": False, "reason": str(exc)}


def _add_blueprint_variable(
    sess: UnrealSession,
    bp_ref: dict[str, Any],
    var: dict[str, Any],
    *,
    graph: Any = None,
) -> None:
    kwargs: dict[str, Any] = {"blueprint": bp_ref, "name": var["name"]}
    if graph is not None:
        kwargs["graph"] = graph
    if var.get("container_type"):
        kwargs["container_type"] = var["container_type"]

    if var["type"] == "object":
        kwargs["object_class"] = {"refPath": var["object_class"]}
        sess.invoke("BlueprintTools", "add_object_variable", **kwargs)
    elif var["type"] == "struct":
        kwargs["struct_type"] = {"refPath": var["struct_type"]}
        sess.invoke("BlueprintTools", "add_struct_variable", **kwargs)
    else:
        kwargs["type_name"] = var["type"]
        sess.invoke("BlueprintTools", "add_variable", **kwargs)

    if graph is None:
        if "instance_editable" in var:
            sess.invoke(
                "BlueprintTools",
                "set_variable_instance_editable",
                blueprint=bp_ref,
                variable_name=var["name"],
                instance_editable=var["instance_editable"],
            )
        if var.get("category"):
            sess.invoke(
                "BlueprintTools",
                "set_variable_category",
                blueprint=bp_ref,
                variable_name=var["name"],
                category=var["category"],
            )


def _add_function_parameter(
    sess: UnrealSession,
    graph_ref: Any,
    param: dict[str, Any],
    *,
    input_param: bool,
) -> None:
    kwargs: dict[str, Any] = {
        "graph": graph_ref,
        "param_name": param["name"],
        "input_param": input_param,
    }
    if param.get("container_type"):
        kwargs["container_type"] = param["container_type"]
    if param["type"] == "object":
        kwargs["object_class"] = {"refPath": param["object_class"]}
        sess.invoke("BlueprintTools", "add_object_function_param", **kwargs)
    elif param["type"] == "struct":
        kwargs["struct_type"] = {"refPath": param["struct_type"]}
        sess.invoke("BlueprintTools", "add_struct_function_param", **kwargs)
    else:
        kwargs["param_type"] = param["type"]
        sess.invoke("BlueprintTools", "add_function_param", **kwargs)


def run(
    spec: dict[str, Any],
    mode: str = "dry-run",
    session: UnrealSession | None = None,
    project: Path | str | None = None,
    engine: Path | str | None = None,
    endpoint: str | None = None,
    evidence_dir: Path | None = None,
    *,
    allowed_roots: tuple[str, ...] | None = None,
    max_correction_attempts: int = 2,
    correction_callback: Callable[[dict[str, Any], dict[str, Any]], dict[str, Any] | None] | None = None,
) -> dict[str, Any]:
    """Validate, inspect, or guardedly create an isolated test Blueprint."""
    if mode not in ("inspect", "dry-run", "apply-test"):
        raise ValueError("Existing asset modification is disabled")
    if max_correction_attempts < 1:
        raise ValueError("max_correction_attempts must be >= 1")

    is_v2 = isinstance(spec, dict) and (spec.get("version") == 2 or allowed_roots is not None)
    start = time.perf_counter()
    validated = validate_blueprint_spec(spec, allowed_roots=allowed_roots) if is_v2 else validate_spec(spec)
    validation_time = time.perf_counter() - start

    start = time.perf_counter()
    if is_v2:
        dsls = generate_program_dsl(validated, allowed_roots=allowed_roots)
        dsl = dsls.get("EventGraph") or next(iter(dsls.values()), "")
    else:
        dsl = generate_dsl(validated)
        dsls = {"EventGraph": dsl}
    generation_time = time.perf_counter() - start

    result: dict[str, Any] = {
        "asset_path": validated["asset_path"],
        "dsl": dsl,
        "dsls": dsls,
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
        if is_v2:
            summary = summarize_blueprint(sess, blueprint)
            return dict(result, status="INSPECTED", summary=summary)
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
            if validated["parent_class"] == "/Script/UMG.UserWidget":
                sess.load_toolset("UMGToolSet")
                bp_ref = sess.invoke(
                    "UMGToolSet",
                    "CreateWidgetBlueprint",
                    folderPath=folder_path,
                    assetName=validated["name"],
                    parentClass={"refPath": validated["parent_class"]},
                )
            else:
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
                created_comps: dict[str, Any] = {}
                for comp in validated["components"]:
                    c_ref = sess.invoke(
                        "ActorTools",
                        "add_component",
                        owner=bp_ref,
                        component_type={"refPath": comp["type"]},
                        name=comp["name"],
                    )
                    created_comps[comp["name"]] = c_ref
                    if comp.get("attach_to") and comp["attach_to"] in created_comps:
                        sess.invoke(
                            "ActorTools",
                            "set_parent_component",
                            component=c_ref,
                            parent=created_comps[comp["attach_to"]],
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
                    _add_blueprint_variable(sess, bp_ref, var)
                sess.invoke("BlueprintTools", "compile_blueprint", blueprint=bp_ref, warnings_as_errors=True)
                defaults = {v["name"]: v["default"] for v in validated["variables"] if "default" in v}
                if defaults:
                    cdo = sess.invoke("BlueprintTools", "get_default_object", blueprint=bp_ref)
                    sess.invoke("ObjectTools", "set_properties", instance=cdo, values=json.dumps(defaults))
                result["timings"]["variables"] = time.perf_counter() - t_var
                journal.step("variables_added", count=len(validated["variables"]))
                tx.checkpoint("variables_added")

            if validated.get("dispatchers"):
                journal.step("add_dispatchers_intent")
                for disp in validated["dispatchers"]:
                    disp_graph = sess.invoke(
                        "BlueprintTools", "add_event_dispatcher", blueprint=bp_ref, name=disp["name"]
                    )
                    for param in disp.get("params", []):
                        _add_function_parameter(sess, disp_graph, param, input_param=True)
                journal.step("dispatchers_added", count=len(validated["dispatchers"]))
                tx.checkpoint("dispatchers_added")

            current_spec = validated
            current_dsls = dict(dsls)
            seen_dsl_hashes = {_dsl_fingerprint(current_dsls)}
            verification: dict[str, Any] = {}
            layout_results: dict[str, Any] = {}
            created_fn_graphs: set[str] = set()

            for attempt in range(1, max_correction_attempts + 1):
                if attempt > 1:
                    repaired = (
                        correction_callback(current_spec, verification) if correction_callback else None
                    )
                    if repaired is None:
                        raise RuntimeError(
                            f"Compilation verification failed: {verification.get('compiler_errors')}"
                        )
                    current_spec = (
                        validate_blueprint_spec(repaired, allowed_roots=allowed_roots)
                        if is_v2
                        else validate_spec(repaired)
                    )
                    current_dsls = (
                        generate_program_dsl(current_spec, allowed_roots=allowed_roots)
                        if is_v2
                        else {"EventGraph": generate_dsl(current_spec)}
                    )
                    next_hash = _dsl_fingerprint(current_dsls)
                    if next_hash in seen_dsl_hashes:
                        raise RuntimeError(
                            "Correction produced an identical failing graph; refusing repeat attempt"
                        )
                    seen_dsl_hashes.add(next_hash)
                    journal.step("correction_applied", attempt=attempt, hash=next_hash)

                try:
                    if is_v2 and current_spec.get("functions"):
                        for fn in current_spec["functions"]:
                            fn_name = fn["name"]
                            if fn_name in created_fn_graphs:
                                fn_graph = sess.invoke(
                                    "BlueprintTools", "get_graph", blueprint=bp_ref, graph_name=fn_name
                                )
                                existing_refs = sess.invoke(
                                    "BlueprintTools", "find_nodes", graph=fn_graph, title=""
                                )
                                existing_infos = (
                                    sess.invoke("BlueprintTools", "get_node_infos", nodes=existing_refs)
                                    if existing_refs
                                    else []
                                )
                                for n in existing_infos:
                                    tid = str(n.get("type_id") or "")
                                    if "FunctionEntry" not in tid and "FunctionResult" not in tid:
                                        sess.invoke("BlueprintTools", "delete_node", node=n["node"])
                            else:
                                fn_graph = sess.invoke(
                                    "BlueprintTools",
                                    "add_function_graph",
                                    blueprint=bp_ref,
                                    graph_name=fn_name,
                                )
                                created_fn_graphs.add(fn_name)
                                for p in fn.get("inputs", []):
                                    with suppress(MCPError, RuntimeError, ValueError):
                                        _add_function_parameter(sess, fn_graph, p, input_param=True)
                                for p in fn.get("outputs", []):
                                    with suppress(MCPError, RuntimeError, ValueError):
                                        _add_function_parameter(sess, fn_graph, p, input_param=False)
                                for lv in fn.get("local_variables", []):
                                    with suppress(MCPError, RuntimeError, ValueError):
                                        _add_blueprint_variable(sess, bp_ref, lv, graph=fn_graph)
                            sess.invoke(
                                "BlueprintTools",
                                "write_graph_dsl",
                                graph=fn_graph,
                                code=current_dsls[fn_name],
                            )
                            layout_results[fn_name] = _arrange_graph_nodes(sess, fn_graph)

                    event_graphs = current_spec.get("graphs", [])
                    if not is_v2 or any(g["name"] == "EventGraph" for g in event_graphs):
                        graph = sess.invoke(
                            "BlueprintTools", "get_graph", blueprint=bp_ref, graph_name="EventGraph"
                        )
                        initial_refs = sess.invoke("BlueprintTools", "find_nodes", graph=graph, title="")
                        initial = (
                            sess.invoke("BlueprintTools", "get_node_infos", nodes=initial_refs)
                            if initial_refs
                            else []
                        )
                        if attempt == 1:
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

                        journal.step(
                            "factory_cleanup_intent" if attempt == 1 else "graph_retry_cleanup",
                            attempt=attempt,
                        )
                        for node in initial:
                            sess.invoke("BlueprintTools", "delete_node", node=node["node"])

                        journal.step("graph_write_intent", attempt=attempt)
                        t_graph = time.perf_counter()
                        eg_dsl = current_dsls["EventGraph"]
                        sess.invoke("BlueprintTools", "write_graph_dsl", graph=graph, code=eg_dsl)
                        result["timings"]["graph_application"] = time.perf_counter() - t_graph

                        if is_v2:
                            layout_results["EventGraph"] = _arrange_graph_nodes(sess, graph)
                        else:
                            _, infos, readback = read_graph(sess, bp_ref)
                            nopos = json.loads(json.dumps(current_spec))
                            for node in nopos["graphs"][0]["nodes"]:
                                node.pop("position", None)
                            mapping = compare_graph(nopos, infos)
                            for node in current_spec["graphs"][0]["nodes"]:
                                if "position" in node:
                                    sess.invoke(
                                        "BlueprintTools",
                                        "set_node_position",
                                        node=mapping[node["id"]],
                                        pos={"x": node["position"][0], "y": node["position"][1]},
                                    )
                            journal.step("graph_written", mapping=mapping, readback_dsl=readback)
                except (MCPError, RuntimeError, ValueError) as write_exc:
                    if correction_callback is None or attempt >= max_correction_attempts:
                        raise
                    verification = {
                        "compilation_result": "GRAPH_WRITE_ERROR",
                        "compiler_errors": [str(write_exc)],
                        "compiler_diagnostics": parse_compiler_diagnostics(str(write_exc)),
                        "attempt": attempt,
                    }
                    journal.step(
                        "compile_diagnosis",
                        attempt=attempt,
                        diagnostics=verification["compiler_diagnostics"],
                        errors=verification["compiler_errors"],
                    )
                    continue

                t_compile = time.perf_counter()
                verification = (
                    compile_and_verify(sess, bp_ref, current_spec, allowed_roots=allowed_roots)
                    if allowed_roots is not None
                    else compile_and_verify(sess, bp_ref, current_spec)
                )
                result["timings"]["compile_and_verification"] = time.perf_counter() - t_compile
                journal.data["verification"] = verification
                journal.data["layout"] = layout_results
                if verification["compilation_result"] == "COMPILED":
                    validated = current_spec
                    break
                journal.step(
                    "compile_diagnosis",
                    attempt=attempt,
                    diagnostics=verification.get("compiler_diagnostics"),
                    errors=verification.get("compiler_errors"),
                )
            else:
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

            persisted_comps = verify_components(sess, reloaded, validated.get("components", []))
            persisted_vars = verify_variables(sess, reloaded, validated.get("variables", []))
            if is_v2:
                persisted_fns = verify_functions(sess, reloaded, validated.get("functions", []))
                persisted_disps = verify_dispatchers(sess, reloaded, validated.get("dispatchers", []))
                reloaded_summary = summarize_blueprint(sess, reloaded)
                journal.step(
                    "reloaded_and_verified",
                    summary=reloaded_summary,
                    persisted_components=persisted_comps,
                    persisted_variables=persisted_vars,
                    persisted_functions=persisted_fns,
                    persisted_dispatchers=persisted_disps,
                )
            else:
                _, reloaded_infos, _ = read_graph(sess, reloaded)
                reloaded_mapping = compare_graph(validated, reloaded_infos)
                journal.step(
                    "reloaded_and_verified",
                    reloaded_mapping=reloaded_mapping,
                    persisted_components=persisted_comps,
                    persisted_variables=persisted_vars,
                )

            result["timings"]["reload_verification"] = time.perf_counter() - t_reload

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
