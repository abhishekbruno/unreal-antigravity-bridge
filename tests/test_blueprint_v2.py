"""Tests for Phase 1 rich Blueprint IR, validation, codegen, inspection, and recovery."""

from __future__ import annotations

import copy
import json
from unittest.mock import Mock

import pytest

from unreal_antigravity_bridge.blueprint import (
    collectible_actor_spec,
    compile_and_verify,
    generate_program_dsl,
    health_component_spec,
    interactive_door_benchmark_spec,
    parse_compiler_diagnostics,
    summarize_blueprint,
    validate_blueprint_spec,
    verification_actor_spec,
)
from unreal_antigravity_bridge.blueprint import mutation as blueprint_mutation
from unreal_antigravity_bridge.blueprint.spec import SpecError, validate_dsl_ast
from unreal_antigravity_bridge.orchestrator import WorkflowOrchestrator


@pytest.mark.parametrize(
    "factory",
    [
        verification_actor_spec,
        interactive_door_benchmark_spec,
        health_component_spec,
        collectible_actor_spec,
    ],
)
def test_benchmark_specs_validate_and_generate_deterministic_dsl(factory):
    spec = factory()
    validated = validate_blueprint_spec(spec)
    assert validated["version"] == 2
    dsls_a = generate_program_dsl(validated)
    dsls_b = generate_program_dsl(copy.deepcopy(validated))
    assert dsls_a == dsls_b
    assert "EventGraph" in dsls_a


@pytest.mark.parametrize(
    "bad_dsl",
    [
        '(event EventBeginPlay (ExecutePython "print(1)"))',
        '(event EventBeginPlay (while true (Development|PrintString "loop")))',
        "(event Unbalanced",
        "",
    ],
)
def test_dsl_ast_rejects_banned_unbounded_or_malformed_scripts(bad_dsl):
    with pytest.raises(SpecError):
        validate_dsl_ast(bad_dsl, "graph.EventGraph.dsl")


def test_validate_blueprint_spec_rejects_duplicate_and_bad_component_parent():
    spec = interactive_door_benchmark_spec()
    bad_parent = copy.deepcopy(spec)
    bad_parent["components"][0]["attach_to"] = "NonExistent"
    with pytest.raises(SpecError, match="attach_to"):
        validate_blueprint_spec(bad_parent)

    dup_fn = copy.deepcopy(spec)
    dup_fn["functions"].append(copy.deepcopy(dup_fn["functions"][0]))
    with pytest.raises(SpecError, match="duplicate function"):
        validate_blueprint_spec(dup_fn)


def test_parse_compiler_diagnostics_classifies_graph_node_and_pin():
    diag = parse_compiler_diagnostics(
        "Graph 'EventGraph': Node Development|PrintString missing pin 'InString'"
    )
    assert diag["affected_graph"] == "EventGraph"
    assert diag["affected_node"] == "Development|PrintString"
    assert diag["affected_pin"] == "InString"
    assert diag["error_kind"] == "UNKNOWN_NODE_OR_PIN"


