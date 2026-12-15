"""Deterministic Epic Graph DSL generator from validated Blueprint specifications."""

from __future__ import annotations

from typing import Any

from unreal_antigravity_bridge.blueprint.parser import parse_sexpr, tokenize_dsl
from unreal_antigravity_bridge.blueprint.spec import ordered_chains, validate_blueprint_spec, validate_spec


def quote(value: str) -> str:
    """Quote a string literal using Epic Graph DSL escape rules."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def generate_dsl(spec: dict[str, Any]) -> str:
    """Validate *spec* and emit deterministic Epic Blueprint Graph DSL."""
    validated = validate_spec(spec)
    chains = ordered_chains(validated)

    if (
        len(chains) == 1
        and chains[0][0]["type"] == "AddEvent|EventBeginPlay"
        and all(n["type"] == "Development|PrintString" for n in chains[0][1:])
    ):
        calls = [
            "  (Development|PrintString :InString " + quote(n["defaults"]["InString"]) + ")"
            for n in chains[0][1:]
        ]
        code = "(event EventBeginPlay ()\n" + "\n".join(calls) + "\n)\n"
        if len(code.encode("utf8")) > 262144:
            raise ValueError("DSL size exceeds bound")
        trees = parse_sexpr(tokenize_dsl(code, strict=True), strict=True)
        if len(trees) != 1 or trees[0][:3] != ["event", "EventBeginPlay", []]:
            raise ValueError("Generated AST mismatch")
        expected = [n["defaults"]["InString"] for n in chains[0][1:]]
        if [c[2] for c in trees[0][3:]] != expected:
            raise ValueError("String round-trip mismatch")
        return code

    event_blocks: list[str] = []
    for chain in chains:
        event_name = chain[0]["type"].removeprefix("AddEvent|")
        calls = []
        for node in chain[1:]:
            ntype = node["type"]
            if ntype == "Development|PrintString":
                calls.append(
                    "  (Development|PrintString :InString " + quote(node["defaults"]["InString"]) + ")"
                )
            elif ntype == "Actor|K2_DestroyActor":
                calls.append("  (Actor|K2_DestroyActor)")
            elif ntype == "Actor|K2_AddActorLocalRotation":
                calls.append("  (Actor|K2_AddActorLocalRotation)")
            elif ntype == "Transformation|AddActorLocalRotation":
                rotation = node["defaults"].get("DeltaRotation", "0, 0, 0")
                calls.append(
                    "  (Transformation|AddActorLocalRotation :DeltaRotation " + quote(rotation) + ")"
                )
            elif ntype == "Actor|SetActorHiddenInGame":
                val = "true" if node["defaults"].get("bNewHidden", True) else "false"
                calls.append(f"  (Actor|SetActorHiddenInGame :bNewHidden {val})")
            elif ntype == "Actor|SetActorEnableCollision":
                val = "true" if node["defaults"].get("bNewActorEnableCollision", True) else "false"
                calls.append(f"  (Actor|SetActorEnableCollision :bNewActorEnableCollision {val})")
            else:
                calls.append(f"  ({ntype})")
        body = "\n".join(calls)
        event_blocks.append(f"(event {event_name} ()\n{body}\n)" if body else f"(event {event_name} ()\n)")

    code = "\n".join(event_blocks) + "\n"
    if len(code.encode("utf8")) > 262144:
        raise ValueError("DSL size exceeds bound")
    trees = parse_sexpr(tokenize_dsl(code, strict=True), strict=True)
    if len(trees) != len(chains):
        raise ValueError("Generated AST mismatch")
    return code


def generate_program_dsl(
    spec: dict[str, Any],
    *,
    allowed_roots: tuple[str, ...] | None = None,
) -> dict[str, str]:
    """Validate v1/v2 Blueprint *spec* and emit deterministic DSL per graph name."""
    if spec.get("version") != 2 and allowed_roots is None:
        return {"EventGraph": generate_dsl(spec)}

    validated = validate_blueprint_spec(spec, allowed_roots=allowed_roots)
    graphs_out: dict[str, str] = {}

    for fn in validated.get("functions", []):
        code = fn["dsl"].rstrip() + "\n"
        if len(code.encode("utf8")) > 262144:
            raise ValueError(f"Function DSL size exceeds bound: {fn['name']}")
        parse_sexpr(tokenize_dsl(code, strict=True), strict=True)
        graphs_out[fn["name"]] = code

    for graph in validated.get("graphs", []):
        if graph.get("dsl") is not None:
            code = graph["dsl"].rstrip() + "\n"
        else:
            linear = {
                "name": "BP_TmpLinear",
                "parent_class": "/Script/Engine.Actor",
                "asset_path": "/Game/AntigravityBridgeTests/Blueprints/BP_TmpLinear",
                "variables": [],
                "graphs": [
                    {
                        "name": "EventGraph",
                        "nodes": graph["nodes"],
                        "connections": graph["connections"],
                    }
                ],
            }
            code = generate_dsl(linear)
        if len(code.encode("utf8")) > 262144:
            raise ValueError(f"Graph DSL size exceeds bound: {graph['name']}")
        parse_sexpr(tokenize_dsl(code, strict=True), strict=True)
        graphs_out[graph["name"]] = code

    return graphs_out
