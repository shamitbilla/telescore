"""Tests for LocalDiagramStore (GcsDiagramStore is checked live by the seed script)."""

from pathlib import Path

from telescore.storage.diagrams import Diagram, LocalDiagramStore, content_type_for

PNG = b"\x89PNG\r\n\x1a\nfake"


def test_get_finds_file_by_question_id(tmp_path: Path) -> None:
    (tmp_path / "JM2024-27J1-Q26.png").write_bytes(PNG)
    diagram = LocalDiagramStore(tmp_path).get("JM2024-27J1-Q26")
    assert diagram == Diagram(PNG, "image/png")
    assert LocalDiagramStore(tmp_path).get("missing") is None
    assert LocalDiagramStore(tmp_path / "nope").get("x") is None


def test_put_overwrites(tmp_path: Path) -> None:
    store = LocalDiagramStore(tmp_path / "d")
    store.put("q1", Diagram(b"one", "image/png"))
    store.put("q1", Diagram(b"two", "image/jpeg"))
    assert store.get("q1").content == b"two"
    assert store.list_ids() == ["q1"]


def test_content_type_for() -> None:
    assert content_type_for(Path("a.png")) == "image/png"
    assert content_type_for(Path("a.jpg")) == "image/jpeg"
    assert content_type_for(Path("a")) == "application/octet-stream"