def test_v2_blueprint_mutation_bounded_recovery_and_layout(tmp_path):
    project = tmp_path / "Game.uproject"
    project.write_text("{}", encoding="utf-8")
    engine = tmp_path / "UE_5.8"
    engine.mkdir()

    spec = health_component_spec()
    broken = copy.deepcopy(spec)
    broken["functions"][0]["dsl"] = "(fn ApplyDamage (Amount)\n  (Unknown|BrokenNode)\n  (return 0.0))\n"

    calls: list[tuple[str, str]] = []
    compiles = {"n": 0}
    created = {"done": False}
    bp_ref = {"refPath": "/Game/BlueprintBenchmarks/AC_Health.AC_Health"}

    session = Mock()
    session.verify_identity.return_value = {"mcp_log_entries": ["Engine Version: 5.8.4"]}
    session.client.transcript = []

    def invoke(toolset, tool_name, **kw):
        calls.append((toolset, tool_name))
        if tool_name in {"get_current_level"}:
            return "/Game/Main"
        if tool_name == "exists":
            return created["done"]
        if tool_name in {"is_dirty", "IsPIERunning"}:
            return False
        if tool_name == "create":
            created["done"] = True
            return bp_ref
        if tool_name == "load_asset":
            return bp_ref
        if tool_name == "get_parent":
            return {"refPath": "/Script/Engine.ActorComponent"}
        if tool_name == "add_function_graph":
            return {"refPath": f"{bp_ref['refPath']}:{kw['graph_name']}"}
        if tool_name == "get_graph":
            return {"refPath": f"{bp_ref['refPath']}:{kw['graph_name']}"}
        if tool_name == "find_nodes":
            return [
                {"refPath": f"{bp_ref['refPath']}:EventGraph.Node_0"},
                {"refPath": f"{bp_ref['refPath']}:EventGraph.Node_1"},
            ]
        if tool_name == "get_node_infos":
            return []
        if tool_name == "add_event_dispatcher":
            return {"refPath": f"{bp_ref['refPath']}:{kw['name']}"}
        if tool_name == "list_event_dispatchers":
            return [{"refPath": f"{bp_ref['refPath']}:OnDepleted"}]
        if tool_name == "list_variables":
            return ["MaxHealth", "CurrentHealth", "IsDead"]
        if tool_name == "list_functions":
            return [{"name": "ApplyDamage"}, {"name": "Heal"}, {"name": "ResetHealth"}]
        if tool_name == "list_events":
            return [{"name": "EventBeginPlay"}]
        if tool_name == "list_graphs":
            return [{"refPath": f"{bp_ref['refPath']}:EventGraph"}]
        if tool_name == "get_default_object":
            return {"refPath": f"{bp_ref['refPath']}.Default__AC_Health_C"}
        if tool_name == "get_properties":
            known = {"MaxHealth": 100.0, "CurrentHealth": 100.0, "IsDead": False}
            return json.dumps({k: known[k] for k in kw["properties"] if k in known})
        if tool_name == "read_graph_dsl":
            g = kw["graph"]["refPath"].rsplit(":", 1)[-1]
            for fn in spec["functions"]:
                if fn["name"] == g:
                    return fn["dsl"]
            return spec["graphs"][0]["dsl"]
        if tool_name == "compile_blueprint":
            compiles["n"] += 1
            if compiles["n"] == 2:
                raise RuntimeError("Graph 'ApplyDamage': Node Unknown|BrokenNode does not exist")
            return True
        if tool_name == "get_class":
            return {"refPath": "/Game/BlueprintBenchmarks/AC_Health.AC_Health_C"}
        return True

    session.invoke.side_effect = invoke

    res = blueprint_mutation.run(
        broken,
        mode="apply-test",
        session=session,
        project=project,
        engine=engine,
        evidence_dir=tmp_path / "ev",
        correction_callback=lambda _cur, _ver: copy.deepcopy(spec),
    )
    assert res["status"] == "SUCCESS"
    assert res["layout"]["EventGraph"]["arranged"] is True
    assert any(step["stage"] == "compile_diagnosis" for step in res["steps"])
    assert any(step["stage"] == "correction_applied" for step in res["steps"])
    assert summarize_blueprint(session, bp_ref)["functions"] == ["ApplyDamage", "Heal", "ResetHealth"]


def test_duplicate_correction_refused_without_infinite_retry(tmp_path):
    project = tmp_path / "Game.uproject"
    project.write_text("{}", encoding="utf-8")
    engine = tmp_path / "UE_5.8"
    engine.mkdir()
    spec = verification_actor_spec()
    compiles = {"n": 0}
    session = Mock()
    session.verify_identity.return_value = {"mcp_log_entries": ["Engine Version: 5.8.4"]}
    session.client.transcript = []

    def invoke(toolset, tool_name, **kw):
        if tool_name == "get_current_level":
            return "/Game/Main"
        if tool_name in {"is_dirty", "exists", "IsPIERunning"}:
            return False
        if tool_name in {"create", "load_asset"}:
            return {"refPath": "/Game/BlueprintBenchmarks/BP_VerificationActor.BP_VerificationActor"}
        if tool_name == "get_parent":
            return {"refPath": "/Script/Engine.Actor"}
        if tool_name == "get_graph":
            return {
                "refPath": "/Game/BlueprintBenchmarks/BP_VerificationActor.BP_VerificationActor:EventGraph"
            }
        if tool_name in {"find_nodes", "get_node_infos"}:
            return []
        if tool_name == "compile_blueprint":
            compiles["n"] += 1
            if compiles["n"] >= 2:
                raise RuntimeError("Compiler failure")
            return True
        return True

    session.invoke.side_effect = invoke
    res = blueprint_mutation.run(
        spec,
        mode="apply-test",
        session=session,
        project=project,
        engine=engine,
        evidence_dir=tmp_path / "ev",
        correction_callback=lambda cur, _ver: copy.deepcopy(cur),
    )
    assert res["status"] == "FAILED"
    assert "identical failing graph" in res["error"]


def test_orchestrator_dispatch_blueprint_uses_valid_run_signature(tmp_path, monkeypatch):
    captured = {}

    def fake_run(spec, **kwargs):
        captured["spec"] = spec
        captured["kwargs"] = kwargs
        return {"status": "DRY_RUN"}

    monkeypatch.setattr("unreal_antigravity_bridge.blueprint.mutation.run", fake_run)
    res = WorkflowOrchestrator.dispatch_blueprint(
        tmp_path / "Proj/Proj.uproject",
        tmp_path / "UE_5.8",
        "http://127.0.0.1:51022/mcp",
        verification_actor_spec(),
        mode="dry-run",
    )
    assert res["status"] == "DRY_RUN"
    assert captured["kwargs"]["mode"] == "dry-run"
    assert (
        captured["kwargs"]["evidence_dir"] == (tmp_path / "Proj/Saved/AntigravityBridge/Blueprints").resolve()
    )


