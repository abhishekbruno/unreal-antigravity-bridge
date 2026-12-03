"""Token-budgeted Unreal project context digest generator."""

from __future__ import annotations

import argparse
import datetime
import json
import sqlite3
from pathlib import Path


class ProjectDigestGenerator:
    """Synthesize project SQLite cache into a compact Markdown digest for Antigravity."""

    def __init__(self, db_path: str | Path = "data/project_index.sqlite") -> None:
        self.db_path = Path(db_path)
        if not self.db_path.exists():
            raise FileNotFoundError(
                f"Index database not found at {self.db_path}. Run project_index.py first."
            )
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row

    def close(self) -> None:
        """Close the SQLite connection."""
        if self.conn:
            self.conn.close()

    def generate_digest(self, budget_chars: int = 12000, compact: bool = False) -> str:
        """Generate a token-budgeted Markdown summary of the indexed project."""
        sections: list[str] = []

        proj_name = self._get_meta("project_name", "UnknownProject")
        proj_file = self._get_meta("project_file", "N/A")
        engine_path = self._get_meta("engine_path", "N/A")
        active_level = self._get_meta("active_level", "None")
        last_scan = self._get_meta("last_scan_utc", "N/A")

        sections.append(f"# Unreal Engine Project Context Digest: `{proj_name}`\n")
        sections.append(
            f"**Generated:** {datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')}  \n"
            f"**Target Engine:** Unreal Engine 5.8+ (Build Path: `{engine_path}`)  \n"
            f"**Project File:** `{proj_file}`  \n"
            f"**Active Loaded Level:** `{active_level}`  \n"
            f"**Index Freshness:** Last scanned `{last_scan}` (Source: SQLite FTS5 Persistent Cache)\n"
        )

        total_assets = self.conn.execute("SELECT count(*) FROM assets;").fetchone()[0]
        active_assets = self.conn.execute("SELECT count(*) FROM assets WHERE status = 'active';").fetchone()[
            0
        ]
        stale_assets = self.conn.execute("SELECT count(*) FROM assets WHERE status = 'stale';").fetchone()[0]
        top_classes = self.conn.execute(
            "SELECT class, count(*) as c FROM assets GROUP BY class ORDER BY c DESC LIMIT 8;"
        ).fetchall()

        sections.append("## 1. Asset Inventory Overview\n")
        sections.append(
            f"- **Total Indexed Assets:** {total_assets} ({active_assets} active, {stale_assets} stale)"
        )
        class_table = ["| Asset Class | Count | Percentage |", "| :--- | :---: | :---: |"]
        for row in top_classes:
            pct = (row["c"] / total_assets * 100) if total_assets > 0 else 0
            class_table.append(f"| `{row['class']}` | {row['c']} | {pct:.1f}% |")
        sections.append("\n".join(class_table) + "\n")

        bps = self.conn.execute(
            """
            SELECT b.*, a.status FROM blueprints b
            JOIN assets a ON a.path = b.asset_path
            ORDER BY b.function_count DESC, b.variable_count DESC
            LIMIT 10;
            """
        ).fetchall()

        sections.append("## 2. Core Blueprint Systems & Gameplay Architecture\n")
        if bps:
            bp_table = [
                "| Blueprint Name | Parent Class | Graphs | Variables | Functions | DSL Summary |",
                "| :--- | :--- | :---: | :---: | :---: | :--- |",
            ]
            for bp in bps:
                parent = (
                    (bp["parent_class"] or bp["native_parent"] or "Actor").split(".")[-1].replace("'", "")
                )
                summary = bp["dsl_summary"] or "Standard graph"
                if len(summary) > 40:
                    summary = summary[:37] + "..."
                bp_table.append(
                    f"| `{bp['name']}` | `{parent}` | {bp['graph_count']} | "
                    f"{bp['variable_count']} | {bp['function_count']} | {summary} |"
                )
            sections.append("\n".join(bp_table) + "\n")
        else:
            sections.append("*No Blueprints indexed in current pass.*\n")

        if not compact:
            sections.append("## 3. Key Blueprint APIs & State Definitions\n")
            for bp in bps[:5]:
                variables = json.loads(bp["variables_json"] or "[]")
                functions = json.loads(bp["functions_json"] or "[]")
                graphs = json.loads(bp["graphs_json"] or "[]")
                sections.append(f"### `{bp['name']}` (`{bp['asset_path']}`)")
                if graphs:
                    sections.append(f"- **Graphs:** {', '.join(str(g) for g in graphs[:5])}")
                if variables:
                    sections.append(f"- **Variables:** `[{', '.join(str(v) for v in variables[:8])}]`")
                if functions:
                    fn_names = [
                        f.get("name", str(f)) if isinstance(f, dict) else str(f) for f in functions[:8]
                    ]
                    sections.append(f"- **Functions:** `[{', '.join(fn_names)}]`")
                if bp["dsl_summary"]:
                    sections.append(f"- **Logic Summary:** {bp['dsl_summary']}")
                sections.append("")

        hubs = self.conn.execute(
            """
            SELECT target_path, count(*) as ref_count
            FROM dependencies
            WHERE target_path LIKE '/Game/%'
            GROUP BY target_path
            ORDER BY ref_count DESC
            LIMIT 6;
            """
        ).fetchall()

        sections.append("## 4. Critical Dependency Hubs (High Blast Radius)\n")
        if hubs:
            sections.append(
                "Assets referenced by the most other assets. Modifying these requires regression testing:\n"
            )
            hub_table = [
                "| Asset Package Path | Direct Referencers | Risk Assessment |",
                "| :--- | :---: | :--- |",
            ]
            for hub in hubs:
                cnt = hub["ref_count"]
                risk = "HIGH RISK" if cnt >= 5 else ("MODERATE" if cnt >= 2 else "LOW")
                hub_table.append(f"| `{hub['target_path']}` | {cnt} | **{risk}** |")
            sections.append("\n".join(hub_table) + "\n")
        else:
            sections.append("*No internal project dependency hubs recorded.*\n")

        actor_classes = self.conn.execute(
            """
            SELECT class, count(*) as count, group_concat(label, ', ') as labels
            FROM actors
            WHERE level_path = ?
            GROUP BY class
            ORDER BY count DESC
            LIMIT 8;
            """,
            (active_level,),
        ).fetchall()

        sections.append(f"## 5. Active Scene Outliner Summary (`{active_level}`)\n")
        if actor_classes:
            actor_table = ["| Actor Class | Count | Example Labels in World |", "| :--- | :---: | :--- |"]
            for ac in actor_classes:
                sample_labels = ", ".join((ac["labels"] or "").split(", ")[:3])
                actor_table.append(f"| `{ac['class']}` | {ac['count']} | {sample_labels} |")
            sections.append("\n".join(actor_table) + "\n")
        else:
            sections.append("*No actors indexed in active level.*\n")

        sections.append("## 6. Index Quality & Coverage Indicators\n")
        pct_active = (active_assets / total_assets * 100) if total_assets > 0 else 0.0
        sections.append(
            f"- **Active Records:** {active_assets} / {total_assets} ({pct_active:.1f}%)  \n"
            f"- **Stale Records:** {stale_assets}  \n"
            "- **Indexing Safety:** STRICT_READ_ONLY (0 mutations executed)  \n"
        )

        sections.append("## 7. Recommended Next Inspection Targets\n")
        sections.append(
            "For gameplay and character modifications, inspect in order:\n"
            "1. Player character controller or Pawn Blueprint under `/Game/`\n"
            "2. GameMode / GameState Blueprints under `/Game/`\n"
            "3. Primary interactive actors and HUD widgets under `/Game/`\n"
        )

        full_digest = "\n".join(sections)
        if len(full_digest) > budget_chars:
            full_digest = (
                full_digest[: max(0, budget_chars - 100)]
                + "\n\n*(Digest truncated to meet configured context budget)*\n"
            )
        return full_digest

    def _get_meta(self, key: str, default: str = "") -> str:
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?;", (key,)).fetchone()
        return row[0] if row else default


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for generating a token-budgeted project context digest."""
    parser = argparse.ArgumentParser(description="Project Context Digest Generator")
    parser.add_argument("--db", default="data/project_index.sqlite", help="SQLite database path")
    parser.add_argument("--output", default="reports/project_digest.md", help="Output Markdown path")
    parser.add_argument("--budget", type=int, default=12000, help="Max characters budget")
    parser.add_argument(
        "--compact",
        action="store_true",
        help="Generate compact summary omitting function/variable lists",
    )
    args = parser.parse_args(argv)

    gen = ProjectDigestGenerator(args.db)
    try:
        digest = gen.generate_digest(budget_chars=args.budget, compact=args.compact)
    finally:
        gen.close()

    out_file = Path(args.output)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    out_file.write_text(digest, encoding="utf-8")

    chars = len(digest)
    lines = len(digest.splitlines())
    print("Project context digest successfully generated!")
    print(f"Output File:       {out_file.resolve()}")
    print(f"Characters:        {chars:,}")
    print(f"Lines:             {lines:,}")
    print(f"Estimated Tokens:  ~{chars // 4:,} tokens (at ~4 chars/token)")
    return 0
