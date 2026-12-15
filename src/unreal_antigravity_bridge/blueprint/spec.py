"""Bounded declarative Actor Blueprint subset validator and reference specifications."""

from __future__ import annotations

import copy
import re
from typing import Any

from unreal_antigravity_bridge.blueprint.parser import BlueprintParser, parse_sexpr, tokenize_dsl
from unreal_antigravity_bridge.errors import SpecValidationError

SpecError = SpecValidationError

ALLOWED_ROOTS = ("/Game/AntigravityBridgeTests/Blueprints/", "/Game/ARC02_Tests/")
ROOT = "/Game/AntigravityBridgeTests/Blueprints/"
ALLOWED_PARENT_CLASSES = {
    "/Script/Engine.Actor",
    "/Script/Engine.ActorComponent",
    "/Script/Engine.Character",
    "/Script/Engine.Pawn",
    "/Script/Engine.GameModeBase",
    "/Script/Engine.GameStateBase",
    "/Script/Engine.PlayerController",
    "/Script/Engine.HUD",
    "/Script/UMG.UserWidget",
}
_PROTECTED_PREFIXES = ("/Engine/", "/Script/", "/Temp/", "/Game/User/")
_BANNED_DSL_CALLS = (
    "ExecutePython",
    "ExecuteConsoleCommand",
    "PythonScript",
    "HttpRequest",
    "RunProcess",
)

EVENT_TYPES = {
    "AddEvent|EventBeginPlay",
    "AddEvent|EventTick",
    "AddEvent|Collision|EventActorBeginOverlap",
}

PINS: dict[str, dict[str, tuple[str, str]]] = {
    "AddEvent|EventBeginPlay": {"then": ("output", "Exec")},
    "AddEvent|EventTick": {"then": ("output", "Exec"), "DeltaSeconds": ("output", "Float")},
    "AddEvent|Collision|EventActorBeginOverlap": {
        "then": ("output", "Exec"),
        "OtherActor": ("output", "Object"),
    },
    "Actor|K2_AddActorLocalRotation": {
        "execute": ("input", "Exec"),
        "then": ("output", "Exec"),
        "DeltaRotation": ("input", "Rotator"),
    },
    "Transformation|AddActorLocalRotation": {
        "execute": ("input", "Exec"),
        "then": ("output", "Exec"),
        "DeltaRotation": ("input", "Rotator"),
    },
    "Actor|K2_DestroyActor": {
        "execute": ("input", "Exec"),
        "then": ("output", "Exec"),
        "Target": ("input", "Object"),
    },
    "Actor|SetActorHiddenInGame": {
        "execute": ("input", "Exec"),
        "then": ("output", "Exec"),
        "bNewHidden": ("input", "Boolean"),
    },
    "Actor|SetActorEnableCollision": {
        "execute": ("input", "Exec"),
        "then": ("output", "Exec"),
        "bNewActorEnableCollision": ("input", "Boolean"),
    },
    "Development|PrintString": {
        "execute": ("input", "Exec"),
        "then": ("output", "Exec"),
        "InString": ("input", "String"),
    },
}

VALID_VAR_TYPES = {
    "bool",
    "int",
    "float",
    "byte",
    "name",
    "string",
    "text",
    "Vector",
    "Rotator",
    "Transform",
    "Vector2D",
    "LinearColor",
}
EXTENDED_VAR_TYPES = VALID_VAR_TYPES | {"object", "struct"}
CONTAINER_TYPES = {"ARRAY", "SET", "MAP"}

SpecError = SpecValidationError


def require(ok: bool, path: str, message: str) -> None:
    """Raise :class:`SpecError` if *ok* is false."""
    if not ok:
        raise SpecError(path, message)


def keys(obj: Any, allowed: tuple[str, ...], required: tuple[str, ...], path: str) -> None:
    """Verify *obj* is a dict containing all *required* keys and no keys outside *allowed*."""
    require(isinstance(obj, dict), path, "must be an object")
    require(set(obj) <= set(allowed), path, "unknown fields")
    require(set(required) <= set(obj), path, "missing required fields")


