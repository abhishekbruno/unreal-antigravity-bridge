"""Read-only Unreal Engine project inspection, dependency graph, SQLite FTS5 index, and digest."""

from __future__ import annotations

from unreal_antigravity_bridge.intelligence.dependencies import AssetDependencyGraph
from unreal_antigravity_bridge.intelligence.digest import ProjectDigestGenerator
from unreal_antigravity_bridge.intelligence.index import (
    CURRENT_SCHEMA_VERSION,
    ProjectIndexDB,
    build_project_index,
    hash_id,
    normalize_package_path,
    resolve_local_asset_mtime,
)
from unreal_antigravity_bridge.intelligence.inspector import (
    inspect_assets,
    inspect_blueprints,
    inspect_project_metadata,
    inspect_scene,
    inspect_toolsets,
    run_inspection,
)
from unreal_antigravity_bridge.intelligence.query import (
    ProjectIndexQuery,
    format_search_markdown,
)

__all__ = [
    "AssetDependencyGraph",
    "CURRENT_SCHEMA_VERSION",
    "ProjectDigestGenerator",
    "ProjectIndexDB",
    "ProjectIndexQuery",
    "build_project_index",
    "format_search_markdown",
    "hash_id",
    "inspect_assets",
    "inspect_blueprints",
    "inspect_project_metadata",
    "inspect_scene",
    "inspect_toolsets",
    "normalize_package_path",
    "resolve_local_asset_mtime",
    "run_inspection",
]
