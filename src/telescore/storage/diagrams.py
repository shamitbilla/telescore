"""Diagram storage: question images, looked up by question id.

- LocalDiagramStore: a folder of "<question_id>.<ext>" files (the layout of data/diagrams/).
  Used in tests and local development.
- GcsDiagramStore: a private Cloud Storage bucket, objects named "diagrams/<question_id>".
  Read with the service account's credentials; the bucket is never public.

The API serves either at /api/diagrams/{question_id}.
"""

import mimetypes
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from google.cloud import storage

from telescore.core.config import DiagramBackend, Settings

GCS_PREFIX = "diagrams/"
DEFAULT_CONTENT_TYPE = "application/octet-stream"


@dataclass(frozen=True)
class Diagram:
    """An image and its MIME type."""

    content: bytes
    content_type: str


def content_type_for(path: Path) -> str:
    """Guess an image's MIME type from its file name (e.g. image/png)."""
    return mimetypes.guess_type(path.name)[0] or DEFAULT_CONTENT_TYPE


class DiagramStore(ABC):
    """Read and write question diagrams by question id."""

    @abstractmethod
    def get(self, question_id: str) -> Diagram | None:
        """Return the diagram for a question, or None if there is none."""

    @abstractmethod
    def put(self, question_id: str, diagram: Diagram) -> None:
        """Insert or overwrite the diagram for a question."""

    @abstractmethod
    def list_ids(self) -> list[str]:
        """Return the question ids that have a diagram, sorted."""


class LocalDiagramStore(DiagramStore):
    """Diagrams as files in a folder: "<question_id>.png" and so on."""

    def __init__(self, directory: Path) -> None:
        """Use `directory`; it is created on the first put."""
        self._dir = directory

    def _find(self, question_id: str) -> Path | None:
        """The file for a question, whatever its extension, or None."""
        if not self._dir.is_dir():
            return None
        return next((p for p in sorted(self._dir.iterdir()) if p.is_file() and p.stem == question_id), None)

    def get(self, question_id: str) -> Diagram | None:
        """Read the file for a question, or None if it does not exist."""
        path = self._find(question_id)
        return Diagram(path.read_bytes(), content_type_for(path)) if path else None

    def put(self, question_id: str, diagram: Diagram) -> None:
        """Write "<question_id><ext>", replacing any existing file for that question."""
        self._dir.mkdir(parents=True, exist_ok=True)
        if (old := self._find(question_id)) is not None:
            old.unlink()
        extension = mimetypes.guess_extension(diagram.content_type) or ""
        (self._dir / f"{question_id}{extension}").write_bytes(diagram.content)

    def list_ids(self) -> list[str]:
        """Question ids with a file in the folder."""
        if not self._dir.is_dir():
            return []
        return sorted({p.stem for p in self._dir.iterdir() if p.is_file() and not p.name.startswith(".")})


class GcsDiagramStore(DiagramStore):
    """Diagrams in a private Cloud Storage bucket as objects "diagrams/<question_id>"."""

    def __init__(self, bucket_name: str, client: storage.Client | None = None, project: str | None = None) -> None:
        """Use the given client, or build one with application default credentials."""
        self._bucket = (client or storage.Client(project=project)).bucket(bucket_name)

    def get(self, question_id: str) -> Diagram | None:
        """Download the object for a question, or None if it does not exist."""
        blob = self._bucket.get_blob(f"{GCS_PREFIX}{question_id}")
        if blob is None:
            return None
        return Diagram(blob.download_as_bytes(), blob.content_type or DEFAULT_CONTENT_TYPE)

    def put(self, question_id: str, diagram: Diagram) -> None:
        """Upload (or overwrite) the object for a question."""
        blob = self._bucket.blob(f"{GCS_PREFIX}{question_id}")
        blob.upload_from_string(diagram.content, content_type=diagram.content_type)

    def list_ids(self) -> list[str]:
        """Question ids with an object under diagrams/."""
        return sorted(b.name.removeprefix(GCS_PREFIX) for b in self._bucket.list_blobs(prefix=GCS_PREFIX))


def make_diagram_store(settings: Settings) -> DiagramStore:
    """Return the DiagramStore named in settings (TELESCORE_DIAGRAMS=local|gcs)."""
    if settings.diagram_backend is DiagramBackend.GCS:
        return GcsDiagramStore(settings.diagrams_bucket, project=settings.google_cloud_project)
    return LocalDiagramStore(settings.diagrams_dir)
