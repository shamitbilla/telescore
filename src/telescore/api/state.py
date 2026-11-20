"""AppState: everything a request handler needs, built once at startup."""

from dataclasses import dataclass, field

from telescore.core.config import Settings
from telescore.core.models import Blueprint, Question
from telescore.engine.blueprint_view import BlueprintView, build_blueprint_view
from telescore.storage.base import Store


@dataclass
class AppState:
    """Loaded data and the store, shared by all requests."""

    settings: Settings
    store: Store
    bank: list[Question]
    blueprint: Blueprint
    bank_by_id: dict[str, Question] = field(init=False)
    blueprint_view: BlueprintView = field(init=False)

    def __post_init__(self) -> None:
        """Index the bank by id and precompute the teacher blueprint view."""
        self.bank_by_id = {q.id: q for q in self.bank}
        self.blueprint_view = build_blueprint_view(self.blueprint)
