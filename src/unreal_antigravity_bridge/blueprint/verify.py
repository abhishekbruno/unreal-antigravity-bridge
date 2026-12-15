"""Semantic graph, component, variable, and compilation verification for Blueprints."""

from __future__ import annotations

import json
import re
from typing import Any

from unreal_antigravity_bridge.blueprint.parser import BlueprintParser, summarize_dsl
from unreal_antigravity_bridge.blueprint.spec import ordered_chains, validate_blueprint_spec, validate_spec
from unreal_antigravity_bridge.errors import MCPError


def compare_graph(spec: dict[str, Any], infos: list[dict[str, Any]]) -> dict[str, Any]:
    """Verify live Blueprint graph nodes and execution wiring against *spec*."""
    validated = validate_spec(spec)
    chains = ordered_chains(validated)
    total_expected = sum(len(c) for c in chains)
    if len(infos) != total_expected:
        raise ValueError(f"Node count mismatch: {len(infos)} != {total_expected}")

    by_ref = {n["node"]["refPath"]: n for n in infos}
    mapping: dict[str, Any] = {}
    seen: set[str] = set()
    used_roots: set[str] = set()
    single_begin_play = len(chains) == 1 and chains[0][0]["type"] == "AddEvent|EventBeginPlay"

    for chain in chains:
        root_spec = chain[0]
        root_candidates = [
            n for n in infos if n["type_id"] == root_spec["type"] and n["node"]["refPath"] not in used_roots
        ]
        if single_begin_play and len(root_candidates) != 1:
            raise ValueError("BeginPlay count mismatch")
        if not root_candidates:
            raise ValueError(f"Missing root node for event: {root_spec['type']}")

        actual = root_candidates[0]
        used_roots.add(actual["node"]["refPath"])

        for index, wanted in enumerate(chain):
            ref = actual["node"]["refPath"]
            if ref in seen or actual["type_id"] != wanted["type"]:
                raise ValueError("Unexpected node type or cycle")
            seen.add(ref)
            mapping[wanted["id"]] = actual["node"]
            if "position" in wanted and actual.get("position") != {
                "x": wanted["position"][0],
                "y": wanted["position"][1],
            }:
                raise ValueError("Node position mismatch")

            for key, value in wanted.get("defaults", {}).items():
                pins = [p for p in actual.get("input_pins", []) if p["name"] == key]
                if len(pins) != 1 or pins[0]["value"] != value or pins[0].get("connected_pins"):
                    raise ValueError("Pin default or unexpected data connection: " + key)

            then = [p for p in actual.get("output_pins", []) if p["name"] == "then"]
            if len(then) != 1:
                raise ValueError("Missing execution output")
            links = then[0].get("connected_pins", [])
            if index == len(chain) - 1:
                if links:
                    raise ValueError("Unexpected trailing execution connection")
            else:
                if len(links) != 1 or links[0].get("direction") != "EGPD_Input":
                    raise ValueError("Broken execution chain")
                target = by_ref.get(links[0]["node"]["refPath"])
                if target is None:
                    raise ValueError("Execution target absent")
                inputs = [p for p in target.get("input_pins", []) if p["name"] == "execute"]
                if len(inputs) != 1:
                    raise ValueError("Execution pins mismatch")
                if single_begin_play:
                    if inputs[0].get("pin_id") and inputs[0]["pin_id"] != links[0]:
                        raise ValueError("Execution pins mismatch")
                    if inputs[0].get("connected_pins") is not None and inputs[0]["connected_pins"] != [
                        then[0]["pin_id"]
                    ]:
                        raise ValueError("Execution pins mismatch")
                actual = target

    if len(seen) != len(infos):
        raise ValueError("Unreachable nodes")
    return mapping


def read_graph(session: Any, blueprint: dict[str, Any]) -> tuple[Any, Any, Any]:
    """Read EventGraph nodes, metadata, and raw DSL for *blueprint*."""
    graph = session.invoke("BlueprintTools", "get_graph", blueprint=blueprint, graph_name="EventGraph")
    refs = session.invoke("BlueprintTools", "find_nodes", graph=graph, title="")
    infos = session.invoke("BlueprintTools", "get_node_infos", nodes=refs)
    dsl = session.invoke("BlueprintTools", "read_graph_dsl", graph=graph)
    return graph, infos, dsl


