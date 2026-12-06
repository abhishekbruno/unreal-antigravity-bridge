"""Only an out-of-band human review can release a frozen scene proposal."""

import json
import sqlite3

import pytest

from test_plan_reconciliation import recovery_plan
from unreal_antigravity_bridge.errors import MCPError
from unreal_antigravity_bridge.mcp.operator_review import OperatorReview


def fixture(tmp_path, decision):
    plan, session, _ = recovery_plan(tmp_path)
    document = json.loads((tmp_path / "approved.json").read_text())
    broker = OperatorReview(plan.project, plan.engine, reviewer=decision)
    proposal = broker.propose(document)
    return broker, proposal, session


def test_proposal_and_rejection_never_dispatch(tmp_path):
    broker, proposal, session = fixture(tmp_path, lambda preview: False)
    session.client.call.assert_not_called()
    assert broker.review_and_execute(proposal["id"], session)["status"] == "rejected"
    session.client.call.assert_not_called()
    with pytest.raises(MCPError):
        broker.review_and_execute(proposal["id"], session)


def test_human_approval_dispatches_exact_plan_once(tmp_path):
    previews = []
    broker, proposal, session = fixture(tmp_path, lambda preview: previews.append(preview) or True)
    result = broker.review_and_execute(proposal["id"], session)
    assert result["status"] == "complete"
    assert session.client.call.call_count == 2
    assert proposal["sha256"] in previews[0]
    assert '"save_assets"' in previews[0]
    with pytest.raises(MCPError):
        broker.review_and_execute(proposal["id"], session)
    assert session.client.call.call_count == 2


def test_editing_proposal_during_review_cannot_change_approved_operations(tmp_path):
    broker, proposal, session = fixture(tmp_path, lambda preview: True)

    def tamper(preview):
        (broker.directory / (proposal["id"] + ".json")).write_text("{}")
        return True

    broker.reviewer = tamper
    with pytest.raises(MCPError):
        broker.review_and_execute(proposal["id"], session)
    session.client.call.assert_not_called()


def test_changed_world_after_review_invalidates_approval(tmp_path):
    broker, proposal, session = fixture(tmp_path, lambda preview: True)
    original = session.invoke.side_effect

    def approve(preview):
        def changed(owner, name, **args):
            result = original(owner, name, **args)
            if name == "GetWorldState":
                result["worldInstance"] = "different"
            return result

        session.invoke.side_effect = changed
        return True

    broker.reviewer = approve
    with pytest.raises(MCPError):
        broker.review_and_execute(proposal["id"], session)
    session.client.call.assert_not_called()


def test_uncertain_dispatch_cannot_be_reviewed_again(tmp_path):
    broker, proposal, session = fixture(tmp_path, lambda preview: True)
    session.client.call.side_effect = TimeoutError("unknown outcome")
    with pytest.raises(TimeoutError):
        broker.review_and_execute(proposal["id"], session)
    with pytest.raises(MCPError):
        broker.review_and_execute(proposal["id"], session)
    assert session.client.call.call_count == 1


def test_dirty_world_refused_before_operator_prompt(tmp_path):
    prompted = []
    broker, proposal, session = fixture(tmp_path, lambda preview: prompted.append(preview) or True)
    original = session.invoke.side_effect

    def dirty(owner, name, **args):
        value = original(owner, name, **args)
        if name == "GetWorldState":
            value["dirtyPackages"] = [value["level"]]
        return value

    session.invoke.side_effect = dirty
    with pytest.raises(MCPError):
        broker.review_and_execute(proposal["id"], session)
    assert prompted == []
    session.client.call.assert_not_called()


def test_model_supplied_approval_flag_is_rejected(tmp_path):
    broker, _, _ = fixture(tmp_path, lambda preview: True)
    doc = json.loads((tmp_path / "approved.json").read_text())
    doc["approved"] = True
    with pytest.raises(MCPError):
        broker.propose(doc)