def test_compile_and_verify_returns_structured_diagnostics():
    session = Mock()
    session.invoke.side_effect = RuntimeError("Compiler error in graph 'EventGraph': pin 'InString' missing")
    res = compile_and_verify(session, {"refPath": "/Game/Test/BP_X.BP_X"}, verification_actor_spec())
    assert res["compilation_result"] == "FAILED"
    assert res["compiler_diagnostics"]["affected_graph"] == "EventGraph"
    assert res["compiler_diagnostics"]["affected_pin"] == "InString"


def test_apply_blueprint_recovers_from_graph_write_error(tmp_path, monkeypatch):
    monkeypatch.setattr(blueprint_mutation, "identity", lambda *_args: {"project": "Mock"})
    monkeypatch.setattr(
        "unreal_antigravity_bridge.automation.state_guard.EditorStateGuard.inspect",
        lambda *_args, **_kw: {"active_level": "/Game/Test/Map", "dirty": {}},
    )
    monkeypatch.setattr(
        "unreal_antigravity_bridge.automation.auto_save.CreationTransaction.commit",
        lambda self: {"status": "COMMITTED"},
    )
    monkeypatch.setattr(
        blueprint_mutation,
        "compile_and_verify",
        lambda *_args, **_kw: {
            "compilation_result": "COMPILED",
            "compiler_errors": [],
            "compiler_diagnostics": {},
            "verified": True,
        },
    )
    monkeypatch.setattr(blueprint_mutation, "verify_components", lambda *_args, **_kw: {"verified": True})
    monkeypatch.setattr(blueprint_mutation, "verify_variables", lambda *_args, **_kw: {"verified": True})
    monkeypatch.setattr(blueprint_mutation, "verify_functions", lambda *_args, **_kw: {"verified": True})
    monkeypatch.setattr(blueprint_mutation, "verify_dispatchers", lambda *_args, **_kw: {"verified": True})
    monkeypatch.setattr(
        blueprint_mutation, "summarize_blueprint", lambda *_args, **_kw: {"name": "BP_RecoveryProbe"}
    )

    project = tmp_path / "Proj.uproject"
    engine = tmp_path / "UE_5.8"
    project.write_text("{}")
    engine.mkdir()

    broken = {
        "version": 2,
        "name": "BP_RecoveryProbe",
        "parent_class": "/Script/Engine.Actor",
        "asset_path": "/Game/Test/BP_RecoveryProbe",
        "graphs": [
            {"name": "EventGraph", "dsl": "(event EventBeginPlay ()\n  (NoSuchCategory|BrokenNode))\n"}
        ],
    }
    repaired = {
        "version": 2,
        "name": "BP_RecoveryProbe",
        "parent_class": "/Script/Engine.Actor",
        "asset_path": "/Game/Test/BP_RecoveryProbe",
        "graphs": [
            {
                "name": "EventGraph",
                "dsl": '(event EventBeginPlay ()\n  (Development|PrintString :InString "UAB_RECOVERY_RESTORED"))\n',
            }
        ],
    }

    session = Mock()
    session.client.transcript = []
    exists_calls = {"count": 0}
    write_calls = {"count": 0}

    def invoke(toolset, tool, **kw):
        if tool == "exists":
            exists_calls["count"] += 1
            return exists_calls["count"] > 1
        if tool == "create":
            return {"refPath": "/Game/Test/BP_RecoveryProbe.BP_RecoveryProbe"}
        if tool == "load_asset":
            return {"refPath": "/Game/Test/BP_RecoveryProbe.BP_RecoveryProbe"}
        if tool == "get_parent":
            return {"refPath": "/Script/Engine.Actor"}
        if tool == "get_graph":
            return {"refPath": "/Game/Test/BP_RecoveryProbe:EventGraph"}
        if tool == "find_nodes":
            return [{"refPath": "/Node1"}]
        if tool == "get_node_infos":
            return [
                {
                    "node": {"refPath": "/Node1"},
                    "type_id": "AddEvent|EventBeginPlay",
                    "input_pins": [],
                    "output_pins": [],
                }
            ]
        if tool == "write_graph_dsl":
            write_calls["count"] += 1
            if write_calls["count"] == 1:
                raise RuntimeError("NoSuchCategory|BrokenNode does not exist")
            return True
        return True

    session.invoke.side_effect = invoke
    res = blueprint_mutation.run(
        broken,
        mode="apply-test",
        session=session,
        project=project,
        engine=engine,
        evidence_dir=tmp_path / "ev",
        max_correction_attempts=2,
        correction_callback=lambda _cur, _ver: copy.deepcopy(repaired),
    )
    assert res["status"] == "SUCCESS"
    stages = [s["stage"] for s in res["steps"]]
    assert "compile_diagnosis" in stages
    assert "correction_applied" in stages
    assert write_calls["count"] == 2
