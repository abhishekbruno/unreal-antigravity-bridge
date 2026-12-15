"""Persistent SQLite + FTS5 project indexing engine for token-efficient Unreal lookups."""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import logging
import sqlite3
from contextlib import suppress
from pathlib import Path
from typing import Any

from unreal_antigravity_bridge.blueprint.parser import summarize_dsl
from unreal_antigravity_bridge.errors import MCPError
from unreal_antigravity_bridge.mcp.session import UnrealSession

logger = logging.getLogger("unreal_antigravity_bridge.index")

CURRENT_SCHEMA_VERSION = 1


def hash_id(identifier: str) -> str:
    """Return a deterministic 16-hex-character SHA-256 ID for *identifier*."""
    return hashlib.sha256(identifier.strip().encode("utf-8")).hexdigest()[:16]


def normalize_package_path(path: str) -> str:
    """Normalize Unreal package paths to forward slashes without asset extensions."""
    norm = path.strip().replace("\\", "/")
    if norm.endswith((".uasset", ".umap")):
        norm = norm.rsplit(".", 1)[0]
    return norm


class ProjectIndexDB:
    """SQLite + FTS5 persistent cache of assets, Blueprints, actors, and dependencies."""

    def __init__(self, db_path: str | Path = "data/project_index.sqlite") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self.conn:
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT,
                    updated_at TEXT
                );
                """
            )
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS assets (
                    id TEXT PRIMARY KEY,
                    path TEXT UNIQUE,
                    name TEXT,
                    class TEXT,
                    package_folder TEXT,
                    is_blueprint INTEGER DEFAULT 0,
                    parent_class TEXT,
                    native_parent TEXT,
                    item_type TEXT,
                    metadata_json TEXT,
                    mtime REAL DEFAULT 0,
                    status TEXT DEFAULT 'active',
                    updated_at TEXT
                );
                """
            )
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_assets_name ON assets(name);")
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_assets_class ON assets(class);")
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_assets_folder ON assets(package_folder);")
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS blueprints (
                    asset_path TEXT PRIMARY KEY,
                    name TEXT,
                    parent_class TEXT,
                    native_parent TEXT,
                    item_type TEXT,
                    graph_count INTEGER DEFAULT 0,
                    variable_count INTEGER DEFAULT 0,
                    function_count INTEGER DEFAULT 0,
                    graphs_json TEXT,
                    variables_json TEXT,
                    functions_json TEXT,
                    dsl_summary TEXT,
                    updated_at TEXT,
                    FOREIGN KEY (asset_path) REFERENCES assets(path) ON DELETE CASCADE
                );
                """
            )
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS actors (
                    id TEXT PRIMARY KEY,
                    level_path TEXT,
                    ref_path TEXT UNIQUE,
                    label TEXT,
                    class TEXT,
                    location_x REAL,
                    location_y REAL,
                    location_z REAL,
                    rotation_p REAL,
                    rotation_y REAL,
                    rotation_r REAL,
                    scale_x REAL,
                    scale_y REAL,
                    scale_z REAL,
                    component_count INTEGER DEFAULT 0,
                    components_json TEXT,
                    tags_json TEXT,
                    updated_at TEXT
                );
                """
            )
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_actors_level ON actors(level_path);")
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_actors_label ON actors(label);")
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_actors_class ON actors(class);")
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS dependencies (
                    source_path TEXT,
                    target_path TEXT,
                    relation_type TEXT,
                    updated_at TEXT,
                    PRIMARY KEY (source_path, target_path, relation_type)
                );
                """
            )
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_dep_source ON dependencies(source_path);")
            self.conn.execute("CREATE INDEX IF NOT EXISTS idx_dep_target ON dependencies(target_path);")
            self.conn.execute(
                """
                CREATE VIRTUAL TABLE IF NOT EXISTS fts_index USING fts5(
                    entity_type,
                    entity_id,
                    name,
                    path,
                    class_name,
                    content,
                    tokenize='porter unicode61'
                );
                """
            )
            now = datetime.datetime.now(datetime.timezone.utc).isoformat()
            self.conn.execute(
                """
                INSERT OR REPLACE INTO meta (key, value, updated_at)
                VALUES ('schema_version', ?, ?);
                """,
                (str(CURRENT_SCHEMA_VERSION), now),
            )

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        if self.conn:
            self.conn.close()

    def set_meta(self, key: str, value: Any) -> None:
        """Persist a metadata key-value entry."""
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        val_str = json.dumps(value) if not isinstance(value, str) else value
        with self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO meta (key, value, updated_at) VALUES (?, ?, ?);",
                (key, val_str, now),
            )

    def get_meta(self, key: str) -> str | None:
        """Retrieve a metadata value by *key*."""
        cur = self.conn.execute("SELECT value FROM meta WHERE key = ?;", (key,))
        row = cur.fetchone()
        return row[0] if row else None

    def upsert_asset(
        self,
        path: str,
        name: str,
        class_name: str,
        package_folder: str,
        is_blueprint: bool = False,
        parent_class: str = "",
        native_parent: str = "",
        item_type: str = "",
        metadata: dict[str, Any] | None = None,
        mtime: float = 0.0,
        status: str = "active",
    ) -> str:
        """Insert or update an asset row and its FTS5 document."""
        aid = hash_id(path)
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        meta_json = json.dumps(metadata or {})
        with self.conn:
            self.conn.execute(
                """
                INSERT OR REPLACE INTO assets (
                    id, path, name, class, package_folder, is_blueprint,
                    parent_class, native_parent, item_type, metadata_json,
                    mtime, status, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    aid,
                    path,
                    name,
                    class_name,
                    package_folder,
                    1 if is_blueprint else 0,
                    parent_class,
                    native_parent,
                    item_type,
                    meta_json,
                    mtime,
                    status,
                    now,
                ),
            )
            content_pieces = [name, path, class_name, parent_class, native_parent, item_type, meta_json]
            content_str = " ".join(p for p in content_pieces if p)
            self.conn.execute("DELETE FROM fts_index WHERE entity_id = ?;", (aid,))
            self.conn.execute(
                """
                INSERT INTO fts_index (entity_type, entity_id, name, path, class_name, content)
                VALUES ('asset', ?, ?, ?, ?, ?);
                """,
                (aid, name, path, class_name, content_str),
            )
        return aid

    def upsert_blueprint(
        self,
        asset_path: str,
        name: str,
        parent_class: str = "",
        native_parent: str = "",
        item_type: str = "",
        graphs: list[Any] | None = None,
        variables: list[Any] | None = None,
        functions: list[Any] | None = None,
        dsl_summary: str = "",
    ) -> None:
        """Insert or update Blueprint structure metadata and FTS5 tokens."""
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        graphs = graphs or []
        variables = variables or []
        functions = functions or []
        bid = f"bp:{hash_id(asset_path)}"
        with self.conn:
            self.conn.execute(
                """
                INSERT OR REPLACE INTO blueprints (
                    asset_path, name, parent_class, native_parent, item_type,
                    graph_count, variable_count, function_count,
                    graphs_json, variables_json, functions_json, dsl_summary, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    asset_path,
                    name,
                    parent_class,
                    native_parent,
                    item_type,
                    len(graphs),
                    len(variables),
                    len(functions),
                    json.dumps(graphs),
                    json.dumps(variables),
                    json.dumps(functions),
                    dsl_summary,
                    now,
                ),
            )
            content_tokens = [name, asset_path, parent_class, native_parent, item_type, dsl_summary]
            content_tokens.extend(str(g) for g in graphs)
            content_tokens.extend(str(v) for v in variables)
            content_tokens.extend(f.get("name", "") if isinstance(f, dict) else str(f) for f in functions)
            self.conn.execute("DELETE FROM fts_index WHERE entity_id = ?;", (bid,))
            self.conn.execute(
                """
                INSERT INTO fts_index (entity_type, entity_id, name, path, class_name, content)
                VALUES ('blueprint', ?, ?, ?, 'Blueprint', ?);
                """,
                (bid, name, asset_path, " ".join(content_tokens)),
            )

    def upsert_actor(
        self,
        level_path: str,
        ref_path: str,
        label: str,
        class_name: str,
        transform: dict[str, Any] | None = None,
        components: list[Any] | None = None,
        tags: list[Any] | None = None,
    ) -> str:
        """Insert or update a level actor row and its FTS5 document."""
        aid = hash_id(ref_path)
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        loc = (transform or {}).get("location", {})
        rot = (transform or {}).get("rotation", {})
        scl = (transform or {}).get("scale", {})
        comps = components or []
        tags = tags or []

        with self.conn:
            self.conn.execute(
                """
                INSERT OR REPLACE INTO actors (
                    id, level_path, ref_path, label, class,
                    location_x, location_y, location_z,
                    rotation_p, rotation_y, rotation_r,
                    scale_x, scale_y, scale_z,
                    component_count, components_json, tags_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    aid,
                    level_path,
                    ref_path,
                    label,
                    class_name,
                    loc.get("x", 0.0),
                    loc.get("y", 0.0),
                    loc.get("z", 0.0),
                    rot.get("pitch", 0.0),
                    rot.get("yaw", 0.0),
                    rot.get("roll", 0.0),
                    scl.get("x", 1.0),
                    scl.get("y", 1.0),
                    scl.get("z", 1.0),
                    len(comps),
                    json.dumps(comps),
                    json.dumps(tags),
                    now,
                ),
            )
            content_str = f"{label} {class_name} {ref_path} {' '.join(str(t) for t in tags)}"
            self.conn.execute("DELETE FROM fts_index WHERE entity_id = ?;", (aid,))
            self.conn.execute(
                """
                INSERT INTO fts_index (entity_type, entity_id, name, path, class_name, content)
                VALUES ('actor', ?, ?, ?, ?, ?);
                """,
                (aid, label, ref_path, class_name, content_str),
            )
        return aid

    def upsert_dependency(
        self,
        source_path: str,
        target_path: str,
        relation_type: str = "dependency",
    ) -> None:
        """Record an asset dependency edge."""
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        with self.conn:
            self.conn.execute(
                """
                INSERT OR REPLACE INTO dependencies (source_path, target_path, relation_type, updated_at)
                VALUES (?, ?, ?, ?);
                """,
                (source_path, target_path, relation_type, now),
            )

    def mark_stale_unseen(self, seen_asset_paths: set[str]) -> None:
        """Mark previously active assets absent from *seen_asset_paths* as ``'stale'``."""
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        with self.conn:
            cur = self.conn.execute("SELECT path FROM assets WHERE status = 'active';")
            for row in cur.fetchall():
                if row[0] not in seen_asset_paths:
                    self.conn.execute(
                        "UPDATE assets SET status = 'stale', updated_at = ? WHERE path = ?;",
                        (now, row[0]),
                    )

    def get_stats(self) -> dict[str, Any]:
        """Return summary counts and database size metrics."""
        with self.conn:
            asset_count = self.conn.execute("SELECT count(*) FROM assets;").fetchone()[0]
            active_assets = self.conn.execute(
                "SELECT count(*) FROM assets WHERE status = 'active';"
            ).fetchone()[0]
            stale_assets = self.conn.execute(
                "SELECT count(*) FROM assets WHERE status = 'stale';"
            ).fetchone()[0]
            bp_count = self.conn.execute("SELECT count(*) FROM blueprints;").fetchone()[0]
            actor_count = self.conn.execute("SELECT count(*) FROM actors;").fetchone()[0]
            dep_count = self.conn.execute("SELECT count(*) FROM dependencies;").fetchone()[0]
            fts_count = self.conn.execute("SELECT count(*) FROM fts_index;").fetchone()[0]
            classes_cur = self.conn.execute(
                "SELECT class, count(*) as c FROM assets GROUP BY class ORDER BY c DESC LIMIT 5;"
            )
            top_classes = {r[0]: r[1] for r in classes_cur.fetchall()}

        return {
            "database_path": str(self.db_path),
            "database_size_bytes": self.db_path.stat().st_size if self.db_path.exists() else 0,
            "total_assets": asset_count,
            "active_assets": active_assets,
            "stale_assets": stale_assets,
            "blueprints_indexed": bp_count,
            "actors_indexed": actor_count,
            "dependencies_indexed": dep_count,
            "fts_records": fts_count,
            "top_classes": top_classes,
        }


