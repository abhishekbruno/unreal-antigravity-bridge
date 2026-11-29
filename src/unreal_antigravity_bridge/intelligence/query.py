"""Deterministic, token-efficient search and context retrieval over SQLite project index."""

from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path
from typing import Any


class ProjectIndexQuery:
    """Multi-tier deterministic search client over ``ProjectIndexDB``."""

    def __init__(self, db_path: str | Path = "data/project_index.sqlite") -> None:
        self.db_path = Path(db_path)
        if not self.db_path.exists():
            raise FileNotFoundError(
                f"Project index database not found at {self.db_path}. Run project_index.py first."
            )
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row

    def close(self) -> None:
        """Close the read-only SQLite connection."""
        if self.conn:
            self.conn.close()

    def get_by_path(self, path: str) -> dict[str, Any] | None:
        """Return exact-path asset details enriched with Blueprint and dependency data."""
        norm_path = path.strip().replace("\\", "/")
        row = self.conn.execute("SELECT * FROM assets WHERE path = ?;", (norm_path,)).fetchone()
        if not row:
            return None

        result = dict(row)
        result["metadata"] = json.loads(result.pop("metadata_json", "{}"))
        result = self._enrich_asset_record(result)
        return {
            "matched_path": norm_path,
            "asset_type": result.get("class", "Unknown"),
            "match_reason": "exact_path",
            "confidence": 1.0,
            "source": "sqlite_index",
            "freshness": result.get("status", "active"),
            "record": result,
        }

    def get_relationships(self, path: str) -> dict[str, list[str]]:
        """Return sorted direct dependencies and referencers for *path*."""
        norm_path = path.strip()
        deps = [
            r[0]
            for r in self.conn.execute(
                "SELECT DISTINCT target_path FROM dependencies WHERE source_path = ? AND relation_type = 'dependency';",
                (norm_path,),
            ).fetchall()
        ]
        refs = [
            r[0]
            for r in self.conn.execute(
                """
                SELECT DISTINCT source_path FROM dependencies
                WHERE target_path = ? AND (relation_type = 'referencer' OR relation_type = 'dependency');
                """,
                (norm_path,),
            ).fetchall()
        ]
        return {"dependencies": sorted(deps), "referencers": sorted(refs)}

    def _enrich_asset_record(self, record: dict[str, Any]) -> dict[str, Any]:
        norm_path = record.get("path", "")
        if record.get("is_blueprint"):
            bp_row = self.conn.execute(
                "SELECT * FROM blueprints WHERE asset_path = ?;", (norm_path,)
            ).fetchone()
            if bp_row:
                bp_dict = dict(bp_row)
                bp_dict["graphs"] = json.loads(bp_dict.pop("graphs_json", "[]"))
                bp_dict["variables"] = json.loads(bp_dict.pop("variables_json", "[]"))
                bp_dict["functions"] = json.loads(bp_dict.pop("functions_json", "[]"))
                record["blueprint_details"] = bp_dict

        record["relationships"] = self.get_relationships(norm_path)
        return record

    def search_by_name(self, name: str, limit: int = 10) -> list[dict[str, Any]]:
        """Search assets by exact or substring name."""
        query_name = name.strip()
        cur = self.conn.execute(
            """
            SELECT * FROM assets
            WHERE name = ? OR name LIKE ?
            ORDER BY (name = ?) DESC, name ASC
            LIMIT ?;
            """,
            (query_name, f"%{query_name}%", query_name, limit),
        )
        results: list[dict[str, Any]] = []
        for row in cur.fetchall():
            item = dict(row)
            item["metadata"] = json.loads(item.pop("metadata_json", "{}"))
            item = self._enrich_asset_record(item)
            is_exact = item["name"].lower() == query_name.lower()
            results.append(
                {
                    "matched_path": item["path"],
                    "asset_type": item.get("class", "Unknown"),
                    "match_reason": "exact_name" if is_exact else "name_substring",
                    "confidence": 0.95 if is_exact else 0.80,
                    "source": "sqlite_index",
                    "freshness": item.get("status", "active"),
                    "record": item,
                }
            )
        return results

    def search_by_class(self, class_name: str, limit: int = 20) -> list[dict[str, Any]]:
        """Search assets by class name."""
        query_cls = class_name.strip()
        cur = self.conn.execute(
            """
            SELECT * FROM assets
            WHERE class = ? OR class LIKE ?
            ORDER BY (class = ?) DESC, name ASC
            LIMIT ?;
            """,
            (query_cls, f"%{query_cls}%", query_cls, limit),
        )
        results: list[dict[str, Any]] = []
        for row in cur.fetchall():
            item = dict(row)
            item["metadata"] = json.loads(item.pop("metadata_json", "{}"))
            is_exact = item["class"].lower() == query_cls.lower()
            results.append(
                {
                    "matched_path": item["path"],
                    "asset_type": item.get("class", "Unknown"),
                    "match_reason": "exact_class" if is_exact else "class_substring",
                    "confidence": 0.90 if is_exact else 0.75,
                    "source": "sqlite_index",
                    "freshness": item.get("status", "active"),
                    "record": item,
                }
            )
        return results

    def _search_blueprints_field(
        self,
        column: str,
        term: str,
        reason_prefix: str,
        limit: int,
    ) -> list[dict[str, Any]]:
        target = term.strip()
        cur = self.conn.execute(
            f"""
            SELECT b.*, a.status FROM blueprints b
            JOIN assets a ON a.path = b.asset_path
            WHERE b.{column} LIKE ?
            LIMIT ?;
            """,
            (f"%{target}%", limit),
        )
        results: list[dict[str, Any]] = []
        for row in cur.fetchall():
            item = dict(row)
            item["variables"] = json.loads(item.pop("variables_json", "[]"))
            item["functions"] = json.loads(item.pop("functions_json", "[]"))
            item["graphs"] = json.loads(item.pop("graphs_json", "[]"))
            results.append(
                {
                    "matched_path": item["asset_path"],
                    "asset_type": "Blueprint",
                    "match_reason": f"{reason_prefix}: {target}",
                    "confidence": 0.90,
                    "source": "sqlite_index",
                    "freshness": item.get("status", "active"),
                    "record": item,
                }
            )
        return results

    def search_by_variable(self, var_name: str, limit: int = 10) -> list[dict[str, Any]]:
        """Search Blueprints containing a variable matching *var_name*."""
        return self._search_blueprints_field("variables_json", var_name, "blueprint_variable_match", limit)

    def search_by_function(self, func_name: str, limit: int = 10) -> list[dict[str, Any]]:
        """Search Blueprints containing a function matching *func_name*."""
        return self._search_blueprints_field("functions_json", func_name, "blueprint_function_match", limit)

    def search_actors(
        self,
        level_path: str | None = None,
        label: str | None = None,
        class_name: str | None = None,
        limit: int = 25,
    ) -> list[dict[str, Any]]:
        """Search indexed level actors by level, label, or class."""
        conditions: list[str] = []
        params: list[Any] = []
        if level_path:
            conditions.append("level_path = ?")
            params.append(level_path.strip())
        if label:
            conditions.append("(label = ? OR label LIKE ?)")
            params.extend([label.strip(), f"%{label.strip()}%"])
        if class_name:
            conditions.append("(class = ? OR class LIKE ?)")
            params.extend([class_name.strip(), f"%{class_name.strip()}%"])

        where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
        query = f"SELECT * FROM actors {where_clause} ORDER BY label ASC LIMIT ?;"
        params.append(limit)

        cur = self.conn.execute(query, params)
        results: list[dict[str, Any]] = []
        for row in cur.fetchall():
            item = dict(row)
            item["components"] = json.loads(item.pop("components_json", "[]"))
            item["tags"] = json.loads(item.pop("tags_json", "[]"))
            results.append(
                {
                    "matched_path": item["ref_path"],
                    "asset_type": item.get("class", "Actor"),
                    "match_reason": "actor_search",
                    "confidence": 0.85,
                    "source": "sqlite_index",
                    "freshness": "active",
                    "record": item,
                }
            )
        return results

    def general_search(self, query: str, limit: int = 10) -> list[dict[str, Any]]:
        """Execute multi-tier ranked search (Exact Path -> Exact Name -> Var/Func -> FTS5)."""
        q = query.strip()
        seen_paths: set[str] = set()
        ranked_results: list[dict[str, Any]] = []

        if "/" in q:
            exact = self.get_by_path(q)
            if exact:
                seen_paths.add(exact["matched_path"])
                ranked_results.append(exact)

        for item in self.search_by_name(q, limit=limit):
            if item["matched_path"] not in seen_paths and item["confidence"] >= 0.9:
                seen_paths.add(item["matched_path"])
                ranked_results.append(item)

        for item in self.search_by_variable(q, limit=limit) + self.search_by_function(q, limit=limit):
            if item["matched_path"] not in seen_paths:
                seen_paths.add(item["matched_path"])
                ranked_results.append(item)

        if len(ranked_results) < limit:
            clean_q = "".join(c for c in q if c.isalnum() or c.isspace()).strip()
            if clean_q:
                try:
                    fts_cur = self.conn.execute(
                        """
                        SELECT entity_type, entity_id, name, path, class_name
                        FROM fts_index
                        WHERE fts_index MATCH ?
                        LIMIT ?;
                        """,
                        (f"{clean_q}*", limit - len(ranked_results)),
                    )
                    for row in fts_cur.fetchall():
                        path_val = row["path"]
                        if path_val not in seen_paths:
                            seen_paths.add(path_val)
                            ranked_results.append(
                                {
                                    "matched_path": path_val,
                                    "asset_type": row["class_name"],
                                    "match_reason": f"fts_match ({row['entity_type']})",
                                    "confidence": 0.70,
                                    "source": "sqlite_index",
                                    "freshness": "active",
                                    "record": {
                                        "name": row["name"],
                                        "path": path_val,
                                        "class": row["class_name"],
                                    },
                                }
                            )
                except sqlite3.Error:
                    pass

        return ranked_results[:limit]


