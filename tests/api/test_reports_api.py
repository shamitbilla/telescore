"""Report endpoints end to end: submit -> student report (en, mr) -> class results and report."""

import pytest
from fastapi.testclient import TestClient

from telescore.core.errors import GeminiUnavailableError
from telescore.core.models import ReportKind, ReportLanguage, report_id
from telescore.engine.report_writer import CLASS_SYSTEM
from telescore.storage.memory import InMemoryStore
from tests.fakes import FakeGemini, plain_report

TICKED = ["U2", "U5", "U11", "U12", "U13", "U16"]


def _paper(client: TestClient) -> tuple[str, list[dict]]:
    paper_id = client.post("/api/papers", json={"unit_ids": TICKED, "seed": 3}).json()["paper"]["paper_id"]
    return paper_id, client.get(f"/api/papers/{paper_id}").json()["questions"]


def _take(client: TestClient, paper_id: str, questions: list[dict], nickname: str, seconds: int, submit: bool = True) -> str:
    attempt_id = client.post(f"/api/papers/{paper_id}/attempts", json={"nickname": nickname}).json()["attempt_id"]
    responses = [
        {"question_id": q["question_id"], "answer": "1" if q["type"] == "MCQ" else "5", "time_ms": seconds * 1000}
        for q in questions
    ]
    assert client.put(f"/api/attempts/{attempt_id}/responses", json={"responses": responses}).status_code == 200
    if submit:
        assert client.post(f"/api/attempts/{attempt_id}/submit").status_code == 200
    return attempt_id


def test_report_needs_a_submitted_attempt(client: TestClient) -> None:
    paper_id, questions = _paper(client)
    attempt_id = _take(client, paper_id, questions, "Rocket", 30, submit=False)
    assert client.get(f"/api/attempts/{attempt_id}/report").status_code == 409
    assert client.get("/api/attempts/a-missing/report").status_code == 404


def test_student_report_after_submit(client: TestClient, store: InMemoryStore, gemini: FakeGemini) -> None:
    paper_id, questions = _paper(client)
    attempt_id = _take(client, paper_id, questions, "Rocket", 30)
    body = client.get(f"/api/attempts/{attempt_id}/report").json()
    assert body["status"] == "ready" and body["lang"] == "en" and body["path"] == "gemini"
    assert body["metrics"]["questions"] == 5 and len(body["metrics"]["question_results"]) == 5
    assert body["metrics"]["predicted"]["max_score"] == 100
    assert body["report"]["headline"] == plain_report().headline
    assert store.get_report(report_id(ReportKind.STUDENT, attempt_id, ReportLanguage.EN)) is not None
    assert all("Rocket" not in prompt for prompt, _ in gemini.calls)
    # cached: a second read makes no new Gemini call
    calls = len(gemini.calls)
    assert client.get(f"/api/attempts/{attempt_id}/report").json()["status"] == "ready"
    assert len(gemini.calls) == calls


def test_marathi_is_translated_once_and_cached(client: TestClient, gemini: FakeGemini) -> None:
    paper_id, questions = _paper(client)
    attempt_id = _take(client, paper_id, questions, "Rocket", 30)
    client.get(f"/api/attempts/{attempt_id}/report")
    before = len(gemini.calls)
    first = client.get(f"/api/attempts/{attempt_id}/report", params={"lang": "mr"}).json()
    assert first["status"] == "ready" and first["lang"] == "mr" and first["path"] == "translated"
    assert len(gemini.calls) == before + 1
    client.get(f"/api/attempts/{attempt_id}/report", params={"lang": "mr"})
    assert len(gemini.calls) == before + 1


@pytest.mark.parametrize("gemini", [FakeGemini(plain_report(), GeminiUnavailableError("503"))])
def test_marathi_falls_back_to_english_with_notice(client: TestClient) -> None:
    paper_id, questions = _paper(client)
    attempt_id = _take(client, paper_id, questions, "Rocket", 30)
    body = client.get(f"/api/attempts/{attempt_id}/report", params={"lang": "mr"}).json()
    assert body["status"] == "ready" and body["lang"] == "en" and body["requested_lang"] == "mr"
    assert "Marathi is not available" in body["notice"]


def test_bad_language_is_rejected(client: TestClient) -> None:
    paper_id, questions = _paper(client)
    attempt_id = _take(client, paper_id, questions, "Rocket", 30)
    assert client.get(f"/api/attempts/{attempt_id}/report", params={"lang": "fr"}).status_code == 422


def test_results_and_class_report(client: TestClient, gemini: FakeGemini) -> None:
    paper_id, questions = _paper(client)
    empty = client.get(f"/api/papers/{paper_id}/results").json()
    assert empty["submissions"] == 0 and empty["class_report"] is None
    assert client.post(f"/api/papers/{paper_id}/report").status_code == 409

    _take(client, paper_id, questions, "Rocket", 60)
    _take(client, paper_id, questions, "Comet", 2)
    _take(client, paper_id, questions, "Late", 60, submit=False)
    results = client.get(f"/api/papers/{paper_id}/results").json()
    assert (results["submissions"], results["in_progress"]) == (2, 1)
    assert [s["nickname"] for s in results["students"]] == ["Rocket", "Comet"]  # teacher screen only
    assert results["metrics"]["guessers"] == ["Student 2"]
    assert len(results["metrics"]["chapters"][0]["cells"]) == 2

    def class_calls() -> list[str]:  # student report jobs run in the background, so count only these
        return [prompt for prompt, system in gemini.calls if system == CLASS_SYSTEM]

    report = client.post(f"/api/papers/{paper_id}/report").json()
    assert report["submissions"] == 2 and report["path"] == "gemini"
    assert len(class_calls()) == 1
    class_prompt = class_calls()[0]
    assert "Rocket" not in class_prompt and "Comet" not in class_prompt and "Student 2" in class_prompt

    # no new submissions: cached, no Gemini call
    client.post(f"/api/papers/{paper_id}/report")
    assert len(class_calls()) == 1
    assert client.get(f"/api/papers/{paper_id}/results").json()["class_report_is_current"] is True

    # a new submission makes it stale; asking again regenerates
    _take(client, paper_id, questions, "Nova", 60)
    assert client.get(f"/api/papers/{paper_id}/results").json()["class_report_is_current"] is False
    assert client.post(f"/api/papers/{paper_id}/report").json()["submissions"] == 3


def test_results_unknown_paper(client: TestClient) -> None:
    assert client.get("/api/papers/p-missing/results").status_code == 404
    assert client.post("/api/papers/p-missing/report").status_code == 404