def validate_spec(spec: dict[str, Any]) -> dict[str, Any]:
    """Validate and deep-copy a bounded Actor Blueprint specification."""
    keys(
        spec,
        ("name", "parent_class", "asset_path", "graphs", "variables", "components"),
        ("name", "parent_class", "asset_path", "graphs", "variables"),
        "spec",
    )

    require(
        isinstance(spec["name"], str) and bool(re.fullmatch(r"BP_[A-Za-z0-9_]{1,80}", spec["name"])),
        "name",
        "invalid isolated test name",
    )

    valid_path = (
        any(
            spec["asset_path"].startswith(root) and spec["asset_path"] == root + spec["name"]
            for root in ALLOWED_ROOTS
        )
        and ".." not in spec["asset_path"]
    )
    require(valid_path, "asset_path", "must be an allowed isolated test path matching name")
    require(spec["parent_class"] == "/Script/Engine.Actor", "parent_class", "only Actor supported")

    require(isinstance(spec["variables"], list), "variables", "must be a list")
    var_names: set[str] = set()
    for var in spec["variables"]:
        keys(var, ("name", "type", "default"), ("name", "type"), "variable")
        require(
            isinstance(var["name"], str) and bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", var["name"])),
            "variable.name",
            "invalid variable name",
        )
        require(var["name"] not in var_names, "variable.name", "duplicate variable name")
        var_names.add(var["name"])
        require(
            isinstance(var["type"], str) and var["type"] in VALID_VAR_TYPES,
            "variable.type",
            f"unsupported variable type: {var.get('type')}",
        )
        if "default" in var:
            default_val = var["default"]
            vtype = var["type"]
            if vtype == "bool":
                require(isinstance(default_val, bool), "variable.default", "expected bool")
            elif vtype in ("int", "byte"):
                require(type(default_val) is int, "variable.default", "expected int")
            elif vtype == "float":
                require(
                    isinstance(default_val, (int, float)) and not isinstance(default_val, bool),
                    "variable.default",
                    "expected number",
                )
            elif vtype in ("string", "name", "text"):
                require(isinstance(default_val, str), "variable.default", "expected str")

    if "components" in spec:
        require(isinstance(spec["components"], list), "components", "must be a list")
        comp_names: set[str] = set()
        for comp in spec["components"]:
            keys(comp, ("name", "type", "properties"), ("name", "type"), "component")
            require(
                isinstance(comp["name"], str)
                and bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", comp["name"])),
                "component.name",
                "invalid component name",
            )
            require(comp["name"] not in comp_names, "component.name", "duplicate component name")
            comp_names.add(comp["name"])
            require(
                isinstance(comp["type"], str)
                and bool(re.fullmatch(r"/Script/Engine\.[A-Za-z0-9_]+Component", comp["type"])),
                "component.type",
                "unsupported component type",
            )
            if "properties" in comp:
                require(isinstance(comp["properties"], dict), "component.properties", "must be an object")
                for pk in comp["properties"]:
                    require(
                        isinstance(pk, str) and bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", pk)),
                        "component.property.key",
                        "invalid property name",
                    )

    require(
        isinstance(spec["graphs"], list) and len(spec["graphs"]) == 1, "graphs", "exactly one graph required"
    )
    graph = spec["graphs"][0]
    keys(graph, ("name", "nodes", "connections"), ("name", "nodes", "connections"), "graph")
    require(graph["name"] == "EventGraph", "graph.name", "only EventGraph supported")
    require(
        isinstance(graph["nodes"], list) and 2 <= len(graph["nodes"]) <= 32, "nodes", "expected 2..32 nodes"
    )

    nodes: dict[str, dict[str, Any]] = {}
    for node in graph["nodes"]:
        keys(node, ("id", "type", "defaults", "position"), ("id", "type", "defaults"), "node")
        require(
            isinstance(node["id"], str) and bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", node["id"])),
            "node.id",
            "invalid stable id",
        )
        require(node["id"] not in nodes, "node.id", "duplicate id")
        require(isinstance(node["type"], str) and node["type"] in PINS, "node.type", "unsupported node")

        allowed_defaults: tuple[str, ...] = ()
        if node["type"] == "Development|PrintString":
            allowed_defaults = ("InString",)
        elif node["type"] == "Actor|SetActorHiddenInGame":
            allowed_defaults = ("bNewHidden",)
        elif node["type"] == "Actor|SetActorEnableCollision":
            allowed_defaults = ("bNewActorEnableCollision",)
        elif node["type"] == "Transformation|AddActorLocalRotation":
            allowed_defaults = ("DeltaRotation",)

        keys(
            node["defaults"],
            allowed_defaults,
            ("InString",) if node["type"] == "Development|PrintString" else (),
            "defaults",
        )
        if "DeltaRotation" in node["defaults"]:
            rotation = node["defaults"]["DeltaRotation"]
            require(
                isinstance(rotation, str)
                and bool(re.fullmatch(r"-?\d+(?:\.\d+)?, -?\d+(?:\.\d+)?, -?\d+(?:\.\d+)?", rotation))
                and all(abs(float(v)) <= 360 for v in rotation.split(", ")),
                "DeltaRotation",
                "expected three finite angles within 360 degrees separated by comma-space",
            )
        if node["defaults"] and "InString" in node["defaults"]:
            text_val = node["defaults"]["InString"]
            require(
                isinstance(text_val, str)
                and len(text_val) <= 4096
                and not any(ord(ch) < 32 and ch not in "\n\r\t" for ch in text_val),
                "InString",
                "expected bounded text without control codes",
            )
        if "position" in node:
            require(
                isinstance(node["position"], list)
                and len(node["position"]) == 2
                and all(type(v) is int and abs(v) <= 100000 for v in node["position"]),
                "position",
                "expected two bounded integers",
            )
        nodes[node["id"]] = node

    event_roots = [nid for nid, node in nodes.items() if node["type"] in EVENT_TYPES]
    require(len(event_roots) >= 1, "nodes", "at least one event node required")
    require(
        isinstance(graph["connections"], list) and len(graph["connections"]) == len(nodes) - len(event_roots),
        "connections",
        "all nodes must form one execution chain"
        if len(event_roots) == 1
        else "all nodes must form execution chains from event roots",
    )

    outgoing: dict[str, str] = {}
    incoming: set[str] = set()
    for conn in graph["connections"]:
        keys(conn, ("from", "to"), ("from", "to"), "connection")
        pins: list[tuple[str, str]] = []
        for side, direction in (("from", "output"), ("to", "input")):
            edge = conn[side]
            keys(edge, ("node", "pin"), ("node", "pin"), side)
            require(isinstance(edge["node"], str) and edge["node"] in nodes, side, "undefined node")
            require(
                isinstance(edge["pin"], str) and edge["pin"] in PINS[nodes[edge["node"]]["type"]],
                side,
                "undefined pin",
            )
            pin_info = PINS[nodes[edge["node"]]["type"]][edge["pin"]]
            require(pin_info[0] == direction, side, "invalid pin direction")
            pins.append(pin_info)
        require(pins[0][1] == pins[1][1] == "Exec", "connection", "only compatible execution links supported")
        src, dst = conn["from"]["node"], conn["to"]["node"]
        require(
            src not in outgoing and dst not in incoming, "connection", "branch or multiple inputs unsupported"
        )
        require(nodes[dst]["type"] not in EVENT_TYPES, "connection", "cannot connect into event root")
        outgoing[src] = dst
        incoming.add(dst)

    begin_roots = [r for r in event_roots if nodes[r]["type"] == "AddEvent|EventBeginPlay"]
    other_roots = [r for r in event_roots if nodes[r]["type"] != "AddEvent|EventBeginPlay"]
    seen: set[str] = set()
    for root in begin_roots + other_roots:
        curr: str | None = root
        while curr:
            require(curr not in seen, "connections", "cycle")
            seen.add(curr)
            curr = outgoing.get(curr)
    require(seen == set(nodes), "connections", "disconnected nodes")
    return copy.deepcopy(spec)


