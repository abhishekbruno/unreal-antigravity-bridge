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
    "AutoSaveManager",
    "BASE",
    "CreationTransaction",
    "ENTITY_CREATION_TOOLS",
    "EditorStateGuard",
    "ErrorCategory",
    "ErrorRecoveryManager",
    "GRAPH_CONSTRUCTION_TOOLS",
    "GameplayAutomationEngine",
    "GameplayError",
    "GameplayJournal",
    "LevelTransaction",
    "MESH",
    "PIEState",
    "TEMPLATE",
    "XFORM",
    "assert_transform",
    "build_gameplay_benchmark_spec",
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
    "validate_gameplay_spec",
    "verify_cube",
]
