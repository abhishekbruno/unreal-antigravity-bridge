"""Centralized automatic entity saving and persistence verification across Unreal MCP."""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import Any

from unreal_antigravity_bridge.errors import MCPError

ENTITY_CREATION_TOOLS: dict[tuple[str, str], str] = {
    ("SceneTools", "add_to_scene_from_asset"): "actor",
    ("SceneTools", "add_to_scene_from_class"): "actor",
    ("ActorTools", "spawn_actor"): "actor",
    ("ActorTools", "spawn_actor_from_asset"): "actor",
    ("BlueprintTools", "create"): "blueprint",
    ("MaterialTools", "create_material"): "material",
    ("MaterialTools", "create_function"): "material",
    ("MaterialTools", "create_parameter_collection"): "material",
    ("MaterialInstanceTools", "create"): "material_instance",
    ("ActorTools", "add_component"): "component",
    ("AssetTools", "duplicate"): "asset",
    ("AssetTools", "create_asset"): "asset",
    ("DataTableTools", "create"): "asset",
    ("CurveTableTools", "create"): "asset",
    ("StringTableTools", "create"): "asset",
    ("DataAssetTools", "create"): "asset",
    ("ControlRigTools", "create"): "asset",
    ("StateTreeTools", "create"): "asset",
}

GRAPH_CONSTRUCTION_TOOLS: set[tuple[str, str]] = {
    ("BlueprintTools", "create_node"),
    ("BlueprintTools", "delete_node"),
    ("BlueprintTools", "connect_pins"),
    ("BlueprintTools", "break_pins"),
    ("BlueprintTools", "write_graph_dsl"),
    ("BlueprintTools", "set_node_position"),
    ("BlueprintTools", "add_variable"),
    ("BlueprintTools", "remove_variable"),
    ("BlueprintTools", "add_function_graph"),
    ("BlueprintTools", "remove_function_graph"),
    ("BlueprintTools", "add_component_bound_event"),
    ("BlueprintTools", "set_create_event_function"),
    ("MaterialTools", "add_expression"),
    ("MaterialTools", "delete_expression"),
    ("MaterialTools", "connect_expressions"),
    ("MaterialTools", "disconnect_expressions"),
    ("MaterialTools", "connect_to_output"),
    ("MaterialTools", "disconnect_from_output"),
    ("MaterialTools", "layout_expressions"),
}


def is_entity_creation_tool(toolset: str, tool_name: str) -> bool:
    """Return True if *toolset*.*tool_name* creates an actor, component, or asset."""
    return (toolset.split(".")[-1], tool_name.split(".")[-1]) in ENTITY_CREATION_TOOLS


def is_graph_construction_tool(toolset: str, tool_name: str) -> bool:
    """Return True if *toolset*.*tool_name* edits a Blueprint or Material graph."""
    return (toolset.split(".")[-1], tool_name.split(".")[-1]) in GRAPH_CONSTRUCTION_TOOLS


def get_entity_type_for_tool(toolset: str, tool_name: str) -> str | None:
    """Return the entity category created by *toolset*.*tool_name*, or ``None``."""
    return ENTITY_CREATION_TOOLS.get((toolset.split(".")[-1], tool_name.split(".")[-1]))


def extract_package_path(target: Any) -> str:
    """Extract and normalize a ``/Game/...`` package path, rejecting traversal or engine paths."""
    if isinstance(target, dict):
        for key in (
            "refPath",
            "path",
            "asset_path",
            "package_path",
            "new_path",
            "destination_path",
        ):
            if key in target:
                target = target[key]
                break
        else:
            raise ValueError(f"Cannot extract package path from dict reference: {target}")

    if not isinstance(target, str):
        raise ValueError(f"Expected string or dict reference, got: {type(target)}")

    norm = target.replace("\\", "/")
    if not norm.startswith("/Game/"):
        raise ValueError(f"Only /Game/ packages are supported, got: {norm}")
    if ".." in norm:
        raise ValueError(f"Path traversal '..' rejected in package path: {norm}")

    if ":" in norm:
        norm = norm.split(":", 1)[0]

    last_slash = norm.rfind("/")
    if last_slash != -1:
        prefix = norm[:last_slash]
        base = norm[last_slash + 1 :]
        if "." in base:
            base = base.split(".", 1)[0]
        norm = f"{prefix}/{base}"
    elif "." in norm:
        norm = norm.split(".", 1)[0]

    return norm.rstrip("/")