def verify_components(
    session: Any,
    blueprint: dict[str, Any],
    expected_components: list[dict[str, Any]],
) -> dict[str, Any]:
    """Verify Blueprint CDO components and configured properties."""
    if not expected_components:
        return {"verified": True, "components": []}
    cdo = session.invoke("BlueprintTools", "get_default_object", blueprint=blueprint)
    comps = session.invoke("ActorTools", "get_components", actor=cdo)
    comp_refs = {c.get("refPath", ""): c for c in comps}
    verified_comps: list[dict[str, Any]] = []

    for wanted in expected_components:
        name = wanted["name"]
        matching = [r for r in comp_refs if f"{name}_GEN_VARIABLE" in r or r.endswith(f":{name}")]
        if not matching:
            raise ValueError(f"Component not found on CDO: {name}")
        comp_ref = comp_refs[matching[0]]
        comp_entry: dict[str, Any] = {"name": name, "ref": comp_ref, "properties": {}}
        if wanted.get("properties"):
            prop_names = list(wanted["properties"].keys())
            raw_props = session.invoke(
                "ObjectTools", "get_properties", instance=comp_ref, properties=prop_names
            )
            props_dict = json.loads(raw_props) if isinstance(raw_props, str) else (raw_props or {})
            for pk, pv in wanted["properties"].items():
                actual_val = props_dict.get(pk)
                if isinstance(pv, str) and isinstance(actual_val, dict) and "refPath" in actual_val:
                    if actual_val["refPath"] != pv:
                        raise ValueError(
                            f"Component {name} property {pk} mismatch: {actual_val['refPath']} != {pv}"
                        )
                elif actual_val != pv:
                    raise ValueError(f"Component {name} property {pk} mismatch: {actual_val} != {pv}")
                comp_entry["properties"][pk] = actual_val
        verified_comps.append(comp_entry)
    return {"verified": True, "components": verified_comps}


def verify_variables(
    session: Any,
    blueprint: dict[str, Any],
    expected_variables: list[dict[str, Any]],
) -> dict[str, Any]:
    """Verify Blueprint member variables and default values on the CDO."""
    if not expected_variables:
        return {"verified": True, "variables": []}
    var_names = session.invoke("BlueprintTools", "list_variables", blueprint=blueprint)
    cdo = None
    verified_vars: list[dict[str, Any]] = []

    for wanted in expected_variables:
        name = wanted["name"]
        if name not in var_names:
            raise ValueError(f"Variable not found on blueprint: {name}")
        var_entry: dict[str, Any] = {"name": name, "type": wanted["type"]}
        if "default" in wanted:
            if cdo is None:
                cdo = session.invoke("BlueprintTools", "get_default_object", blueprint=blueprint)
            raw_props = session.invoke("ObjectTools", "get_properties", instance=cdo, properties=[name])
            props_dict = json.loads(raw_props) if isinstance(raw_props, str) else (raw_props or {})
            actual_val = props_dict.get(name)
            if actual_val != wanted["default"]:
                raise ValueError(f"Variable {name} default mismatch: {actual_val} != {wanted['default']}")
            var_entry["default"] = actual_val
        verified_vars.append(var_entry)
    return {"verified": True, "variables": verified_vars}


def parse_compiler_diagnostics(error_text: str) -> dict[str, Any]:
    """Extract structured graph, node, pin, and error classification from compiler text."""
    text = str(error_text or "").strip()
    low = text.lower()
    kind = "UNKNOWN"
    if "undefined variable" in low:
        kind = "UNDEFINED_VARIABLE"
    elif "not found in graph" in low or "param" in low:
        kind = "MISSING_PARAMETER"
    elif "does not exist" in low or "unknown node" in low or "missing" in low:
        kind = "UNKNOWN_NODE_OR_PIN"
    elif "mismatch" in low or "incompatible" in low or ("pin" in low and "type" in low):
        kind = "PIN_TYPE_MISMATCH"
    elif "cycle" in low or "loop" in low:
        kind = "GRAPH_CYCLE"
    elif "compile" in low or "compiler" in low or "error" in low:
        kind = "COMPILER_ERROR"

    graph_match = re.search(r"graph\s+['\"]?([A-Za-z0-9_]+)['\"]?", text, re.I)
    node_match = re.search(r"([A-Za-z][A-Za-z0-9_]*\|[A-Za-z0-9_|().]+)", text)
    pin_match = re.search(r"pin\s+['\":]?([A-Za-z0-9_ ]+)['\"]?", text, re.I)
    return {
        "error_kind": kind,
        "affected_graph": graph_match[1] if graph_match else None,
        "affected_node": node_match[1] if node_match else None,
        "affected_pin": pin_match[1].strip() if pin_match else None,
        "message": text[:400],
    }


