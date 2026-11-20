"""End-to-end API tests over the fixtures and an in-memory store."""

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from telescore.api.app import create_app
from telescore.core.config import Settings, StoreBackend
from telescore.core.errors import DataFileError
from telescore.storage.memory import InMemoryStore

TICKED = ["U2", "U5", "U11", "U12", "U13", "U16"]


def _new_paper(client: TestClient, **body: object) -> dict:
    response = client.post("/api/papers", json={"unit_ids": TICKED, **body})
    assert response.status_code == 201, response.text
    return response.json()


def test_health(client: TestClient) -> None:
    body = client.get("/api/health").json()
    assert body == {"status": "ok", "questions": 150, "blueprint_id": "bp-fixture-v1", "store": "memory"}


def test_blueprint_is_teacher_view(client: TestClient) -> None:
    body = client.get("/api/blueprint").json()
    assert sum(c["questions"] for c in body["chapters"]) == 25
    assert "validation" not in body
    assert all("range" not in c for c in body["chapters"])


def test_create_paper_defaults(client: TestClient) -> None:
    created = _new_paper(client)
    paper = created["paper"]
    assert len(paper["question_ids"]) == 5
    assert paper["class_id"] == "demo-class"
    assert isinstance(paper["seed"], int)
    assert created["student_url"] == f"/p/{paper['paper_id']}"


def test_second_paper_avoids_seen_questions(client: TestClient) -> None:
    first = set(_new_paper(client)["paper"]["question_ids"])
    second = set(_new_paper(client)["paper"]["question_ids"])
    other_class = set(_new_paper(client, class_id="12-B", seed=1)["paper"]["question_ids"])
    assert not first & second
    assert other_class  # a different class has seen nothing


def test_paper_errors(client: TestClient) -> None:
    assert client.post("/api/papers", json={"unit_ids": ["U99"]}).status_code == 422
    assert client.post("/api/papers", json={"unit_ids": []}).status_code == 422
    assert client.post("/api/papers", json={"unit_ids": ["U2"], "n": 11}).status_code == 422
    assert client.get("/api/papers/p-missing").status_code == 404


def test_student_paper_hides_answers(client: TestClient) -> None:
    paper_id = _new_paper(client)["paper"]["paper_id"]
    response = client.get(f"/api/papers/{paper_id}")
    assert response.status_code == 200
    assert '"answer"' not in response.text and '"pattern"' not in response.text
    assert response.json()["total_questions"] == 5


def test_full_attempt_flow(client: TestClient) -> None:
    paper_id = _new_paper(client, seed=5)["paper"]["paper_id"]
    questions = client.get(f"/api/papers/{paper_id}").json()["questions"]

    attempt = client.post(f"/api/papers/{paper_id}/attempts", json={"nickname": "Rocket"})
    assert attempt.status_code == 201
    attempt_id = attempt.json()["attempt_id"]

    mcq = next(q for q in questions if q["type"] == "MCQ")
    num = next(q for q in questions if q["type"] == "NUM")
    payload = {
        "responses": [
            {"question_id": mcq["question_id"], "answer": "2", "time_ms": 30500, "answer_changes": 1},
            {"question_id": num["question_id"], "answer": "12.5", "time_ms": 61000, "answer_changes": 0},
        ]
    }
    for _ in range(2):  # idempotent
        saved = client.put(f"/api/attempts/{attempt_id}/responses", json=payload)
        assert saved.status_code == 200 and saved.json()["saved"] == 2

    bad = {"responses": [{"question_id": mcq["question_id"], "answer": "7", "time_ms": 1}]}
    assert client.put(f"/api/attempts/{attempt_id}/responses", json=bad).status_code == 422

    submitted = client.post(f"/api/attempts/{attempt_id}/submit")
    assert submitted.status_code == 200
    assert submitted.json()["answered"] == 2 and submitted.json()["attempt"]["status"] == "submitted"
    assert client.post(f"/api/attempts/{attempt_id}/submit").status_code == 200
    assert client.put(f"/api/attempts/{attempt_id}/responses", json=payload).status_code == 409


def test_attempt_errors(client: TestClient) -> None:
    assert client.post("/api/papers/p-missing/attempts", json={"nickname": "Fox"}).status_code == 404
    assert client.post("/api/attempts/a-missing/submit").status_code == 404


def test_diagrams_served_by_question_id(client: TestClient) -> None:
    response = client.get("/api/diagrams/JM2024-27J1-Q03")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"
    assert response.content.startswith(b"\x89PNG")
    assert client.get("/api/diagrams/JM2024-27J1-Q04").status_code == 404  # question without a diagram
    assert client.get("/api/diagrams/no-such-question").status_code == 404


def test_paper_never_fails_when_class_runs_out(client: TestClient) -> None:
    for _ in range(12):  # far more than the fresh questions in two units
        created = client.post("/api/papers", json={"unit_ids": ["U2", "U5"], "n": 10, "class_id": "12-C"})
        assert created.status_code == 201
    assert any("earlier test" in note for note in created.json()["paper"]["notes"])


def test_startup_fails_without_reference_data(settings: Settings) -> None:
    with pytest.raises(DataFileError, match="seed_reference_data"):
        create_app(settings=replace(settings, store_backend=StoreBackend.FIRESTORE), store=InMemoryStore())


def test_blueprint_map_endpoint(client) -> None:  # type: ignore[no-untyped-def]
    body = client.get("/api/blueprint/map").json()
    assert body["heading"].endswith("25 questions, as we expect them")
    assert sum(t["questions"] for t in body["tiles"]) == 25
    assert all(set(t["rect"]) == {"x", "y", "w", "h"} and t["sentences"] for t in body["tiles"])
    assert "avg_error" not in str(body) and "range" not in body


def test_exclude_diagrams_leaves_out_every_question_with_a_diagram(client, bank) -> None:  # type: ignore[no-untyped-def]
    with_diagram = {q.id for q in bank if q.has_diagram}
    assert with_diagram  # the fixtures have some, so this test means something
    units = client.get("/api/blueprint").json()["chapters"]
    all_units = [c["unit_id"] for c in units]
    for n in (5, 10):
        body = client.post("/api/papers", json={"unit_ids": all_units, "n": n, "exclude_diagrams": True, "class_id": f"nd-{n}"}).json()
        assert body["paper"]["question_ids"] and not set(body["paper"]["question_ids"]) & with_diagram
        shown = client.get(f"/api/papers/{body['paper']['paper_id']}").json()["questions"]
        assert all(q["diagram_url"] is None for q in shown)