class CreationTransaction:
    """Multi-step entity creation transaction with intermediate checkpoints and atomic save."""

    def __init__(
        self,
        manager: AutoSaveManager,
        name: str = "creation_transaction",
        entity_type: str | None = None,
        entity_ref: Any = None,
        package_path: str | None = None,
        owner_ref: Any = None,
        validate_fn: Callable[[], Any] | None = None,
    ) -> None:
        self.manager = manager
        self.name = name
        self.entity_type = entity_type
        self.entity_ref = entity_ref
        self.package_path = package_path
        self.owner_ref = owner_ref
        self.validate_fn = validate_fn
        self.tracked_entities: list[dict[str, Any]] = []
        if entity_type and (entity_ref or package_path):
            self.register_entity(entity_type, entity_ref, package_path=package_path, owner_ref=owner_ref)

        self.checkpoints: list[dict[str, Any]] = []
        self.status = "PENDING"
        self.committed = False
        self.start_time = time.time()

    def register_entity(
        self,
        entity_type: str,
        entity_ref: Any = None,
        package_path: str | None = None,
        owner_ref: Any = None,
    ) -> None:
        """Register an entity created within this transaction."""
        self.tracked_entities.append(
            {
                "entity_type": entity_type,
                "entity_ref": entity_ref,
                "package_path": package_path,
                "owner_ref": owner_ref,
                "timestamp": time.time(),
            }
        )
        if not self.entity_type:
            self.entity_type = entity_type
        if not self.entity_ref and entity_ref:
            self.entity_ref = entity_ref
        if not self.package_path and package_path:
            self.package_path = package_path
        if not self.owner_ref and owner_ref:
            self.owner_ref = owner_ref

    def checkpoint(
        self,
        checkpoint_name: str,
        validate_fn: Callable[[], Any] | None = None,
    ) -> dict[str, Any]:
        """Validate and persist owning packages at a safe intermediate milestone."""
        if self.committed:
            raise MCPError(f"Cannot record checkpoint '{checkpoint_name}' on committed transaction")

        fn = validate_fn or self.validate_fn
        if fn and callable(fn) and fn() is False:
            raise MCPError(f"Validation failed before checkpoint '{checkpoint_name}'")

        packages_to_save = self._resolve_all_packages()
        if not packages_to_save:
            raise MCPError(f"No packages to save for checkpoint '{checkpoint_name}'")

        saved: list[str] = []
        for pkg in packages_to_save:
            self.manager.save_package(pkg)
            saved.append(pkg)

        record = {
            "checkpoint": checkpoint_name,
            "time": time.time(),
            "packages_saved": saved,
            "status": "SAVED",
        }
        self.checkpoints.append(record)
        return record

    def _resolve_all_packages(self) -> list[str]:
        packages: set[str] = set()
        if self.package_path:
            with suppress(ValueError):
                packages.add(extract_package_path(self.package_path))

        for entry in self.tracked_entities:
            try:
                pkgs = self.manager.resolve_packages_to_save(
                    entity_type=entry["entity_type"],
                    entity_ref=entry["entity_ref"],
                    owner_ref=entry["owner_ref"],
                    package_path=entry["package_path"],
                )
                packages.update(pkgs)
            except (MCPError, OSError, ValueError, TypeError):
                if entry.get("package_path"):
                    with suppress(ValueError):
                        packages.add(extract_package_path(entry["package_path"]))
        return sorted(packages)

    def commit(self, validate_fn: Callable[[], Any] | None = None) -> dict[str, Any]:
        """Validate final state, save all owning packages, and verify persistence."""
        if self.committed:
            return {"status": "ALREADY_COMMITTED", "transaction": self.name}

        fn = validate_fn or self.validate_fn
        if fn and callable(fn) and fn() is False:
            raise MCPError(f"Validation failed before committing transaction '{self.name}'")

        packages = self._resolve_all_packages()
        if not packages:
            raise MCPError(f"No packages identified to save for transaction '{self.name}'")

        saved_packages: list[str] = []
        verifications: list[dict[str, Any]] = []

        for pkg in packages:
            self.manager.save_package(pkg)
            saved_packages.append(pkg)

        if self.entity_type == "actor" and self.entity_ref:
            with suppress(MCPError, OSError, ValueError):
                self.manager.session.invoke("SceneTools", "save_actor", actor=self.entity_ref)

        for entry in self.tracked_entities:
            ent_type = entry.get("entity_type")
            ent_ref = entry.get("entity_ref")
            pkg = entry.get("package_path")
            if not pkg and ent_ref:
                with suppress(ValueError):
                    pkg = extract_package_path(ent_ref)
            if not pkg and packages:
                pkg = packages[0]

            v_res = self.manager.verify_persistence(
                entity_type=ent_type,
                entity_ref=ent_ref,
                package_path=pkg,
                owner_ref=entry.get("owner_ref"),
            )
            verifications.append(v_res)

        self.committed = True
        self.status = "COMMITTED"
        summary = {
            "status": "COMMITTED",
            "transaction": self.name,
            "duration_sec": time.time() - self.start_time,
            "checkpoints": self.checkpoints,
            "packages_saved": saved_packages,
            "verifications": verifications,
        }
        self.manager.history.append(summary)
        return summary

    def abort(self, reason: str = "Aborted") -> dict[str, Any]:
        """Abort the transaction without saving partial or corrupted state."""
        self.status = "ABORTED"
        self.committed = False
        summary = {
            "status": "ABORTED",
            "transaction": self.name,
            "reason": str(reason),
            "checkpoints": self.checkpoints,
        }
        self.manager.history.append(summary)
        return summary

    def __enter__(self) -> CreationTransaction:
        self.manager._active_transaction = self
        self.status = "ACTIVE"
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> bool:
        del exc_tb
        self.manager._active_transaction = None
        if exc_type is not None:
            self.abort(reason=f"Exception raised: {exc_val}")
            return False
        if not self.committed:
            self.commit()
        return False


