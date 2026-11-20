"""AppState: everything a request handler needs, built once at startup."""

from dataclasses import dataclass, field

from telescore.api.jobs import ReportJobs
from telescore.core.config import Settings
from telescore.core.models import Blueprint, Question
from telescore.engine.blueprint_map import BlueprintMap, build_blueprint_map
from telescore.engine.blueprint_view import BlueprintView, build_blueprint_view
from telescore.engine.report_service import ReportContext, SubmissionLoader
from telescore.engine.report_writer import JsonModel
from telescore.storage.base import Store
from telescore.storage.diagrams import DiagramStore


@dataclass
class AppState:
    """Reference data cached at startup, plus the stores and report machinery, shared by all requests."""

    settings: Settings
    store: Store
    diagrams: DiagramStore
    bank: list[Question]
    blueprint: Blueprint
    gemini: JsonModel | None = None  # None: reports use the plain template
    jobs: ReportJobs = field(default_factory=ReportJobs)
    bank_by_id: dict[str, Question] = field(init=False)
    blueprint_view: BlueprintView = field(init=False)
    blueprint_map: BlueprintMap = field(init=False)
    reports: ReportContext = field(init=False)

    def __post_init__(self) -> None:
        """Index the bank by id, precompute the teacher blueprint view, set up report building."""
        self.bank_by_id = {q.id: q for q in self.bank}
        self.blueprint_view = build_blueprint_view(self.blueprint)
        self.blueprint_map = build_blueprint_map(self.blueprint, self.blueprint_view)
        self.reports = ReportContext(
            store=self.store,
            bank=self.bank_by_id,
            blueprint=self.blueprint,
            gemini=self.gemini,
            loader=SubmissionLoader(self.store),
        )
