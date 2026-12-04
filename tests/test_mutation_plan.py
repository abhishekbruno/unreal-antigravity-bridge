"""Exact-operation authorization and crash-safe replay prevention."""

import hashlib
import json
from unittest.mock import Mock

import pytest

from unreal_antigravity_bridge.errors import MCPError
from unreal_antigravity_bridge.mcp.mutation_plan import MutationPlan

LEVEL = "/Game/BridgeTests/Map"
CALL = {
    "toolset_name": "editor_toolset.toolsets.scene.SceneTools",
    "tool_name": "add_to_scene_from_asset",
    "arguments": {"asset_path": "/Engine/BasicShapes/Cube", "name": "ApprovedCube", "xform": {}},
}


def setup_plan(tmp_path):
    project = tmp_path / "Game.uproject"
    project.write_text("{}")
    saved = tmp_path / "Content/BridgeTests/Map.umap"
    saved.parent.mkdir(parents=True)
    saved.write_bytes(b"saved map baseline")
    engine = tmp_path / "EngineRoot"
    document = {
        "version": 1,
        "project": str(project),
        "engine": str(engine),
        "level": LEVEL,
        "operations": [CALL],
    }
    path = tmp_path / "approved.json"
    raw = json.dumps(document).encode()
    path.write_bytes(raw)
    session = Mock()
    session.invoke.side_effect = lambda toolset, name, **kw: (
        False if name in {"IsPIERunning", "is_dirty"} else LEVEL
    )
    session.tool.return_value = ({}, {"inputSchema": {"type": "object"}})
    session.client.call.return_value = {"content": []}
    return path, hashlib.sha256(raw).hexdigest(), project, engine, session


def test_wrong_digest_never_authorizes(tmp_path):
    path, _, project, engine, _ = setup_plan(tmp_path)
    with pytest.raises(MCPError):
        MutationPlan(path, "0" * 64, project, engine)


@pytest.mark.parametrize(
    "operation",
    [
        {
            "toolset_name": "editor_toolset.toolsets.asset.AssetTools",
            "tool_name": "delete",
            "arguments": {"path": LEVEL},
        },
        {
            "toolset_name": "editor_toolset.toolsets.object.ObjectTools",
            "tool_name": "set_properties",
            "arguments": {"instance": {"refPath": "/Game/Other.Map:PersistentLevel.Actor"}, "values": "{}"},
        },
        {
            "toolset_name": "editor_toolset.toolsets.asset.AssetTools",
            "tool_name": "save_assets",
            "arguments": {"asset_paths": [LEVEL, "/Game/Other"]},
        },
    ],
)
def test_plan_rejects_destructive_or_out_of_scope_tools(tmp_path, operation):
    path, _, project, engine, _ = setup_plan(tmp_path)
    doc = json.loads(path.read_text())
    doc["operations"] = [operation]
    raw = json.dumps(doc).encode()
    path.write_bytes(raw)
    with pytest.raises(MCPError):
        MutationPlan(path, hashlib.sha256(raw).hexdigest(), project, engine)


def test_wrong_process_identity_never_dispatches(tmp_path):
    path, digest, project, engine, session = setup_plan(tmp_path)
    session.verify_identity.side_effect = MCPError("Wrong editor identity")
    with pytest.raises(MCPError):
        MutationPlan(path, digest, project, engine).execute(session, CALL)
    session.client.call.assert_not_called()


def test_exact_call_consumed_once_across_restart(tmp_path):
    path, digest, project, engine, session = setup_plan(tmp_path)
    plan = MutationPlan(path, digest, project, engine)
    plan.execute(session, CALL)
    again = MutationPlan(path, digest, project, engine)
    with pytest.raises(MCPError):
        again.execute(session, CALL)
    assert session.client.call.call_count == 1


def test_altered_arguments_never_dispatch(tmp_path):
    path, digest, project, engine, session = setup_plan(tmp_path)
    plan = MutationPlan(path, digest, project, engine)
    altered = json.loads(json.dumps(CALL))
    altered["arguments"]["name"] = "Unapproved"
    with pytest.raises(MCPError):
        plan.execute(session, altered)
    session.client.call.assert_not_called()


def test_uncertain_dispatch_cannot_replay(tmp_path):
    path, digest, project, engine, session = setup_plan(tmp_path)
    plan = MutationPlan(path, digest, project, engine)
    session.client.call.side_effect = TimeoutError("unknown result")
    with pytest.raises(TimeoutError):
        plan.execute(session, CALL)
    with pytest.raises(MCPError):
        MutationPlan(path, digest, project, engine).execute(session, CALL)
    assert session.client.call.call_count == 1


def test_wrong_level_never_dispatches(tmp_path):
    path, digest, project, engine, session = setup_plan(tmp_path)
    session.invoke.side_effect = lambda *a, **kw: "/Game/Other/Map"
    with pytest.raises(MCPError):
        MutationPlan(path, digest, project, engine).execute(session, CALL)
    session.client.call.assert_not_called()


def test_dirty_initial_level_is_not_modified(tmp_path):
    path, digest, project, engine, session = setup_plan(tmp_path)
    session.invoke.side_effect = lambda toolset, name, **kw: (
        False if name == "IsPIERunning" else True if name == "is_dirty" else LEVEL
    )
    with pytest.raises(MCPError):
        MutationPlan(path, digest, project, engine).execute(session, CALL)
    session.client.call.assert_not_called()


def test_saved_map_snapshot_precedes_dispatch(tmp_path):
    path, digest, project, engine, session = setup_plan(tmp_path)
    plan = MutationPlan(path, digest, project, engine)

    def dispatch(*args):
        assert (plan.directory / (digest + ".umap.snapshot")).read_bytes() == b"saved map baseline"
        return {"content": []}

    session.client.call.side_effect = dispatch
    plan.execute(session, CALL)
