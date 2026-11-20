"""reset_runtime_data: removes papers, attempts, responses and reports; keeps reference data."""

from telescore.storage.reset import reset_runtime_data


class FakeDoc:
    """A document snapshot that is also its own reference."""

    def __init__(self, parent: "FakeCollection", doc_id: str) -> None:
        self.parent, self.id = parent, doc_id
        self.reference = self
        self.subcollections: dict[str, FakeCollection] = {}

    def collection(self, name: str) -> "FakeCollection":
        return self.subcollections.setdefault(name, FakeCollection())

    def delete(self) -> None:
        del self.parent.docs[self.id]


class FakeCollection:
    def __init__(self) -> None:
        self.docs: dict[str, FakeDoc] = {}

    def add(self, doc_id: str) -> FakeDoc:
        self.docs[doc_id] = FakeDoc(self, doc_id)
        return self.docs[doc_id]

    def stream(self) -> list[FakeDoc]:
        return list(self.docs.values())


class FakeDb:
    def __init__(self) -> None:
        self.collections: dict[str, FakeCollection] = {}

    def collection(self, name: str) -> FakeCollection:
        return self.collections.setdefault(name, FakeCollection())


def populated() -> FakeDb:
    db = FakeDb()
    for q in ("q1", "q2", "q3"):
        db.collection("questions").add(q)
    db.collection("blueprints").add("bp")
    db.collection("config").add("active_blueprint")
    db.collection("papers").add("p1")
    db.collection("papers").add("p2")
    for a in ("a1", "a2"):
        attempt = db.collection("attempts").add(a)
        for r in ("r1", "r2", "r3"):
            attempt.collection("responses").add(r)
    db.collection("reports").add("student-a1")
    db.collection("reports").add("class-p1")
    db.collection("reports").add("class-p2")
    return db


def test_dry_run_counts_and_changes_nothing() -> None:
    db = populated()
    assert reset_runtime_data(db) == {"papers": 2, "attempts": 2, "responses": 6, "reports": 3}
    assert len(db.collection("papers").docs) == 2 and len(db.collection("attempts").docs) == 2
    assert len(db.collection("attempts").docs["a1"].collection("responses").docs) == 3


def test_delete_removes_runtime_data_and_keeps_reference_data() -> None:
    db = populated()
    assert reset_runtime_data(db, delete=True) == {"papers": 2, "attempts": 2, "responses": 6, "reports": 3}
    for name in ("papers", "attempts", "reports"):
        assert db.collection(name).docs == {}
    assert len(db.collection("questions").docs) == 3
    assert len(db.collection("blueprints").docs) == 1 and len(db.collection("config").docs) == 1
    assert reset_runtime_data(db, delete=True) == {"papers": 0, "attempts": 0, "responses": 0, "reports": 0}
