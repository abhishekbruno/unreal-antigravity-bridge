"""No implicit truthiness, unknown-state success or replay after uncertain PIE starts."""

from unittest.mock import Mock, patch

import pytest

from unreal_antigravity_bridge.automation.playtest import query_pie_status, run_playtest
from unreal_antigravity_bridge.errors import MCPError


@pytest.mark.parametrize("value", [None, "false", "true", 0, 1, {}, []])
def test_pie_state_requires_a_boolean(value):
    client = Mock()
    client.call.return_value = {"structuredContent": {"returnValue": value}}
    assert query_pie_status(client) is None


def session_mock():
    session = Mock()
    session.top_tools = [{"name": "call_tool"}]
    session.client.call.return_value = {"content": []}
    return session


@pytest.mark.parametrize("states", [[False, None, False], [False, True, None]])
def test_unknown_start_or_stop_cannot_report_success(tmp_path, states):
    session = session_mock()
    with (
        patch("unreal_antigravity_bridge.automation.playtest.UnrealSession", return_value=session),
        patch("unreal_antigravity_bridge.automation.playtest.query_pie_status", side_effect=states),
    ):
        result = run_playtest(tmp_path / "Game.uproject", duration=0, engine=tmp_path)
    assert result["status"] == "failed"


def test_timeout_does_not_retry_start(tmp_path):
    session = session_mock()
    session.client.call.side_effect = [MCPError("timeout"), {"content": []}]
    with (
        patch("unreal_antigravity_bridge.automation.playtest.UnrealSession", return_value=session),
        patch("unreal_antigravity_bridge.automation.playtest.query_pie_status", side_effect=[False, False]),
    ):
        result = run_playtest(tmp_path / "Game.uproject", duration=0, engine=tmp_path)
    operations = [call.args[1]["tool_name"] for call in session.client.call.call_args_list]
    assert operations == ["StartPIE", "StopPIE"]
    assert result["status"] == "failed"


def test_wrong_project_identity_prevents_every_pie_mutation(tmp_path):
    session = session_mock()
    session.verify_identity.side_effect = MCPError("Wrong project")
    with (
        patch("unreal_antigravity_bridge.automation.playtest.UnrealSession", return_value=session),
        pytest.raises(MCPError, match="Wrong project"),
    ):
        run_playtest(tmp_path / "Game.uproject", duration=0, engine=tmp_path)
    session.client.call.assert_not_called()
