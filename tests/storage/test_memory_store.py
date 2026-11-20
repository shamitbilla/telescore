"""Contract tests for the Store interface, run against InMemoryStore."""

from datetime import timedelta

from telescore.core.models import (
    Attempt,
    Blueprint,
    Paper,
    Question,
    Report,
    ReportContent,
    ReportKind,
    ReportLanguage,
    ReportPath,
    Response,
    report_id,
    utc_now,
)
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


def test_question_last_seen_uses_latest_paper(store: InMemoryStore) -> None:
    old, new = _paper("p1", qids=["a", "b"], age=60), _paper("p2", qids=["b", "c"], age=5)
    store.save_paper(new)
    store.save_paper(old)
    store.save_paper(_paper("p3", class_id="12-B", qids=["z"]))
    last_seen = store.question_last_seen("demo-class")
    assert last_seen == {"a": old.created_at, "b": new.created_at, "c": new.created_at}


def test_questions_upsert_and_delete(store: InMemoryStore, bank: list[Question]) -> None:
    store.save_questions(bank[:3])
    store.save_questions(bank[:3])
    assert [q.id for q in store.list_questions()] == sorted(q.id for q in bank[:3])
    store.delete_questions([bank[0].id, "unknown"])
    assert len(store.list_questions()) == 2


def test_active_blueprint(store: InMemoryStore, blueprint: Blueprint) -> None:
    assert store.get_active_blueprint() is None
    store.save_blueprint(blueprint)
    assert store.get_active_blueprint() is None
    store.set_active_blueprint(blueprint.blueprint_id)
    assert store.get_active_blueprint() == blueprint
    store.set_active_blueprint("missing")
    assert store.get_active_blueprint() is None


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
    content = ReportContent(headline="Well done", actions=["a", "b", "c"], chapters=[])
    rid = report_id(ReportKind.STUDENT, "a1", ReportLanguage.EN)
    report = Report(
        report_id=rid, kind=ReportKind.STUDENT, subject_id="a1", lang=ReportLanguage.EN,
        content=content, metrics={"score": 4}, path=ReportPath.TEMPLATE,
    )  # fmt: skip
    store.save_report(report)
    store.save_report(report)  # same id overwrites
    assert [r.report_id for r in store.list_reports("a1")] == ["student-a1-en"]
    assert store.get_report(rid).metrics == {"score": 4}
    assert store.get_report("missing") is None
