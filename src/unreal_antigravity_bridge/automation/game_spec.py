"""Structured Unreal Engine Game Specification, dependency validation, and guarded plan generation."""

from __future__ import annotations

import copy
from typing import Any

from unreal_antigravity_bridge.blueprint.spec import (
    collectible_actor_spec,
    health_component_spec,
    interactive_door_benchmark_spec,
    validate_blueprint_spec,
)

GAME_STATES: tuple[str, ...] = ("INITIALIZING", "PLAYING", "WON", "LOST", "RESTARTING")
ALLOWED_UMG_WIDGET_CLASSES: frozenset[str] = frozenset(
    {
        "/Script/UMG.CanvasPanel",
        "/Script/UMG.VerticalBox",
        "/Script/UMG.HorizontalBox",
        "/Script/UMG.Border",
        "/Script/UMG.TextBlock",
    }
)
REQUIRED_CONTROL_ACTIONS: tuple[str, ...] = (
    "move_forward",
    "move_backward",
    "move_left",
    "move_right",
    "look",
    "jump",
    "sprint",
    "interact",
    "restart",
)
REQUIRED_HUD_BINDINGS: tuple[str, ...] = ("HealthText", "CoresText", "ObjectiveText", "StateText")

_SCENE = "editor_toolset.toolsets.scene.SceneTools"
_ACTOR = "editor_toolset.toolsets.actor.ActorTools"
_ASSET = "editor_toolset.toolsets.asset.AssetTools"
_UMG = "UMGToolSet.UMGToolSet"
_CONFIG = "ConfigSettingsToolset.ConfigSettingsToolset"


class GameSpecError(ValueError):
    """Raised when a GameSpec is incomplete, unsafe, or has unresolved dependencies."""


def _require_game_folder(folder: str) -> str:
    if not isinstance(folder, str) or not folder.startswith("/Game/") or ".." in folder:
        raise GameSpecError(f"Game folder must stay inside /Game/: {folder!r}")
    return folder.rstrip("/") + "/"


def _require_game_asset(path: str) -> str:
    if (
        not isinstance(path, str)
        or not path.startswith("/Game/")
        or ".." in path
        or any(ch in path for ch in (" ", "\t", "\n", "\r", "."))
    ):
        raise GameSpecError(f"Game asset path must be a clean /Game/... package path: {path!r}")
    return path


def _vec3_dict(raw: Any, field_name: str) -> dict[str, float]:
    if not isinstance(raw, dict):
        raise GameSpecError(f"{field_name} must be a dict with x, y, z floats")
    out: dict[str, float] = {}
    for axis in ("x", "y", "z"):
        val = raw.get(axis)
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise GameSpecError(f"{field_name}.{axis} must be numeric")
        out[axis] = float(val)
    return out


