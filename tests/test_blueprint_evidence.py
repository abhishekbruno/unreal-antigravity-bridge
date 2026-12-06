"""Authoring readback must not claim disk reload or gameplay execution."""

from unittest.mock import MagicMock, Mock

from unreal_antigravity_bridge.blueprint import mutation
from unreal_antigravity_bridge.blueprint.spec import example_spec


def test_successful_authoring_does_not_claim_runtime_or_disk_reload(tmp_path, monkeypatch):
    spec = example_spec()
    ref = {"refPath": spec["asset_path"] + "." + spec["name"]}
    session = Mock()
    session.client.transcript = []

    def invoke(owner, name, **args):
        if name == "exists":
            return False
        if name in {"create", "load_asset"}:
            return ref
        if name == "get_parent":
            return {"refPath": spec["parent_class"]}
        if name in {"find_nodes", "get_node_infos"}:
            return []
        return True

    session.invoke.side_effect = invoke
    monkeypatch.setattr(mutation, "identity", lambda *args: {})
    guard = Mock()
    guard.inspect.return_value = {"active_level": "/Game/Test", "dirty": {}}
    monkeypatch.setattr(mutation, "EditorStateGuard", lambda *args, **kwargs: guard)
    monkeypatch.setattr(mutation, "AutoSaveManager", MagicMock())
    monkeypatch.setattr(mutation, "read_graph", lambda *args: ({}, [], ""))
    monkeypatch.setattr(mutation, "compare_graph", lambda *args: {})
    monkeypatch.setattr(mutation, "verify_components", lambda *args: [])
    monkeypatch.setattr(mutation, "verify_variables", lambda *args: [])
    monkeypatch.setattr(mutation, "compile_and_verify", lambda *args: {"compilation_result": "COMPILED"})
    result = mutation.run(
        spec,
        "apply-test",
        session=session,
        project=tmp_path / "Test.uproject",
        engine=tmp_path / "Engine",
        evidence_dir=tmp_path,
    )
    assert result["status"] == "SUCCESS"
    assert result["save_status"] == "SAVED"
    assert result["runtime_verification"] is False
    assert result["reload_verification"] is False
    assert result["editor_readback_verified"] is True
