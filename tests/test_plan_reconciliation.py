"""Recovery must prove earlier edits without replaying an uncertain operation."""

import hashlib
import json

import pytest

from test_mutation_plan import CALL, LEVEL, setup_plan
from unreal_antigravity_bridge.errors import MCPError
from unreal_antigravity_bridge.mcp.mutation_plan import MutationPlan

ACTOR = {"refPath": LEVEL + ".Map:PersistentLevel.ApprovedCube"}


def recovery_plan(tmp_path):
    path, _, project, engine, session = setup_plan(tmp_path)
    doc = json.loads(path.read_text())
    doc["version"] = 2
    save = {
        "toolset_name": "editor_toolset.toolsets.asset.AssetTools",
        "tool_name": "save_assets",
        "arguments": {"asset_paths": [LEVEL]},
    }
    doc["operations"].append(save)
    label = {
        "toolset_name": "editor_toolset.toolsets.actor.ActorTools",
        "tool_name": "get_label",
        "arguments": {"actor": ACTOR},
        "expected": "ApprovedCube",
    }
    doc["postconditions"] = [
        [label],
        [
            {
                "toolset_name": "editor_toolset.toolsets.asset.AssetTools",
                "tool_name": "is_dirty",
                "arguments": {"asset_path": LEVEL},
                "expected": False,
            },
        ],
    ]
    raw = json.dumps(doc).encode()
    path.write_bytes(raw)
    plan = MutationPlan(path, hashlib.sha256(raw).hexdigest(), project, engine)
    original = session.invoke.side_effect
    session.invoke.side_effect = lambda toolset, name, **kw: (
        "ApprovedCube" if name == "get_label" else original(toolset, name, **kw)
    )
    return plan, session, save


def test_reconciliation_allows_next_operation_without_replaying_first(tmp_path):
    plan, session, save = recovery_plan(tmp_path)
    plan.execute(session, CALL)
    with pytest.raises(MCPError):
        plan.execute(session, save)
    assert plan.reconcile(session)["status"] == "ready"
    assert session.client.call.call_count == 1
    plan.execute(session, save)
    assert plan.reconcile(session)["status"] == "complete"
    assert session.client.call.call_count == 2
    with pytest.raises(MCPError):
        plan.execute(session, save)


@pytest.mark.parametrize("changed", ["editorSession", "worldInstance"])
def test_reconciliation_refuses_editor_restart_or_same_process_map_reload(tmp_path, changed):
    plan, session, _ = recovery_plan(tmp_path)
    plan.execute(session, CALL)
    original = session.invoke.side_effect

    def invoke(toolset, name, **kw):
        result = original(toolset, name, **kw)
        if name == "GetWorldState":
            result[changed] = "replacement"
        return result

    session.invoke.side_effect = invoke
    with pytest.raises(MCPError, match="Editor/world changed"):
        plan.reconcile(session)
    assert session.client.call.call_count == 1


def test_verified_state_is_rechecked_before_next_dispatch(tmp_path):
    plan, session, save = recovery_plan(tmp_path)
    plan.execute(session, CALL)
    plan.reconcile(session)
    original = session.invoke.side_effect
    session.invoke.side_effect = lambda toolset, name, **kw: (
        "ChangedByUser" if name == "get_label" else original(toolset, name, **kw)
    )
    with pytest.raises(MCPError, match="postcondition differs"):
        plan.execute(session, save)
    assert session.client.call.call_count == 1


def test_timeout_cannot_be_reconciled_or_replayed(tmp_path):
    plan, session, _ = recovery_plan(tmp_path)
    session.client.call.side_effect = TimeoutError("result unknown")
    with pytest.raises(TimeoutError):
        plan.execute(session, CALL)
    with pytest.raises(MCPError, match="Uncertain"):
        plan.reconcile(session)
    assert session.client.call.call_count == 1


@pytest.mark.parametrize("references", [None, {}, [], [None, None]])
def test_invalid_result_journal_refuses_dispatch(tmp_path, references):
    plan, session, save = recovery_plan(tmp_path)
    plan.execute(session, CALL)
    plan.reconcile(session)
    state = json.loads(plan.journal.read_text())
    state["results"] = references
    plan.journal.write_text(json.dumps(state))
    with pytest.raises(MCPError, match="Result journal"):
        plan.execute(session, save)
    assert session.client.call.call_count == 1