def verify_functions(
    session: Any,
    blueprint: dict[str, Any],
    expected_functions: list[dict[str, Any]],
) -> dict[str, Any]:
    """Verify declared custom Blueprint function graphs, parameters, and parsed AST structure."""
    if not expected_functions:
        return {"verified": True, "functions": []}
    listed = session.invoke("BlueprintTools", "list_functions", blueprint=blueprint)
    listed_names = {
        str(item.get("name", item)) if isinstance(item, dict) else str(item)
        for item in (listed if isinstance(listed, list) else [])
    }
    parser = BlueprintParser()
    verified_fns: list[dict[str, Any]] = []
    for wanted in expected_functions:
        fn_name = wanted["name"]
        if listed_names and fn_name not in listed_names:
            raise ValueError(f"Function not found on blueprint: {fn_name}")
        graph = session.invoke("BlueprintTools", "get_graph", blueprint=blueprint, graph_name=fn_name)
        dsl = session.invoke("BlueprintTools", "read_graph_dsl", graph=graph)
        ast = parser.parse(dsl or "")
        matching_fn = [f for f in ast.functions if f.get("name") == fn_name]
        if not matching_fn:
            raise ValueError(f"Function graph {fn_name} missing parsed DSL definition")
        expected_inputs = [p["name"] for p in wanted.get("inputs", [])]
        actual_inputs = matching_fn[0].get("parameters", [])
        if expected_inputs and actual_inputs != expected_inputs:
            raise ValueError(f"Function {fn_name} parameter mismatch: {actual_inputs} != {expected_inputs}")
        verified_fns.append(
            {
                "name": fn_name,
                "parameters": actual_inputs,
                "statement_count": matching_fn[0].get("statement_count", 0),
                "calls": matching_fn[0].get("calls", []),
            }
        )
    return {"verified": True, "functions": verified_fns}


def verify_dispatchers(
    session: Any,
    blueprint: dict[str, Any],
    expected_dispatchers: list[dict[str, Any]],
) -> dict[str, Any]:
    """Verify declared Event Dispatchers on *blueprint*."""
    if not expected_dispatchers:
        return {"verified": True, "dispatchers": []}
    raw = session.invoke("BlueprintTools", "list_event_dispatchers", blueprint=blueprint)
    found_names = {
        (item.get("refPath", "").rsplit(":", 1)[-1] if isinstance(item, dict) else str(item))
        for item in (raw if isinstance(raw, list) else [])
    }
    verified: list[str] = []
    for disp in expected_dispatchers:
        if disp["name"] not in found_names:
            raise ValueError(f"Event dispatcher missing on blueprint: {disp['name']}")
        verified.append(disp["name"])
    return {"verified": True, "dispatchers": verified}


def summarize_blueprint(session: Any, blueprint: dict[str, Any]) -> dict[str, Any]:
    """Produce a token-efficient structural and AST summary for a single Blueprint."""
    parent = session.invoke("BlueprintTools", "get_parent", blueprint=blueprint)
    variables = session.invoke("BlueprintTools", "list_variables", blueprint=blueprint)
    functions = session.invoke("BlueprintTools", "list_functions", blueprint=blueprint)
    events = session.invoke("BlueprintTools", "list_events", blueprint=blueprint)
    graphs = session.invoke("BlueprintTools", "list_graphs", blueprint=blueprint)

    graph_summaries: dict[str, Any] = {}
    for g in graphs if isinstance(graphs, list) else []:
        ref_path = g.get("refPath", "") if isinstance(g, dict) else str(g)
        g_name = ref_path.rsplit(":", 1)[-1].rsplit(".", 1)[-1] or ref_path
        try:
            dsl = session.invoke("BlueprintTools", "read_graph_dsl", graph=g)
            graph_summaries[g_name] = summarize_dsl(dsl or "")
        except (MCPError, OSError, ValueError) as exc:
            graph_summaries[g_name] = {"error": str(exc)}

    parent_path = parent.get("refPath") if isinstance(parent, dict) else str(parent)
    components: list[str] = []
    if not str(parent_path).endswith(
        ("ActorComponent", "SceneComponent", "UserWidget", "BlueprintFunctionLibrary")
    ):
        try:
            cdo = session.invoke("BlueprintTools", "get_default_object", blueprint=blueprint)
            raw_comps = session.invoke("ActorTools", "get_components", actor=cdo)
            components = [
                c.get("refPath", "").rsplit(".", 1)[-1] if isinstance(c, dict) else str(c)
                for c in (raw_comps if isinstance(raw_comps, list) else [])
            ]
        except (MCPError, OSError, ValueError):
            pass

    return {
        "blueprint": blueprint,
        "parent_class": parent_path,
        "components": components,
        "variables": variables if isinstance(variables, list) else [],
        "functions": [
            f.get("name") if isinstance(f, dict) else str(f)
            for f in (functions if isinstance(functions, list) else [])
        ],
        "events": [
            e.get("name") if isinstance(e, dict) else str(e)
            for e in (events if isinstance(events, list) else [])
        ],
        "graphs": graph_summaries,
    }


