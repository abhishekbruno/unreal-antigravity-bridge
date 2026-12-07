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

    def invoke(toolset, name, **kw):
        if name == "GetWorldState":
            return {
                "schemaVersion": 1,
                "editorSession": "editor-1",
                "worldInstance": "world-1",
                "level": LEVEL,
                "pieRunning": False,
                "singlePackage": True,
                "loadedLevels": [LEVEL],
                "streamingLevelCount": 0,
                "dirtyPackages": [],
            }
        if name in {"IsPIERunning", "is_dirty", "exists"}:
            return False
        if name == "get_properties":
            known = {"StreamingLevels": [], "bUseExternalActors": False, "bUseActorFolders": False}
            return json.dumps({key: known[key] for key in kw["properties"]})
        return LEVEL

    session.invoke.side_effect = invoke
    session.tool.return_value = ({}, {"inputSchema": {"type": "object"}})
    session.client.call.return_value = {"content": []}
    return path, hashlib.sha256(raw).hexdigest(), project, engine, session


def test_wrong_digest_never_authorizes(tmp_path):
    path, _, project, engine, _ = setup_plan(tmp_path)
    with pytest.raises(MCPError):
        MutationPlan(path, "0" * 64, project, engine)


def test_spawn_parent_cannot_escape_snapshot_scope(tmp_path):
    path, _, project, engine, session = setup_plan(tmp_path)
    document = json.loads(path.read_text())
    document["operations"][0]["arguments"]["parent"] = {"refPath": "/Game/Other.Map:PersistentLevel.Actor"}
    raw = json.dumps(document).encode()
    path.write_bytes(raw)
    with pytest.raises(MCPError, match="Parented spawns"):
        MutationPlan(path, hashlib.sha256(raw).hexdigest(), project, engine)
    session.client.call.assert_not_called()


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
    original = session.invoke.side_effect
    session.invoke.side_effect = lambda toolset, name, **kw: (
        True if name == "is_dirty" else original(toolset, name, **kw)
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


@pytest.mark.parametrize("values", [{}, None, {"schemaVersion": 99}])
def test_unproven_world_coverage_never_dispatches(tmp_path, values):
    path, digest, project, engine, session = setup_plan(tmp_path)
    original = session.invoke.side_effect
    session.invoke.side_effect = lambda toolset, name, **kw: (
        values if name == "GetWorldState" else original(toolset, name, **kw)
    )
    with pytest.raises(MCPError, match="world-state"):
        MutationPlan(path, digest, project, engine).execute(session, CALL)
    session.client.call.assert_not_called()


@pytest.mark.parametrize(
    "changes",
    [
        {"singlePackage": False},
        {"streamingLevelCount": 1},
        {"loadedLevels": [LEVEL, "/Game/Sublevel"]},
        {"pieRunning": True},
        {"dirtyPackages": ["/Game/Unrelated"]},
        {"dirtyPackages": None},
    ],
)
def test_external_packages_never_dispatch(tmp_path, changes):
    path, digest, project, engine, session = setup_plan(tmp_path)
    original = session.invoke.side_effect

    def invoke(toolset, name, **kw):
        result = original(toolset, name, **kw)
        if name == "GetWorldState":
            result.update(changes)
        return result

    session.invoke.side_effect = invoke
    with pytest.raises(MCPError):
        MutationPlan(path, digest, project, engine).execute(session, CALL)
    session.client.call.assert_not_called()


def test_partial_plan_cannot_resume_after_world_reload(tmp_path):
    path, _, project, engine, session = setup_plan(tmp_path)
    document = json.loads(path.read_text())
    save = {
        "toolset_name": "editor_toolset.toolsets.asset.AssetTools",
        "tool_name": "save_assets",
        "arguments": {"asset_paths": [LEVEL]},
    }
    document["operations"].append(save)
    raw = json.dumps(document).encode()
    path.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()
    plan = MutationPlan(path, digest, project, engine)
    plan.execute(session, CALL)
    # Same process, same level name and a fresh session are insufficient proof
    # that the previous spawn survived a reload or restart.
    for candidate in (plan, MutationPlan(path, digest, project, engine)):
        with pytest.raises(MCPError, match="reconciliation"):
            candidate.execute(session, save)
    assert session.client.call.call_count == 1


@pytest.mark.parametrize("unsafe_state", [None, "unrelated", "future", "existing", "wrong_result"])
def test_phase_e_multi_op_material_and_actor_pipeline(tmp_path, unsafe_state):
    path, _, project, engine, session = setup_plan(tmp_path)
    mi_asset = "/Game/Materials/MI_PhaseE"
    mi_obj = "/Game/Materials/MI_PhaseE.MI_PhaseE"
    cube_ref = f"{LEVEL}.Map:PersistentLevel.HeroCube_1"
    ops = [
        CALL,
        {
            "toolset_name": "editor_toolset.toolsets.material_instance.MaterialInstanceTools",
            "tool_name": "create",
            "arguments": {
                "folder_path": "/Game/Materials",
                "asset_name": "MI_PhaseE",
                "parent": {"refPath": "/Engine/BasicShapes/BasicShapeMaterial"},
            },
        },
        {
            "toolset_name": "editor_toolset.toolsets.material_instance.MaterialInstanceTools",
            "tool_name": "set_vector_parameter",
            "arguments": {
                "instance": {"refPath": "$result:1"},
                "name": "BaseColor",
                "value": {"r": 0.9, "g": 0.2, "b": 0.1, "a": 1.0},
            },
        },
        {
            "toolset_name": "editor_toolset.toolsets.object.ObjectTools",
            "tool_name": "set_properties",
            "arguments": {
                "instance": {"refPath": "$result:0.StaticMeshComponent0"},
                "values": json.dumps({"OverrideMaterials": [{"refPath": "$result:1"}]}),
            },
        },
        {
            "toolset_name": "editor_toolset.toolsets.actor.ActorTools",
            "tool_name": "add_tag",
            "arguments": {"actor": {"refPath": "$result:0"}, "tag": "PhaseE"},
        },
        {
            "toolset_name": "editor_toolset.toolsets.asset.AssetTools",
            "tool_name": "save_assets",
            "arguments": {"asset_paths": [LEVEL, mi_asset]},
        },
    ]
    postconditions = [
        [
            {
                "toolset_name": "editor_toolset.toolsets.object.ObjectTools",
                "tool_name": "get_properties",
                "arguments": {
                    "instance": {"refPath": "$result:0.StaticMeshComponent0"},
                    "properties": ["StaticMesh"],
                },
                "expected": {"StaticMesh": {"refPath": "/Engine/BasicShapes/Cube.Cube"}},
            }
        ],
        [
            {
                "toolset_name": "editor_toolset.toolsets.material_instance.MaterialInstanceTools",
                "tool_name": "get_scalar_parameter",
                "arguments": {"instance": {"refPath": "$result:1"}, "name": "Roughness"},
                "expected": 0.5,
            }
        ],
        [
            {
                "toolset_name": "editor_toolset.toolsets.material_instance.MaterialInstanceTools",
                "tool_name": "get_vector_parameter",
                "arguments": {"instance": {"refPath": "$result:1"}, "name": "BaseColor"},
                "expected": {"r": 0.9, "g": 0.2, "b": 0.1, "a": 1},
            }
        ],
        [
            {
                "toolset_name": "editor_toolset.toolsets.object.ObjectTools",
                "tool_name": "get_properties",
                "arguments": {
                    "instance": {"refPath": "$result:0.StaticMeshComponent0"},
                    "properties": ["OverrideMaterials"],
                },
                "expected": {"OverrideMaterials": [{"refPath": mi_obj}]},
            }
        ],
        [
            {
                "toolset_name": "editor_toolset.toolsets.actor.ActorTools",
                "tool_name": "get_label",
                "arguments": {"actor": {"refPath": "$result:0"}},
                "expected": "ApprovedCube",
            }
        ],
        [
            {
                "toolset_name": "editor_toolset.toolsets.asset.AssetTools",
                "tool_name": "is_dirty",
                "arguments": {"asset_path": mi_asset},
                "expected": False,
            }
        ],
    ]
    doc = {
        "version": 2,
        "project": str(project),
        "engine": str(engine),
        "level": LEVEL,
        "operations": ops,
        "postconditions": postconditions,
    }
    raw = json.dumps(doc).encode()
    path.write_bytes(raw)
    digest = hashlib.sha256(raw).hexdigest()

    base_invoke = session.invoke.side_effect
    material_vec = {"r": 0.0, "g": 0.0, "b": 0.0, "a": 1.0}
    override_mats: list[dict[str, str]] = []
    dirty_packages = []

    def invoke(toolset, tool_name, **kw):
        if tool_name == "GetWorldState":
            return {**base_invoke(toolset, tool_name, **kw), "dirtyPackages": list(dirty_packages)}
        if tool_name == "exists":
            return unsafe_state == "existing"
        if tool_name == "get_properties":
            if kw["properties"] == ["StaticMesh"]:
                return json.dumps({"StaticMesh": {"refPath": "/Engine/BasicShapes/Cube.Cube"}})
            if kw["properties"] == ["OverrideMaterials"]:
                return json.dumps({"OverrideMaterials": override_mats})
        if tool_name == "get_scalar_parameter":
            return 0.5
        if tool_name == "get_vector_parameter":
            return dict(material_vec)
        if tool_name == "get_label":
            return "ApprovedCube"
        return base_invoke(toolset, tool_name, **kw)

    session.invoke.side_effect = invoke
    dispatched_calls: list[dict] = []

    def dispatch(method, payload):
        assert method == "call_tool"
        dispatched_calls.append(payload)
        if payload["tool_name"] == "add_to_scene_from_asset":
            if unsafe_state == "future":
                dirty_packages.append(mi_asset)
            return {"content": [{"type": "text", "text": json.dumps({"returnValue": {"refPath": cube_ref}})}]}
        if payload["tool_name"] == "create":
            dirty_packages.append(mi_asset)
            if unsafe_state == "unrelated":
                dirty_packages.append("/Game/UserWork")
            result_path = "/Game/Other.Other" if unsafe_state == "wrong_result" else mi_obj
            return {
                "content": [{"type": "text", "text": json.dumps({"returnValue": {"refPath": result_path}})}]
            }
        if payload["tool_name"] == "save_assets":
            dirty_packages.clear()
        if payload["tool_name"] == "set_vector_parameter":
            material_vec.update(payload["arguments"]["value"])
        if payload["tool_name"] == "set_properties":
            override_mats[:] = json.loads(payload["arguments"]["values"])["OverrideMaterials"]
        return {"content": []}

    session.client.call.side_effect = dispatch

    plan = MutationPlan(path, digest, project, engine)
    if unsafe_state:
        with pytest.raises(MCPError, match="Unrelated dirty|proven absent"):
            for op in ops:
                plan.execute(session, op)
                plan.reconcile(session)
        assert len(dispatched_calls) == (1 if unsafe_state in {"future", "existing"} else 2)
        return
    for op in ops:
        plan.execute(session, op)
        state = plan.reconcile(session)
    assert state["status"] == "complete"
    assert dispatched_calls[2]["arguments"]["instance"]["refPath"] == mi_obj
    assert dispatched_calls[3]["arguments"]["instance"]["refPath"] == f"{cube_ref}.StaticMeshComponent0"
    assert json.loads(dispatched_calls[3]["arguments"]["values"]) == {
        "OverrideMaterials": [{"refPath": mi_obj}]
    }
    assert dispatched_calls[4]["arguments"]["actor"]["refPath"] == cube_ref
    assert dispatched_calls[5]["arguments"]["asset_paths"] == [LEVEL, mi_asset]


@pytest.mark.parametrize(
    "bad_op",
    [
        {
            "toolset_name": "editor_toolset.toolsets.material_instance.MaterialInstanceTools",
            "tool_name": "set_vector_parameter",
            "arguments": {
                "instance": {"refPath": "/Game/Unrelated/MI_Other.MI_Other"},
                "name": "BaseColor",
                "value": {"r": 1, "g": 0, "b": 0, "a": 1},
            },
        },
        {
            "toolset_name": "editor_toolset.toolsets.material_instance.MaterialInstanceTools",
            "tool_name": "create",
            "arguments": {
                "folder_path": "/Engine/Forbidden",
                "asset_name": "MI_Evil",
                "parent": {"refPath": "/Engine/BasicShapes/BasicShapeMaterial"},
            },
        },
        {
            "toolset_name": "editor_toolset.toolsets.actor.ActorTools",
            "tool_name": "add_tag",
            "arguments": {"actor": {"refPath": "$result:0"}, "tag": "SelfRef"},
        },
        {
            "toolset_name": "editor_toolset.toolsets.asset.AssetTools",
            "tool_name": "save_assets",
            "arguments": {"asset_paths": ["/Game/Unrelated/Asset"]},
        },
    ],
)
def test_out_of_scope_material_and_future_refs_rejected(tmp_path, bad_op):
    path, _, project, engine, _ = setup_plan(tmp_path)
    doc = json.loads(path.read_text())
    doc["operations"] = [bad_op]
    raw = json.dumps(doc).encode()
    path.write_bytes(raw)
    with pytest.raises(MCPError):
        MutationPlan(path, hashlib.sha256(raw).hexdigest(), project, engine)
