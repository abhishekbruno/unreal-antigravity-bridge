"""A staged native bundle must not restore the direct-HTTP bypass."""

import json
from pathlib import Path

from unreal_antigravity_bridge.antigravity.config import matching_mcp_servers, validate_plugin_bundle
from unreal_antigravity_bridge.project.install import install_plugin_files, merge_antigravity_mcp


def test_staged_gateway_is_valid_and_self_contained(tmp_path):
    bundle = Path(__file__).resolve().parents[1]
    staged = install_plugin_files(tmp_path, 8234, bundle)
    assert validate_plugin_bundle(staged)["valid"]
    assert (staged / "scripts/inspection_gateway.py").is_file()
    cfg = json.loads((staged / "mcp_config.json").read_text())
    assert "serverUrl" not in cfg["mcpServers"]["unreal-mcp"]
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