def compile_and_verify(
    session: Any,
    blueprint: dict[str, Any],
    spec: dict[str, Any],
    *,
    allowed_roots: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Compile *blueprint* with warnings as errors and verify live graphs, components, variables, and functions."""
    result: dict[str, Any] = {
        "compilation_attempted": True,
        "compilation_result": "UNKNOWN",
        "compiler_warnings": None,
        "compiler_errors": None,
        "compiler_diagnostics": None,
        "readback_verification": False,
    }
    try:
        response = session.invoke(
            "BlueprintTools", "compile_blueprint", blueprint=blueprint, warnings_as_errors=True
        )
        result["native_response"] = response
        if spec.get("version") == 2 or allowed_roots is not None:
            validated = validate_blueprint_spec(spec, allowed_roots=allowed_roots)
            parser = BlueprintParser()
            graph_reads: dict[str, Any] = {}
            for g in validated.get("graphs", []):
                graph_ref = session.invoke(
                    "BlueprintTools", "get_graph", blueprint=blueprint, graph_name=g["name"]
                )
                dsl = session.invoke("BlueprintTools", "read_graph_dsl", graph=graph_ref)
                ast = parser.parse(dsl or "")
                if g.get("dsl") is not None:
                    expected_ast = parser.parse(g["dsl"])
                    expected_events = [e["name"] for e in expected_ast.events]
                    actual_events = {e["name"] for e in ast.events}
                    missing_events = [ev for ev in expected_events if ev not in actual_events]
                    if missing_events:
                        raise ValueError(f"Graph {g['name']} missing compiled events: {missing_events}")
                else:
                    _, infos, _ = read_graph(session, blueprint)
                    compare_graph(
                        {
                            "name": "BP_TmpCompare",
                            "parent_class": "/Script/Engine.Actor",
                            "asset_path": "/Game/AntigravityBridgeTests/Blueprints/BP_TmpCompare",
                            "variables": [],
                            "graphs": [
                                {
                                    "name": "EventGraph",
                                    "nodes": g["nodes"],
                                    "connections": g["connections"],
                                }
                            ],
                        },
                        infos,
                    )
                graph_reads[g["name"]] = ast.to_dict()
            result["graph_asts"] = graph_reads
            result["readback_verification"] = True
            result["generated_class"] = session.invoke("ObjectTools", "get_class", instance=blueprint)
            if validated.get("variables"):
                result["variables"] = verify_variables(session, blueprint, validated["variables"])
            if validated.get("components"):
                result["components"] = verify_components(session, blueprint, validated["components"])
            if validated.get("functions"):
                result["functions"] = verify_functions(session, blueprint, validated["functions"])
            if validated.get("dispatchers"):
                result["dispatchers"] = verify_dispatchers(session, blueprint, validated["dispatchers"])
            result["compilation_result"] = "COMPILED"
            return result

        _, infos, dsl = read_graph(session, blueprint)
        result["node_mapping"] = compare_graph(spec, infos)
        result["readback_verification"] = True
        result["readback_dsl"] = dsl
        result["generated_class"] = session.invoke("ObjectTools", "get_class", instance=blueprint)
        if spec.get("variables"):
            result["variables"] = verify_variables(session, blueprint, spec["variables"])
        if spec.get("components"):
            result["components"] = verify_components(session, blueprint, spec["components"])
        result["compilation_result"] = "COMPILED"
    except (MCPError, OSError, ValueError, RuntimeError, ConnectionError) as exc:
        result["compilation_result"] = "FAILED"
        result["compiler_errors"] = [str(exc)]
        result["compiler_diagnostics"] = parse_compiler_diagnostics(str(exc))
    return result
