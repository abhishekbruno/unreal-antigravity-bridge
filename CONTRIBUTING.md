# Contributing to Unreal Antigravity Bridge

Thank you for contributing to `unreal-antigravity-bridge`.

## Target Environment

- **Operating System:** Windows 10 and Windows 11 exclusively (`x86_64` / `arm64`). macOS and Linux contributions are out of scope for this Windows-exclusive architecture.
- **Python:** Python `3.10`, `3.11`, or `3.12` (zero required runtime dependencies on Python 3.11+; `tomli` on Python 3.10).
- **Unreal Engine:** Unreal Engine `5.8+` (`ModelContextProtocol`, `AllToolsets`, `ToolsetRegistry`).
- **Agent Platform:** Google Antigravity (App, IDE, and `agy` CLI).

## Engineering Standards

1. **Typed Python & Structured Errors:**
   - Place shared library code under `src/unreal_antigravity_bridge/` with explicit type annotations and structured exceptions from `unreal_antigravity_bridge.errors`.
   - Keep `scripts/*.py` as thin CLI wrappers/re-exports without duplicating core logic.
2. **Windows-Native Safety & Bounds:**
   - Always pass subprocess argument lists (`shell=False` by default) and explicit timeouts.
   - Never expose Unreal MCP outside `127.0.0.1` / `localhost` / `::1`.
   - Never commit secrets, `.env` files, private project paths, or SQLite/log dumps.
3. **Antigravity Manifest Integrity:**
   - Validate `plugin.json`, `mcp_config.json`, `hooks.json`, `rules/`, and `skills/*/SKILL.md` against official Antigravity schemas using `python scripts/validate_plugin.py` (and `agy plugin validate` when available).
   - Never invent undocumented manifest fields.
4. **Honest Reporting:**
   - Clearly distinguish offline unit/mocked tests from live Unreal Editor and live Antigravity runtime verification.
   - Never represent deferred module boundaries as implemented runtime capabilities.

## Local Validation Checklist

Run before submitting changes:

```powershell
python -m pip install --no-build-isolation -e .[dev]
ruff check src scripts tests
ruff format --check src scripts tests
pytest -v
python scripts/validate_plugin.py
```
