"""Tests for unified orchestration, compatible binary reuse, port allocation, and routing."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from unreal_antigravity_bridge.errors import MCPError
from unreal_antigravity_bridge.orchestrator import WorkflowOrchestrator, classify_intent


def _make_engine(root: Path, build_id: str = "55116800") -> Path:
    (root / "Engine/Build").mkdir(parents=True, exist_ok=True)
    (root / "Engine/Build/Build.version").write_text("{}", encoding="utf-8")
    (root / "Engine/Binaries/Win64").mkdir(parents=True, exist_ok=True)
    (root / "Engine/Binaries/Win64/UnrealEditor.exe").write_bytes(b"MZ")
    (root / "Engine/Binaries/Win64/UnrealEditor.modules").write_text(
        json.dumps({"BuildId": build_id}), encoding="utf-8"
    )
    return root


def _make_repo_bundle(root: Path) -> Path:
    src = root / "unreal/AntigravityWorldState/Source/AntigravityWorldState/Private"
    src.mkdir(parents=True, exist_ok=True)
    (src / "Toolset.cpp").write_text("// world state\n", encoding="utf-8")
    return root


def test_classify_intent_routes_capabilities_deterministically():
    scene = classify_intent("Create a 5-cube pyramid with lighting and custom material")
    assert scene.primary == "scene"
    assert scene.mutates_scene is True
    bp = classify_intent("Create an interactive door blueprint and compile it")
    assert bp.primary == "blueprint"
    assert bp.mutates_blueprints is True
    game = classify_intent("Build a playable survival game with combat, enemies, health and UI")
    assert game.primary == "gameplay"
    assert game.runs_playtest is True
    rec = classify_intent("Recover and reconcile the interrupted build")
    assert rec.primary == "recover"


def test_discover_or_initialize_creates_new_project_and_enables_loopback(tmp_path):
    engine = _make_engine(tmp_path / "UE_5.8")
    adapter = Mock()
    adapter.resolve_engine_root.return_value = engine
    adapter.parse_uproject_descriptor.side_effect = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))
    orch = WorkflowOrchestrator(adapter=adapter, bundle_root=tmp_path)

    proj = tmp_path / "FreshGame/FreshGame.uproject"
    res = orch.discover_or_initialize_project(proj, engine_root=engine)
    assert res["created"] is True
    assert proj.is_file()
    assert (proj.parent / "Config/DefaultEngine.ini").is_file()
    assert "DefaultBindAddress=127.0.0.1" in (proj.parent / "Config/DefaultEngine.ini").read_text()


def test_sync_world_state_plugin_reuses_matching_binary_and_rejects_mismatch(tmp_path):
    engine = _make_engine(tmp_path / "UE_5.8", build_id="55116800")
    bundle = _make_repo_bundle(tmp_path / "repo")
    donor = tmp_path / "Donor"
    donor.mkdir()
    (donor / "Donor.uproject").write_text("{}", encoding="utf-8")
    donor_plugin = donor / "Plugins/AntigravityWorldState"
    (donor_plugin / "Binaries/Win64").mkdir(parents=True)
    (donor_plugin / "Binaries/Win64/UnrealEditor-AntigravityWorldState.dll").write_bytes(b"DLL")
    (donor_plugin / "Binaries/Win64/UnrealEditor.modules").write_text(
        json.dumps({"BuildId": "55116800"}), encoding="utf-8"
    )
    (donor_plugin / "Source/AntigravityWorldState/Private").mkdir(parents=True)
    (donor_plugin / "Source/AntigravityWorldState/Private/Toolset.cpp").write_text(
        "// world state\n", encoding="utf-8"
    )

    target = tmp_path / "Target/Target.uproject"
    target.parent.mkdir()
    target.write_text(json.dumps({"FileVersion": 3, "Plugins": []}), encoding="utf-8")

    orch = WorkflowOrchestrator(adapter=Mock(), bundle_root=bundle)
    reused = orch.sync_world_state_plugin(target, engine, donor_projects=[donor])
    assert reused["status"] == "reused"
    assert (
        target.parent / "Plugins/AntigravityWorldState/Binaries/Win64/UnrealEditor-AntigravityWorldState.dll"
    ).is_file()
    assert any(p["Name"] == "AntigravityWorldState" for p in json.loads(target.read_text())["Plugins"])

    # Incompatible BuildId must not blindly copy binary from any donor or sibling.
    other = tmp_path / "Other/Other.uproject"
    other.parent.mkdir()
    other.write_text(json.dumps({"FileVersion": 3, "Plugins": []}), encoding="utf-8")
    mismatched_engine = _make_engine(tmp_path / "UE_5.9", build_id="99999999")
    mismatch = orch.sync_world_state_plugin(other, mismatched_engine, donor_projects=[donor])
    assert mismatch["status"] == "build_required"


def test_find_project_editor_reuses_running_instance_without_duplicate_launch(tmp_path):
    engine = _make_engine(tmp_path / "UE_5.8")
    proj = tmp_path / "Cube/Cube.uproject"
    proj.parent.mkdir()
    proj.write_text("{}", encoding="utf-8")

    adapter = Mock()
    adapter.resolve_engine_root.return_value = engine
    adapter.resolve_editor_executable.return_value = engine / "Engine/Binaries/Win64/UnrealEditor.exe"
    adapter.find_running_editor_processes.return_value = [
        {
            "pid": 18236,
            "executable": str(engine / "Engine/Binaries/Win64/UnrealEditor.exe"),
            "cmdline": f'"{engine / "Engine/Binaries/Win64/UnrealEditor.exe"}" "{proj}" -ModelContextProtocolPort=51022',
        }
    ]
    adapter.is_port_in_use.return_value = True
    adapter.verify_project_identity.return_value = True

    orch = WorkflowOrchestrator(adapter=adapter, bundle_root=tmp_path)
    with patch("unreal_antigravity_bridge.orchestrator.UnrealSession") as mock_session_cls:
        mock_sess = Mock()
        mock_sess.names = ["SceneTools", "AssetTools"]
        mock_session_cls.return_value = mock_sess
        res = orch.ensure_editor_session(proj, engine)

    assert res["reused_existing"] is True
    assert res["launched"] is False
    assert res["port"] == 51022
    adapter.launch_editor.assert_not_called()


def test_rebind_gateway_backs_up_antigravity_config_and_reports_reload_requirement(tmp_path):
    engine = _make_engine(tmp_path / "UE_5.8")
    proj = tmp_path / "Cube/Cube.uproject"
    proj.parent.mkdir()
    proj.write_text("{}", encoding="utf-8")
    fake_global = tmp_path / ".gemini/config"
    fake_global.mkdir(parents=True)
    cfg = fake_global / "config.json"
    cfg.write_text(json.dumps({"plugins": {}}), encoding="utf-8")

    orch = WorkflowOrchestrator(adapter=Mock(), bundle_root=tmp_path)
    with patch("unreal_antigravity_bridge.orchestrator.antigravity_global_dir", return_value=fake_global):
        res = orch.rebind_gateway(proj, engine, "http://127.0.0.1:51022/mcp", update_antigravity_config=True)
    assert res["requires_host_reload"] is True
    saved = json.loads(cfg.read_text(encoding="utf-8"))
    vars_dict = saved["plugins"]["unreal-antigravity-bridge"]["mcp"]["unreal-antigravity-bridge_unreal-mcp"][
        "variables"
    ]
    assert vars_dict["UNREAL_ENDPOINT"] == "http://127.0.0.1:51022/mcp"
    assert list(fake_global.glob("config.json.backup-*"))


def test_ensure_saved_level_routes_temp_and_dirty_states_safely(tmp_path):
    proj = tmp_path / "Cube/Cube.uproject"
    proj.parent.mkdir()
    proj.write_text("{}", encoding="utf-8")
    broker = Mock()
    session = Mock()
    session.invoke.return_value = False

    orch = WorkflowOrchestrator(adapter=Mock(), bundle_root=tmp_path)

    broker.world_status.return_value = {
        "level": "/Temp/Untitled_1",
        "world_clean": False,
        "dirty_packages": [],
    }
    broker.bootstrap_level.return_value = {"status": "bootstrapped", "level": "/Game/Antigravity/MainLevel"}
    res_boot = orch.ensure_saved_level(session, broker, proj)
    assert res_boot["status"] == "bootstrapped"
    broker.bootstrap_level.assert_called_once()

    broker.world_status.return_value = {
        "level": "/Game/Existing",
        "world_clean": False,
        "dirty_packages": ["/Game/Existing"],
    }
    broker.resolve_dirty_level.return_value = {"status": "saved", "dirty": False}
    res_dirty = orch.ensure_saved_level(session, broker, proj)
    assert res_dirty["status"] == "saved"
    broker.resolve_dirty_level.assert_called_once_with(session)


def test_bounded_recover_reconciles_ready_and_halts_on_blocked(tmp_path):
    broker = Mock()
    session = Mock()
    broker.inspect.return_value = {"status": "requires_reconciliation"}
    broker.reconcile_proposal.return_value = {"status": "complete"}
    assert WorkflowOrchestrator.bounded_recover(broker, "a" * 32, session)["status"] == "complete"

    broker.inspect.return_value = {"status": "blocked", "error": "Timeout uncertain"}
    halt = WorkflowOrchestrator.bounded_recover(broker, "b" * 32, session)
    assert halt["status"] == "halted_for_operator"


def test_verify_persistence_validates_umap_clean_world_and_actors(tmp_path):
    proj = tmp_path / "Game/Game.uproject"
    umap = tmp_path / "Game/Content/Maps/Main.umap"
    umap.parent.mkdir(parents=True)
    proj.write_text("{}", encoding="utf-8")
    umap.write_bytes(b"saved umap")

    session = Mock()

    def invoke_clean(owner, tool_name, **kw):
        if tool_name == "GetWorldState":
            return {
                "schemaVersion": 1,
                "editorSession": "E1",
                "worldInstance": "W1",
                "level": "/Game/Maps/Main",
                "pieRunning": False,
                "singlePackage": True,
                "loadedLevels": ["/Game/Maps/Main"],
                "streamingLevelCount": 0,
                "dirtyPackages": [],
            }
        if tool_name == "is_dirty":
            return False
        if tool_name == "find_actors":
            return [{"refPath": "/Game/Maps/Main.Main:PersistentLevel.StaticMeshActor_1"}]
        if tool_name == "get_label":
            return "Pyramid_Base_01"
        return None

    session.invoke.side_effect = invoke_clean
    res = WorkflowOrchestrator.verify_persistence(
        session, proj, tmp_path / "Engine", "/Game/Maps/Main", expected_labels=["Pyramid_Base_01"]
    )
    assert res["status"] == "verified"
    assert res["umap_bytes"] == len(b"saved umap")

    def invoke_dirty(owner, tool_name, **kw):
        if tool_name == "GetWorldState":
            return {
                "schemaVersion": 1,
                "editorSession": "E1",
                "worldInstance": "W1",
                "level": "/Game/Maps/Main",
                "pieRunning": False,
                "singlePackage": True,
                "loadedLevels": ["/Game/Maps/Main"],
                "streamingLevelCount": 0,
                "dirtyPackages": ["/Game/Maps/Main"],
            }
        return False

    session.invoke.side_effect = invoke_dirty
    with pytest.raises(MCPError, match="unsaved"):
        WorkflowOrchestrator.verify_persistence(session, proj, tmp_path / "Engine", "/Game/Maps/Main")
