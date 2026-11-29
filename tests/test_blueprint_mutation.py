import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

from unreal_antigravity_bridge.blueprint.mutation import AssetLock, run
from unreal_antigravity_bridge.blueprint.spec import example_spec
from unreal_antigravity_bridge.blueprint.spec import (
    test_cube_spec as make_test_cube_spec,
)
from unreal_antigravity_bridge.blueprint.verify import (
    compare_graph,
    compile_and_verify,
    verify_components,
    verify_variables,
)


class SafetyTests(unittest.TestCase):
    def test_lock(self):
        with tempfile.TemporaryDirectory() as d:
            with AssetLock(Path(d), "same"), self.assertRaises(RuntimeError), AssetLock(Path(d), "same"):
                pass
            with AssetLock(Path(d), "same"):
                pass

    def test_dry_run_never_calls_editor(self):
        class Never:
            def __getattr__(self, n):
                raise AssertionError(n)

        r = run(example_spec(), "dry-run", session=Never())
        self.assertEqual(r["status"], "DRY_RUN")

    def test_dry_run_cube_spec(self):
        class Never:
            def __getattr__(self, n):
                raise AssertionError(n)

        r = run(make_test_cube_spec(), "dry-run", session=Never())
        self.assertEqual(r["status"], "DRY_RUN")
        self.assertIn("EventBeginPlay", r["dsl"])

    def test_modify_existing_disabled(self):
        with self.assertRaises(ValueError):
            run(example_spec(), "modify-existing")

    def test_graph_mismatch(self):
        with self.assertRaises(ValueError):
            compare_graph(example_spec(), [])


class GraphVerificationTests(unittest.TestCase):
    def setUp(self):
        self.infos = json.loads((Path(__file__).parent / "fixtures/phase3-native-graph.json").read_text())

    def test_real_engine_graph(self):
        spec = example_spec()
        spec["graphs"][0]["nodes"][1]["defaults"]["InString"] = (
            "Unreal Codex Bridge: Blueprint execution successful"
        )
        self.assertEqual(set(compare_graph(spec, self.infos)), {"begin", "print"})

    def test_broken_backlink(self):
        self.infos[1]["input_pins"][0]["connected_pins"] = []
        with self.assertRaises(ValueError):
            compare_graph(example_spec(), self.infos)

    def test_wrong_message(self):
        self.infos[1]["input_pins"][1]["value"] = "wrong"
        with self.assertRaises(ValueError):
            compare_graph(example_spec(), self.infos)

    def test_wrong_node(self):
        self.infos[1]["type_id"] = "Unexpected"
        with self.assertRaises(ValueError):
            compare_graph(example_spec(), self.infos)

    def test_extra_node(self):
        self.infos.append(self.infos[-1])
        with self.assertRaises(ValueError):
            compare_graph(example_spec(), self.infos)

    def test_compile_failure(self):
        class Failed:
            def invoke(self, *a, **kw):
                raise RuntimeError("Compiler error at node X")

        r = compile_and_verify(Failed(), {"refPath": "unused"}, example_spec())
        self.assertEqual(r["compilation_result"], "FAILED")
        self.assertIn("node X", r["compiler_errors"][0])

    def test_disconnect(self):
        class Offline:
            def invoke(self, *a, **kw):
                raise ConnectionError("Editor disconnected")

        self.assertEqual(compile_and_verify(Offline(), {}, example_spec())["compilation_result"], "FAILED")

    def test_journal_durable(self):
        from unittest.mock import patch

        from unreal_antigravity_bridge.blueprint.mutation import Journal

        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"UAB_EVIDENCE_DIR": d}):
            j = Journal("/Game/AntigravityBridgeTests/Blueprints/BP_AntigravityBridge_Test")
            j.step("write_intent")
            j.data["status"] = "FAILED"
            j.flush()
            data = json.loads(j.path.read_text())
            self.assertEqual(data["status"], "FAILED")
            self.assertEqual(data["save_status"], "NOT_ATTEMPTED")
            self.assertFalse(data["atomic"])

    def test_identity_relative_path_rejected(self):
        from unreal_antigravity_bridge.mcp.client import MCPError
        from unreal_antigravity_bridge.mcp.session import verify_process_identity

        with self.assertRaises(MCPError):
            verify_process_identity(
                {
                    "ExecutablePath": "C:/UE_5.8/Engine/Binaries/Win64/UnrealEditor.exe",
                    "CommandLine": "UnrealEditor.exe DemoGame.uproject",
                },
                Path("DemoGame.uproject"),
                Path("C:/UE_5.8"),
            )

    def test_second_process_lock(self):
        import subprocess

        with tempfile.TemporaryDirectory() as d, AssetLock(Path(d), "same"):
            code = (
                "import sys; sys.path.insert(0, 'src'); "
                "from unreal_antigravity_bridge.locking import AssetLock; from pathlib import Path; "
                f"AssetLock(Path({d!r}), 'same').__enter__()"
            )
            r = subprocess.run(
                [sys.executable, "-c", code],
                cwd=Path(__file__).resolve().parents[1],
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("Mutation lock exists", r.stderr)

    def test_verify_components_mock(self):
        class MockSession:
            def invoke(self, toolset, tool, **kw):
                if tool == "get_default_object":
                    return {"refPath": "/Game/Test.Default__BP_Test_C"}
                if tool == "get_components":
                    return [{"refPath": "/Game/Test.BP_Test_C:CubeMesh_GEN_VARIABLE"}]
                if tool == "get_properties":
                    return json.dumps({"StaticMesh": {"refPath": "/Engine/BasicShapes/Cube.Cube"}})
                raise AssertionError(f"Unexpected tool: {toolset}.{tool}")

        expected = [
            {
                "name": "CubeMesh",
                "type": "/Script/Engine.StaticMeshComponent",
                "properties": {"StaticMesh": "/Engine/BasicShapes/Cube.Cube"},
            }
        ]
        res = verify_components(MockSession(), {"refPath": "/Game/Test.BP_Test"}, expected)
        self.assertTrue(res["verified"])
        self.assertEqual(len(res["components"]), 1)

    def test_verify_variables_mock(self):
        class MockSession:
            def invoke(self, toolset, tool, **kw):
                if tool == "list_variables":
                    return ["TestScore"]
                if tool == "get_default_object":
                    return {"refPath": "/Game/Test.Default__BP_Test_C"}
                if tool == "get_properties":
                    return json.dumps({"TestScore": 42})
                raise AssertionError(f"Unexpected tool: {toolset}.{tool}")

        expected = [{"name": "TestScore", "type": "int", "default": 42}]
        res = verify_variables(MockSession(), {"refPath": "/Game/Test.BP_Test"}, expected)
        self.assertTrue(res["verified"])
        self.assertEqual(res["variables"][0]["default"], 42)


if __name__ == "__main__":
    unittest.main()