def resolve_local_asset_mtime(project_dir: Path, package_path: str) -> float:
    """Return disk mtime for a ``/Game/...`` ``.uasset`` or ``.umap`` file, or ``0.0``."""
    if not package_path.startswith("/Game/"):
        return 0.0
    rel_part = package_path[len("/Game/") :]
    content_dir = project_dir / "Content"
    for suffix in (".uasset", ".umap"):
        candidate = content_dir / f"{rel_part}{suffix}"
        if candidate.is_file():
            return candidate.stat().st_mtime
    return 0.0


def build_project_index(
    session: UnrealSession,
    project_path: Path,
    engine_path: Path,
    db_path: str | Path = "data/project_index.sqlite",
    asset_limit: int = 150,
    actor_limit: int = 40,
    blueprint_limit: int = 30,
    incremental: bool = True,
    include_component_classes: bool = False,
) -> dict[str, Any]:
    """Read-only scan of an active Unreal project into SQLite + FTS5."""
    db = ProjectIndexDB(db_path=db_path)
    session.verify_identity(project_path, engine_path)
    current_level = str(session.invoke("SceneTools", "get_current_level"))

    db.set_meta("project_name", project_path.stem)
    db.set_meta("project_file", str(project_path))
    db.set_meta("engine_path", str(engine_path))
    db.set_meta("active_level", current_level)
    db.set_meta("last_scan_utc", datetime.datetime.now(datetime.timezone.utc).isoformat())

    project_dir = project_path.parent
    seen_paths: set[str] = set()
    new_or_updated = 0
    skipped_unchanged = 0

    raw_assets = session.invoke("AssetTools", "find_assets", folder_path="/Game", name="", recursive=True)
    if isinstance(raw_assets, list):
        for path in raw_assets[:asset_limit]:
            norm_path = normalize_package_path(path)
            seen_paths.add(norm_path)
            name = norm_path.split("/")[-1]
            folder = "/".join(norm_path.split("/")[:-1])

            disk_mtime = resolve_local_asset_mtime(project_dir, norm_path)
            if incremental and disk_mtime > 0:
                row = db.conn.execute(
                    "SELECT mtime, class FROM assets WHERE path = ?;", (norm_path,)
                ).fetchone()
                if row and row["mtime"] >= disk_mtime:
                    skipped_unchanged += 1
                    continue

            cls_name = "Unknown"
            with suppress(MCPError, OSError, ValueError):
                cls_name = str(session.invoke("AssetTools", "get_asset_class", asset_path=path))

            tags: dict[str, Any] = {}
            try:
                raw_tags = session.invoke("AssetTools", "get_asset_tags", asset_path=path)
                if isinstance(raw_tags, dict):
                    tags = raw_tags
            except (MCPError, OSError, ValueError):
                pass

            parent_cls = str(tags.get("ParentClass", ""))
            native_parent = str(tags.get("NativeParentClass", ""))
            item_type = str(tags.get("ItemTypeDisplayName", tags.get("ItemType", "")))
            is_bp = cls_name.endswith("_C") or "Blueprint" in cls_name or bool(parent_cls)

            db.upsert_asset(
                path=norm_path,
                name=name,
                class_name=cls_name,
                package_folder=folder,
                is_blueprint=is_bp,
                parent_class=parent_cls,
                native_parent=native_parent,
                item_type=item_type,
                metadata=tags,
                mtime=disk_mtime,
                status="active",
            )
            new_or_updated += 1

            try:
                deps = session.invoke("AssetTools", "get_dependencies", asset_path=path)
                if isinstance(deps, list):
                    for dep in deps:
                        db.upsert_dependency(norm_path, normalize_package_path(dep), "dependency")
            except (MCPError, OSError, ValueError):
                pass

            try:
                refs = session.invoke("AssetTools", "get_referencers", asset_path=path)
                if isinstance(refs, list):
                    for ref in refs:
                        db.upsert_dependency(normalize_package_path(ref), norm_path, "referencer")
            except (MCPError, OSError, ValueError):
                pass

    db.mark_stale_unseen(seen_paths)

    session.load_toolset("BlueprintTools")
    bps_to_inspect = db.conn.execute(
        "SELECT path, name, parent_class, native_parent, item_type FROM assets WHERE is_blueprint = 1 LIMIT ?;",
        (blueprint_limit,),
    ).fetchall()

    for bp in bps_to_inspect:
        bp_path = bp["path"]
        bp_name = bp["name"]
        ref = {"refPath": f"{bp_path}.{bp_name}"}

        graphs: list[str] = []
        try:
            g_list = session.invoke("BlueprintTools", "list_graphs", blueprint=ref)
            if isinstance(g_list, list):
                graphs = [
                    g.get("refPath", "").split(".")[-1] if isinstance(g, dict) else str(g) for g in g_list
                ]
        except (MCPError, OSError, ValueError):
            pass

        variables: list[Any] = []
        try:
            v_list = session.invoke("BlueprintTools", "list_variables", blueprint=ref)
            if isinstance(v_list, list):
                variables = v_list
        except (MCPError, OSError, ValueError):
            pass

        functions: list[Any] = []
        try:
            f_list = session.invoke("BlueprintTools", "list_functions", blueprint=ref)
            if isinstance(f_list, list):
                functions = f_list
        except (MCPError, OSError, ValueError):
            pass

        dsl_summary = ""
        event_graph_ref = f"{bp_path}.{bp_name}:EventGraph"
        try:
            dsl = session.invoke("BlueprintTools", "read_graph_dsl", graph={"refPath": event_graph_ref})
            if isinstance(dsl, str) and dsl.strip():
                dsl_summary = summarize_dsl(dsl).get("summary", "")
        except (MCPError, OSError, ValueError):
            pass

        db.upsert_blueprint(
            asset_path=bp_path,
            name=bp_name,
            parent_class=bp["parent_class"],
            native_parent=bp["native_parent"],
            item_type=bp["item_type"],
            graphs=graphs,
            variables=variables,
            functions=functions,
            dsl_summary=dsl_summary,
        )

    actor_refs = session.invoke("SceneTools", "find_actors", name="", tag="", collision_channels=[])
    if isinstance(actor_refs, list):
        for ref in actor_refs[:actor_limit]:
            ref_path = ref.get("refPath", "")
            label = ""
            with suppress(MCPError, OSError, ValueError):
                label = str(session.invoke("ActorTools", "get_label", actor=ref))

            cls_name = "Actor"
            try:
                cls_info = session.invoke("ObjectTools", "get_class", instance=ref)
                cls_name = (
                    cls_info.get("refPath", "").split(".")[-1]
                    if isinstance(cls_info, dict)
                    else str(cls_info)
                )
            except (MCPError, OSError, ValueError):
                pass

            transform: dict[str, Any] = {}
            try:
                raw_xform = session.invoke("ActorTools", "get_actor_transform", actor=ref)
                if isinstance(raw_xform, dict):
                    transform = raw_xform
            except (MCPError, OSError, ValueError):
                pass

            components: list[dict[str, str]] = []
            try:
                comps = session.invoke("ActorTools", "get_components", actor=ref)
                if isinstance(comps, list):
                    for c_ref in comps:
                        c_cls = "Component"
                        if include_component_classes:
                            try:
                                c_info = session.invoke("ObjectTools", "get_class", instance=c_ref)
                                c_cls = (
                                    c_info.get("refPath", "").split(".")[-1]
                                    if isinstance(c_info, dict)
                                    else str(c_info)
                                )
                            except (MCPError, OSError, ValueError):
                                pass
                        components.append({"refPath": c_ref.get("refPath", ""), "class": c_cls})
            except (MCPError, OSError, ValueError):
                pass

            tags_list: list[Any] = []
            try:
                raw_actor_tags = session.invoke("ActorTools", "get_tags", actor=ref)
                if isinstance(raw_actor_tags, list):
                    tags_list = raw_actor_tags
            except (MCPError, OSError, ValueError):
                pass

            db.upsert_actor(
                level_path=current_level,
                ref_path=ref_path,
                label=label,
                class_name=cls_name,
                transform=transform,
                components=components,
                tags=tags_list,
            )

    stats = db.get_stats()
    stats["new_or_updated"] = new_or_updated
    stats["skipped_unchanged"] = skipped_unchanged
    db.close()
    return stats


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for building or inspecting the SQLite + FTS5 project index."""
    parser = argparse.ArgumentParser(description="Persistent Unreal Project Index Engine (SQLite + FTS5)")
    parser.add_argument("--project", required=True, type=Path, help="Path to .uproject file")
    parser.add_argument("--engine", required=True, type=Path, help="Path to Unreal Engine directory")
    parser.add_argument("--endpoint", default="http://127.0.0.1:8000/mcp")
    parser.add_argument("--db", default="data/project_index.sqlite", help="SQLite database path")
    parser.add_argument("--asset-limit", type=int, default=150, help="Max assets to index")
    parser.add_argument("--actor-limit", type=int, default=100, help="Max actors to index")
    parser.add_argument("--blueprint-limit", type=int, default=30, help="Max blueprints to index")
    parser.add_argument(
        "--no-incremental",
        action="store_true",
        help="Force full re-index without skipping unchanged mtimes",
    )
    parser.add_argument("--stats", action="store_true", help="Print database statistics and exit")
    args = parser.parse_args(argv)

    db_path = Path(args.db)
    if args.stats:
        if not db_path.exists():
            print(f"Error: Database file does not exist at {db_path}")
            return 1
        db = ProjectIndexDB(str(db_path))
        print(json.dumps(db.get_stats(), indent=2))
        db.close()
        return 0

    session = UnrealSession(endpoint=args.endpoint)
    session.connect(full=False)

    print(f"Building project index into {db_path}...")
    stats = build_project_index(
        session=session,
        project_path=args.project.resolve(),
        engine_path=args.engine.resolve(),
        db_path=str(db_path),
        asset_limit=args.asset_limit,
        actor_limit=args.actor_limit,
        blueprint_limit=args.blueprint_limit,
        incremental=not args.no_incremental,
    )

    print("Index build complete!")
    print(json.dumps(stats, indent=2))
    return 0