def test_world_change_at_first_dispatch_still_invalidates_human_approval(tmp_path):
    broker, proposal, session = fixture(tmp_path, lambda preview: True)
    original = session.invoke.side_effect
    reads = 0

    def changed(owner, name, **args):
        nonlocal reads
        result = original(owner, name, **args)
        if name == "GetWorldState":
            reads += 1
            if reads >= 3:
                result["worldInstance"] = "replacement_after_review"
        return result

    session.invoke.side_effect = changed
    with pytest.raises(MCPError):
        broker.review_and_execute(proposal["id"], session)
    session.client.call.assert_not_called()


def test_expired_proposal_never_opens_review(tmp_path):
    prompted = []
    broker, proposal, session = fixture(tmp_path, lambda preview: prompted.append(preview) or True)
    with sqlite3.connect(broker.database) as db:
        db.execute("UPDATE proposals SET created=0")
    with pytest.raises(MCPError, match="expired"):
        broker.review_and_execute(proposal["id"], session)
    assert prompted == []
    assert broker.inspect(proposal["id"])["status"] == "blocked"
    session.client.call.assert_not_called()


def test_ui_failure_never_authorizes(tmp_path):
    def failed_ui(preview):
        raise RuntimeError("No interactive desktop")

    broker, proposal, session = fixture(tmp_path, failed_ui)
    with pytest.raises(RuntimeError):
        broker.review_and_execute(proposal["id"], session)
    session.client.call.assert_not_called()


def test_decoupled_multi_op_plan_executes_under_one_approval(tmp_path):
    plan, session, _ = recovery_plan(tmp_path)
    doc = json.loads((tmp_path / "approved.json").read_text())
    names = ["Pyramid_Base_01", "Pyramid_Base_02", "Pyramid_Base_03", "Pyramid_Base_04", "Pyramid_Top_01"]
    doc["operations"] = [
        {
            "toolset_name": "editor_toolset.toolsets.scene.SceneTools",
            "tool_name": "add_to_scene_from_asset",
            "arguments": {
                "asset_path": "/Engine/BasicShapes/Cube",
                "name": actor_name,
                "xform": {"location": {"x": idx * 100, "y": 0, "z": 50}},
            },
        }
        for idx, actor_name in enumerate(names)
    ]
    doc["postconditions"] = [
        [
            {
                "toolset_name": "editor_toolset.toolsets.actor.ActorTools",
                "tool_name": "get_label",
                "arguments": {"actor": {"refPath": f"$result:{idx}"}},
                "expected": actor_name,
            }
        ]
        for idx, actor_name in enumerate(names)
    ]
    broker = OperatorReview(plan.project, plan.engine, reviewer=lambda preview: True)
    proposal = broker.propose(doc, session=session)
    assert proposal["ready_for_review"] is True
    assert proposal["operations"] == 5

    # Simulate Unreal marking the approved level dirty once operation 0 spawns into it.
    dirty_after_first = False
    call_idx = 0

    def fake_call(name, payload):
        nonlocal dirty_after_first, call_idx
        dirty_after_first = True
        idx = call_idx
        call_idx += 1
        return {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(
                        {
                            "returnValue": {
                                "refPath": f"{plan.level}.Map:PersistentLevel.StaticMeshActor_{idx}"
                            }
                        }
                    ),
                }
            ]
        }

    def fake_invoke(owner, name, **args):
        if name == "GetWorldState":
            return {
                "schemaVersion": 1,
                "editorSession": "E1",
                "worldInstance": "W1",
                "level": plan.level,
                "pieRunning": False,
                "singlePackage": True,
                "loadedLevels": [plan.level],
                "streamingLevelCount": 0,
                "dirtyPackages": [plan.level] if dirty_after_first else [],
            }
        if name == "is_dirty":
            return dirty_after_first
        if name == "IsPIERunning":
            return False
        if name == "get_current_level":
            return plan.level
        if name == "get_label":
            ref = args["actor"]["refPath"]
            actor_idx = int(ref.rsplit("_", 1)[-1])
            return names[actor_idx]
        raise AssertionError(f"Unexpected invoke: {owner}.{name}")

    session.client.call.side_effect = fake_call
    session.invoke.side_effect = fake_invoke

    with pytest.raises(MCPError, match="not in operator-approved"):
        broker.execute_approved(proposal["id"], session)
    session.client.call.assert_not_called()

    approval = broker.request_approval(proposal["id"], session)
    assert approval["status"] == "approved"
    assert broker.inspect(proposal["id"])["status"] == "approved"

    execution = broker.execute_approved(proposal["id"], session)
    assert execution["status"] == "complete"
    assert execution["executed"] == 5
    assert session.client.call.call_count == 5
    status = broker.inspect(proposal["id"])
    assert status["status"] == "complete"
    assert status["next_operation"] == 5
    assert status["snapshot_exists"] is True


