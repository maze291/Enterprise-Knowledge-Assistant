"""Minimal connector interface and a deterministic local-directory source."""

from __future__ import annotations

import mimetypes
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path

from .models import SourceArtifact, SourceSpec, deterministic_source_id


class DocumentConnector(ABC):
    """The complete connector contract needed by this prototype."""

    @abstractmethod
    def discover(self) -> tuple[SourceSpec, ...]:
        """Return the connector's explicitly bounded source set."""

    @abstractmethod
    def fetch(self, spec: SourceSpec) -> SourceArtifact:
        """Fetch one discovered source without writing it to disk."""


class LocalDirectoryConnector(DocumentConnector):
    """Read only supported documents immediately under one local directory."""

    SUPPORTED = {".html": "text/html", ".htm": "text/html", ".md": "text/markdown",
                 ".markdown": "text/markdown", ".pdf": "application/pdf"}

    def __init__(self, directory: Path):
        self.directory = directory.resolve()

    def discover(self) -> tuple[SourceSpec, ...]:
        if not self.directory.is_dir():
            raise FileNotFoundError(self.directory)
        specs = []
        for path in sorted(self.directory.iterdir(), key=lambda item: item.name.lower()):
            if not path.is_file() or path.suffix.lower() not in self.SUPPORTED:
                continue
            doc_id = path.stem
            specs.append(SourceSpec(
                source_id=deterministic_source_id("local", doc_id),
                stable_document_id=doc_id,
                title=doc_id.replace("-", " ").replace("_", " ").strip(),
                source_url=path.as_uri(),
                content_url=path.as_uri(),
                local_source_filename=path.name,
                content_type=self.SUPPORTED.get(path.suffix.lower())
                or mimetypes.guess_type(path.name)[0] or "application/octet-stream",
            ))
        return tuple(specs)

    def fetch(self, spec: SourceSpec) -> SourceArtifact:
        path = (self.directory / spec.local_source_filename).resolve()
        if path.parent != self.directory or not path.is_file():
            raise FileNotFoundError(spec.local_source_filename)
        retrieved = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        return SourceArtifact.from_content(spec, path.read_bytes(), retrieved)
