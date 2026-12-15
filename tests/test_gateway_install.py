"""A staged native bundle must not restore the direct-HTTP bypass."""

import json
from pathlib import Path

import pytest

from unreal_antigravity_bridge.antigravity.config import matching_mcp_servers, validate_plugin_bundle
from unreal_antigravity_bridge.project.install import (
    guard_installation,
    install_plugin_files,
    merge_antigravity_mcp,
)


def test_missing_guarded_bundle_never_creates_direct_http_config(tmp_path):
    with pytest.raises(ValueError, match="stdio gateway"):
        merge_antigravity_mcp(tmp_path, 8234)
    assert not (tmp_path / ".agents/mcp_config.json").exists()


def test_unsafe_listener_is_rejected_before_project_changes(tmp_path):
    config = tmp_path / "Config/DefaultEngine.ini"
    config.parent.mkdir()
    config.write_text("[HTTPServer.Listeners]\nDefaultBindAddress=0.0.0.0\n")
    before = config.read_bytes()
    with pytest.raises(ValueError, match="Unsafe"):
        guard_installation(tmp_path, 8234, Path(__file__).resolve().parents[1])
    assert config.read_bytes() == before
    assert not (tmp_path / ".agents").exists()


def test_staged_gateway_is_valid_and_self_contained(tmp_path):
    bundle = Path(__file__).resolve().parents[1]
    staged = install_plugin_files(tmp_path, 8234, bundle)
    assert validate_plugin_bundle(staged)["valid"]
    assert (staged / "scripts/inspection_gateway.py").is_file()
    assert (staged / "unreal/AntigravityWorldState/AntigravityWorldState.uplugin").is_file()
    assert (staged / "unreal/AntigravityWorldState/LICENSE").is_file()
    assert (staged / "scripts/build_world_state.ps1").is_file()
    assert (staged / "docs/integration/WORLD_STATE_RECOVERY.md").is_file()
    assert not (tmp_path / "Plugins/AntigravityWorldState").exists()
    cfg = json.loads((staged / "mcp_config.json").read_text())
    assert "serverUrl" not in cfg["mcpServers"]["unreal-mcp"]
    assert "--operator-review" in cfg["mcpServers"]["unreal-mcp"]["args"]
    merge_antigravity_mcp(tmp_path, 8234)
    cfg = json.loads((tmp_path / ".agents/mcp_config.json").read_text())
    server = cfg["mcpServers"]["unreal-mcp"]
    assert "serverUrl" not in server
    assert server["disabled"] is True
    assert Path(server["args"][0]).is_file()


def test_doctor_matches_configured_gateway_endpoint():
    config = {
        "mcpServers": {
            "guarded": {
                "command": "python",
                "args": [
                    "C:/plugin/scripts/inspection_gateway.py",
                    "--endpoint",
                    "http://127.0.0.1:8234/mcp",
                ],
            }
        }
    }
    assert matching_mcp_servers(config, "http://localhost:8234/mcp") == ["guarded"]
    assert matching_mcp_servers(config, "http://localhost:8235/mcp") == []


def test_reinstall_preserves_configured_gateway(tmp_path):
    install_plugin_files(tmp_path, 8234)
    merge_antigravity_mcp(tmp_path, 8234)
    path = tmp_path / ".agents/mcp_config.json"
    config = json.loads(path.read_text())
    server = config["mcpServers"]["unreal-mcp"]
    server["args"][2] = "C:/Selected/Game.uproject"
    server["args"][4] = "C:/Selected/Engine"
    server["args"][6] = "http://127.0.0.1:8234/mcp"
    server["disabled"] = False
    server.pop("variables")
    path.write_text(json.dumps(config))
    before = path.read_bytes()
    merge_antigravity_mcp(tmp_path, 8234)
    assert path.read_bytes() == before


def test_reinstall_preserves_custom_variables_and_siblings(tmp_path):
    install_plugin_files(tmp_path, 8234)
    path = tmp_path / ".agents/mcp_config.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    custom = {
        "mcpServers": {
            "context7": {"serverUrl": "https://example.com/mcp"},
            "unreal-mcp": {
                "command": "python",
                "args": [
                    str(
                        (
                            tmp_path
                            / ".agents/plugins/unreal-antigravity-bridge/scripts/inspection_gateway.py"
                        ).resolve()
                    ),
                    "--project",
                    "C:/Custom/MyProj.uproject",
                    "--engine",
                    "C:/Custom/UE_5.8",
                    "--endpoint",
                    "http://127.0.0.1:8444/mcp",
                ],
                "disabled": False,
                "variables": [{"name": "CUSTOM_VAR", "title": "Keep custom var"}],
            },
        }
    }
    path.write_text(json.dumps(custom, indent=2) + "\n", encoding="utf-8")
    before = path.read_bytes()
    merge_antigravity_mcp(tmp_path, 8234)
    assert path.read_bytes() == before


def test_windows_plugin_lock_detection_blocks_unsafe_overwrite_and_verifies_parity(tmp_path):
    from unreal_antigravity_bridge.project.install import (
        detect_plugin_file_locks,
        install_plugin_files,
        safe_update_plugin,
        verify_plugin_parity,
    )

    bundle = Path(__file__).resolve().parents[1]
    staged = install_plugin_files(tmp_path / "Proj", 8234, bundle)
    locked_rows = [
        {
            "ProcessId": 4321,
            "Name": "python.exe",
            "ExecutablePath": r"C:\Python312\python.exe",
            "CommandLine": f'python "{staged / "scripts/inspection_gateway.py"}" --project x',
        }
    ]
    locks = detect_plugin_file_locks(staged, process_rows=locked_rows)
    assert len(locks) == 1
    assert locks[0]["pid"] == 4321

    blocked = safe_update_plugin(bundle, staged, process_rows=locked_rows)
    assert blocked["status"] == "blocked_by_lock"
    assert blocked["remediation"]

    # After locks release, tamper with one file and verify safe_update_plugin restores 100% parity
    (staged / "plugin.json").write_text('{"name":"stale"}', encoding="utf-8")
    stale_parity = verify_plugin_parity(bundle, staged)
    assert stale_parity["in_sync"] is False
    assert "plugin.json" in stale_parity["mismatched"]

    updated = safe_update_plugin(bundle, staged, process_rows=[])
    assert updated["status"] == "updated"
    assert updated["parity"]["in_sync"] is True
    assert verify_plugin_parity(bundle, staged)["in_sync"] is True