def test_interrupted_postcondition_reconciles_and_resumes_without_replay(tmp_path):
    plan, session, _ = recovery_plan(tmp_path)
    doc = json.loads((tmp_path / "approved.json").read_text())
    broker = OperatorReview(plan.project, plan.engine, reviewer=lambda preview: True)
    proposal = broker.propose(doc)
    assert broker.request_approval(proposal["id"], session)["status"] == "approved"

    original = session.invoke.side_effect
    fail_label = True

    def invoke(owner, name, **args):
        if name == "get_label" and fail_label:
            return "StaleBeforeReconcile"
        return original(owner, name, **args)

    session.invoke.side_effect = invoke
    with pytest.raises(MCPError, match="postcondition differs"):
        broker.execute_approved(proposal["id"], session)
    assert session.client.call.call_count == 1
    assert broker.inspect(proposal["id"])["status"] == "requires_reconciliation"

    fail_label = False
    rec = broker.reconcile_proposal(proposal["id"], session)
    assert rec["status"] == "approved"
    assert rec["next_operation"] == 1
    assert session.client.call.call_count == 1

    resumed = broker.execute_approved(proposal["id"], session)
    assert resumed["status"] == "complete"
    assert resumed["executed"] == 1
    assert session.client.call.call_count == 2


def test_uncertain_dispatch_blocks_reconcile_and_execute(tmp_path):
    broker, proposal, session = fixture(tmp_path, lambda preview: True)
    assert broker.request_approval(proposal["id"], session)["status"] == "approved"
    session.client.call.side_effect = TimeoutError("ambiguous transport timeout")
    with pytest.raises(TimeoutError):
        broker.execute_approved(proposal["id"], session)
    assert broker.inspect(proposal["id"])["status"] == "blocked"
    with pytest.raises(MCPError):
        broker.reconcile_proposal(proposal["id"], session)
    with pytest.raises(MCPError):
        broker.execute_approved(proposal["id"], session)


@pytest.mark.parametrize("choice", ["cancel", "save", "discard"])
def test_dirty_level_resolution_requires_explicit_operator_choice(tmp_path, choice):
    plan, session, _ = recovery_plan(tmp_path)
    level = plan.level
    is_dirty_flag = True

    def invoke(owner, name, **args):
        nonlocal is_dirty_flag
        if name == "GetWorldState":
            return {
                "schemaVersion": 1,
                "editorSession": "E1",
                "worldInstance": "W1",
                "level": level,
                "pieRunning": False,
                "singlePackage": True,
                "loadedLevels": [level],
                "streamingLevelCount": 0,
                "dirtyPackages": [level] if is_dirty_flag else [],
            }
        if name == "get_current_level":
            return level
        if name == "is_dirty":
            return is_dirty_flag
        if name in {"save_assets", "load_level"}:
            is_dirty_flag = False
            return True
        raise AssertionError(f"Unexpected call {owner}.{name}")

    session.invoke.side_effect = invoke
    broker = OperatorReview(plan.project, plan.engine, dirty_reviewer=lambda details: choice)
    assert broker.world_status(session)["world_clean"] is False
    result = broker.resolve_dirty_level(session)
    if choice == "cancel":
        assert result == {"status": "cancelled", "level": level, "dirty": True}
        assert is_dirty_flag is True
    elif choice == "save":
        assert result == {"status": "saved", "level": level, "dirty": False}
    else:
        assert result == {"status": "discarded", "level": level, "dirty": False}


