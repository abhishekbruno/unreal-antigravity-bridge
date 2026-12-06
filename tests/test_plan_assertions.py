"""An approved assertion must never provide a path to an unapproved mutation."""

from copy import deepcopy
from unittest.mock import Mock

import pytest

from unreal_antigravity_bridge.errors import MCPError
from unreal_antigravity_bridge.mcp.plan_assertions import validate_assertions, verify_assertions

LEVEL = "/Game/Bridge/Map"
CHECK = {
    "toolset_name": "editor_toolset.toolsets.object.ObjectTools",
    "tool_name": "get_properties",
    "arguments": {"instance": {"refPath": LEVEL + ".Map:PersistentLevel.Cube"}, "properties": ["visible"]},
    "expected": {"visible": True},
}


@pytest.mark.parametrize("groups", [None, [], [[]], [[{}]]])
def test_missing_assertions_are_rejected(groups):
    with pytest.raises(MCPError):
        validate_assertions(groups, 1, LEVEL)


@pytest.mark.parametrize(
    "change",
    [
        {"tool_name": "set_properties"},
        {"arguments": {"instance": {"refPath": "/Game/Unrelated.Map:PersistentLevel.Cube"}}},
        {"toolset_name": "arbitrary.Toolset"},
    ],
)
def test_mutation_and_unrelated_object_assertions_are_rejected(change):
    check = deepcopy(CHECK)
    check.update(change)
    with pytest.raises(MCPError):
        validate_assertions([[check]], 1, LEVEL)


def test_native_property_json_is_compared_as_data():
    session = Mock()
    session.invoke.return_value = '{"visible":true}'
    verify_assertions(session, [[CHECK]])
    session.invoke.return_value = '{"visible":1}'
    with pytest.raises(MCPError):
        verify_assertions(session, [[CHECK]])


def test_spawn_result_reference_is_bound_to_approved_level():
    check = deepcopy(CHECK)
    check["arguments"]["instance"] = {"refPath": "$result:0"}
    validate_assertions([[check]], 1, LEVEL)
    session = Mock()
    session.invoke.return_value = '{"visible":true}'
    verify_assertions(session, [[check]], [{"refPath": LEVEL + ".Map:PersistentLevel.Spawned"}], LEVEL)
    assert session.invoke.call_args.kwargs["instance"]["refPath"].endswith(".Spawned")
    with pytest.raises(MCPError):
        verify_assertions(session, [[check]], [{"refPath": "/Game/Other.Map:PersistentLevel.Spawned"}], LEVEL)


def test_future_result_cannot_be_used_in_postcondition():
    check = deepcopy(CHECK)
    check["arguments"]["instance"] = {"refPath": "$result:1"}
    with pytest.raises(MCPError):
        validate_assertions([[check]], 1, LEVEL)


def test_component_subobject_result_reference_resolves_within_level():
    check = {
        "toolset_name": "editor_toolset.toolsets.object.ObjectTools",
        "tool_name": "get_properties",
        "arguments": {
            "instance": {"refPath": "$result:0.StaticMeshComponent0"},
            "properties": ["StaticMesh"],
        },
        "expected": {"StaticMesh": {"refPath": "/Engine/BasicShapes/Cube.Cube"}},
    }
    validate_assertions([[check]], 1, LEVEL)
    session = Mock()
    session.invoke.return_value = '{"StaticMesh":{"refPath":"/Engine/BasicShapes/Cube.Cube"}}'
    verify_assertions(session, [[check]], [{"refPath": LEVEL + ".Map:PersistentLevel.Cube_1"}], LEVEL)
    assert (
        session.invoke.call_args.kwargs["instance"]["refPath"]
        == LEVEL + ".Map:PersistentLevel.Cube_1.StaticMeshComponent0"
    )


def test_integer_valued_floats_match_unreal_json_without_equating_bool():
    check = {
        "toolset_name": "editor_toolset.toolsets.actor.ActorTools",
        "tool_name": "get_actor_transform",
        "arguments": {"actor": {"refPath": "$result:0"}},
        "expected": {
            "location": {"x": -60.0, "y": 0.0, "z": 50.0},
            "rotation": {"pitch": 0.0, "yaw": 0.0, "roll": 0.0},
            "scale": {"x": 1.0, "y": 1.0, "z": 1.0},
        },
    }
    session = Mock()
    session.invoke.return_value = {
        "location": {"x": -60, "y": 0, "z": 50},
        "rotation": {"pitch": 0, "yaw": 0, "roll": 0},
        "scale": {"x": 1, "y": 1, "z": 1},
    }
    verify_assertions(session, [[check]], [{"refPath": LEVEL + ".Map:PersistentLevel.Cube_1"}], LEVEL)


def test_material_instance_postcondition_requires_plan_created_asset():
    check = {
        "toolset_name": "editor_toolset.toolsets.material_instance.MaterialInstanceTools",
        "tool_name": "get_scalar_parameter",
        "arguments": {"instance": {"refPath": "$result:0"}, "name": "Roughness"},
        "expected": 0.25,
    }
    validate_assertions([[check]], 1, LEVEL, allowed_assets={"/Game/Materials/MI_Test"})
    session = Mock()
    session.invoke.return_value = 0.25
    verify_assertions(
        session,
        [[check]],
        [{"refPath": "/Game/Materials/MI_Test.MI_Test"}],
        LEVEL,
        allowed_assets={"/Game/Materials/MI_Test"},
    )
    with pytest.raises(MCPError, match="outside the approved level"):
        verify_assertions(
            session,
            [[check]],
            [{"refPath": "/Game/Other/MI_Evil.MI_Evil"}],
            LEVEL,
            allowed_assets={"/Game/Materials/MI_Test"},
        )
    explicit_bad = deepcopy(check)
    explicit_bad["arguments"]["instance"] = {"refPath": "/Game/Other/MI_Evil.MI_Evil"}
    with pytest.raises(MCPError, match="outside approved level"):
        validate_assertions([[explicit_bad]], 1, LEVEL, allowed_assets={"/Game/Materials/MI_Test"})
