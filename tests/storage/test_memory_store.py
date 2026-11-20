"""Contract tests for the Store interface, run against InMemoryStore."""

from datetime import timedelta

from telescore.core.models import Attempt, Paper, Report, Response, utc_now
from telescore.storage.memory import InMemoryStore


def _paper(paper_id: str, class_id: str = "demo-class", qids: list[str] | None = None, age: int = 0) -> Paper:
    return Paper(
        paper_id=paper_id,
        class_id=class_id,
        blueprint_id="bp",
        unit_ids=["U1"],
        question_ids=qids or ["q1"],
        seed=1,
        allocation={"U1": 1},
        created_at=utc_now() - timedelta(minutes=age),
    )


def test_paper_round_trip_and_missing(store: InMemoryStore) -> None:
    store.save_paper(_paper("p1"))
    assert store.get_paper("p1").paper_id == "p1"
    assert store.get_paper("nope") is None


def test_list_papers_by_class_oldest_first(store: InMemoryStore) -> None:
    store.save_paper(_paper("new", age=0))
    store.save_paper(_paper("old", age=10))
    store.save_paper(_paper("other", class_id="12-B"))
    assert [p.paper_id for p in store.list_papers("demo-class")] == ["old", "new"]


def test_seen_question_ids(store: InMemoryStore) -> None:
    store.save_paper(_paper("p1", qids=["a", "b"]))
    store.save_paper(_paper("p2", qids=["b", "c"]))
    store.save_paper(_paper("p3", class_id="12-B", qids=["z"]))
    assert store.seen_question_ids("demo-class") == {"a", "b", "c"}


def test_returned_records_are_copies(store: InMemoryStore) -> None:
    store.save_paper(_paper("p1"))
    store.get_paper("p1").question_ids.append("hacked")
    assert store.get_paper("p1").question_ids == ["q1"]


def test_responses_upsert_by_question(store: InMemoryStore) -> None:
    store.save_response(Response(attempt_id="a1", question_id="q1", answer="1", time_ms=10, answer_changes=0))
    store.save_response(Response(attempt_id="a1", question_id="q1", answer="2", time_ms=20, answer_changes=1))
    store.save_response(Response(attempt_id="a2", question_id="q1", answer="3", time_ms=5, answer_changes=0))
    responses = store.list_responses("a1")
    assert len(responses) == 1 and responses[0].answer == "2"


def test_attempts_and_reports(store: InMemoryStore) -> None:
    store.save_attempt(Attempt(attempt_id="a1", paper_id="p1", nickname="Rocket"))
    assert store.get_attempt("a1").nickname == "Rocket"
    assert [a.attempt_id for a in store.list_attempts("p1")] == ["a1"]
    store.save_report(Report(report_id="r1", attempt_id="a1", audience="student", body="Well done"))
    assert [r.report_id for r in store.list_reports("a1")] == ["r1"]
