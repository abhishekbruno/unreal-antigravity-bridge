"""Exclusive cross-process file lock primitives shared by Blueprint and Gameplay tooling."""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any


class AssetLock:
    """Exclusive cross-process lock file. Stale locks require explicit inspection."""

    def __init__(self, directory: Path | str, key: str) -> None:
        self.path = Path(directory) / (hashlib.sha256(key.casefold().encode()).hexdigest() + ".lock")
        self.fd: int | None = None

    def __enter__(self) -> AssetLock:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self.fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError as exc:
            raise RuntimeError("Mutation lock exists; inspect owner/journal before manual recovery") from exc
        os.write(self.fd, json.dumps({"pid": os.getpid(), "started": time.time()}).encode())
        os.fsync(self.fd)
        return self

    def __exit__(self, *args: Any) -> None:
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
        self.path.unlink(missing_ok=True)


__all__ = ["AssetLock"]