def validate_game_spec(spec: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize a structured :class:`GameSpec` dictionary."""
    if not isinstance(spec, dict):
        raise GameSpecError("GameSpec must be a JSON object")
    if spec.get("version") != 1:
        raise GameSpecError("GameSpec requires version == 1")

    title = str(spec.get("title") or "").strip()
    if not title or any(ch in title for ch in ("/", "\\", "..")):
        raise GameSpecError(f"Invalid game title: {title!r}")
    genre = str(spec.get("genre") or "").strip()
    if not genre:
        raise GameSpecError("GameSpec requires a non-empty genre")

    folder = _require_game_folder(str(spec.get("folder") or ""))
    level = _require_game_asset(str(spec.get("level") or ""))
    if not level.startswith(folder):
        raise GameSpecError("GameSpec level must live inside the configured game folder")

    camera_raw = spec.get("camera")
    if not isinstance(camera_raw, dict) or camera_raw.get("mode") != "third_person":
        raise GameSpecError("GameSpec requires camera.mode == 'third_person'")
    arm_len = camera_raw.get("spring_arm_length", 360.0)
    if isinstance(arm_len, bool) or not isinstance(arm_len, (int, float)) or arm_len <= 0:
        raise GameSpecError("camera.spring_arm_length must be > 0")
    pitch_offset = camera_raw.get("pitch_offset", -20.0)
    if isinstance(pitch_offset, bool) or not isinstance(pitch_offset, (int, float)):
        raise GameSpecError("camera.pitch_offset must be numeric")
    camera = {
        "mode": "third_person",
        "spring_arm_length": float(arm_len),
        "pitch_offset": float(pitch_offset),
    }

    player_raw = spec.get("player")
    if not isinstance(player_raw, dict):
        raise GameSpecError("GameSpec requires player configuration")
    parent_class = str(player_raw.get("parent_class") or "")
    if parent_class not in ("/Script/Engine.Character", "/Script/Engine.Pawn"):
        raise GameSpecError("player.parent_class must be Character or Pawn")
    bp_name = str(player_raw.get("blueprint_name") or "").strip()
    if not bp_name:
        raise GameSpecError("player.blueprint_name is required")
    walk_speed = player_raw.get("walk_speed", 600.0)
    sprint_speed = player_raw.get("sprint_speed", 950.0)
    if (
        isinstance(walk_speed, bool)
        or not isinstance(walk_speed, (int, float))
        or walk_speed <= 0
        or isinstance(sprint_speed, bool)
        or not isinstance(sprint_speed, (int, float))
        or sprint_speed < walk_speed
    ):
        raise GameSpecError("player speeds must satisfy 0 < walk_speed <= sprint_speed")
    controls = player_raw.get("controls")
    if not isinstance(controls, dict):
        raise GameSpecError("player.controls must be a dict")
    missing_controls = [action for action in REQUIRED_CONTROL_ACTIONS if not controls.get(action)]
    if missing_controls:
        raise GameSpecError("Missing required player control bindings: " + ", ".join(missing_controls))
    player = {
        "blueprint_name": bp_name,
        "parent_class": parent_class,
        "walk_speed": float(walk_speed),
        "sprint_speed": float(sprint_speed),
        "controls": {str(k): str(v) for k, v in controls.items()},
    }

    health_raw = spec.get("health")
    if not isinstance(health_raw, dict):
        raise GameSpecError("GameSpec requires health configuration")
    comp_name = str(health_raw.get("component_name") or "").strip()
    max_hp = health_raw.get("max_health", 100.0)
    init_hp = health_raw.get("initial_health", max_hp)
    hazard_dmg = health_raw.get("hazard_damage", 25.0)
    for num, label in ((max_hp, "max_health"), (init_hp, "initial_health"), (hazard_dmg, "hazard_damage")):
        if isinstance(num, bool) or not isinstance(num, (int, float)) or num <= 0:
            raise GameSpecError(f"health.{label} must be > 0")
    if not comp_name or float(init_hp) > float(max_hp):
        raise GameSpecError("Invalid health component name or initial_health > max_health")
    health = {
        "component_name": comp_name,
        "max_health": float(max_hp),
        "initial_health": float(init_hp),
        "hazard_damage": float(hazard_dmg),
    }

    arena_raw = spec.get("arena")
    if not isinstance(arena_raw, dict):
        raise GameSpecError("GameSpec requires arena configuration")
    bounds = arena_raw.get("bounds")
    if not isinstance(bounds, dict):
        raise GameSpecError("arena.bounds must be a dict")
    for dim in ("width", "depth", "wall_height"):
        val = bounds.get(dim)
        if isinstance(val, bool) or not isinstance(val, (int, float)) or val <= 0:
            raise GameSpecError(f"arena.bounds.{dim} must be > 0")
    player_start = _vec3_dict(arena_raw.get("player_start"), "arena.player_start")
    hazard_raw = arena_raw.get("hazard_zone")
    if not isinstance(hazard_raw, dict):
        raise GameSpecError("arena.hazard_zone must be a dict")
    hazard_loc = _vec3_dict(hazard_raw.get("location"), "arena.hazard_zone.location")
    hazard_scale = _vec3_dict(hazard_raw.get("scale"), "arena.hazard_zone.scale")
    obstacles = arena_raw.get("obstacles", [])
    if not isinstance(obstacles, list) or len(obstacles) < 1:
        raise GameSpecError("arena.obstacles must define at least one obstacle/cover volume")
    norm_obstacles: list[dict[str, Any]] = []
    for idx, obs in enumerate(obstacles):
        if not isinstance(obs, dict) or not obs.get("label"):
            raise GameSpecError(f"arena.obstacles[{idx}] requires a label")
        norm_obstacles.append(
            {
                "label": str(obs["label"]),
                "location": _vec3_dict(obs.get("location"), f"arena.obstacles[{idx}].location"),
                "scale": _vec3_dict(obs.get("scale"), f"arena.obstacles[{idx}].scale"),
            }
        )
    arena = {
        "bounds": {k: float(bounds[k]) for k in ("width", "depth", "wall_height")},
        "player_start": player_start,
        "obstacles": norm_obstacles,
        "hazard_zone": {
            "label": str(hazard_raw.get("label") or "HazardZone"),
            "location": hazard_loc,
            "scale": hazard_scale,
        },
    }

    coll_raw = spec.get("collectibles")
    if not isinstance(coll_raw, dict):
        raise GameSpecError("GameSpec requires collectibles configuration")
    coll_name = str(coll_raw.get("blueprint_name") or "").strip()
    coll_count = coll_raw.get("count")
    coll_locs = coll_raw.get("locations")
    if (
        not coll_name
        or type(coll_count) is not int
        or coll_count < 1
        or not isinstance(coll_locs, list)
        or len(coll_locs) != coll_count
    ):
        raise GameSpecError("collectibles count must match locations list")
    norm_locs = [_vec3_dict(loc, f"collectibles.locations[{idx}]") for idx, loc in enumerate(coll_locs)]
    seen_coords = {(loc["x"], loc["y"], loc["z"]) for loc in norm_locs}
    if len(seen_coords) != len(norm_locs):
        raise GameSpecError("collectibles locations must be distinct")
    collectibles = {
        "blueprint_name": coll_name,
        "count": coll_count,
        "locations": norm_locs,
    }

    door_raw = spec.get("exit_door")
    if not isinstance(door_raw, dict) or not door_raw.get("blueprint_name"):
        raise GameSpecError("GameSpec requires exit_door configuration")
    req_cores = door_raw.get("unlock_requires_collectibles", coll_count)
    open_yaw = door_raw.get("open_yaw", 90.0)
    if (
        type(req_cores) is not int
        or req_cores < 0
        or isinstance(open_yaw, bool)
        or not isinstance(open_yaw, (int, float))
    ):
        raise GameSpecError("Invalid exit_door unlock count or open_yaw")
    exit_door = {
        "blueprint_name": str(door_raw["blueprint_name"]),
        "unlock_requires_collectibles": req_cores,
        "location": _vec3_dict(door_raw.get("location"), "exit_door.location"),
        "open_yaw": float(open_yaw),
    }

    ui_raw = spec.get("ui")
    if not isinstance(ui_raw, dict) or not ui_raw.get("widget_blueprint"):
        raise GameSpecError("GameSpec requires ui.widget_blueprint")
    widgets = ui_raw.get("widgets")
    if not isinstance(widgets, list) or not widgets:
        raise GameSpecError("ui.widgets must define at least one widget")
    seen_widgets: set[str] = set()
    norm_widgets: list[dict[str, Any]] = []
    for idx, w in enumerate(widgets):
        if not isinstance(w, dict):
            raise GameSpecError(f"ui.widgets[{idx}] must be a dict")
        w_name = str(w.get("name") or "").strip()
        w_class = str(w.get("widget_class") or "").strip()
        if not w_name or w_name in seen_widgets:
            raise GameSpecError(f"Duplicate or empty widget name: {w_name!r}")
        if w_class not in ALLOWED_UMG_WIDGET_CLASSES:
            raise GameSpecError(f"Unsupported UMG widget class: {w_class!r}")
        parent = w.get("parent")
        if parent is not None and parent not in seen_widgets:
            raise GameSpecError(f"Widget {w_name!r} references undefined parent {parent!r}")
        seen_widgets.add(w_name)
        item: dict[str, Any] = {
            "name": w_name,
            "widget_class": w_class,
            "is_variable": bool(w.get("is_variable", False)),
        }
        if parent is not None:
            item["parent"] = str(parent)
        if "initial_text" in w:
            item["initial_text"] = str(w["initial_text"])
        norm_widgets.append(item)
    ui = {"widget_blueprint": str(ui_raw["widget_blueprint"]), "widgets": norm_widgets}

    sm_raw = spec.get("state_machine")
    if not isinstance(sm_raw, dict):
        raise GameSpecError("GameSpec requires state_machine")
    states = sm_raw.get("states")
    initial_state = sm_raw.get("initial_state")
    transitions = sm_raw.get("transitions")
    if (
        not isinstance(states, list)
        or not states
        or any(s not in GAME_STATES for s in states)
        or initial_state not in states
        or not isinstance(transitions, list)
        or not transitions
    ):
        raise GameSpecError("state_machine must declare valid GAME_STATES and transitions")
    for tr in transitions:
        if (
            not isinstance(tr, dict)
            or tr.get("from") not in states
            or tr.get("to") not in states
            or not tr.get("trigger")
        ):
            raise GameSpecError(f"Invalid state machine transition: {tr!r}")
    state_machine = {
        "states": list(states),
        "initial_state": str(initial_state),
        "transitions": [copy.deepcopy(tr) for tr in transitions],
    }

    out = {
        "version": 1,
        "title": title,
        "genre": genre,
        "description": str(spec.get("description") or "").strip(),
        "folder": folder,
        "level": level,
        "camera": camera,
        "player": player,
        "health": health,
        "arena": arena,
        "collectibles": collectibles,
        "exit_door": exit_door,
        "ui": ui,
        "state_machine": state_machine,
    }
    validate_game_dependencies(out)
    return out


def validate_game_dependencies(spec: dict[str, Any]) -> dict[str, Any]:
    """Verify cross-asset dependencies and missing-prerequisite invariants for a GameSpec."""
    missing: list[str] = []
    if spec["exit_door"]["unlock_requires_collectibles"] > spec["collectibles"]["count"]:
        missing.append("exit_door requires more collectibles than spawned in arena")
    var_widgets = {w["name"] for w in spec["ui"]["widgets"] if w.get("is_variable")}
    for needed in REQUIRED_HUD_BINDINGS:
        if needed not in var_widgets:
            missing.append(f"HUD widget variable missing: {needed}")
    if "WON" not in spec["state_machine"]["states"] or "LOST" not in spec["state_machine"]["states"]:
        missing.append("Game state machine must include WON and LOST terminal states")
    if missing:
        raise GameSpecError("Game dependency check failed: " + "; ".join(missing))
    return {"valid": True, "missing": []}


def build_game_blueprint_specs(spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Return dependency-ordered Blueprint v2 specs for a validated GameSpec."""
    bp_folder = spec["folder"] + "Blueprints/"
    health_spec = health_component_spec(name=spec["health"]["component_name"], folder=bp_folder)
    for var in health_spec["variables"]:
        if var["name"] in ("MaxHealth", "CurrentHealth"):
            var["default"] = float(spec["health"]["max_health"])

    coll_spec = collectible_actor_spec(name=spec["collectibles"]["blueprint_name"], folder=bp_folder)
    door_spec = interactive_door_benchmark_spec(name=spec["exit_door"]["blueprint_name"], folder=bp_folder)
    for var in door_spec["variables"]:
        if var["name"] == "IsLocked":
            var["default"] = spec["exit_door"]["unlock_requires_collectibles"] > 0
        elif var["name"] == "OpenYaw":
            var["default"] = float(spec["exit_door"]["open_yaw"])

    ordered = [health_spec, coll_spec, door_spec]
    return [validate_blueprint_spec(item, allowed_roots=(bp_folder,)) for item in ordered]


def build_ui_review_proposal(
    spec: dict[str, Any],
    *,
    project: str,
    engine: str,
) -> dict[str, Any]:
    """Build a bounded version-2 MutationPlan proposal creating and saving the HUD Widget Blueprint."""
    validated = validate_game_spec(spec)
    ui_folder = validated["folder"].rstrip("/") + "/UI"
    wbp_name = validated["ui"]["widget_blueprint"]
    wbp_asset = f"{ui_folder}/{wbp_name}"

    ops: list[dict[str, Any]] = [
        {
            "toolset_name": _UMG,
            "tool_name": "CreateWidgetBlueprint",
            "arguments": {
                "folderPath": ui_folder,
                "assetName": wbp_name,
                "parentClass": {"refPath": "/Script/UMG.UserWidget"},
            },
        }
    ]
    posts: list[list[dict[str, Any]]] = [
        [{"toolset_name": _ASSET, "tool_name": "exists", "arguments": {"path": wbp_asset}, "expected": True}]
    ]

    widget_indices: dict[str, int] = {}
    for w in validated["ui"]["widgets"]:
        idx = len(ops)
        args: dict[str, Any] = {
            "widgetBlueprint": {"refPath": "$result:0"},
            "widgetClass": {"refPath": w["widget_class"]},
            "widgetDisplayName": w["name"],
        }
        if w.get("parent"):
            args["parentWidget"] = {"refPath": f"$result:{widget_indices[w['parent']]}.widget"}
        ops.append({"toolset_name": _UMG, "tool_name": "AddWidget", "arguments": args})
        posts.append(
            [
                {
                    "toolset_name": _ASSET,
                    "tool_name": "exists",
                    "arguments": {"path": wbp_asset},
                    "expected": True,
                }
            ]
        )
        widget_indices[w["name"]] = idx

        if w.get("is_variable") and w["widget_class"] != "/Script/UMG.CanvasPanel":
            ops.append(
                {
                    "toolset_name": _UMG,
                    "tool_name": "ToggleWidgetAsVariable",
                    "arguments": {
                        "widgetBlueprint": {"refPath": "$result:0"},
                        "widget": {"refPath": f"$result:{idx}.widget"},
                        "bIsVariable": True,
                    },
                }
            )
            posts.append(
                [
                    {
                        "toolset_name": _ASSET,
                        "tool_name": "exists",
                        "arguments": {"path": wbp_asset},
                        "expected": True,
                    }
                ]
            )

    ops.append(
        {
            "toolset_name": _UMG,
            "tool_name": "CompileWidgetBlueprint",
            "arguments": {"widgetBlueprint": {"refPath": "$result:0"}},
        }
    )
    posts.append(
        [{"toolset_name": _ASSET, "tool_name": "exists", "arguments": {"path": wbp_asset}, "expected": True}]
    )
    ops.append(
        {"toolset_name": _ASSET, "tool_name": "save_assets", "arguments": {"asset_paths": [wbp_asset]}}
    )
    posts.append(
        [
            {
                "toolset_name": _ASSET,
                "tool_name": "is_dirty",
                "arguments": {"asset_path": wbp_asset},
                "expected": False,
            }
        ]
    )

    return {
        "version": 2,
        "project": project,
        "engine": engine,
        "level": validated["level"],
        "operations": ops,
        "postconditions": posts,
    }


def build_arena_geometry_plan(
    spec: dict[str, Any],
    *,
    project: str,
    engine: str,
) -> dict[str, Any]:
    """Build a version-2 guarded MutationPlan creating enclosed arena geometry, obstacles, and hazard zone."""
    validated = validate_game_spec(spec)
    arena = validated["arena"]
    width = arena["bounds"]["width"]
    depth = arena["bounds"]["depth"]
    wall_h = arena["bounds"]["wall_height"]
    half_w = width / 2.0
    half_d = depth / 2.0
    wall_z = wall_h / 2.0
    sx = width / 100.0
    sy = depth / 100.0
    sz_wall = wall_h / 100.0
    zero_rot = {"pitch": 0.0, "yaw": 0.0, "roll": 0.0}

    primitives: list[tuple[str, str, dict[str, float], dict[str, float]]] = [
        (
            "Arena_Floor",
            "/Engine/BasicShapes/Cube.Cube",
            {"x": 0.0, "y": 0.0, "z": -50.0},
            {"x": sx, "y": sy, "z": 1.0},
        ),
        (
            "Arena_Wall_North",
            "/Engine/BasicShapes/Cube.Cube",
            {"x": half_w, "y": 0.0, "z": wall_z},
            {"x": 1.0, "y": sy, "z": sz_wall},
        ),
        (
            "Arena_Wall_South",
            "/Engine/BasicShapes/Cube.Cube",
            {"x": -half_w, "y": 0.0, "z": wall_z},
            {"x": 1.0, "y": sy, "z": sz_wall},
        ),
        (
            "Arena_Wall_East",
            "/Engine/BasicShapes/Cube.Cube",
            {"x": 0.0, "y": half_d, "z": wall_z},
            {"x": sx, "y": 1.0, "z": sz_wall},
        ),
        (
            "Arena_Wall_West",
            "/Engine/BasicShapes/Cube.Cube",
            {"x": 0.0, "y": -half_d, "z": wall_z},
            {"x": sx, "y": 1.0, "z": sz_wall},
        ),
    ]
    for obs in arena["obstacles"]:
        primitives.append((obs["label"], "/Engine/BasicShapes/Cube.Cube", obs["location"], obs["scale"]))
    hz = arena["hazard_zone"]
    primitives.append((hz["label"], "/Engine/BasicShapes/Cube.Cube", hz["location"], hz["scale"]))

    ops: list[dict[str, Any]] = []
    posts: list[list[dict[str, Any]]] = []
    for label, mesh, loc, scale in primitives:
        if len(ops) + 2 >= 20:
            break
        idx = len(ops)
        xform = {"location": loc, "rotation": zero_rot, "scale": scale}
        ops.append(
            {
                "toolset_name": _SCENE,
                "tool_name": "add_to_scene_from_asset",
                "arguments": {"asset_path": mesh, "name": label, "xform": xform},
            }
        )
        posts.append(
            [
                {
                    "toolset_name": _ACTOR,
                    "tool_name": "get_actor_transform",
                    "arguments": {"actor": {"refPath": f"$result:{idx}"}},
                    "expected": xform,
                }
            ]
        )
        ops.append(
            {
                "toolset_name": _ACTOR,
                "tool_name": "set_label",
                "arguments": {"actor": {"refPath": f"$result:{idx}"}, "label": label},
            }
        )
        posts.append(
            [
                {
                    "toolset_name": _ACTOR,
                    "tool_name": "get_label",
                    "arguments": {"actor": {"refPath": f"$result:{idx}"}},
                    "expected": label,
                }
            ]
        )

    ops.append(
        {
            "toolset_name": _ASSET,
            "tool_name": "save_assets",
            "arguments": {"asset_paths": [validated["level"]]},
        }
    )
    posts.append(
        [
            {
                "toolset_name": _ASSET,
                "tool_name": "is_dirty",
                "arguments": {"asset_path": validated["level"]},
                "expected": False,
            }
        ]
    )
    return {
        "version": 2,
        "project": project,
        "engine": engine,
        "level": validated["level"],
        "operations": ops,
        "postconditions": posts,
    }


def sentinel_game_spec(folder: str = "/Game/SentinelGame/") -> dict[str, Any]:
    """Return the validated specification for SentinelGame (third-person arena adventure)."""
    norm_folder = _require_game_folder(folder)
    raw = {
        "version": 1,
        "title": "SentinelGame",
        "genre": "third_person_arena_adventure",
        "description": (
            "Enclosed third-person arena adventure where the player collects 3 energy cores, "
            "avoids a damaging hazard zone using AC_Health, unlocks the E-interactable exit door, "
            "monitors progress in WBP_SentinelHUD, and supports Won/Lost/Restart states."
        ),
        "folder": norm_folder,
        "level": norm_folder + "Maps/SentinelArena",
        "camera": {"mode": "third_person", "spring_arm_length": 360.0, "pitch_offset": -20.0},
        "player": {
            "blueprint_name": "BP_SentinelCharacter",
            "parent_class": "/Script/Engine.Character",
            "walk_speed": 600.0,
            "sprint_speed": 950.0,
            "controls": {
                "move_forward": "W",
                "move_backward": "S",
                "move_left": "A",
                "move_right": "D",
                "look": "MouseXY",
                "jump": "SpaceBar",
                "sprint": "LeftShift",
                "interact": "E",
                "restart": "R",
            },
        },
        "health": {
            "component_name": "AC_Health",
            "max_health": 100.0,
            "initial_health": 100.0,
            "hazard_damage": 35.0,
        },
        "arena": {
            "bounds": {"width": 2400.0, "depth": 2400.0, "wall_height": 300.0},
            "player_start": {"x": -750.0, "y": 0.0, "z": 120.0},
            "obstacles": [
                {
                    "label": "Arena_Obstacle_North",
                    "location": {"x": -100.0, "y": 320.0, "z": 100.0},
                    "scale": {"x": 2.0, "y": 2.0, "z": 2.0},
                },
                {
                    "label": "Arena_Obstacle_South",
                    "location": {"x": 150.0, "y": -320.0, "z": 100.0},
                    "scale": {"x": 2.0, "y": 2.0, "z": 2.0},
                },
            ],
            "hazard_zone": {
                "label": "Sentinel_HazardZone",
                "location": {"x": 0.0, "y": 0.0, "z": 10.0},
                "scale": {"x": 3.5, "y": 3.5, "z": 0.25},
            },
        },
        "collectibles": {
            "blueprint_name": "BP_EnergyCore",
            "count": 3,
            "locations": [
                {"x": -250.0, "y": -450.0, "z": 100.0},
                {"x": 250.0, "y": 450.0, "z": 100.0},
                {"x": 500.0, "y": 0.0, "z": 100.0},
            ],
        },
        "exit_door": {
            "blueprint_name": "BP_ExitDoor",
            "unlock_requires_collectibles": 3,
            "location": {"x": 980.0, "y": 0.0, "z": 100.0},
            "open_yaw": 90.0,
        },
        "ui": {
            "widget_blueprint": "WBP_SentinelHUD",
            "widgets": [
                {"name": "RootCanvas", "widget_class": "/Script/UMG.CanvasPanel"},
                {"name": "HUDBox", "widget_class": "/Script/UMG.VerticalBox", "parent": "RootCanvas"},
                {
                    "name": "HealthText",
                    "widget_class": "/Script/UMG.TextBlock",
                    "parent": "HUDBox",
                    "is_variable": True,
                    "initial_text": "HP: 100 / 100",
                },
                {
                    "name": "CoresText",
                    "widget_class": "/Script/UMG.TextBlock",
                    "parent": "HUDBox",
                    "is_variable": True,
                    "initial_text": "Cores: 0 / 3",
                },
                {
                    "name": "ObjectiveText",
                    "widget_class": "/Script/UMG.TextBlock",
                    "parent": "HUDBox",
                    "is_variable": True,
                    "initial_text": "Objective: Collect 3 Energy Cores",
                },
                {
                    "name": "StateText",
                    "widget_class": "/Script/UMG.TextBlock",
                    "parent": "HUDBox",
                    "is_variable": True,
                    "initial_text": "STATE: PLAYING",
                },
                {
                    "name": "PromptText",
                    "widget_class": "/Script/UMG.TextBlock",
                    "parent": "HUDBox",
                    "is_variable": True,
                    "initial_text": "WASD Move | Shift Sprint | Space Jump | E Interact | R Restart",
                },
            ],
        },
        "state_machine": {
            "states": list(GAME_STATES),
            "initial_state": "INITIALIZING",
            "transitions": [
                {"from": "INITIALIZING", "to": "PLAYING", "trigger": "begin_play_ready"},
                {"from": "PLAYING", "to": "WON", "trigger": "all_cores_collected_and_exit_reached"},
                {"from": "PLAYING", "to": "LOST", "trigger": "health_depleted"},
                {"from": "WON", "to": "RESTARTING", "trigger": "press_restart"},
                {"from": "LOST", "to": "RESTARTING", "trigger": "press_restart"},
                {"from": "PLAYING", "to": "RESTARTING", "trigger": "press_restart"},
                {"from": "RESTARTING", "to": "PLAYING", "trigger": "reset_complete"},
            ],
        },
    }
    return validate_game_spec(raw)


__all__ = [
    "ALLOWED_UMG_WIDGET_CLASSES",
    "GAME_STATES",
    "GameSpecError",
    "REQUIRED_CONTROL_ACTIONS",
    "REQUIRED_HUD_BINDINGS",
    "build_arena_geometry_plan",
    "build_game_blueprint_specs",
    "build_ui_review_proposal",
    "sentinel_game_spec",
    "validate_game_dependencies",
    "validate_game_spec",
]