def format_search_markdown(results: list[dict[str, Any]], query_label: str = "") -> str:
    """Render ranked search results into concise Markdown for agent consumption."""
    if not results:
        return f"No results found for query: `{query_label}`"

    lines = [f"### Project Index Search Results: `{query_label}` ({len(results)} matches)"]
    for idx, result in enumerate(results, 1):
        rec = result.get("record", {})
        path = result.get("matched_path", "")
        cls = result.get("asset_type", "")
        reason = result.get("match_reason", "")
        conf = result.get("confidence", 0.0)

        lines.append(
            f"**{idx}. {rec.get('name', path.split('/')[-1])}** (`{cls}`) — Confidence: {conf * 100:.0f}%"
        )
        lines.append(f"   - **Path:** `{path}`")
        lines.append(f"   - **Match Reason:** {reason}")

        if "blueprint_details" in rec:
            bp = rec["blueprint_details"]
            lines.append(
                f"   - **Parent Class:** `{bp.get('parent_class') or bp.get('native_parent', 'N/A')}`"
            )
            lines.append(f"   - **Graphs:** {', '.join(bp.get('graphs', [])[:4])}")
            lines.append(f"   - **Variables:** {', '.join(str(v) for v in bp.get('variables', [])[:6])}")

        if "relationships" in rec:
            rel = rec["relationships"]
            if rel.get("dependencies"):
                lines.append(
                    f"   - **Direct Dependencies ({len(rel['dependencies'])}):** {', '.join(rel['dependencies'][:3])}"
                )
            if rel.get("referencers"):
                lines.append(
                    f"   - **Direct Referencers ({len(rel['referencers'])}):** {', '.join(rel['referencers'][:3])}"
                )

    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for deterministic project index queries."""
    parser = argparse.ArgumentParser(description="Search and Context Retrieval Engine")
    parser.add_argument("--db", default="data/project_index.sqlite", help="SQLite database path")
    parser.add_argument("-q", "--query", help="General multi-tier search query")
    parser.add_argument("--path", help="Exact package path lookup")
    parser.add_argument("--name", help="Search by asset name")
    parser.add_argument("--type", help="Search by asset class/type")
    parser.add_argument("--variable", help="Search Blueprints by variable name")
    parser.add_argument("--function", help="Search Blueprints by function name")
    parser.add_argument("--actor", help="Search scene actors by label or class")
    parser.add_argument("--limit", type=int, default=10, help="Max results to return")
    parser.add_argument("--json", action="store_true", help="Output raw JSON instead of markdown")
    args = parser.parse_args(argv)

    engine = ProjectIndexQuery(args.db)
    try:
        results: list[dict[str, Any]] = []
        label = ""

        if args.path:
            exact = engine.get_by_path(args.path)
            results = [exact] if exact else []
            label = f"path:{args.path}"
        elif args.name:
            results = engine.search_by_name(args.name, limit=args.limit)
            label = f"name:{args.name}"
        elif args.type:
            results = engine.search_by_class(args.type, limit=args.limit)
            label = f"type:{args.type}"
        elif args.variable:
            results = engine.search_by_variable(args.variable, limit=args.limit)
            label = f"variable:{args.variable}"
        elif args.function:
            results = engine.search_by_function(args.function, limit=args.limit)
            label = f"function:{args.function}"
        elif args.actor:
            results = engine.search_actors(label=args.actor, limit=args.limit)
            label = f"actor:{args.actor}"
        elif args.query:
            results = engine.general_search(args.query, limit=args.limit)
            label = args.query
        else:
            print(
                "Please specify a search parameter (e.g. -q, --name, --type, --variable, --function, --actor)."
            )
            return 1

        if args.json:
            print(json.dumps(results, indent=2))
        else:
            print(format_search_markdown(results, label))
        return 0
    finally:
        engine.close()
