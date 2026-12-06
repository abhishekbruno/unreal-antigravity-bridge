"""The production fixture must contain a complete, bounded game loop."""

from unreal_antigravity_bridge.automation import arena_benchmark as arena
from unreal_antigravity_bridge.blueprint.parser import parse_sexpr, tokenize_dsl


def test_arena_graph_has_reset_damage_objectives_and_terminal_states():
    code = arena.game_graph()
    trees = parse_sexpr(tokenize_dsl(code, strict=True), strict=True)
    assert {tree[1] for tree in trees} == {"EventBeginPlay", "EventTick"}
    for event in ("UAB_ARENA_RESET", "UAB_ARENA_WIN", "UAB_ARENA_LOSS"):
        assert event in code
    assert "IsInputKeyDown" in code
    assert "SetHealth" in code and "DeltaSeconds" in code
    assert all(f"SetCollected{i}" in code for i in range(1, 4))
    assert ':Key "UAB_STATUS"' in code
    assert "ToString(Float) :InDouble" in code


def test_gameplay_acceptance_requires_all_observed_transitions():
    complete = {key: True for key in arena.REQUIRED_CHECKS}
    assert arena.acceptance_passed(complete)
    for key in arena.REQUIRED_CHECKS:
        assert not arena.acceptance_passed({**complete, key: False})
    assert not arena.acceptance_passed({key: "true" for key in arena.REQUIRED_CHECKS})
