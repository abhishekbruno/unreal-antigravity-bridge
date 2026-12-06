"""Bounded declarative Actor Blueprint subset validator and reference specifications."""

from __future__ import annotations

import copy
import re
from typing import Any

from unreal_antigravity_bridge.errors import SpecValidationError

SpecError = SpecValidationError

ALLOWED_ROOTS = ("/Game/AntigravityBridgeTests/Blueprints/", "/Game/ARC02_Tests/")
ROOT = "/Game/AntigravityBridgeTests/Blueprints/"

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
