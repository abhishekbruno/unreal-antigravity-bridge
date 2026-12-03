"""Antigravity MCP configuration, discovery, and plugin bundle validation helpers."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from unreal_antigravity_bridge.mcp.client import validate_endpoint

DEFAULT_SERVER_NAME = "unreal-mcp"
PLUGIN_NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
FORBIDDEN_DISPLAY_PREFIXES = ("antigravity", "gemini", "claude", "cursor")
ALLOWED_PLUGIN_KEYS = frozenset(
    {
        "$schema",
        "name",
        "displayName",
        "description",
        "version",
        "disabled",
        "logo",
        "suggestedPrompts",
        "skills",
        "author",
        "homepage",
        "repository",
        "license",
        "keywords",
        "extensions",
    }
)
ALLOWED_LOGO_EXTS = frozenset({".svg", ".png", ".jpg", ".jpeg", ".webp"})
ALLOWED_HOOK_EVENTS = frozenset(
    {"SessionStart", "PreToolUse", "PostToolUse", "PreInvocation", "PostInvocation", "Stop"}
)
GROUPED_HOOK_EVENTS = frozenset({"PreToolUse", "PostToolUse"})
ALLOWED_RULE_TRIGGERS = frozenset({"always_on", "model_decision", "glob", "manual"})
MAX_RULE_BYTES = 24000


def antigravity_global_dir() -> Path:
    """Return the Antigravity global configuration directory (``~/.gemini/config``)."""
    return Path.home() / ".gemini" / "config"


def _endpoint_key(url: str) -> tuple[str, int, str]:
    parsed = urlsplit(validate_endpoint(url))
    return ("loopback", parsed.port or 80, parsed.path.rstrip("/"))


def matching_mcp_servers(document: dict[str, Any], endpoint: str) -> list[str]:
    """Return server keys in an Antigravity ``mcp_config.json`` matching *endpoint*."""
    servers = document.get("mcpServers")
    if not isinstance(servers, dict):
        return []
    target_key = _endpoint_key(endpoint)
    matches: list[str] = []
    for name, settings in servers.items():
        if not isinstance(settings, dict):
            continue
        url_val = settings.get("serverUrl") or settings.get("url") or ""
        args = settings.get("args")
        if (
            not url_val
            and settings.get("command")
            and isinstance(args, list)
            and args
            and isinstance(args[0], str)
            and Path(args[0]).name == "inspection_gateway.py"
            and args.count("--endpoint") == 1
        ):
            index = args.index("--endpoint") + 1
            if index < len(args) and isinstance(args[index], str):
                url_val = args[index]
        try:
            if _endpoint_key(str(url_val)) == target_key:
                matches.append(name)
        except (ValueError, TypeError):
            continue
    return matches


def mcp_config_content(
    original: str,
    endpoint: str,
    *,
    server_name: str = DEFAULT_SERVER_NAME,
    timeout_seconds: int = 180,
) -> str:
    """Idempotently merge *server_name* into an Antigravity ``mcp_config.json`` payload."""
    validate_endpoint(endpoint)
    if timeout_seconds < 1:
        raise ValueError("timeout_seconds must be >= 1")

    if original.strip():
        data = json.loads(original)
        if not isinstance(data, dict):
            raise ValueError("mcp_config.json root must be a JSON object")
    else:
        data = {}

    servers = data.setdefault("mcpServers", {})
    if not isinstance(servers, dict):
        raise ValueError("mcp_config.json 'mcpServers' must be a JSON object")

    matches = matching_mcp_servers(data, endpoint)
    if len(matches) > 1:
        raise ValueError("Duplicate MCP registrations: " + ", ".join(matches))
    if matches:
        if servers[matches[0]].get("disabled") is True:
            raise ValueError("Existing Unreal MCP registration is disabled; review before enabling")
        return original

    if server_name in servers:
        raise ValueError(f"Existing {server_name} endpoint differs; reconcile explicitly")

    servers[server_name] = {
        "serverUrl": endpoint,
        "timeoutSeconds": int(timeout_seconds),
    }
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def discover_antigravity_mcp_configs(
    project_dir: Path | None = None,
    *,
    plugin_root: Path | None = None,
) -> list[Path]:
    """Return existing Antigravity ``mcp_config.json`` files across workspace, plugin, and global scopes."""
    candidates: list[Path] = []
    if project_dir is not None:
        candidates.append(project_dir / ".agents" / "mcp_config.json")
        candidates.append(
            project_dir / ".agents" / "plugins" / "unreal-antigravity-bridge" / "mcp_config.json"
        )
    if plugin_root is not None:
        candidates.append(plugin_root / "mcp_config.json")
    global_dir = antigravity_global_dir()
    candidates.append(global_dir / "mcp_config.json")
    candidates.append(global_dir / "plugins" / "unreal-antigravity-bridge" / "mcp_config.json")

    seen: set[Path] = set()
    found: list[Path] = []
    for path in candidates:
        res = path.resolve()
        if res not in seen and res.is_file():
            seen.add(res)
            found.append(res)
    return found


def validate_plugin_bundle(plugin_dir: Path) -> dict[str, Any]:
    """Validate an Antigravity plugin directory against official manifest, MCP, hook, rule, and skill schemas."""
    root = Path(plugin_dir).resolve()
    errors: list[str] = []
    warnings: list[str] = []

    manifest_path = root / ".antigravity-plugin" / "plugin.json"
    if not manifest_path.is_file():
        manifest_path = root / "plugin.json"
    if not manifest_path.is_file():
        errors.append("Missing plugin.json (or .antigravity-plugin/plugin.json)")
        return {"valid": False, "errors": errors, "warnings": warnings}

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        errors.append(f"Invalid plugin.json JSON: {exc}")
        return {"valid": False, "errors": errors, "warnings": warnings}

    if not isinstance(manifest, dict):
        errors.append("plugin.json root must be a JSON object")
        return {"valid": False, "errors": errors, "warnings": warnings}

    unknown = sorted(set(manifest) - ALLOWED_PLUGIN_KEYS)
    if unknown:
        errors.append(f"Unsupported top-level plugin.json keys: {unknown}")

    name = manifest.get("name", "")
    if not isinstance(name, str) or not PLUGIN_NAME_RE.fullmatch(name):
        errors.append(f"Invalid plugin.json name {name!r}; must match lowercase kebab-case")

    display_name = manifest.get("displayName", "")
    if not isinstance(display_name, str) or not display_name.strip():
        warnings.append("Missing recommended displayName in plugin.json")
    elif display_name.strip().lower().startswith(FORBIDDEN_DISPLAY_PREFIXES):
        errors.append(f"displayName {display_name!r} must not start with Antigravity/Gemini/Claude/Cursor")

    for req_field in ("description", "version"):
        if not isinstance(manifest.get(req_field), str) or not manifest[req_field].strip():
            warnings.append(f"Missing recommended field {req_field!r} in plugin.json")

    prompts = manifest.get("suggestedPrompts")
    if prompts is not None and (
        not isinstance(prompts, list)
        or len(prompts) > 3
        or any(not isinstance(p, str) or not p.strip() for p in prompts)
    ):
        errors.append("suggestedPrompts must be a list of at most 3 non-empty strings")

    logo = manifest.get("logo")
    if logo is not None:
        if (
            not isinstance(logo, str)
            or logo.startswith(("http://", "https://", "/"))
            or Path(logo).is_absolute()
        ):
            errors.append(f"logo must be a relative path inside plugin root: {logo!r}")
        else:
            logo_path = (root / logo).resolve()
            if not logo_path.is_file() or logo_path.suffix.lower() not in ALLOWED_LOGO_EXTS:
                errors.append(f"logo file missing or unsupported extension: {logo}")

    # Multi-tool files that should not remain in a native Antigravity-only bundle
    for legacy_file in (".mcp.json", "mcp.json", "AGENTS.md", ".codex-plugin", ".claude-plugin"):
        if (root / legacy_file).exists():
            warnings.append(f"Legacy/other-tool artifact present at plugin root: {legacy_file}")

    # Validate mcp_config.json
    mcp_path = root / "mcp_config.json"
    if mcp_path.is_file():
        try:
            mcp_data = json.loads(mcp_path.read_text(encoding="utf-8-sig"))
            servers = mcp_data.get("mcpServers") if isinstance(mcp_data, dict) else None
            if not isinstance(servers, dict) or not servers:
                errors.append("mcp_config.json must define a non-empty mcpServers object")
            else:
                for sname, cfg in servers.items():
                    if not isinstance(cfg, dict):
                        errors.append(f"mcpServers.{sname} must be an object")
                        continue
                    url_val = cfg.get("serverUrl") or cfg.get("url")
                    cmd_val = cfg.get("command")
                    if bool(url_val) == bool(cmd_val):
                        errors.append(
                            f"mcpServers.{sname} must define exactly one of serverUrl/url or command"
                        )
                    if url_val:
                        try:
                            validate_endpoint(str(url_val))
                        except ValueError as exc:
                            errors.append(f"mcpServers.{sname} endpoint error: {exc}")
                    for bad_key in ("type", "tool_timeout_sec", "extensions", "httpUrl"):
                        if bad_key in cfg:
                            errors.append(f"Unsupported MCP config key {bad_key!r} in {sname}")
        except (OSError, ValueError) as exc:
            errors.append(f"Invalid mcp_config.json: {exc}")

    # Validate hooks.json at plugin root
    hooks_path = root / "hooks.json"
    allowed_handler_keys = frozenset({"type", "command", "timeout"})

    def _validate_handler(handler: Any, label: str) -> None:
        if not isinstance(handler, dict) or not handler.get("command"):
            errors.append(f"{label} handlers must define 'command'")
            return
        unknown_keys = sorted(set(handler) - allowed_handler_keys)
        if unknown_keys:
            errors.append(f"{label} contains unsupported handler keys: {unknown_keys}")
        htype = handler.get("type", "command")
        if htype != "command":
            errors.append(f"{label} handler type must be 'command', got {htype!r}")
        if "timeout" in handler and (
            not isinstance(handler["timeout"], int)
            or isinstance(handler["timeout"], bool)
            or handler["timeout"] < 1
        ):
            errors.append(f"{label} handler timeout must be a positive integer")
        if "${CLAUDE_PLUGIN_ROOT}" in str(handler.get("command")):
            errors.append(f"{label} command uses unsupported CLAUDE_PLUGIN_ROOT")

    if hooks_path.is_file():
        try:
            hooks_data = json.loads(hooks_path.read_text(encoding="utf-8-sig"))
            if not isinstance(hooks_data, dict):
                errors.append("hooks.json root must be an object")
            else:
                for hook_name, spec in hooks_data.items():
                    if not isinstance(spec, dict):
                        errors.append(f"hooks.json.{hook_name} must be an object")
                        continue
                    for event_name, entries in spec.items():
                        if event_name == "enabled":
                            if not isinstance(entries, bool):
                                errors.append(f"hooks.json.{hook_name}.enabled must be boolean")
                            continue
                        if event_name not in ALLOWED_HOOK_EVENTS:
                            errors.append(f"Unsupported hook event {event_name!r} in {hook_name}")
                            continue
                        if not isinstance(entries, list):
                            errors.append(f"hooks.json.{hook_name}.{event_name} must be a list")
                            continue
                        if event_name in GROUPED_HOOK_EVENTS:
                            for group in entries:
                                if not isinstance(group, dict) or not isinstance(group.get("hooks"), list):
                                    errors.append(
                                        f"{hook_name}.{event_name} entries must contain 'matcher' and 'hooks'"
                                    )
                                else:
                                    for handler in group["hooks"]:
                                        _validate_handler(handler, f"{hook_name}.{event_name}")
                        else:
                            for handler in entries:
                                _validate_handler(handler, f"{hook_name}.{event_name}")
        except (OSError, ValueError) as exc:
            errors.append(f"Invalid hooks.json: {exc}")

    # Validate rules/
    rules_dir = root / "rules"
    if rules_dir.is_dir():
        for rule_file in sorted(rules_dir.glob("*.md")):
            raw_bytes = rule_file.read_bytes()
            if len(raw_bytes) > MAX_RULE_BYTES:
                errors.append(f"Rule {rule_file.name} exceeds 24,000-byte cap ({len(raw_bytes)} bytes)")
            text = raw_bytes.decode("utf-8")
            if rule_file.name in ("AGENTS.md", "GEMINI.md"):
                if text.lstrip().startswith("---"):
                    errors.append(f"{rule_file.name} must not contain YAML frontmatter")
            else:
                fm_match = re.match(r"^---\r?\n(.*?)\r?\n---", text, re.DOTALL)
                if not fm_match:
                    errors.append(f"Rule {rule_file.name} missing required YAML frontmatter")
                else:
                    fm = fm_match.group(1)
                    trig = re.search(r"^trigger:\s*(\S+)", fm, re.M)
                    if not trig or trig.group(1) not in ALLOWED_RULE_TRIGGERS:
                        errors.append(f"Rule {rule_file.name} missing valid trigger")

    # Validate skills/
    skills_dir = root / "skills"
    skill_names: list[str] = []
    if skills_dir.is_dir():
        for skill_md in sorted(skills_dir.glob("*/SKILL.md")):
            folder_name = skill_md.parent.name
            text = skill_md.read_text(encoding="utf-8")
            fm_match = re.match(r"^---\r?\n(.*?)\r?\n---", text, re.DOTALL)
            if not fm_match:
                errors.append(f"Skill {folder_name} missing YAML frontmatter")
                continue
            fm = fm_match.group(1)
            name_m = re.search(r"^name:\s*([a-z0-9-]+)", fm, re.M)
            desc_m = re.search(r"^description:\s*(.+)", fm, re.M)
            if not name_m:
                errors.append(f"Skill {folder_name} missing lowercase kebab-case name")
            elif name_m.group(1) != folder_name:
                errors.append(
                    f"Skill frontmatter name {name_m.group(1)!r} must match directory {folder_name!r}"
                )
            else:
                skill_names.append(name_m.group(1))
            if not desc_m:
                errors.append(f"Skill {folder_name} missing description")

    return {
        "valid": not errors,
        "manifest": str(manifest_path.relative_to(root)),
        "name": name,
        "skills": skill_names,
        "errors": errors,
        "warnings": warnings,
    }
