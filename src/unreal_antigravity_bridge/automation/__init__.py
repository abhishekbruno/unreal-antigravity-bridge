"""Editor state guards, transactional auto-save, level transactions, playtesting, and gameplay automation."""

from __future__ import annotations

from unreal_antigravity_bridge.automation.auto_save import (
    ENTITY_CREATION_TOOLS,
    GRAPH_CONSTRUCTION_TOOLS,
    AutoSaveManager,
    CreationTransaction,
    extract_package_path,
    get_entity_type_for_tool,
    is_entity_creation_tool,
    is_graph_construction_tool,
)
from unreal_antigravity_bridge.automation.game_spec import (
    ALLOWED_UMG_WIDGET_CLASSES,
    GAME_STATES,
    REQUIRED_CONTROL_ACTIONS,
    REQUIRED_HUD_BINDINGS,
    GameSpecError,
    build_arena_geometry_plan,
    build_game_blueprint_specs,
    build_ui_review_proposal,
    sentinel_game_spec,
    validate_game_dependencies,
    validate_game_spec,
)
from unreal_antigravity_bridge.automation.gameplay import (
    ErrorCategory,
    ErrorRecoveryManager,
    GameplayAutomationEngine,
    GameplayError,
    GameplayJournal,
    build_gameplay_benchmark_spec,
    validate_gameplay_spec,
)
from unreal_antigravity_bridge.automation.level_transaction import LevelTransaction
from unreal_antigravity_bridge.automation.live_test import (
    BASE,
    MESH,
    TEMPLATE,
    XFORM,
    assert_transform,
    choose_level,
    execute,
    verify_cube,
)
from unreal_antigravity_bridge.automation.playtest import (
    PIEState,
    find_project_log,
    inspect_log_telemetry,
    query_pie_status,
    run_playtest,
)
from unreal_antigravity_bridge.automation.state_guard import EditorStateGuard

__all__ = [
    "ALLOWED_UMG_WIDGET_CLASSES",
    "AutoSaveManager",
    "BASE",
    "CreationTransaction",
    "ENTITY_CREATION_TOOLS",
    "EditorStateGuard",
    "ErrorCategory",
    "ErrorRecoveryManager",
    "GAME_STATES",
    "GRAPH_CONSTRUCTION_TOOLS",
    "GameSpecError",
    "GameplayAutomationEngine",
    "GameplayError",
    "GameplayJournal",
    "LevelTransaction",
    "MESH",
    "PIEState",
    "REQUIRED_CONTROL_ACTIONS",
    "REQUIRED_HUD_BINDINGS",
    "TEMPLATE",
    "XFORM",
    "assert_transform",
    "build_arena_geometry_plan",
    "build_game_blueprint_specs",
    "build_gameplay_benchmark_spec",
    "build_ui_review_proposal",
    "choose_level",
    "execute",
    "extract_package_path",
    "find_project_log",
    "get_entity_type_for_tool",
    "inspect_log_telemetry",
    "is_entity_creation_tool",
    "is_graph_construction_tool",
    "query_pie_status",
    "run_playtest",
    "sentinel_game_spec",
    "validate_game_dependencies",
    "validate_game_spec",
    "validate_gameplay_spec",
    "verify_cube",
]
