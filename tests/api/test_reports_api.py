"""Report endpoints end to end: submit -> rule-based report at once -> Gemini upgrade -> class report."""

import time

from fastapi.testclient import TestClient

from telescore.core.errors import GeminiUnavailableError
from telescore.core.models import ReportKind, report_id
from telescore.storage.memory import InMemoryStore
from tests.fakes import FakeGemini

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


def _until_upgraded(client: TestClient, attempt_id: str) -> dict:
    for _ in range(100):
        body = client.get(f"/api/attempts/{attempt_id}/report").json()
        if body["upgrade"] != "pending":
            return body
        time.sleep(0.05)
    raise AssertionError("upgrade never finished")


def test_report_needs_a_submitted_attempt(client: TestClient) -> None:
    paper_id, questions = _paper(client)
    attempt_id = _take(client, paper_id, questions, "Rocket", 30, submit=False)
    assert client.get(f"/api/attempts/{attempt_id}/report").status_code == 409
    assert client.get("/api/attempts/a-missing/report").status_code == 404


def test_rule_based_report_at_once_then_gemini_upgrade(client: TestClient, store: InMemoryStore, gemini: FakeGemini) -> None:
    paper_id, questions = _paper(client)
    attempt_id = _take(client, paper_id, questions, "Rocket", 30)
    stored = store.get_report(report_id(ReportKind.STUDENT, attempt_id))
    assert stored is not None  # written during submit, before any Gemini call returns
    body = _until_upgraded(client, attempt_id)
    assert body["upgrade"] == "done" and body["path"] == "gemini"
    assert body["report"]["headline"].startswith("Gemini: ")
    assert len(body["report"]["actions"]) == 3
    assert all("Rocket" not in prompt for prompt, _ in gemini.calls)
    assert all(o["thinking_level"] == "minimal" and o["timeout_s"] == 180.0 for o in gemini.options)


def test_failed_upgrade_keeps_rule_based_report(settings, store) -> None:  # type: ignore[no-untyped-def]
    from telescore.api.app import create_app
    from telescore.storage.diagrams import LocalDiagramStore

    app = create_app(settings=settings, store=store, diagrams=LocalDiagramStore(settings.diagrams_dir),
                     gemini=FakeGemini(GeminiUnavailableError("503")))  # fmt: skip
    with TestClient(app) as client:
        paper_id, questions = _paper(client)
        attempt_id = _take(client, paper_id, questions, "Rocket", 30)
        body = _until_upgraded(client, attempt_id)
        assert body["upgrade"] == "failed" and body["path"] == "rules"


def test_results_and_class_report(client: TestClient) -> None:
    paper_id, questions = _paper(client)
    empty = client.get(f"/api/papers/{paper_id}/results").json()
    assert empty["submissions"] == 0 and empty["class_report"] is None
    assert client.post(f"/api/papers/{paper_id}/report").status_code == 409

    _take(client, paper_id, questions, "Rocket", 60)
    _take(client, paper_id, questions, "Comet", 2)
    _take(client, paper_id, questions, "Late", 60, submit=False)
    results = client.get(f"/api/papers/{paper_id}/results").json()
    assert (results["submissions"], results["in_progress"]) == (2, 1)
    assert [s["nickname"] for s in results["students"]] == ["Rocket", "Comet"]
    assert results["metrics"]["guessers"] == ["Student 2"]
    assert results["class_report"]["submissions"] == 2
    assert client.post(f"/api/papers/{paper_id}/report").json()["submissions"] == 2


def test_results_unknown_paper(client: TestClient) -> None:
    assert client.get("/api/papers/p-missing/results").status_code == 404
    assert client.post("/api/papers/p-missing/report").status_code == 404


def test_marathi_report_is_instant_rule_based_with_the_same_numbers(client: TestClient, gemini: FakeGemini) -> None:
    import re

    paper_id, questions = _paper(client)
    attempt_id = _take(client, paper_id, questions, "Rocket", 30)
    english = _until_upgraded(client, attempt_id)
    calls = len(gemini.calls)
    marathi = client.get(f"/api/attempts/{attempt_id}/report?lang=mr").json()
    assert len(gemini.calls) == calls  # no model call for Marathi
    assert marathi["language"] == "mr" and marathi["path"] == "rules"
    assert re.search(r"[ऀ-ॿ]", marathi["report"]["headline"])
    assert marathi["metrics"] == english["metrics"]
    numbers = lambda t: sorted(re.findall(r"\d+(?:\.\d+)?", t))  # noqa: E731
    assert numbers(marathi["report"]["headline"]) == numbers(english["report"]["headline"].removeprefix("Gemini: "))
    assert client.get(f"/api/attempts/{attempt_id}/report?lang=xx").status_code == 422


def test_class_report_in_marathi(client: TestClient) -> None:
    paper_id, questions = _paper(client)
    _take(client, paper_id, questions, "Rocket", 60)
    body = client.get(f"/api/papers/{paper_id}/results?lang=mr").json()
    assert body["class_report"]["language"] == "mr" and body["class_report"]["path"] == "rules"
    assert "विद्यार्थी" in body["class_report"]["report"]["headline"]


def test_report_get_never_waits_for_gemini(settings, store) -> None:  # type: ignore[no-untyped-def]
    import threading

    from telescore.api.app import create_app
    from telescore.storage.diagrams import LocalDiagramStore
    from tests.fakes import echo_draft

    gate = threading.Event()

    def slow(prompt: str, system: str | None):  # type: ignore[no-untyped-def]
        gate.wait(10)
        return echo_draft(prompt, system)

    app = create_app(settings=settings, store=store, diagrams=LocalDiagramStore(settings.diagrams_dir), gemini=FakeGemini(slow))
    with TestClient(app) as client:
        paper_id, questions = _paper(client)
        attempt_id = _take(client, paper_id, questions, "Rocket", 30)
        started = time.perf_counter()
        body = client.get(f"/api/attempts/{attempt_id}/report").json()
        assert time.perf_counter() - started < 1.0
        assert body["path"] == "rules" and body["upgrade"] == "pending"
        gate.set()
        assert _until_upgraded(client, attempt_id)["path"] == "gemini"


def test_insights_in_report_and_results(client: TestClient) -> None:
    paper_id, questions = _paper(client)
    first = _take(client, paper_id, questions, "Rocket", 60)
    assert client.get(f"/api/attempts/{first}/report").json()["insights"] is None  # nobody to compare with yet
    second = _take(client, paper_id, questions, "Comet", 60)
    _take(client, paper_id, questions, "Late", 60, submit=False)

    body = client.get(f"/api/attempts/{second}/report").json()
    insights = body["insights"]
    assert insights["class_size"] == 2 and insights["rank"] == 1  # same answers: tied, both first
    assert insights["rank_text"] == "You ranked 1st of 2 in this test."
    assert len(insights["questions"]) == len(questions) and len(insights["chapters"]) >= 1
    mr = client.get(f"/api/attempts/{second}/report?lang=mr").json()["insights"]
    assert mr["rank"] == 1 and mr["rank_text"] != insights["rank_text"]

    results = client.get(f"/api/papers/{paper_id}/results").json()
    assert results["insights"]["not_submitted"] == 1 == results["in_progress"]
    assert sum(b["students"] for b in results["insights"]["score_distribution"]) == 2
    assert len(results["insights"]["questions"]) == len(questions)
    empty = client.get(f"/api/papers/{_paper(client)[0]}/results").json()["insights"]
    assert empty["questions"] == [] and empty["score_distribution"] == []
