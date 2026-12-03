"""Asset Dependency Graph & Impact Analysis Engine with Tarjan SCC cycle detection."""

from __future__ import annotations

import argparse
import json
import logging
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from unreal_antigravity_bridge.errors import MCPError
from unreal_antigravity_bridge.mcp.session import UnrealSession

logger = logging.getLogger("unreal_antigravity_bridge.dependencies")


class AssetDependencyGraph:
    """Directed forward/reverse Unreal asset dependency graph with bounded BFS & Tarjan SCC."""

    def __init__(self) -> None:
        self.nodes: dict[str, dict[str, Any]] = {}
        self.forward_adj: dict[str, set[str]] = defaultdict(set)
        self.reverse_adj: dict[str, set[str]] = defaultdict(set)
        self.edge_types: dict[tuple[str, str], str] = {}

    def add_node(
        self,
        path: str,
        asset_type: str | None = None,
        exists: bool = True,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        """Register an asset or native module node in the graph."""
        norm_path = path.strip()
        if norm_path not in self.nodes:
            short_name = norm_path.split("/")[-1].split(":")[-1]
            category = "project"
            if norm_path.startswith("/Script/"):
                category = "native_script"
                if not asset_type:
                    asset_type = "NativePackage"
            elif norm_path.startswith("/Engine/"):
                category = "engine_asset"
            elif norm_path.startswith("/Game/"):
                category = "game_asset"

            self.nodes[norm_path] = {
                "path": norm_path,
                "name": short_name,
                "class": asset_type or "Unknown",
                "category": category,
                "exists": exists,
                "metadata": metadata or {},
            }
        else:
            if asset_type and self.nodes[norm_path]["class"] in ("Unknown", None):
                self.nodes[norm_path]["class"] = asset_type
            if metadata:
                self.nodes[norm_path]["metadata"].update(metadata)

    def add_edge(self, source: str, target: str, edge_type: str = "reference") -> None:
        """Add a directed dependency edge *source* -> *target*."""
        src = source.strip()
        tgt = target.strip()
        if not src or not tgt or src == tgt:
            return
        if src not in self.nodes:
            self.add_node(src)
        if tgt not in self.nodes:
            self.add_node(tgt)

        self.forward_adj[src].add(tgt)
        self.reverse_adj[tgt].add(src)
        self.edge_types[(src, tgt)] = edge_type

    def get_direct_dependencies(self, path: str) -> list[str]:
        """Return sorted immediate forward dependencies of *path*."""
        return sorted(self.forward_adj.get(path.strip(), set()))

    def get_direct_referencers(self, path: str) -> list[str]:
        """Return sorted immediate reverse referencers of *path*."""
        return sorted(self.reverse_adj.get(path.strip(), set()))

    def _bounded_bfs(
        self,
        start_path: str,
        adjacency: dict[str, set[str]],
        max_depth: int,
    ) -> dict[str, int]:
        """Traverse *adjacency* with depth-bounded BFS and return ``{node: min_depth}``."""
        start = start_path.strip()
        visited: dict[str, int] = {}
        queue: deque[tuple[str, int]] = deque([(start, 0)])

        while queue:
            curr, depth = queue.popleft()
            if curr in visited and visited[curr] <= depth:
                continue
            visited[curr] = depth
            if depth < max_depth:
                for neighbor in sorted(adjacency.get(curr, set())):
                    if neighbor not in visited or visited[neighbor] > depth + 1:
                        queue.append((neighbor, depth + 1))

        visited.pop(start, None)
        return visited

    def get_transitive_dependencies(self, path: str, max_depth: int = 5) -> dict[str, Any]:
        """Return bounded transitive dependencies of *path*."""
        start = path.strip()
        visited = self._bounded_bfs(start, self.forward_adj, max_depth)
        return {
            "root": start,
            "max_depth_applied": max_depth,
            "total_dependencies": len(visited),
            "dependencies_by_depth": {
                d: [k for k, v in visited.items() if v == d]
                for d in range(1, max_depth + 1)
                if any(v == d for v in visited.values())
            },
            "all_dependencies": sorted(visited.keys()),
        }

    def get_affected_assets(self, path: str, max_depth: int = 5) -> dict[str, Any]:
        """Calculate blast radius when modifying *path* by traversing reverse referencers."""
        start = path.strip()
        visited = self._bounded_bfs(start, self.reverse_adj, max_depth)
        immediate = [k for k, v in visited.items() if v == 1]
        transitive = [k for k, v in visited.items() if v > 1]
        risk = (
            "HIGH"
            if len(visited) > 10
            else ("MEDIUM" if len(visited) > 3 else ("LOW" if visited else "NONE"))
        )
        return {
            "target_asset": start,
            "max_depth_applied": max_depth,
            "total_potentially_affected": len(visited),
            "immediate_referencers": immediate,
            "transitive_referencers": transitive,
            "impact_by_depth": {
                d: [k for k, v in visited.items() if v == d]
                for d in range(1, max_depth + 1)
                if any(v == d for v in visited.values())
            },
            "potential_risk_level": risk,
            "assessment_note": (
                "Lists assets with potential compilation or runtime dependencies. "
                "Verification required before deletion or signature change."
            ),
        }

    def find_cycles(self) -> list[list[str]]:
        """Find directed cycles in the dependency graph via DFS."""
        visited: set[str] = set()
        stack: list[str] = []
        in_stack: set[str] = set()
        cycles: list[list[str]] = []
        seen_cycles: set[str] = set()

        def dfs(node: str) -> None:
            visited.add(node)
            stack.append(node)
            in_stack.add(node)

            for neighbor in self.forward_adj.get(node, set()):
                if neighbor not in visited:
                    dfs(neighbor)
                elif neighbor in in_stack:
                    idx = stack.index(neighbor)
                    cycle = stack[idx:] + [neighbor]
                    cycle_key = "->".join(sorted(cycle))
                    if cycle_key not in seen_cycles:
                        seen_cycles.add(cycle_key)
                        cycles.append(cycle)

            stack.pop()
            in_stack.remove(node)

        for node in sorted(self.nodes.keys()):
            if node not in visited:
                dfs(node)

        return cycles

    def find_strongly_connected_components(self) -> list[list[str]]:
        """Run Tarjan's algorithm to detect circular dependency clusters (SCC size > 1)."""
        idx = 0
        indices: dict[str, int] = {}
        lowlinks: dict[str, int] = {}
        on_stack: set[str] = set()
        stack: list[str] = []
        sccs: list[list[str]] = []

        def strongconnect(node: str) -> None:
            nonlocal idx
            indices[node] = idx
            lowlinks[node] = idx
            idx += 1
            stack.append(node)
            on_stack.add(node)

            for neighbor in self.forward_adj.get(node, set()):
                if neighbor not in indices:
                    strongconnect(neighbor)
                    lowlinks[node] = min(lowlinks[node], lowlinks[neighbor])
                elif neighbor in on_stack:
                    lowlinks[node] = min(lowlinks[node], indices[neighbor])

            if lowlinks[node] == indices[node]:
                scc: list[str] = []
                while True:
                    w = stack.pop()
                    on_stack.remove(w)
                    scc.append(w)
                    if w == node:
                        break
                if len(scc) > 1:
                    sccs.append(sorted(scc))

        for node in sorted(self.nodes.keys()):
            if node not in indices:
                strongconnect(node)

        return sccs

    def find_unresolved_references(self) -> list[dict[str, Any]]:
        """Identify edges pointing to nodes marked as missing or nonexistent."""
        unresolved: list[dict[str, Any]] = []
        for src, targets in self.forward_adj.items():
            for tgt in targets:
                node = self.nodes.get(tgt)
                if not node or not node.get("exists", True):
                    unresolved.append(
                        {
                            "referencer": src,
                            "missing_target": tgt,
                            "edge_type": self.edge_types.get((src, tgt), "reference"),
                        }
                    )
        return unresolved

    def summarize_asset(self, path: str, max_depth: int = 2) -> dict[str, Any]:
        """Return a compact summary of an asset's graph neighborhood."""
        norm_path = path.strip()
        node = self.nodes.get(
            norm_path,
            {"path": norm_path, "name": norm_path.split("/")[-1], "class": "Unknown"},
        )
        deps = self.get_transitive_dependencies(norm_path, max_depth=max_depth)
        affected = self.get_affected_assets(norm_path, max_depth=max_depth)

        return {
            "asset": node,
            "direct_dependency_count": len(self.forward_adj.get(norm_path, set())),
            "direct_dependencies": sorted(self.forward_adj.get(norm_path, set())),
            "direct_referencer_count": len(self.reverse_adj.get(norm_path, set())),
            "direct_referencers": sorted(self.reverse_adj.get(norm_path, set())),
            "transitive_dependencies_count": deps["total_dependencies"],
            "potentially_affected_count": affected["total_potentially_affected"],
            "impact_risk": affected["potential_risk_level"],
        }

    def build_from_session(
        self,
        session: UnrealSession,
        root_folder: str = "/Game",
        asset_limit: int = 100,
    ) -> None:
        """Discover project assets and query native ``get_dependencies`` / ``get_referencers``."""
        raw_assets = session.invoke(
            "AssetTools", "find_assets", folder_path=root_folder, name="", recursive=True
        )
        if not isinstance(raw_assets, list):
            return

        for asset_path in raw_assets[:asset_limit]:
            cls_name = "Unknown"
            try:
                cls_info = session.invoke("AssetTools", "get_asset_class", asset_path=asset_path)
                cls_name = str(cls_info)
            except (MCPError, OSError, ValueError):
                pass

            tags: dict[str, Any] = {}
            try:
                raw_tags = session.invoke("AssetTools", "get_asset_tags", asset_path=asset_path)
                if isinstance(raw_tags, dict):
                    tags = {
                        k: v
                        for k, v in raw_tags.items()
                        if k in ("ParentClass", "NativeParentClass", "ItemTypeDisplayName")
                    }
            except (MCPError, OSError, ValueError):
                pass

            self.add_node(asset_path, asset_type=cls_name, exists=True, metadata=tags)

            try:
                deps = session.invoke("AssetTools", "get_dependencies", asset_path=asset_path)
                if isinstance(deps, list):
                    for dep in deps:
                        self.add_edge(asset_path, dep, edge_type="dependency")
            except (MCPError, OSError, ValueError) as exc:
                logger.debug("Failed get_dependencies for %s: %s", asset_path, exc)

            try:
                refs = session.invoke("AssetTools", "get_referencers", asset_path=asset_path)
                if isinstance(refs, list):
                    for ref in refs:
                        self.add_edge(ref, asset_path, edge_type="referencer")
            except (MCPError, OSError, ValueError) as exc:
                logger.debug("Failed get_referencers for %s: %s", asset_path, exc)

    def to_dict(self) -> dict[str, Any]:
        """Serialize the graph and summary statistics to a dictionary."""
        return {
            "nodes": self.nodes,
            "edges": [
                {"source": s, "target": t, "type": self.edge_types.get((s, t), "reference")}
                for s, targets in self.forward_adj.items()
                for t in targets
            ],
            "statistics": {
                "total_nodes": len(self.nodes),
                "total_edges": len(self.edge_types),
                "cycles_detected": len(self.find_cycles()),
                "strongly_connected_components": len(self.find_strongly_connected_components()),
            },
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AssetDependencyGraph:
        """Reconstruct an :class:`AssetDependencyGraph` from serialized dictionary data."""
        graph = cls()
        for path, node in data.get("nodes", {}).items():
            graph.add_node(
                path,
                asset_type=node.get("class"),
                exists=node.get("exists", True),
                metadata=node.get("metadata", {}),
            )
        for edge in data.get("edges", []):
            graph.add_edge(edge["source"], edge["target"], edge_type=edge.get("type", "reference"))
        return graph


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for building and querying Unreal asset dependency graphs."""
    parser = argparse.ArgumentParser(description="Unreal Asset Dependency Graph Engine")
    parser.add_argument("--project", help="Path to .uproject file")
    parser.add_argument("--engine", help="Path to Unreal Engine directory")
    parser.add_argument("--endpoint", default="http://127.0.0.1:8000/mcp")
    parser.add_argument("--asset", help="Inspect dependencies/impact for specific asset")
    parser.add_argument("--depth", type=int, default=3, help="Max traversal depth")
    parser.add_argument("--impact", action="store_true", help="Show blast radius impact analysis")
    parser.add_argument("--cycles", action="store_true", help="Find circular dependencies")
    parser.add_argument("--limit", type=int, default=50, help="Max assets to discover")
    parser.add_argument("--output", default="reports/asset_dependencies.json", help="Output JSON path")
    args = parser.parse_args(argv)

    project = Path(args.project).resolve() if args.project else None
    engine = Path(args.engine).resolve() if args.engine else None

    session = UnrealSession(endpoint=args.endpoint)
    session.connect(full=False)
    if project and engine:
        session.verify_identity(project, engine)

    graph = AssetDependencyGraph()
    print(f"Scanning assets in /Game (limit={args.limit})...")
    graph.build_from_session(session, root_folder="/Game", asset_limit=args.limit)

    stats = graph.to_dict()["statistics"]
    print(f"Graph constructed: {stats['total_nodes']} nodes, {stats['total_edges']} edges.")

    cycles = graph.find_cycles()
    if cycles:
        print(f"WARNING: {len(cycles)} cycles detected:")
        for cyc in cycles[:3]:
            print("  Cycle:", " -> ".join(cyc))
    else:
        print("Cycles detected: 0 (Graph is acyclic)")

    if args.asset:
        print(f"\nDependency summary for {args.asset}:")
        summary = graph.summarize_asset(args.asset, max_depth=args.depth)
        print(json.dumps(summary, indent=2))
        if args.impact:
            print("\nImpact / Blast-Radius Analysis:")
            impact = graph.get_affected_assets(args.asset, max_depth=args.depth)
            print(json.dumps(impact, indent=2))

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(graph.to_dict(), indent=2), encoding="utf-8")
    print(f"\nDependency graph saved to: {out_path}")
    return 0
