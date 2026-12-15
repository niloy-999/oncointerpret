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

    def persist(self, key: str) -> None:  # no-op: the local disk is the only copy
        return None

    def persist_tree(self, prefix: str) -> None:
        return None


class MirroredStorage(LocalStorage):
    """LocalStorage plus a durable copy of every persisted file in the database. The disk stays the working copy (the pipeline needs real paths);
    a file that has vanished from disk (container restart on an ephemeral host) is restored from the database the next time its key is opened."""

    def path(self, key: str) -> Path:
        p = super().path(key)
        if not p.exists():
            self._restore(key, p)
        return p

    def _restore(self, key: str, dest: Path) -> None:
        from sqlalchemy import select

        from app.db import session_factory
        from app.models import StoredBlob
        with session_factory()() as db:
            data = db.scalar(select(StoredBlob.data).where(StoredBlob.key == key))
        if data is not None:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)

    def persist(self, key: str) -> None:
        from app.db import session_factory
        from app.models import StoredBlob
        p = LocalStorage.path(self, key)
        if not p.is_file():
            return
        data = p.read_bytes()
        with session_factory()() as db:
            row = db.get(StoredBlob, key)
            if row is None:
                db.add(StoredBlob(key=key, data=data, size_bytes=len(data)))
            else:
                row.data, row.size_bytes = data, len(data)
            db.commit()

    def persist_tree(self, prefix: str) -> None:
        root = LocalStorage.path(self, prefix)
        for f in sorted(root.rglob("*")) if root.is_dir() else []:
            if f.is_file() and not f.name.endswith(".part"):
                self.persist(f.relative_to(self.root).as_posix())

    def delete(self, key: str) -> None:
        from app.db import session_factory
        from app.models import StoredBlob
        super().delete(key)
        with session_factory()() as db:
            row = db.get(StoredBlob, key)
            if row is not None:
                db.delete(row)
                db.commit()
