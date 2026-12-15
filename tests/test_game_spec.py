"""Tests for structured GameSpec validation, dependencies, guarded UI/scene proposals, and orchestration."""

from __future__ import annotations

import copy
import json
from unittest.mock import Mock

import pytest

from unreal_antigravity_bridge.automation.game_spec import (
    GAME_STATES,
    GameSpecError,
    build_arena_geometry_plan,
    build_game_blueprint_specs,
    build_ui_review_proposal,
    sentinel_game_spec,
    validate_game_spec,
)
from unreal_antigravity_bridge.mcp.operator_review import OperatorReview
from unreal_antigravity_bridge.orchestrator import WorkflowOrchestrator


def test_sentinel_game_spec_validates_with_all_subsystems():
    spec = sentinel_game_spec()
    assert spec["title"] == "SentinelGame"
    assert spec["level"] == "/Game/SentinelGame/Maps/SentinelArena"
    assert spec["camera"]["mode"] == "third_person"
    assert spec["collectibles"]["count"] == 3
    assert tuple(spec["state_machine"]["states"]) == GAME_STATES
    bps = build_game_blueprint_specs(spec)
    assert [b["name"] for b in bps] == ["AC_Health", "BP_EnergyCore", "BP_ExitDoor"]


def test_game_spec_rejects_missing_controls_duplicate_spawns_and_bad_ui():
    bad = sentinel_game_spec()
    del bad["player"]["controls"]["interact"]
    with pytest.raises(GameSpecError, match="interact"):
        validate_game_spec(bad)

    bad_coords = sentinel_game_spec()
    bad_coords["collectibles"]["locations"][1] = dict(bad_coords["collectibles"]["locations"][0])
    with pytest.raises(GameSpecError, match="distinct"):
        validate_game_spec(bad_coords)

    bad_unlock = sentinel_game_spec()
    bad_unlock["exit_door"]["unlock_requires_collectibles"] = 5
    with pytest.raises(GameSpecError, match="more collectibles"):
        validate_game_spec(bad_unlock)

    bad_ui = sentinel_game_spec()
    bad_ui["ui"]["widgets"] = [w for w in bad_ui["ui"]["widgets"] if w["name"] != "StateText"]
    with pytest.raises(GameSpecError, match="StateText"):
        validate_game_spec(bad_ui)

    bad_parent = sentinel_game_spec()
    bad_parent["ui"]["widgets"][1]["parent"] = "MissingCanvas"
    with pytest.raises(GameSpecError, match="MissingCanvas"):
        validate_game_spec(bad_parent)

    bad_state = sentinel_game_spec()
    bad_state["state_machine"]["states"] = ["INITIALIZING", "PLAYING", "LOST", "RESTARTING"]
    bad_state["state_machine"]["transitions"] = [{"from": "INITIALIZING", "to": "PLAYING", "trigger": "go"}]
    with pytest.raises(GameSpecError, match="WON"):
        validate_game_spec(bad_state)


def test_build_ui_and_arena_plans_pass_operator_review_validation(tmp_path, monkeypatch):
    monkeypatch.setenv("UAB_EVIDENCE_DIR", str(tmp_path / "evidence"))
    project = tmp_path / "SentinelGame.uproject"
    project.write_text("{}", encoding="utf-8")
    umap = tmp_path / "Content/SentinelGame/Maps/SentinelArena.umap"
    umap.parent.mkdir(parents=True)
    umap.write_bytes(b"clean umap")
    engine = tmp_path / "UE_5.8"
    engine.mkdir()

    spec = sentinel_game_spec()
    ui_plan = build_ui_review_proposal(spec, project=str(project), engine=str(engine))
    arena_plan = build_arena_geometry_plan(spec, project=str(project), engine=str(engine))
    assert 1 <= len(ui_plan["operations"]) <= 20
    assert 1 <= len(arena_plan["operations"]) <= 20
    assert ui_plan["operations"][0]["arguments"]["folderPath"] == "/Game/SentinelGame/UI"

    session = Mock()
    session.tool.return_value = ({}, {"inputSchema": {"type": "object"}})
    session.invoke.side_effect = lambda ts, tn, **_kw: (
        {
            "schemaVersion": 1,
            "editorSession": "E1",
            "worldInstance": "W1",
            "level": spec["level"],
            "pieRunning": False,
            "singlePackage": True,
            "loadedLevels": [spec["level"]],
            "streamingLevelCount": 0,
            "dirtyPackages": [],
        }
        if tn == "GetWorldState"
        else False
    )
    review = OperatorReview(project, engine)
    proposed_ui = review.propose(ui_plan, session=session)
    proposed_arena = review.propose(arena_plan, session=session)
    assert proposed_ui["status"] == "awaiting_review"
    assert proposed_arena["status"] == "awaiting_review"


def test_orchestrator_plan_game_integrates_dependencies_and_review_batches(tmp_path):
    project = tmp_path / "SentinelGame.uproject"
    engine = tmp_path / "UE_5.8"
    plan = WorkflowOrchestrator.plan_game(sentinel_game_spec(), project, engine)
    assert plan["dependencies"]["valid"] is True
    assert len(plan["blueprint_specs"]) == 3
    assert set(plan["review_plans"]) == {"arena_geometry", "hud_widget"}
    assert json.loads(json.dumps(copy.deepcopy(plan)))["spec"]["title"] == "SentinelGame"