def _ordered_root_chains(spec: dict[str, Any]) -> list[list[dict[str, Any]]]:
    graph = spec["graphs"][0]
    nodes = {n["id"]: n for n in graph["nodes"]}
    nexts = {c["from"]["node"]: c["to"]["node"] for c in graph["connections"]}
    event_roots = [nid for nid, node in nodes.items() if node["type"] in EVENT_TYPES]
    begin_roots = [r for r in event_roots if nodes[r]["type"] == "AddEvent|EventBeginPlay"]
    other_roots = [r for r in event_roots if nodes[r]["type"] != "AddEvent|EventBeginPlay"]

    chains: list[list[dict[str, Any]]] = []
    for root in begin_roots + other_roots:
        chain: list[dict[str, Any]] = []
        current: str | None = root
        while current:
            chain.append(nodes[current])
            current = nexts.get(current)
        chains.append(chain)
    return chains


def ordered_nodes(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Return Blueprint nodes ordered by execution chain."""
    return [node for chain in _ordered_root_chains(spec) for node in chain]


def ordered_chains(spec: dict[str, Any]) -> list[list[dict[str, Any]]]:
    """Return Blueprint event execution chains in deterministic order."""
    return _ordered_root_chains(spec)


def example_spec(name: str = "BP_AntigravityBridge_Test") -> dict[str, Any]:
    """Return a minimal valid BeginPlay + PrintString Blueprint specification."""
    return {
        "name": name,
        "parent_class": "/Script/Engine.Actor",
        "asset_path": ROOT + name,
        "variables": [],
        "components": [],
        "graphs": [
            {
                "name": "EventGraph",
                "nodes": [
                    {"id": "begin", "type": "AddEvent|EventBeginPlay", "defaults": {}},
                    {
                        "id": "print",
                        "type": "Development|PrintString",
                        "defaults": {"InString": "Unreal Antigravity Bridge: Blueprint execution successful"},
                    },
                ],
                "connections": [
                    {"from": {"node": "begin", "pin": "then"}, "to": {"node": "print", "pin": "execute"}}
                ],
            }
        ],
    }


def test_cube_spec(name: str = "BP_ARC02_TestCube", folder: str = "/Game/ARC02_Tests/") -> dict[str, Any]:
    """Return a valid test cube Blueprint specification with variables and components."""
    return {
        "name": name,
        "parent_class": "/Script/Engine.Actor",
        "asset_path": folder + name,
        "variables": [{"name": "TestScore", "type": "int", "default": 42}],
        "components": [
            {
                "name": "CubeMesh",
                "type": "/Script/Engine.StaticMeshComponent",
                "properties": {"StaticMesh": "/Engine/BasicShapes/Cube.Cube"},
            }
        ],
        "graphs": [
            {
                "name": "EventGraph",
                "nodes": [
                    {"id": "begin", "type": "AddEvent|EventBeginPlay", "defaults": {}},
                    {
                        "id": "print",
                        "type": "Development|PrintString",
                        "defaults": {"InString": "Unreal Antigravity Bridge: ARC02 TestCube Active"},
                    },
                ],
                "connections": [
                    {"from": {"node": "begin", "pin": "then"}, "to": {"node": "print", "pin": "execute"}}
                ],
            }
        ],
    }


def interactive_door_spec(name: str = "BP_InteractiveDoor") -> dict[str, Any]:
    """Proximity door benchmark using a native overlap event and explicit rotation."""
    return {
        "name": name,
        "parent_class": "/Script/Engine.Actor",
        "asset_path": ROOT + name,
        "variables": [],
        "components": [
            {
                "name": "DoorMesh",
                "type": "/Script/Engine.StaticMeshComponent",
                "properties": {"StaticMesh": "/Engine/BasicShapes/Cube.Cube"},
            },
            {
                "name": "Proximity",
                "type": "/Script/Engine.BoxComponent",
                "properties": {"BoxExtent": {"x": 180, "y": 180, "z": 180}},
            },
        ],
        "graphs": [
            {
                "name": "EventGraph",
                "nodes": [
                    {"id": "overlap", "type": "AddEvent|Collision|EventActorBeginOverlap", "defaults": {}},
                    {
                        "id": "open",
                        "type": "Transformation|AddActorLocalRotation",
                        "defaults": {"DeltaRotation": "0, 90, 0"},
                    },
                    {
                        "id": "report",
                        "type": "Development|PrintString",
                        "defaults": {"InString": "UAB_DOOR_OPENED"},
                    },
                ],
                "connections": [
                    {"from": {"node": "overlap", "pin": "then"}, "to": {"node": "open", "pin": "execute"}},
                    {"from": {"node": "open", "pin": "then"}, "to": {"node": "report", "pin": "execute"}},
                ],
            }
        ],
    }


def collectible_cube_spec(
    name: str = "BP_ARC02_CollectibleCube",
    folder: str = "/Game/ARC02_Tests/",
) -> dict[str, Any]:
    """Return a multi-event collectible cube Blueprint specification."""
    return {
        "name": name,
        "parent_class": "/Script/Engine.Actor",
        "asset_path": folder + name,
        "variables": [
            {"name": "ScoreValue", "type": "int", "default": 1},
            {"name": "IsCollected", "type": "bool", "default": False},
            {"name": "CubeIndex", "type": "int", "default": 0},
        ],
        "components": [
            {
                "name": "CubeMesh",
                "type": "/Script/Engine.StaticMeshComponent",
                "properties": {
                    "StaticMesh": "/Engine/BasicShapes/Cube.Cube",
                    "CollisionProfileName": "OverlapAllDynamic",
                },
            },
            {
                "name": "RotatingMovement",
                "type": "/Script/Engine.RotatingMovementComponent",
                "properties": {"RotationRate": {"Pitch": 0.0, "Yaw": 90.0, "Roll": 0.0}},
            },
        ],
        "graphs": [
            {
                "name": "EventGraph",
                "nodes": [
                    {"id": "begin", "type": "AddEvent|EventBeginPlay", "defaults": {}},
                    {
                        "id": "print_ready",
                        "type": "Development|PrintString",
                        "defaults": {"InString": "ARC02 Collectible Cube Ready [pickup]"},
                    },
                    {"id": "overlap", "type": "AddEvent|Collision|EventActorBeginOverlap", "defaults": {}},
                    {
                        "id": "print_collect",
                        "type": "Development|PrintString",
                        "defaults": {"InString": "ARC02 Cube Collected! +1 point [pickup] [score]"},
                    },
                    {"id": "destroy", "type": "Actor|K2_DestroyActor", "defaults": {}},
                ],
                "connections": [
                    {
                        "from": {"node": "begin", "pin": "then"},
                        "to": {"node": "print_ready", "pin": "execute"},
                    },
                    {
                        "from": {"node": "overlap", "pin": "then"},
                        "to": {"node": "print_collect", "pin": "execute"},
                    },
                    {
                        "from": {"node": "print_collect", "pin": "then"},
                        "to": {"node": "destroy", "pin": "execute"},
                    },
                ],
            }
        ],
    }


def game_manager_spec(
    name: str = "BP_ARC02_GameManager",
    folder: str = "/Game/ARC02_Tests/",
) -> dict[str, Any]:
    """Return a GameManager Blueprint specification."""
    return {
        "name": name,
        "parent_class": "/Script/Engine.Actor",
        "asset_path": folder + name,
        "variables": [
            {"name": "CurrentScore", "type": "int", "default": 0},
            {"name": "TargetScore", "type": "int", "default": 3},
        ],
        "components": [],
        "graphs": [
            {
                "name": "EventGraph",
                "nodes": [
                    {"id": "begin", "type": "AddEvent|EventBeginPlay", "defaults": {}},
                    {
                        "id": "print_init",
                        "type": "Development|PrintString",
                        "defaults": {"InString": "ARC02 Game Manager Active. 3 Collectibles Spawned [score]"},
                    },
                ],
                "connections": [
                    {"from": {"node": "begin", "pin": "then"}, "to": {"node": "print_init", "pin": "execute"}}
                ],
            }
        ],
    }


def _validate_safe_game_path(path: Any, field: str, *, allow_script: bool = False) -> str:
    require(isinstance(path, str) and bool(path), field, "expected non-empty Unreal path")
    require(not any(bad in path for bad in ("..", "\\", "\x00")), field, "unsafe path characters")
    if allow_script and path.startswith("/Script/"):
        require(
            bool(re.fullmatch(r"/Script/[A-Za-z0-9_]+\.[A-Za-z0-9_]+", path)),
            field,
            "invalid class path",
        )
        return path
    require(
        bool(re.fullmatch(r"/Game(?:/[A-Za-z0-9_]+)+(?:\.[A-Za-z0-9_]+)?", path)),
        field,
        "must be /Game/... path",
    )
    return path


def _json_str_tokens(items: list[Any]) -> set[str]:
    out: set[str] = set()
    for item in items:
        if isinstance(item, list):
            out.update(_json_str_tokens(item))
        elif isinstance(item, str):
            out.add(item)
    return out


def _ast_has_unbounded_while(form: Any) -> bool:
    if not isinstance(form, list) or not form:
        return False
    if (
        form[0] == "while"
        and len(form) >= 2
        and form[1] is True
        and "break" not in _json_str_tokens(form[2:])
    ):
        return True
    return any(_ast_has_unbounded_while(sub) for sub in form if isinstance(sub, list))


def validate_dsl_ast(
    dsl_text: str,
    field: str,
    *,
    expect_head: str | None = None,
    expect_name: str | None = None,
) -> dict[str, Any]:
    """Validate Epic Blueprint Graph DSL syntax, boundedness, and banned constructs."""
    require(isinstance(dsl_text, str) and bool(dsl_text.strip()), field, "DSL text must be non-empty")
    require(len(dsl_text.encode("utf-8")) <= 262144, field, "DSL exceeds 256 KiB bound")
    try:
        tokens = tokenize_dsl(dsl_text, strict=True)
        trees = parse_sexpr(tokens, strict=True)
    except ValueError as exc:
        raise SpecError(field, f"invalid DSL syntax: {exc}") from exc
    require(bool(trees), field, "DSL contains no top-level forms")
    for form in trees:
        require(isinstance(form, list) and len(form) >= 2, field, "top-level form must be a list")
        require(form[0] in {"event", "fn"}, field, f"unsupported top-level form {form[0]!r}")
        if expect_head is not None:
            require(form[0] == expect_head, field, f"expected top-level ({expect_head} ...)")
        if expect_name is not None:
            require(str(form[1]) == expect_name, field, f"expected form name {expect_name!r}")
        require(
            not _ast_has_unbounded_while(form),
            field,
            "unbounded (while true ...) loop without (break)",
        )
    ast = BlueprintParser().parse(dsl_text)
    ast_dict = ast.to_dict()
    call_heads = set(ast_dict["metrics"]["unique_calls"]) | {
        str(item[0]) for item in _json_str_tokens_with_heads(trees)
    }
    for call in call_heads:
        for banned in _BANNED_DSL_CALLS:
            require(banned.lower() not in call.lower(), field, f"banned Blueprint call: {call}")
    return ast_dict


def _json_str_tokens_with_heads(forms: Any) -> list[list[Any]]:
    heads: list[list[Any]] = []
    if isinstance(forms, list) and forms:
        if isinstance(forms[0], str):
            heads.append(forms)
        for item in forms:
            if isinstance(item, list):
                heads.extend(_json_str_tokens_with_heads(item))
    return heads


def _validate_var_entry(var: Any, seen: set[str], field_prefix: str = "variable") -> None:
    keys(
        var,
        (
            "name",
            "type",
            "default",
            "object_class",
            "struct_type",
            "container_type",
            "instance_editable",
            "category",
        ),
        ("name", "type"),
        field_prefix,
    )
    require(
        isinstance(var["name"], str) and bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", var["name"])),
        f"{field_prefix}.name",
        "invalid variable name",
    )
    require(var["name"] not in seen, f"{field_prefix}.name", f"duplicate variable name: {var['name']}")
    seen.add(var["name"])
    vtype = var["type"]
    require(
        isinstance(vtype, str) and vtype in EXTENDED_VAR_TYPES,
        f"{field_prefix}.type",
        f"unsupported type: {vtype}",
    )
    if "container_type" in var and var["container_type"] is not None:
        require(
            var["container_type"] in CONTAINER_TYPES,
            f"{field_prefix}.container_type",
            "invalid container_type",
        )
    if vtype == "object":
        _validate_safe_game_path(var.get("object_class"), f"{field_prefix}.object_class", allow_script=True)
    elif vtype == "struct":
        _validate_safe_game_path(var.get("struct_type"), f"{field_prefix}.struct_type", allow_script=True)
    if "instance_editable" in var:
        require(
            isinstance(var["instance_editable"], bool), f"{field_prefix}.instance_editable", "expected bool"
        )
    if "category" in var:
        require(
            isinstance(var["category"], str) and len(var["category"]) <= 64,
            f"{field_prefix}.category",
            "invalid category",
        )
    if "default" in var:
        default_val = var["default"]
        if vtype == "bool":
            require(isinstance(default_val, bool), f"{field_prefix}.default", "expected bool")
        elif vtype in ("int", "byte"):
            require(type(default_val) is int, f"{field_prefix}.default", "expected int")
        elif vtype == "float":
            require(
                isinstance(default_val, (int, float)) and not isinstance(default_val, bool),
                f"{field_prefix}.default",
                "expected number",
            )
        elif vtype in ("string", "name", "text"):
            require(isinstance(default_val, str), f"{field_prefix}.default", "expected str")


def validate_blueprint_spec(
    spec: dict[str, Any],
    *,
    allowed_roots: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Validate either v1 linear Blueprint spec or v2 rich multi-graph Blueprint IR."""
    if not isinstance(spec, dict):
        raise SpecError("spec", "must be an object")
    if spec.get("version") != 2 and allowed_roots is None:
        return validate_spec(spec)

    keys(
        spec,
        (
            "version",
            "name",
            "parent_class",
            "asset_path",
            "components",
            "variables",
            "functions",
            "dispatchers",
            "interfaces",
            "graphs",
            "referenced_assets",
            "dependencies",
            "expected_behaviour",
        ),
        ("name", "parent_class", "asset_path"),
        "spec",
    )
    require(spec.get("version") in (None, 2), "version", "expected version 2")
    require(
        isinstance(spec["name"], str)
        and bool(re.fullmatch(r"(?:BP|AC|GM|GS|PC|HUD|WBP|BPI)_[A-Za-z0-9_]{1,80}", spec["name"])),
        "name",
        "invalid Blueprint identifier",
    )
    asset_path = _validate_safe_game_path(spec["asset_path"], "asset_path")
    require(asset_path.rsplit("/", 1)[-1] == spec["name"], "asset_path", "asset name must match spec.name")
    roots = allowed_roots if allowed_roots is not None else ("/Game/",)
    if allowed_roots is None:
        require(
            not any(asset_path.startswith(prefix) for prefix in _PROTECTED_PREFIXES),
            "asset_path",
            "asset path is protected",
        )
    else:
        require(any(asset_path.startswith(r) for r in roots), "asset_path", f"must reside under {roots}")

    deps: set[str] = set()
    for dep in spec.get("dependencies", []):
        deps.add(_validate_safe_game_path(dep, "dependencies", allow_script=True))
    for ref_asset in spec.get("referenced_assets", []):
        _validate_safe_game_path(ref_asset, "referenced_assets", allow_script=True)
    for iface in spec.get("interfaces", []):
        _validate_safe_game_path(iface, "interfaces", allow_script=True)

    parent_class = spec["parent_class"]
    require(isinstance(parent_class, str), "parent_class", "must be a string")
    if parent_class not in ALLOWED_PARENT_CLASSES:
        p_norm = _validate_safe_game_path(parent_class, "parent_class")
        require(
            p_norm in deps or parent_class in deps,
            "parent_class",
            "custom parent_class must be declared in dependencies",
        )

    var_names: set[str] = set()
    for var in spec.get("variables", []):
        _validate_var_entry(var, var_names, "variable")

    comp_seen: set[str] = set()
    for comp in spec.get("components", []):
        keys(comp, ("name", "type", "properties", "attach_to"), ("name", "type"), "component")
        require(
            isinstance(comp["name"], str) and bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", comp["name"])),
            "component.name",
            "invalid component name",
        )
        require(comp["name"] not in comp_seen, "component.name", "duplicate component name")
        comp_seen.add(comp["name"])
        require(
            isinstance(comp["type"], str)
            and bool(re.fullmatch(r"/Script/[A-Za-z0-9_]+\.[A-Za-z0-9_]+Component", comp["type"])),
            "component.type",
            "unsupported component type",
        )
        if "attach_to" in comp and comp["attach_to"] is not None:
            require(
                isinstance(comp["attach_to"], str)
                and comp["attach_to"] in comp_seen
                and comp["attach_to"] != comp["name"],
                "component.attach_to",
                "attach_to must reference an earlier declared component in the same Blueprint",
            )
        if "properties" in comp:
            require(isinstance(comp["properties"], dict), "component.properties", "must be an object")
            for pk in comp["properties"]:
                require(
                    isinstance(pk, str) and bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", pk)),
                    "component.property.key",
                    "invalid property key",
                )

    disp_names: set[str] = set()
    for disp in spec.get("dispatchers", []):
        keys(disp, ("name", "params"), ("name",), "dispatcher")
        require(
            isinstance(disp["name"], str) and bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", disp["name"])),
            "dispatcher.name",
            "invalid dispatcher name",
        )
        require(disp["name"] not in disp_names, "dispatcher.name", "duplicate dispatcher name")
        disp_names.add(disp["name"])
        p_seen: set[str] = set()
        for param in disp.get("params", []):
            _validate_var_entry(param, p_seen, "dispatcher.param")

    fn_names: set[str] = set()
    for fn in spec.get("functions", []):
        keys(fn, ("name", "inputs", "outputs", "local_variables", "dsl"), ("name", "dsl"), "function")
        require(
            isinstance(fn["name"], str) and bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", fn["name"])),
            "function.name",
            "invalid function name",
        )
        require(fn["name"] not in fn_names, "function.name", "duplicate function name")
        fn_names.add(fn["name"])
        p_seen = set()
        for param in fn.get("inputs", []):
            _validate_var_entry(param, p_seen, "function.input")
        for param in fn.get("outputs", []):
            _validate_var_entry(param, p_seen, "function.output")
        local_seen: set[str] = set()
        for lvar in fn.get("local_variables", []):
            _validate_var_entry(lvar, local_seen, "function.local_variable")
        validate_dsl_ast(fn["dsl"], f"function.{fn['name']}.dsl", expect_head="fn", expect_name=fn["name"])

    graphs = spec.get("graphs", [])
    require(isinstance(graphs, list), "graphs", "must be a list")
    graph_names: set[str] = set()
    for g in graphs:
        keys(g, ("name", "dsl", "nodes", "connections", "bound_events"), ("name",), "graph")
        require(
            isinstance(g["name"], str) and bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", g["name"])),
            "graph.name",
            "invalid graph name",
        )
        require(g["name"] not in graph_names, "graph.name", "duplicate graph name")
        graph_names.add(g["name"])
        if "dsl" in g and g["dsl"] is not None:
            validate_dsl_ast(g["dsl"], f"graph.{g['name']}.dsl", expect_head="event")
        elif "nodes" in g and "connections" in g:
            linear = {
                "name": "BP_TmpValidate",
                "parent_class": "/Script/Engine.Actor",
                "asset_path": ROOT + "BP_TmpValidate",
                "variables": [],
                "graphs": [{"name": "EventGraph", "nodes": g["nodes"], "connections": g["connections"]}],
            }
            validate_spec(linear)
        else:
            raise SpecError("graph", "graph requires either 'dsl' or 'nodes'+'connections'")
        for be in g.get("bound_events", []):
            keys(be, ("component", "event_name"), ("component", "event_name"), "bound_event")
            require(
                be["component"] in comp_seen, "bound_event.component", "component not defined in Blueprint"
            )
            require(
                isinstance(be["event_name"], str) and bool(be["event_name"]),
                "bound_event.event_name",
                "required",
            )

    return copy.deepcopy(spec)


def verification_actor_spec(
    name: str = "BP_VerificationActor",
    folder: str = "/Game/BlueprintBenchmarks/",
) -> dict[str, Any]:
    """Benchmark A — Basic Actor Blueprint with mesh, int/bool variables, and BeginPlay log."""
    return {
        "version": 2,
        "name": name,
        "parent_class": "/Script/Engine.Actor",
        "asset_path": folder + name,
        "variables": [
            {"name": "VerificationCount", "type": "int", "default": 1, "instance_editable": True},
            {"name": "VerificationEnabled", "type": "bool", "default": True, "instance_editable": True},
        ],
        "components": [
            {
                "name": "DisplayMesh",
                "type": "/Script/Engine.StaticMeshComponent",
                "properties": {"StaticMesh": "/Engine/BasicShapes/Cube.Cube"},
            }
        ],
        "graphs": [
            {
                "name": "EventGraph",
                "dsl": (
                    "(event EventBeginPlay ()\n"
                    "  (if (Variables|Default|GetVerificationEnabled)\n"
                    '    (Development|PrintString :InString "UAB_VERIFICATION_ACTOR_ACTIVE")))\n'
                ),
            }
        ],
        "expected_behaviour": "Spawns with mesh and logs UAB_VERIFICATION_ACTOR_ACTIVE on BeginPlay when enabled.",
    }


def interactive_door_benchmark_spec(
    name: str = "BP_InteractiveDoor",
    folder: str = "/Game/BlueprintBenchmarks/",
) -> dict[str, Any]:
    """Benchmark B — Door Blueprint with frame/panel, open/close state, and repeat-safe toggle."""
    return {
        "version": 2,
        "name": name,
        "parent_class": "/Script/Engine.Actor",
        "asset_path": folder + name,
        "variables": [
            {"name": "IsOpen", "type": "bool", "default": False, "instance_editable": True},
            {"name": "IsLocked", "type": "bool", "default": False, "instance_editable": True},
            {"name": "OpenYaw", "type": "float", "default": 90.0, "instance_editable": True},
        ],
        "components": [
            {
                "name": "DoorFrame",
                "type": "/Script/Engine.StaticMeshComponent",
                "properties": {"StaticMesh": "/Engine/BasicShapes/Cube.Cube"},
            },
            {
                "name": "DoorPanel",
                "type": "/Script/Engine.StaticMeshComponent",
                "attach_to": "DoorFrame",
                "properties": {"StaticMesh": "/Engine/BasicShapes/Cube.Cube"},
            },
            {
                "name": "TriggerBox",
                "type": "/Script/Engine.BoxComponent",
                "attach_to": "DoorFrame",
                "properties": {"BoxExtent": {"x": 180, "y": 180, "z": 180}},
            },
        ],
        "functions": [
            {
                "name": "TryToggleDoor",
                "inputs": [],
                "outputs": [{"name": "Toggled", "type": "bool"}],
                "dsl": (
                    "(fn TryToggleDoor ()\n"
                    "  (if (Variables|Default|GetIsLocked)\n"
                    '    (Development|PrintString :InString "UAB_DOOR_LOCKED" :bPrintToScreen false)\n'
                    "    (return false))\n"
                    "  (bind yaw (Variables|Default|GetOpenYaw))\n"
                    "  (if (Variables|Default|GetIsOpen)\n"
                    "    (Transformation|AddActorLocalRotation :DeltaRotation (Math|Rotator|MakeRotator :Roll 0.0 :Pitch 0.0 :Yaw (- yaw)))\n"
                    "    (Variables|Default|SetIsOpen false)\n"
                    '    (Development|PrintString :InString "UAB_DOOR_CLOSED" :bPrintToScreen false)\n'
                    "    (else\n"
                    "      (Transformation|AddActorLocalRotation :DeltaRotation (Math|Rotator|MakeRotator :Roll 0.0 :Pitch 0.0 :Yaw yaw))\n"
                    "      (Variables|Default|SetIsOpen true)\n"
                    '      (Development|PrintString :InString "UAB_DOOR_OPENED" :bPrintToScreen false)))\n'
                    "  (return true))\n"
                ),
            }
        ],
        "graphs": [
            {
                "name": "EventGraph",
                "dsl": (
                    "(event Collision|EventActorBeginOverlap ()\n"
                    "  (if (and (not (Variables|Default|GetIsLocked)) (not (Variables|Default|GetIsOpen)))\n"
                    "    (Transformation|AddActorLocalRotation :DeltaRotation (Math|Rotator|MakeRotator :Roll 0.0 :Pitch 0.0 :Yaw (Variables|Default|GetOpenYaw)))\n"
                    "    (Variables|Default|SetIsOpen true)\n"
                    '    (Development|PrintString :InString "UAB_DOOR_OPENED" :bPrintToScreen false)))\n'
                ),
            }
        ],
        "expected_behaviour": "Locks cleanly when IsLocked=true; opens once by OpenYaw degrees when unlocked; toggles cleanly without duplicate rotation.",
    }


def health_component_spec(
    name: str = "AC_Health",
    folder: str = "/Game/BlueprintBenchmarks/",
) -> dict[str, Any]:
    """Benchmark C — Reusable ActorComponent health system with clamp, depletion, and reset."""
    return {
        "version": 2,
        "name": name,
        "parent_class": "/Script/Engine.ActorComponent",
        "asset_path": folder + name,
        "variables": [
            {"name": "MaxHealth", "type": "float", "default": 100.0, "instance_editable": True},
            {"name": "CurrentHealth", "type": "float", "default": 100.0, "instance_editable": True},
            {"name": "IsDead", "type": "bool", "default": False, "instance_editable": True},
        ],
        "dispatchers": [{"name": "OnDepleted", "params": []}],
        "functions": [
            {
                "name": "ApplyDamage",
                "inputs": [{"name": "Amount", "type": "float"}],
                "outputs": [{"name": "NewHealth", "type": "float"}],
                "dsl": (
                    "(fn ApplyDamage (Amount)\n"
                    "  (if (or (Variables|Default|GetIsDead) (<= Amount 0.0))\n"
                    "    (return (Variables|Default|GetCurrentHealth)))\n"
                    "  (bind nextHealth (- (Variables|Default|GetCurrentHealth) Amount))\n"
                    "  (if (<= nextHealth 0.0)\n"
                    "    (Variables|Default|SetCurrentHealth 0.0)\n"
                    "    (Variables|Default|SetIsDead true)\n"
                    '    (Development|PrintString :InString "UAB_HEALTH_DEPLETED" :bPrintToScreen false)\n'
                    "    (else\n"
                    "      (Variables|Default|SetCurrentHealth nextHealth)))\n"
                    "  (return (Variables|Default|GetCurrentHealth)))\n"
                ),
            },
            {
                "name": "Heal",
                "inputs": [{"name": "Amount", "type": "float"}],
                "outputs": [{"name": "NewHealth", "type": "float"}],
                "dsl": (
                    "(fn Heal (Amount)\n"
                    "  (if (or (Variables|Default|GetIsDead) (<= Amount 0.0))\n"
                    "    (return (Variables|Default|GetCurrentHealth)))\n"
                    "  (bind maxHp (Variables|Default|GetMaxHealth))\n"
                    "  (bind healed (+ (Variables|Default|GetCurrentHealth) Amount))\n"
                    "  (if (>= healed maxHp)\n"
                    "    (Variables|Default|SetCurrentHealth maxHp)\n"
                    "    (else\n"
                    "      (Variables|Default|SetCurrentHealth healed)))\n"
                    "  (return (Variables|Default|GetCurrentHealth)))\n"
                ),
            },
            {
                "name": "ResetHealth",
                "inputs": [],
                "outputs": [],
                "dsl": (
                    "(fn ResetHealth ()\n"
                    "  (Variables|Default|SetCurrentHealth (Variables|Default|GetMaxHealth))\n"
                    "  (Variables|Default|SetIsDead false)\n"
                    "  (return))\n"
                ),
            },
        ],
        "graphs": [
            {
                "name": "EventGraph",
                "dsl": (
                    "(event EventBeginPlay ()\n"
                    "  (Variables|Default|SetCurrentHealth (Variables|Default|GetMaxHealth))\n"
                    "  (Variables|Default|SetIsDead false))\n"
                ),
            }
        ],
        "expected_behaviour": "Initial health == MaxHealth, ApplyDamage clamps >= 0 and sets IsDead, Heal clamps <= MaxHealth, ResetHealth restores MaxHealth and clears IsDead.",
    }


def collectible_actor_spec(
    name: str = "BP_Collectible",
    folder: str = "/Game/BlueprintBenchmarks/",
) -> dict[str, Any]:
    """Benchmark D — Collectible Blueprint with single-pickup guard and restart reset."""
    return {
        "version": 2,
        "name": name,
        "parent_class": "/Script/Engine.Actor",
        "asset_path": folder + name,
        "variables": [
            {"name": "ScoreValue", "type": "int", "default": 1, "instance_editable": True},
            {"name": "IsCollected", "type": "bool", "default": False, "instance_editable": True},
        ],
        "components": [
            {
                "name": "PickupMesh",
                "type": "/Script/Engine.StaticMeshComponent",
                "properties": {
                    "StaticMesh": "/Engine/BasicShapes/Sphere.Sphere",
                    "BodyInstance": {
                        "collisionEnabled": "NoCollision",
                        "collisionProfileName": "NoCollision",
                    },
                },
            },
            {
                "name": "TriggerVolume",
                "type": "/Script/Engine.SphereComponent",
                "attach_to": "PickupMesh",
                "properties": {
                    "SphereRadius": 90.0,
                    "BodyInstance": {
                        "collisionEnabled": "QueryOnly",
                        "collisionProfileName": "OverlapAllDynamic",
                    },
                },
            },
        ],
        "functions": [
            {
                "name": "ResetCollectible",
                "inputs": [],
                "outputs": [],
                "dsl": (
                    "(fn ResetCollectible ()\n"
                    "  (Variables|Default|SetIsCollected false)\n"
                    "  (Rendering|SetActorHiddenInGame :bNewHidden false)\n"
                    "  (Collision|SetActorEnableCollision :bNewActorEnableCollision true)\n"
                    "  (return))\n"
                ),
            }
        ],
        "graphs": [
            {
                "name": "EventGraph",
                "dsl": (
                    "(event Collision|EventActorBeginOverlap ()\n"
                    "  (if (not (Variables|Default|GetIsCollected))\n"
                    "    (Variables|Default|SetIsCollected true)\n"
                    "    (Rendering|SetActorHiddenInGame :bNewHidden true)\n"
                    "    (Collision|SetActorEnableCollision :bNewActorEnableCollision false)\n"
                    '    (Development|PrintString :InString "UAB_COLLECTIBLE_PICKED")))\n'
                ),
            }
        ],
        "expected_behaviour": "Awards pickup once, hides and disables collision until ResetCollectible restores availability.",
    }
