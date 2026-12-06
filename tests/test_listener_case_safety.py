"""Unreal listener parameters are case-insensitive; ambiguous aliases must fail closed."""

import pytest

from unreal_antigravity_bridge.project.configure import guard_listener_overrides


@pytest.mark.parametrize(
    "entry",
    [
        '(port=51021,bindaddress="0.0.0.0")',
        '(pOrT=51021,BiNdAdDrEsS="::")',
        '(Port=8000,port=51021,BindAddress="0.0.0.0")',
        '(Port=51021,BindAddress="127.0.0.1",bindaddress="0.0.0.0")',
    ],
)
def test_case_variants_never_allow_public_listener(tmp_path, entry):
    path = tmp_path / "DefaultEngine.ini"
    path.write_text("[HTTPServer.Listeners]\n+ListenerOverrides=" + entry + "\n")
    with pytest.raises(ValueError):
        guard_listener_overrides([path], 51021)


def test_lowercase_loopback_is_supported(tmp_path):
    path = tmp_path / "DefaultEngine.ini"
    path.write_text('[HTTPServer.Listeners]\n+ListenerOverrides=(port=51021,bindaddress="127.0.0.1")\n')
    guard_listener_overrides([path], 51021)