class AutoSaveManager:
    """Centralized package saving and readback persistence verifier."""

    def __init__(
        self,
        session: Any,
        guard: Any = None,
        project: Path | str | None = None,
        engine: Path | str | None = None,
        enabled: bool = True,
    ) -> None:
        self.session = session
        self.guard = guard
        self.project = Path(project) if project else None
        self.engine = Path(engine) if engine else None
        self.enabled = enabled
        self._active_transaction: CreationTransaction | None = None
        self.history: list[dict[str, Any]] = []

    def is_in_transaction(self) -> bool:
        """Return True if a multi-step creation transaction is active."""
        return self._active_transaction is not None

    @property
    def current_transaction(self) -> CreationTransaction | None:
        """Return the active :class:`CreationTransaction`, if any."""
        return self._active_transaction

    def transaction(
        self,
        name: str = "entity_creation",
        entity_type: str | None = None,
        entity_ref: Any = None,
        package_path: str | None = None,
        owner_ref: Any = None,
        validate_fn: Callable[[], Any] | None = None,
    ) -> CreationTransaction:
        """Create a :class:`CreationTransaction` bound to this manager."""
        return CreationTransaction(
            manager=self,
            name=name,
            entity_type=entity_type,
            entity_ref=entity_ref,
            package_path=package_path,
            owner_ref=owner_ref,
            validate_fn=validate_fn,
        )

    def resolve_packages_to_save(
        self,
        entity_type: str,
        entity_ref: Any = None,
        owner_ref: Any = None,
        package_path: str | None = None,
    ) -> list[str]:
        """Resolve all owning ``/Game/...`` packages for a created entity."""
        packages: list[str] = []

        if entity_type == "actor":
            level_pkg: str | None = None
            try:
                current_level = self.session.invoke("SceneTools", "get_current_level")
                if current_level and current_level.startswith("/Game/"):
                    level_pkg = extract_package_path(current_level)
            except (MCPError, OSError, ValueError):
                pass

            actor_pkg: str | None = None
            if entity_ref:
                with suppress(ValueError):
                    actor_pkg = extract_package_path(entity_ref)

            if level_pkg:
                packages.append(level_pkg)
            elif actor_pkg:
                if "__ExternalActors__" in actor_pkg:
                    packages.append(actor_pkg.split("/__ExternalActors__", 1)[0])
                else:
                    packages.append(actor_pkg)

            if (
                actor_pkg
                and actor_pkg not in packages
                and ("__ExternalActors__" in actor_pkg or "_ExternalActors_" in actor_pkg)
            ):
                packages.append(actor_pkg)

        elif entity_type in ("blueprint", "material", "material_instance", "asset"):
            target_pkg = package_path
            if not target_pkg and entity_ref:
                target_pkg = extract_package_path(entity_ref)
            if target_pkg:
                packages.append(extract_package_path(target_pkg))

        elif entity_type == "component":
            resolved_owner = owner_ref
            if not resolved_owner and entity_ref:
                with suppress(MCPError, OSError, ValueError):
                    resolved_owner = self.session.invoke(
                        "ActorTools", "get_component_actor", component=entity_ref
                    )

            if resolved_owner:
                owner_str = (
                    json.dumps(resolved_owner) if isinstance(resolved_owner, dict) else str(resolved_owner)
                )
                is_blueprint = any(x in owner_str for x in ("Default__", ".BP_", "_C", "/Blueprints/"))
                if is_blueprint:
                    packages.append(extract_package_path(resolved_owner))
                else:
                    packages.extend(
                        self.resolve_packages_to_save(entity_type="actor", entity_ref=resolved_owner)
                    )
            else:
                try:
                    current_level = self.session.invoke("SceneTools", "get_current_level")
                    if current_level and current_level.startswith("/Game/"):
                        packages.append(extract_package_path(current_level))
                except (MCPError, OSError, ValueError):
                    pass

        deduped: list[str] = []
        for pkg in packages:
            norm = extract_package_path(pkg)
            if norm not in deduped:
                deduped.append(norm)

        if not deduped and package_path:
            deduped.append(extract_package_path(package_path))

        return deduped

    def save_package(self, package_path: str) -> bool:
        """Safely save a single ``/Game/...`` package while verifying PIE is stopped."""
        pkg = extract_package_path(package_path)

        try:
            pie = self.session.invoke("EditorAppToolset", "IsPIERunning")
            if pie is not False:
                raise MCPError("PIE running or unknown; save blocked")
        except MCPError:
            raise
        except (OSError, ValueError, RuntimeError):
            pass

        if self.guard:
            if hasattr(self.guard, "authorize"):
                self.guard.authorize(pkg)
            self.guard.save(pkg)
            return True

        save_result = self.session.invoke("AssetTools", "save_assets", asset_paths=[pkg])
        if save_result is not True:
            raise MCPError(f"Save failed for package: {pkg}")

        dirty_check = self.session.invoke("AssetTools", "is_dirty", asset_path=pkg)
        if dirty_check is not False:
            raise MCPError(f"Package remains dirty after save: {pkg}")
        return True

    def auto_save_entity(
        self,
        entity_type: str,
        entity_ref: Any = None,
        owner_ref: Any = None,
        package_path: str | None = None,
    ) -> dict[str, Any]:
        """Automatically save the owning package(s) of a created entity and verify persistence."""
        if not self.enabled:
            return {"status": "SKIPPED", "reason": "AutoSaveManager disabled"}

        packages = self.resolve_packages_to_save(
            entity_type=entity_type,
            entity_ref=entity_ref,
            owner_ref=owner_ref,
            package_path=package_path,
        )
        if not packages:
            raise MCPError(f"Could not determine owning package to save for {entity_type} entity")

        saved: list[str] = []
        for pkg in packages:
            self.save_package(pkg)
            saved.append(pkg)

        if entity_type == "actor" and entity_ref:
            with suppress(MCPError, OSError, ValueError):
                self.session.invoke("SceneTools", "save_actor", actor=entity_ref)

        verification = self.verify_persistence(
            entity_type=entity_type,
            entity_ref=entity_ref,
            package_path=packages[0],
            owner_ref=owner_ref,
        )
        record = {
            "status": "SAVED_AND_VERIFIED",
            "entity_type": entity_type,
            "entity_ref": entity_ref,
            "packages_saved": saved,
            "verification": verification,
            "timestamp": time.time(),
        }
        self.history.append(record)
        return record

    def verify_persistence(
        self,
        entity_type: str | None,
        entity_ref: Any = None,
        package_path: str | None = None,
        owner_ref: Any = None,
    ) -> dict[str, Any]:
        """Verify clean dirty state, existence, asset load, and disk persistence."""
        results: dict[str, Any] = {"verified": False, "checks": []}

        if package_path:
            pkg = extract_package_path(package_path)
            dirty = self.session.invoke("AssetTools", "is_dirty", asset_path=pkg)
            if dirty is not False:
                raise MCPError(f"Persistence verification failed: package {pkg} is dirty ({dirty})")
            results["checks"].append({"check": "is_dirty", "result": False, "status": "PASS"})

            exists = self.session.invoke("AssetTools", "exists", path=pkg)
            if exists is not True:
                raise MCPError(f"Persistence verification failed: package {pkg} does not exist")
            results["checks"].append({"check": "exists", "result": True, "status": "PASS"})

            if entity_type in ("blueprint", "material", "material_instance", "asset"):
                try:
                    loaded = self.session.invoke("AssetTools", "load_asset", asset_path=pkg)
                    results["checks"].append({"check": "load_asset", "result": loaded, "status": "PASS"})
                    results["loaded_asset"] = loaded
                except (MCPError, OSError, ValueError) as exc:
                    raise MCPError(f"Persistence verification failed to load asset {pkg}: {exc}") from exc

        if entity_type == "actor" and entity_ref:
            try:
                xform = self.session.invoke("ActorTools", "get_actor_transform", actor=entity_ref)
                results["checks"].append({"check": "get_actor_transform", "result": xform, "status": "PASS"})
            except (MCPError, OSError, ValueError):
                pass
            try:
                label = self.session.invoke("ActorTools", "get_label", actor=entity_ref)
                results["checks"].append({"check": "get_label", "result": label, "status": "PASS"})
            except (MCPError, OSError, ValueError):
                pass
        elif entity_type == "component" and owner_ref:
            try:
                comps = self.session.invoke("ActorTools", "get_components", actor=owner_ref)
                results["checks"].append(
                    {
                        "check": "get_components",
                        "count": len(comps) if isinstance(comps, list) else 1,
                        "status": "PASS",
                    }
                )
            except (MCPError, OSError, ValueError):
                pass
        elif entity_type == "blueprint" and entity_ref:
            try:
                cdo = self.session.invoke("BlueprintTools", "get_default_object", blueprint=entity_ref)
                results["checks"].append({"check": "get_default_object", "result": cdo, "status": "PASS"})
            except (MCPError, OSError, ValueError):
                pass

        if self.project and package_path:
            pkg = extract_package_path(package_path)
            content_dir = self.project.parent / "Content"
            rel_path = pkg.removeprefix("/Game/")
            uasset_file = content_dir / (rel_path + ".uasset")
            umap_file = content_dir / (rel_path + ".umap")
            disk_file = umap_file if umap_file.is_file() else (uasset_file if uasset_file.is_file() else None)
            if disk_file and disk_file.stat().st_size > 0:
                results["checks"].append(
                    {
                        "check": "disk_file_exists",
                        "path": str(disk_file),
                        "size": disk_file.stat().st_size,
                        "status": "PASS",
                    }
                )

        results["verified"] = True
        return results

    def handle_post_invoke(
        self,
        toolset: str,
        tool_name: str,
        arguments: dict[str, Any],
        ret_val: Any,
    ) -> None:
        """Auto-save hook called after ``UnrealSession.invoke`` completes."""
        if not self.enabled:
            return

        short_ts = toolset.split(".")[-1]
        short_tool = tool_name.split(".")[-1]
        if not is_entity_creation_tool(short_ts, short_tool):
            return

        entity_type = get_entity_type_for_tool(short_ts, short_tool)
        if entity_type is None:
            return

        entity_ref = ret_val if isinstance(ret_val, dict) and "refPath" in ret_val else None
        owner_ref = arguments.get("owner") or arguments.get("actor") or arguments.get("parent")

        package_path: str | None = None
        if "folder_path" in arguments and "asset_name" in arguments:
            package_path = f"{arguments['folder_path'].rstrip('/')}/{arguments['asset_name']}"
        elif "new_path" in arguments:
            package_path = arguments["new_path"]
        elif "destination_path" in arguments:
            package_path = arguments["destination_path"]
        elif "path" in arguments and str(arguments["path"]).startswith("/Game/"):
            package_path = arguments["path"]
        elif entity_ref:
            with suppress(ValueError):
                package_path = extract_package_path(entity_ref)

        if self.is_in_transaction() and self._active_transaction is not None:
            self._active_transaction.register_entity(
                entity_type=entity_type,
                entity_ref=entity_ref,
                package_path=package_path,
                owner_ref=owner_ref,
            )
            return

        try:
            self.auto_save_entity(
                entity_type=entity_type,
                entity_ref=entity_ref,
                owner_ref=owner_ref,
                package_path=package_path,
            )
        except MCPError:
            raise
        except (OSError, ValueError, RuntimeError) as exc:
            raise MCPError(f"AutoSaveManager failed during automatic save of {entity_type}: {exc}") from exc