def test_bootstrap_level_creates_saves_loads_and_sets_startup_map(tmp_path):
    plan, session, _ = recovery_plan(tmp_path)
    target = "/Game/Antigravity/BootstrappedMap"
    current = "/Temp/Untitled_1"
    created_umap = plan.project.parent / "Content/Antigravity/BootstrappedMap.umap"
    calls = []

    def invoke(owner, name, **args):
        nonlocal current
        calls.append((name, args))
        if name == "IsPIERunning":
            return False
        if name == "GetWorldState":
            return {
                "schemaVersion": 1,
                "editorSession": "E1",
                "worldInstance": "W1" if current == "/Temp/Untitled_1" else "W2",
                "level": current,
                "pieRunning": False,
                "singlePackage": current == target,
                "loadedLevels": [current],
                "streamingLevelCount": 0,
                "dirtyPackages": [],
            }
        if name == "exists":
            if args["path"] == "/Engine/Maps/Templates/Template_Default":
                return True
            if args["path"] == target:
                return created_umap.exists()
            return False
        if name == "list_folders":
            return ["/Game/"]
        if name == "create_folder":
            created_umap.parent.mkdir(parents=True, exist_ok=True)
            return True
        if name == "duplicate":
            created_umap.parent.mkdir(parents=True, exist_ok=True)
            created_umap.write_bytes(b"bootstrapped map")
            return True
        if name == "save_assets":
            return True
        if name == "load_level":
            current = args["level_path"]
            return True
        if name == "get_current_level":
            return current
        if name == "is_dirty":
            return args["asset_path"] != target
        if name in {"SetSectionProperties", "SaveSection"}:
            return True
        raise AssertionError(f"Unexpected call {owner}.{name}")

    session.invoke.side_effect = invoke
    broker = OperatorReview(
        plan.project,
        plan.engine,
        bootstrap_reviewer=lambda details: False,
    )
    rejected = broker.bootstrap_level(session, target, set_startup_map=True)
    assert rejected == {"status": "rejected", "level": target, "created": False}
    assert not created_umap.exists()

    broker.bootstrap_reviewer = lambda details: True
    res = broker.bootstrap_level(session, target, set_startup_map=True)
    assert res["status"] == "bootstrapped"
    assert res["created"] is True
    assert res["single_package"] is True
    assert res["startup_map_configured"] is True
    assert created_umap.is_file()
    assert any(n == "SaveSection" for n, _ in calls)

    # Re-running against an already existing map must refuse cleanly to protect user work.
    with pytest.raises(MCPError, match="already exists"):
        broker.bootstrap_level(session, target)


def test_bootstrap_refuses_dirty_project_packages_before_prompt(tmp_path):
    plan, session, _ = recovery_plan(tmp_path)
    prompted = []

    def invoke(owner, name, **args):
        if name == "IsPIERunning":
            return False
        if name == "GetWorldState":
            return {
                "schemaVersion": 1,
                "editorSession": "E1",
                "worldInstance": "W1",
                "level": "/Temp/Untitled_1",
                "pieRunning": False,
                "singlePackage": False,
                "loadedLevels": ["/Temp/Untitled_1"],
                "streamingLevelCount": 0,
                "dirtyPackages": ["/Game/ExistingDirty"],
            }
        return False

    session.invoke.side_effect = invoke
    broker = OperatorReview(
        plan.project, plan.engine, bootstrap_reviewer=lambda d: prompted.append(d) or True
    )
    with pytest.raises(MCPError, match="Unsaved changes"):
        broker.bootstrap_level(session, "/Game/Fresh/Map")
    assert prompted == []


def test_set_startup_map_requires_clean_disk_map_and_human_confirmation(tmp_path):
    plan, session, _ = recovery_plan(tmp_path)
    calls = []

    def invoke(owner, name, **args):
        calls.append(name)
        if name == "exists":
            return True
        return name != "is_dirty"

    session.invoke.side_effect = invoke
    broker = OperatorReview(plan.project, plan.engine, startup_reviewer=lambda d: False)
    assert broker.set_startup_map(session, plan.level)["status"] == "rejected"
    assert "SetSectionProperties" not in calls

    broker.startup_reviewer = lambda d: True
    res = broker.set_startup_map(session, plan.level)
    assert res == {"status": "configured", "level": plan.level, "configured": True}
    assert "SaveSection" in calls
