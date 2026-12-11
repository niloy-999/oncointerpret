from __future__ import annotations

import hashlib
import os
import uuid
from collections.abc import Iterable
from pathlib import Path

from app.core.errors import ApiError


class LocalStorage:
    """Filesystem storage with server-generated keys. Keys never derive from user input, so path traversal is impossible;
    `path()` additionally verifies containment. (S3-compatible storage is a planned alternative implementation.)"""

    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def new_key(self, prefix: str, suffix: str = "") -> str:
        return f"{prefix}/{uuid.uuid4().hex}{suffix}"

    def path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if not p.is_relative_to(self.root):
            raise ValueError("storage key escapes root")
        return p

    def save_stream(self, key: str, chunks: Iterable[bytes], max_bytes: int) -> tuple[str, int]:
        dest = self.path(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".part")
        h, size = hashlib.sha256(), 0
        try:
            with open(tmp, "wb") as fh:
                for chunk in chunks:
                    size += len(chunk)
                    if size > max_bytes:
                        raise ApiError(413, "FILE_TOO_LARGE", f"File exceeds the {max_bytes // (1024 * 1024)} MB limit")
                    h.update(chunk)
                    fh.write(chunk)
            os.replace(tmp, dest)
        finally:
            if tmp.exists():
                tmp.unlink(missing_ok=True)
        return h.hexdigest(), size

    def delete(self, key: str) -> None:
        self.path(key).unlink(missing_ok=True)
