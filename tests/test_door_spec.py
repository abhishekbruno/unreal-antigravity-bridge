import pytest

from unreal_antigravity_bridge.blueprint import spec
from unreal_antigravity_bridge.blueprint.codegen import generate_dsl


def test_door_generates_overlap_rotation_with_explicit_angle():
    door = spec.interactive_door_spec()
    validated = spec.validate_spec(door)
    code = generate_dsl(validated)
    assert "(event Collision|EventActorBeginOverlap" in code
    assert '(Transformation|AddActorLocalRotation :DeltaRotation "0, 90, 0")' in code
    assert "UAB_DOOR_OPENED" in code
    assert door["components"][1]["properties"]["BoxExtent"] == {"x": 180, "y": 180, "z": 180}


@pytest.mark.parametrize("value", ["nan, 90, 0", "0, inf, 0", "0, 90", "0, 9999, 0", True])
def test_door_rejects_invalid_rotation_defaults(value):
    door = spec.interactive_door_spec()
    door["graphs"][0]["nodes"][1]["defaults"]["DeltaRotation"] = value
    with pytest.raises(spec.SpecError):
        spec.validate_spec(door)
