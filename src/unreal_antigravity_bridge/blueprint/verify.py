"""Semantic graph, component, variable, and compilation verification for Blueprints."""

from __future__ import annotations

import json
from typing import Any

from unreal_antigravity_bridge.blueprint.spec import ordered_chains, validate_spec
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


def compile_and_verify(
    session: Any,
    blueprint: dict[str, Any],
    spec: dict[str, Any],
) -> dict[str, Any]:
    """Compile *blueprint* with warnings as errors and verify live graph/components/variables."""
    result: dict[str, Any] = {
        "compilation_attempted": True,
        "compilation_result": "UNKNOWN",
        "compiler_warnings": None,
        "compiler_errors": None,
        "readback_verification": False,
    }
    try:
        response = session.invoke(
            "BlueprintTools", "compile_blueprint", blueprint=blueprint, warnings_as_errors=True
        )
        result["native_response"] = response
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
    return result
