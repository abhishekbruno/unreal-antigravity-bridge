"""Operator-approved exact scene operations with durable, non-replayable intent.

The digest must be supplied by the operator at process launch, never via MCP.
Changing an operation requires a new approval. Generic execution and destructive
tools are deliberately outside this initial scene-only authorization surface.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import shutil
from copy import deepcopy
from pathlib import Path
from typing import Any

from unreal_antigravity_bridge.blueprint.spec import SpecError, validate_dsl_ast
from unreal_antigravity_bridge.errors import MCPError
from unreal_antigravity_bridge.locking import AssetLock
from unreal_antigravity_bridge.mcp.client import content, verify_project
from unreal_antigravity_bridge.mcp.plan_assertions import validate_assertions, verify_assertions
from unreal_antigravity_bridge.mcp.session import validate_inputs
from unreal_antigravity_bridge.mcp.world_state import inspect_world, lifecycle

SCENE = "editor_toolset.toolsets.scene.SceneTools"
ACTOR = "editor_toolset.toolsets.actor.ActorTools"
ASSET = "editor_toolset.toolsets.asset.AssetTools"
OBJECT = "editor_toolset.toolsets.object.ObjectTools"
MATERIAL = "editor_toolset.toolsets.material.MaterialTools"
MATERIAL_INSTANCE = "editor_toolset.toolsets.material_instance.MaterialInstanceTools"
BLUEPRINT = "editor_toolset.toolsets.blueprint.BlueprintTools"
UMG = "UMGToolSet.UMGToolSet"
CONFIG = "ConfigSettingsToolset.ConfigSettingsToolset"
CAPABILITIES = {
    (SCENE, "add_to_scene_from_asset"),
    (SCENE, "add_to_scene_from_class"),
    (ACTOR, "set_actor_transform"),
    (ACTOR, "set_label"),
    (ACTOR, "add_tag"),
    (ACTOR, "look_at"),
    (ACTOR, "add_component"),
    (ACTOR, "set_parent_component"),
    (OBJECT, "set_properties"),
    (MATERIAL, "create_material"),
    (MATERIAL, "add_expression"),
    (MATERIAL, "connect_expressions"),
    (MATERIAL, "connect_to_output"),
    (MATERIAL, "layout_expressions"),
    (MATERIAL, "recompile"),
    (MATERIAL_INSTANCE, "create"),
    (MATERIAL_INSTANCE, "set_vector_parameter"),
    (MATERIAL_INSTANCE, "set_scalar_parameter"),
    (MATERIAL_INSTANCE, "set_parent"),
    (MATERIAL_INSTANCE, "set_parameter_override"),
    (BLUEPRINT, "create"),
    (BLUEPRINT, "get_graph"),
    (BLUEPRINT, "add_function_graph"),
    (BLUEPRINT, "add_function_param"),
    (BLUEPRINT, "add_object_function_param"),
    (BLUEPRINT, "add_struct_function_param"),
    (BLUEPRINT, "add_event"),
    (BLUEPRINT, "add_event_dispatcher"),
    (BLUEPRINT, "add_component_bound_event"),
    (BLUEPRINT, "add_variable"),
    (BLUEPRINT, "add_object_variable"),
    (BLUEPRINT, "add_struct_variable"),
    (BLUEPRINT, "set_variable_instance_editable"),
    (BLUEPRINT, "set_variable_category"),
    (BLUEPRINT, "get_default_object"),
    (BLUEPRINT, "write_graph_dsl"),
    (BLUEPRINT, "delete_node"),
    (BLUEPRINT, "arrange_nodes"),
    (BLUEPRINT, "compile_blueprint"),
    (UMG, "CreateWidgetBlueprint"),
    (UMG, "AddWidget"),
    (UMG, "ToggleWidgetAsVariable"),
    (UMG, "RenameWidget"),
    (UMG, "BindToEventProperty"),
    (UMG, "CompileWidgetBlueprint"),
    (CONFIG, "SetSectionProperties"),
    (CONFIG, "SaveSection"),
    (ASSET, "save_assets"),
}
_RESULT_REF_RE = re.compile(r"\$result:(\d+)(?:\.([A-Za-z0-9_]+))?")
_ASSET_CREATORS = {
    (MATERIAL_INSTANCE, "create"): ("folder_path", "asset_name"),
    (MATERIAL, "create_material"): ("folder_path", "asset_name"),
    (BLUEPRINT, "create"): ("folder_path", "asset_name"),
    (UMG, "CreateWidgetBlueprint"): ("folderPath", "assetName"),
}
_PROTECTED_ASSET_PREFIXES = ("/Engine/", "/Script/", "/Temp/", "/Game/User/")
_ALLOWED_CONFIG_SECTIONS = {
    "Maps": {"editorStartupMap", "gameDefaultMap", "gameInstanceClass", "globalDefaultGameMode"},
    "InputSettings": {"actionMappings", "axisMappings"},
}


def canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


class MutationPlan:
    """Sequential scene-only grants bound to project, engine, level and digest."""

    def __init__(
        self,
        path: Path,
        digest: str,
        project: Path,
        engine: Path,
        *,
        approved_world: dict[str, str] | None = None,
    ):
        with path.open("rb") as handle:
            raw = handle.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024 or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise MCPError("Invalid or oversized approved plan")
        if not hmac.compare_digest(hashlib.sha256(raw).hexdigest(), digest):
            raise MCPError("Plan differs from the operator-approved digest")
        data = json.loads(raw)
        if (
            not isinstance(data, dict)
            or type(data.get("version")) is not int
            or data.get("version") not in (1, 2)
        ):
            raise MCPError("Unsupported mutation plan")
        self.project, self.engine = Path(project).resolve(), Path(engine).resolve()
        verify_project(data.get("project"), self.project)
        verify_project(data.get("engine"), self.engine)
        self.level = data.get("level")
        if not isinstance(self.level, str) or not re.fullmatch(r"/Game/[A-Za-z0-9_/]+", self.level):
            raise MCPError("Plan requires a task-owned saved /Game/ level")
        self.operations = data.get("operations")
        if not isinstance(self.operations, list) or not 1 <= len(self.operations) <= 100:
            raise MCPError("Plan must contain 1 to 100 exact operations")
        self._created_asset_steps: dict[str, int] = {}
        self._created_assets: set[str] = set()
        raw_approved_existing = data.get("approved_existing_assets") or []
        if not isinstance(raw_approved_existing, list):
            raise MCPError("approved_existing_assets must be a list")
        self.approved_existing_assets: set[str] = set()
        for item in raw_approved_existing:
            if (
                not isinstance(item, str)
                or not re.fullmatch(r"/Game(?:/[A-Za-z0-9_]+)+", item)
                or any(item.startswith(p) for p in _PROTECTED_ASSET_PREFIXES)
                or ".." in item
            ):
                raise MCPError("Invalid approved existing asset path")
            self.approved_existing_assets.add(item)
        for op_index, operation in enumerate(self.operations):
            self._validate_operation(operation, op_index)
        allowed_scope = self._created_assets | self.approved_existing_assets
        self.postconditions = (
            validate_assertions(
                data.get("postconditions"),
                len(self.operations),
                self.level,
                allowed_assets=allowed_scope,
            )
            if data["version"] == 2
            else None
        )
        self.digest = digest
        self.approved_world = dict(approved_world) if approved_world is not None else None
        self.directory = self.project.parent / "Saved" / "AntigravityBridge" / "Approvals"
        if not self.directory.resolve().is_relative_to(self.project.parent):
            raise MCPError("Approval directory escapes the selected project")
        self.journal = self.directory / (digest + ".json")

    def _validate_ref_string(self, ref: Any, op_index: int, *, allow_created_asset: bool = False) -> None:
        if not isinstance(ref, str) or any(x in ref for x in ("..", "\\", "\x00")):
            raise MCPError("Mutation target is outside the approved level")
        alias = _RESULT_REF_RE.fullmatch(ref)
        if alias:
            if int(alias[1]) >= op_index:
                raise MCPError("Operation cannot reference its own or future result")
            return
        if allow_created_asset and (
            any(
                (ref == asset or ref.startswith(asset + ".") or ref.startswith(asset + ":"))
                and step < op_index
                for asset, step in self._created_asset_steps.items()
            )
            or any(
                ref == asset or ref.startswith(asset + ".") or ref.startswith(asset + ":")
                for asset in self.approved_existing_assets
            )
        ):
            return
        prefix = self.level + "." + self.level.rsplit("/", 1)[-1] + ":PersistentLevel."
        if not ref.startswith(prefix):
            raise MCPError("Mutation target is outside the approved level")

    def _validate_nested_aliases(self, value: Any, op_index: int) -> None:
        if isinstance(value, str):
            if "$result:" in value:
                alias = _RESULT_REF_RE.fullmatch(value)
                if not alias or int(alias[1]) >= op_index:
                    raise MCPError("Property reference cannot use self or future operation results")
        elif isinstance(value, list):
            for item in value:
                self._validate_nested_aliases(item, op_index)
        elif isinstance(value, dict):
            for item in value.values():
                self._validate_nested_aliases(item, op_index)

    def _validate_operation(self, op: Any, op_index: int = 0) -> None:
        if not isinstance(op, dict) or set(op) != {"toolset_name", "tool_name", "arguments"}:
            raise MCPError("Invalid approved operation")
        if not isinstance(op["toolset_name"], str) or not isinstance(op["tool_name"], str):
            raise MCPError("Invalid capability name")
        capability = (op["toolset_name"], op["tool_name"])
        if capability not in CAPABILITIES or not isinstance(op["arguments"], dict):
            raise MCPError("Capability is not eligible for scene authorization")
        args = op["arguments"]
        canonical(args)  # Reject non-finite values before approval is used.
        if capability[0] == SCENE and args.get("parent") is not None:
            parent_ref = args.get("parent")
            if (
                not isinstance(parent_ref, dict)
                or set(parent_ref) != {"refPath"}
                or not isinstance(parent_ref["refPath"], str)
                or not _RESULT_REF_RE.fullmatch(parent_ref["refPath"])
                or int(_RESULT_REF_RE.fullmatch(parent_ref["refPath"])[1]) >= op_index
            ):
                raise MCPError("Parented spawns are not supported by single-level scene authorization")
        if capability == (ASSET, "save_assets"):
            paths = args.get("asset_paths")
            if (
                not isinstance(paths, list)
                or not paths
                or len(paths) != len(set(paths))
                or any(
                    not isinstance(item, str)
                    or (
                        item != self.level
                        and item not in self.approved_existing_assets
                        and not (
                            item in self._created_asset_steps and self._created_asset_steps[item] < op_index
                        )
                    )
                    for item in paths
                )
            ):
                raise MCPError("Only the approved level or plan-created assets may be saved")
        elif capability in _ASSET_CREATORS:
            folder_key, name_key = _ASSET_CREATORS[capability]
            folder_path = args.get(folder_key)
            asset_name = args.get(name_key)
            if (
                not isinstance(folder_path, str)
                or not re.fullmatch(r"/Game(?:/[A-Za-z0-9_]+)*", folder_path)
                or any(folder_path.startswith(p) for p in _PROTECTED_ASSET_PREFIXES)
                or not isinstance(asset_name, str)
                or not re.fullmatch(r"[A-Za-z0-9_]+", asset_name)
            ):
                raise MCPError("Asset creation requires a safe /Game/ folder and valid asset name")
            for ref_key in ("parent", "asset_type", "parentClass"):
                if ref_key in args and args[ref_key] is not None:
                    ref_obj = args[ref_key]
                    if not isinstance(ref_obj, dict) or set(ref_obj) != {"refPath"}:
                        raise MCPError(f"Invalid {ref_key} reference")
                    ref_val = ref_obj["refPath"]
                    if not isinstance(ref_val, str) or any(x in ref_val for x in ("..", "\\", "\x00")):
                        raise MCPError(f"Unsafe {ref_key} reference")
                    alias = _RESULT_REF_RE.fullmatch(ref_val)
                    if alias:
                        if int(alias[1]) >= op_index:
                            raise MCPError(f"{ref_key} cannot reference a future operation")
                    elif not ref_val.startswith(("/Game/", "/Engine/", "/Script/")):
                        raise MCPError(f"{ref_key} must use /Game/, /Engine/, or /Script/")
            created = f"{folder_path}/{asset_name}"
            self._created_asset_steps.setdefault(created, op_index)
            self._created_assets.add(created)
        elif capability[0] == CONFIG:
            if (
                args.get("containerName") != "Project"
                or args.get("categoryName") not in {"Project", "Engine"}
                or args.get("sectionName") not in _ALLOWED_CONFIG_SECTIONS
            ):
                raise MCPError("Configuration modification outside approved sections is forbidden")
            if capability[1] == "SetSectionProperties":
                try:
                    cfg_props = json.loads(args.get("propertiesJson", ""))
                except (TypeError, ValueError) as exc:
                    raise MCPError("Invalid ConfigSettings propertiesJson") from exc
                allowed_keys = _ALLOWED_CONFIG_SECTIONS[args["sectionName"]]
                if not isinstance(cfg_props, dict) or not set(cfg_props) <= allowed_keys:
                    raise MCPError("Config property outside approved allowlist")
        elif capability[0] in {ACTOR, OBJECT, MATERIAL, MATERIAL_INSTANCE, BLUEPRINT, UMG}:
            target_keys = [
                k
                for k in (
                    "actor",
                    "owner",
                    "component",
                    "instance",
                    "blueprint",
                    "widgetBlueprint",
                    "graph",
                    "material",
                    "material_or_function",
                    "from_expression",
                    "to_expression",
                    "expression",
                    "node",
                    "nodes",
                    "widget",
                )
                if k in args and args[k] is not None
            ]
            if not target_keys:
                raise MCPError("Mutation requires an explicit task-scoped target")
            allow_asset = capability[0] in {MATERIAL, MATERIAL_INSTANCE, BLUEPRINT, UMG, OBJECT, ACTOR}
            for tk in target_keys:
                val = args[tk]
                if tk == "nodes":
                    if not isinstance(val, list) or not val:
                        raise MCPError("nodes list must be non-empty")
                    for item in val:
                        if not isinstance(item, dict) or set(item) != {"refPath"}:
                            raise MCPError("Each node entry requires refPath")
                        self._validate_ref_string(item["refPath"], op_index, allow_created_asset=True)
                else:
                    if not isinstance(val, dict) or set(val) != {"refPath"}:
                        raise MCPError("Mutation requires an explicit task-level object")
                    self._validate_ref_string(val["refPath"], op_index, allow_created_asset=allow_asset)
            if capability == (BLUEPRINT, "write_graph_dsl"):
                try:
                    validate_dsl_ast(args.get("code"), "operation.arguments.code")
                except SpecError as exc:
                    raise MCPError(str(exc)) from exc
            if (
                capability == (OBJECT, "set_properties")
                and isinstance(args.get("values"), str)
                and "$result:" in args["values"]
            ):
                try:
                    parsed_values = json.loads(args["values"])
                except ValueError as exc:
                    raise MCPError("Invalid JSON values for object property reference") from exc
                self._validate_nested_aliases(parsed_values, op_index)

    def inspect_journal(self) -> dict[str, Any] | None:
        """Read-only inspection of this plan's durable execution journal and snapshot status."""
        if not self.journal.is_file():
            return None
        state = json.loads(self.journal.read_text(encoding="utf-8"))
        snapshot = self.directory / (self.digest + ".umap.snapshot")
        if isinstance(state, dict):
            return {
                **state,
                "snapshot_exists": snapshot.is_file(),
            }
        return None

    def _record(self, state: dict[str, Any]) -> None:
        temp = self.journal.with_suffix(".tmp")
        with temp.open("w", encoding="utf-8") as handle:
            json.dump(state, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, self.journal)

    def _resolve_ref_alias(self, ref_str: str, references: list[Any]) -> str:
        match = _RESULT_REF_RE.fullmatch(ref_str)
        if not match:
            return ref_str
        ref_index, suffix = int(match[1]), match[2]
        if not isinstance(references, list) or not 0 <= ref_index < len(references):
            raise MCPError("Approved result reference is unavailable")
        resolved = references[ref_index]
        if (
            suffix
            and isinstance(resolved, dict)
            and isinstance(resolved.get(suffix), dict)
            and isinstance(resolved[suffix].get("refPath"), str)
        ):
            path = resolved[suffix]["refPath"]
            suffix = None
        else:
            path = resolved.get("refPath") if isinstance(resolved, dict) else None
        if not isinstance(path, str) or any(x in path for x in ("..", "\\", "\x00")):
            raise MCPError("Returned object reference is invalid")
        prefix = self.level + "." + self.level.rsplit("/", 1)[-1] + ":PersistentLevel."
        allowed_assets = self._created_assets | self.approved_existing_assets
        in_level = path.startswith(prefix)
        in_created_assets = any(
            path == asset or path.startswith(asset + ".") or path.startswith(asset + ":")
            for asset in allowed_assets
        )
        if not in_level and not in_created_assets:
            raise MCPError("Returned object is outside the approved plan scope")
        return f"{path}.{suffix}" if suffix else path

    def _resolve_nested_values(self, value: Any, references: list[Any]) -> Any:
        if isinstance(value, str):
            return self._resolve_ref_alias(value, references) if "$result:" in value else value
        if isinstance(value, list):
            return [self._resolve_nested_values(item, references) for item in value]
        if isinstance(value, dict):
            return {key: self._resolve_nested_values(item, references) for key, item in value.items()}
        return value

    def _resolve_operation_refs(self, operation: dict[str, Any], references: list[Any]) -> dict[str, Any]:
        dispatched = deepcopy(operation)
        args = dispatched["arguments"]
        for key in (
            "actor",
            "owner",
            "component",
            "parent",
            "instance",
            "blueprint",
            "widgetBlueprint",
            "graph",
            "material",
            "material_or_function",
            "from_expression",
            "to_expression",
            "expression",
            "node",
            "widget",
            "parentWidget",
            "newParent",
            "object_class",
        ):
            ref = args.get(key)
            if isinstance(ref, dict) and isinstance(ref.get("refPath"), str) and "$result:" in ref["refPath"]:
                ref["refPath"] = self._resolve_ref_alias(ref["refPath"], references)
        if isinstance(args.get("nodes"), list):
            for item in args["nodes"]:
                if (
                    isinstance(item, dict)
                    and isinstance(item.get("refPath"), str)
                    and "$result:" in item["refPath"]
                ):
                    item["refPath"] = self._resolve_ref_alias(item["refPath"], references)
        if (
            dispatched["toolset_name"] == OBJECT
            and dispatched["tool_name"] == "set_properties"
            and isinstance(args.get("values"), str)
            and "$result:" in args["values"]
        ):
            parsed = json.loads(args["values"])
            args["values"] = json.dumps(self._resolve_nested_values(parsed, references))
        return dispatched

    def _world(self, session: Any, state: dict[str, Any]) -> dict[str, Any]:
        session.verify_identity(self.project, self.engine)
        # Only returned, prior creations (or explicitly approved existing assets) qualify.
        references = state.get("results", [])
        index = state.get("next", 0)
        allowed = set(self.approved_existing_assets)
        for asset, step in self._created_asset_steps.items():
            if (
                type(index) is int
                and isinstance(references, list)
                and step < index
                and step < len(references)
                and references[step] == {"refPath": asset + "." + asset.rsplit("/", 1)[-1]}
            ):
                allowed.add(asset)
        world = inspect_world(session, self.level, allowed_dirty_assets=frozenset(allowed))
        if self.approved_world is not None and self.approved_world != lifecycle(world):
            raise MCPError("Editor/world differs from the human-reviewed approval")
        if state.get("world") is not None and state["world"] != lifecycle(world):
            raise MCPError("Editor/world changed; approval requires a new reviewed plan")
        return world

    def reconcile(self, session: Any) -> dict[str, Any]:
        """Verify returned edits without replaying them; never resolve uncertain dispatches."""
        with AssetLock(self.directory, str(self.project)):
            if self.postconditions is None or not self.journal.is_file():
                raise MCPError("Reconciliation requires a version 2 plan and an existing journal")
            state = json.loads(self.journal.read_text(encoding="utf-8"))
            if not isinstance(state, dict) or state.get("digest") != self.digest:
                raise MCPError("Invalid reconciliation journal")
            index = state.get("next")
            if (
                state.get("status") != "requires_reconciliation"
                or state.get("last_result") != "returned_unverified"
                or type(index) is not int
                or not 1 <= index <= len(self.operations)
                or not isinstance(state.get("world"), dict)
            ):
                raise MCPError("Uncertain or legacy journal cannot be reconciled automatically")
            self._world(session, state)
            verify_assertions(
                session,
                self.postconditions[:index],
                state.get("results"),
                self.level,
                allowed_assets=self._created_assets | self.approved_existing_assets,
            )
            self._world(session, state)
            state.update(
                status="complete" if index == len(self.operations) else "ready",
                last_result="postconditions_verified",
            )
            self._record(state)
            return state

    def execute(self, session: Any, operation: dict[str, Any]) -> Any:
        """Dispatch once; uncertain outcomes remain blocked for reconciliation."""
        with AssetLock(self.directory, str(self.project)):
            state = {"digest": self.digest, "next": 0, "status": "ready"}
            if self.journal.exists():
                state = json.loads(self.journal.read_text(encoding="utf-8"))
            if (
                not isinstance(state, dict)
                or state.get("digest") != self.digest
                or state.get("status") != "ready"
            ):
                raise MCPError("Approval journal requires operator reconciliation")
            index = state.get("next")
            if type(index) is not int or not 0 <= index < len(self.operations):
                raise MCPError("No remaining approved operation")
            references = state.setdefault("results", [])
            if not isinstance(references, list) or len(references) != index:
                raise MCPError("Result journal requires reconciliation")
            if canonical(operation) != canonical(self.operations[index]):
                raise MCPError("Call does not match the next approved operation")
            if index and (
                self.postconditions is None
                or state.get("last_result") != "postconditions_verified"
                or not isinstance(state.get("world"), dict)
            ):
                raise MCPError("Prior operation requires scene-state reconciliation")
            world = self._world(session, state)
            if index:
                verify_assertions(
                    session,
                    self.postconditions[:index],
                    state.get("results"),
                    self.level,
                    allowed_assets=self._created_assets | self.approved_existing_assets,
                )
                self._world(session, state)
            dispatched = self._resolve_operation_refs(operation, references)
            state["world"] = lifecycle(world)
            _, schema = session.tool(dispatched["toolset_name"], dispatched["tool_name"])
            validate_inputs(schema["inputSchema"], dispatched["arguments"])
            cap = (dispatched["toolset_name"], dispatched["tool_name"])
            if cap in _ASSET_CREATORS:
                args = dispatched["arguments"]
                fkey, nkey = _ASSET_CREATORS[cap]
                asset = f"{args[fkey]}/{args[nkey]}"
                if session.invoke("AssetTools", "exists", path=asset) is not False:
                    raise MCPError("Asset creation requires a proven absent asset")
            if index == 0:
                if world["dirtyPackages"]:
                    raise MCPError("Approved level must be clean before snapshot")
                if session.invoke("AssetTools", "is_dirty", asset_path=self.level) is not False:
                    raise MCPError(
                        "Save or reconcile existing level changes before starting an approved plan"
                    )
                saved_map = (
                    self.project.parent / "Content" / (self.level.removeprefix("/Game/") + ".umap")
                ).resolve()
                if not saved_map.is_relative_to(self.project.parent) or not saved_map.is_file():
                    raise MCPError("Approved level has no safe on-disk snapshot source")
                snapshot = self.directory / (self.digest + ".umap.snapshot")
                # Exclusive creation prevents overwriting recovery evidence from
                # a previous interrupted start, even if its journal is absent.
                with saved_map.open("rb") as source, snapshot.open("xb") as target:
                    shutil.copyfileobj(source, target)
                    target.flush()
                    os.fsync(target.fileno())
                for approved_asset in sorted(self.approved_existing_assets):
                    uasset = (
                        self.project.parent / "Content" / (approved_asset.removeprefix("/Game/") + ".uasset")
                    ).resolve()
                    if uasset.is_relative_to(self.project.parent) and uasset.is_file():
                        asset_snap = self.directory / (
                            f"{self.digest}.{hashlib.sha256(approved_asset.encode()).hexdigest()[:12]}.uasset.snapshot"
                        )
                        with uasset.open("rb") as source, asset_snap.open("xb") as target:
                            shutil.copyfileobj(source, target)
                            target.flush()
                            os.fsync(target.fileno())
            state["status"] = "dispatched"
            self._record(state)
            result = session.client.call("call_tool", dispatched)
            returned = content(result)
            if isinstance(returned, dict) and "returnValue" in returned:
                returned = returned["returnValue"]
            references.append(
                returned
                if isinstance(returned, dict)
                and (
                    set(returned) == {"refPath"}
                    or "widget" in returned
                    or "slot" in returned
                    or "Widget" in returned
                    or "Slot" in returned
                )
                else None
            )
            # Do not equate a successful transport with verified scene state.
            state.update(next=index + 1, status="requires_reconciliation", last_result="returned_unverified")
            self._record(state)
            return result
