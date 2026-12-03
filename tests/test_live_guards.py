import unittest

from unreal_antigravity_bridge.automation.live_test import XFORM, assert_transform, choose_level
from unreal_antigravity_bridge.mcp.client import MCPError


class LiveGuardTests(unittest.TestCase):
    def test_transform_exact_values(self):
        assert_transform(XFORM)
        with self.assertRaises(MCPError):
            assert_transform({**XFORM, "location": {"x": 0, "y": 0, "z": 0}})

    def test_existing_map_is_never_reused(self):
        existing = {
            "/Game/AntigravityBridgeTests/ARC01_TestLevel",
            "/Game/AntigravityBridgeTests/ARC01_TestLevel_001",
        }
        self.assertEqual(
            choose_level(lambda p: p in existing), "/Game/AntigravityBridgeTests/ARC01_TestLevel_002"
        )

    def test_first_run_uses_preferred_map(self):
        self.assertEqual(choose_level(lambda p: False), "/Game/AntigravityBridgeTests/ARC01_TestLevel")


if __name__ == "__main__":
    unittest.main()
