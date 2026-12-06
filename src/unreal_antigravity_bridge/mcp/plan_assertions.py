"""Operator-approved read assertions for reconciliation; never executes writes."""

import json
import re
from copy import deepcopy
from typing import Any

from unreal_antigravity_bridge.errors import MCPError

ACTOR = "editor_toolset.toolsets.actor.ActorTools"
OBJECT = "editor_toolset.toolsets.object.ObjectTools"
ASSET = "editor_toolset.toolsets.asset.AssetTools"
READS = {
    (ACTOR, "get_label"),
    (ACTOR, "get_actor_transform"),
    (OBJECT, "get_properties"),
    (ASSET, "is_dirty"),
}


def _normalize_json(value: Any) -> Any:
    """Normalize integer-valued floats cleanly while keeping bool distinct from int."""
    if isinstance(value, bool):
        return value
    if isinstance(value, float):
        if value.is_integer():
            return int(value)
        return value
    if isinstance(value, list):
        return [_normalize_json(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _normalize_json(item) for key, item in value.items()}
    return value


def validate_assertions(checks: Any, count: int, level: str) -> list[list[dict[str, Any]]]:
    """Require at least one exact, level-scoped read assertion per approved operation."""
    if not isinstance(checks, list) or len(checks) != count:
        raise MCPError("Version 2 requires postconditions for every operation")
    prefix = level + "." + level.rsplit("/", 1)[-1] + ":PersistentLevel."
    for index, group in enumerate(checks):
        if not isinstance(group, list) or not 1 <= len(group) <= 20:
            raise MCPError("Each operation requires 1 to 20 postconditions")
        for check in group:
            if not isinstance(check, dict) or set(check) != {
                "toolset_name",
                "tool_name",
                "arguments",
                "expected",
            }:
                raise MCPError("Invalid postcondition")
            toolset, name, args = check["toolset_name"], check["tool_name"], check["arguments"]
            if not isinstance(toolset, str) or not isinstance(name, str) or (toolset, name) not in READS:
                raise MCPError("Postcondition capability is not an approved read")
            if not isinstance(args, dict):
                raise MCPError("Invalid postcondition arguments")
            if toolset == ASSET:
                if args != {"asset_path": level}:
                    raise MCPError("Postcondition package differs from approved level")
            else:
                ref = args.get("instance" if toolset == OBJECT else "actor")
                if not isinstance(ref, dict) or set(ref) != {"refPath"}:
                    raise MCPError("Postcondition requires an explicit level object")
                path = ref["refPath"]
                alias = (
                    re.fullmatch(r"\$result:(\d+)(?:\.([A-Za-z0-9_]+))?", path)
                    if isinstance(path, str)
                    else None
                )
                if alias:
                    if int(alias[1]) > index:
                        raise MCPError("Postcondition cannot reference a future operation")
                    continue
                if (
                    not isinstance(path, str)
                    or not path.startswith(prefix)
                    or any(x in path for x in ("..", "\\", "\x00"))
                ):
                    raise MCPError("Postcondition object outside approved level")
            json.dumps(check, allow_nan=False)
    return checks


def verify_assertions(
    session: Any,
    groups: list[list[dict[str, Any]]],
    results: list[Any] | None = None,
    level: str | None = None,
) -> None:
    """Evaluate exact results, including native JSON-string property responses."""
    for group in groups:
        for check in group:
            arguments = deepcopy(check["arguments"])
            for key in ("actor", "instance"):
                ref = arguments.get(key)
                if not isinstance(ref, dict):
                    continue
                alias = re.fullmatch(r"\$result:(\d+)(?:\.([A-Za-z0-9_]+))?", ref.get("refPath", ""))
                if alias:
                    index = int(alias[1])
                    suffix = alias[2]
                    if not isinstance(results, list) or index >= len(results) or not level:
                        raise MCPError("Approved result reference is unavailable")
                    resolved = results[index]
                    prefix = level + "." + level.rsplit("/", 1)[-1] + ":PersistentLevel."
                    path = resolved.get("refPath") if isinstance(resolved, dict) else None
                    if (
                        not isinstance(path, str)
                        or not path.startswith(prefix)
                        or any(x in path for x in ("..", "\\", "\x00"))
                    ):
                        raise MCPError("Returned object is outside the approved level")
                    if suffix:
                        path = f"{path}.{suffix}"
                    arguments[key] = {"refPath": path}
            actual = session.invoke(check["toolset_name"], check["tool_name"], **arguments)
            if check["tool_name"] == "get_properties" and isinstance(actual, str):
                try:
                    actual = json.loads(actual)
                except ValueError as exc:
                    raise MCPError("Unreadable property postcondition") from exc
            actual_json = json.dumps(
                _normalize_json(actual), sort_keys=True, separators=(",", ":"), allow_nan=False
            )
            expected_json = json.dumps(
                _normalize_json(check["expected"]), sort_keys=True, separators=(",", ":"), allow_nan=False
            )
            if actual_json != expected_json:
                raise MCPError("Scene postcondition differs; reconcile the world before continuing")
