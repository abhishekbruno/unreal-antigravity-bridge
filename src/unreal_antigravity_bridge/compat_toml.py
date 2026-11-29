"""Cross-version TOML parsing compatibility helper (Python 3.10+).

Prefers standard library ``tomllib`` (Python 3.11+).
Falls back to ``tomli`` on Python 3.10.
"""

from __future__ import annotations

try:
    import tomllib
except ModuleNotFoundError:
    try:
        import tomli as tomllib  # type: ignore[no-redef]
    except ModuleNotFoundError as inner_exc:
        raise ImportError(
            "TOML parsing requires 'tomllib' (Python 3.11+) or 'tomli' (Python < 3.11). "
            "Install with: pip install tomli"
        ) from inner_exc

__all__ = ["tomllib"]
