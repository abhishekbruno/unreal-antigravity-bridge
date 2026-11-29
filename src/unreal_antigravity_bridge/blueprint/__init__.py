"""Unreal Engine Blueprint AST parser, bounded declarative specs, DSL codegen, and guarded mutation."""

from __future__ import annotations

from unreal_antigravity_bridge.blueprint.codegen import generate_dsl, quote
from unreal_antigravity_bridge.blueprint.mutation import AssetLock, Journal, identity, run
from unreal_antigravity_bridge.blueprint.parser import (
    BlueprintAST,
    BlueprintParser,
    format_ast_markdown,
    parse_sexpr,
    summarize_dsl,
    tokenize_dsl,
)
from unreal_antigravity_bridge.blueprint.spec import (
    ALLOWED_ROOTS,
    EVENT_TYPES,
    PINS,
    ROOT,
    VALID_VAR_TYPES,
    SpecError,
    collectible_cube_spec,
    example_spec,
    game_manager_spec,
    ordered_chains,
    ordered_nodes,
    test_cube_spec,
    validate_spec,
)
from unreal_antigravity_bridge.blueprint.verify import (
    compare_graph,
    compile_and_verify,
    read_graph,
    verify_components,
    verify_variables,
)

__all__ = [
    "ALLOWED_ROOTS",
    "AssetLock",
    "BlueprintAST",
    "BlueprintParser",
    "EVENT_TYPES",
    "Journal",
    "PINS",
    "ROOT",
    "SpecError",
    "VALID_VAR_TYPES",
    "collectible_cube_spec",
    "compare_graph",
    "compile_and_verify",
    "example_spec",
    "format_ast_markdown",
    "game_manager_spec",
    "generate_dsl",
    "identity",
    "ordered_chains",
    "ordered_nodes",
    "parse_sexpr",
    "quote",
    "read_graph",
    "run",
    "summarize_dsl",
    "test_cube_spec",
    "tokenize_dsl",
    "validate_spec",
    "verify_components",
    "verify_variables",
]
