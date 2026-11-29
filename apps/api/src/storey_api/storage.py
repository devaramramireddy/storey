"""File storage (ADR 0012). Paths are built only from server-generated UUIDs."""

import os
import tempfile
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO


class LocalStorage:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()

    def _path(self, *parts: str) -> Path:
        path = self.root.joinpath(*parts).resolve()
        if self.root not in path.parents:
            raise ValueError("storage path escapes the root")
        return path

    def upload_path(self, workspace_id: uuid.UUID, upload_id: uuid.UUID, ext: str) -> Path:
        return self._path("uploads", str(workspace_id), str(upload_id), f"source{ext}")

    def snapshot_path(
        self, workspace_id: uuid.UUID, dataset_id: uuid.UUID, snapshot_id: uuid.UUID
    ) -> Path:
        return self._path("snapshots", str(workspace_id), str(dataset_id), f"{snapshot_id}.parquet")

    def extract_path(self, workspace_id: uuid.UUID, publication_id: uuid.UUID) -> Path:
        return self._path("publications", str(workspace_id), str(publication_id), "extract.json")

    def remove_extracts(self, workspace_id: uuid.UUID, publication_id: uuid.UUID) -> None:
        """Delete every extract file (live, staged or partial) of a publication."""
        folder = self.extract_path(workspace_id, publication_id).parent
        if folder.exists():
            for f in folder.iterdir():
                f.unlink(missing_ok=True)

    @contextmanager
    def open_write(self, path: Path) -> Iterator[BinaryIO]:
        """Write to a temp file and rename into place, so readers never see partial files."""
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".partial-")
        try:
            with os.fdopen(fd, "wb") as f:
                yield f
            Path(tmp).replace(path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
