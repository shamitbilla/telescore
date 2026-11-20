"""Paper Maker: builds a test that follows the blueprint, from the units a teacher has taught.

Algorithm (no AI, fully reproducible from the stored seed):

1. Renormalise blueprint weights over the ticked units.
2. Each unit gets floor(weight x N) slots; leftover slots are drawn at random,
   weighted by the fractional remainders (without replacement).
3. A unit that has fewer usable questions than slots gives the excess to the
   biggest other ticked unit with room, and the teacher gets a note.
   "Usable" means: not seen by this class before, and one per problem pattern.
4. About the exam's share of numerical questions (5/25 = 20% in JEE Main) are NUM,
   spread across units in proportion to their slots.
5. No problem pattern appears twice; no question the class has already seen is used.
6. Order: MCQ first, then NUM (like sections A and B), shuffled within each.
"""

import random
import secrets
from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence

from telescore.core.errors import ConflictError, InvalidRequestError
from telescore.core.models import Blueprint, Paper, Question, QuestionType
from telescore.core.syllabus import is_unit_id, unit_name, unit_order

DEFAULT_QUESTION_COUNT = 10
DEFAULT_CLASS_ID = "demo-class"
MAX_SEED = 2**31 - 1

PatternKey = tuple[str, str]


def new_paper_id() -> str:
    """Return a short random paper id, e.g. "p-3f9a1c2e" (used in the QR link /p/{id})."""
    return f"p-{secrets.token_hex(4)}"


def _normalise_units(unit_ids: Collection[str]) -> list[str]:
    """Validate, de-duplicate and sort ticked units in syllabus order."""
    bad = sorted({u for u in unit_ids if not is_unit_id(u)})
    if bad:
        raise InvalidRequestError(f"unknown unit id(s): {', '.join(bad)}; expected U1-U20")
    if not unit_ids:
        raise InvalidRequestError("tick at least one unit")
    return sorted(set(unit_ids), key=unit_order)


def _weighted_sample(items: Sequence[str], weights: Sequence[float], k: int, rng: random.Random) -> list[str]:
    """Draw k distinct items, each draw weighted by `weights` (zero-weight items only if nothing else is left)."""
    pool = list(zip(items, weights))
    chosen: list[str] = []
    for _ in range(k):
        total = sum(w for _, w in pool)
        if total > 0:
            pick = rng.choices(range(len(pool)), weights=[w for _, w in pool])[0]
        else:
            pick = rng.randrange(len(pool))
        chosen.append(pool.pop(pick)[0])
    return chosen


def allocate_slots(weights: dict[str, float], n: int, rng: random.Random) -> dict[str, int]:
    """Split n slots over units: floor of each weighted share, leftovers drawn by remainder.

    `weights` need not sum to 1; they are renormalised. Returns a count for every unit.
    """
    total_weight = sum(weights.values())
    shares = {u: w / total_weight * n for u, w in weights.items()}
    allocation = {u: int(s) for u, s in shares.items()}
    leftover = n - sum(allocation.values())
    units = list(weights)
    for unit in _weighted_sample(units, [shares[u] - allocation[u] for u in units], leftover, rng):
        allocation[unit] += 1
    return allocation


def _group_by_pattern(questions: Iterable[Question]) -> dict[str, dict[PatternKey, list[Question]]]:
    """unit_id -> pattern -> questions, in bank order."""
    grouped: dict[str, dict[PatternKey, list[Question]]] = defaultdict(lambda: defaultdict(list))
    for q in questions:
        grouped[q.unit_id][q.pattern_key].append(q)
    return grouped


def _reassign_shortfalls(
    allocation: dict[str, int],
    capacity: dict[str, int],
    weights: dict[str, float],
    class_id: str,
) -> list[str]:
    """Move slots from units without enough usable questions to the biggest ticked units with room.

    Mutates `allocation`. Returns notes for the teacher.

    Raises:
        ConflictError: if the ticked units together cannot fill the paper.
    """
    needed = sum(allocation.values())
    if sum(capacity.values()) < needed:
        raise ConflictError(
            f"not enough unused questions for class {class_id}: the ticked units have "
            f"{sum(capacity.values())} usable question(s) with distinct patterns, the paper needs {needed}. "
            "Tick more units or ask for fewer questions."
        )
    by_size = sorted(allocation, key=lambda u: (-weights[u], unit_order(u)))
    notes: list[str] = []
    for unit in by_size:
        excess = allocation[unit] - capacity[unit]
        if excess <= 0:
            continue
        allocation[unit] = capacity[unit]
        moved: list[str] = []
        for receiver in by_size:
            room = capacity[receiver] - allocation[receiver]
            if receiver == unit or room <= 0:
                continue
            take = min(room, excess)
            allocation[receiver] += take
            excess -= take
            moved.append(f"{take} to {unit_name(receiver)} ({receiver})")
            if excess == 0:
                break
        notes.append(
            f"{unit_name(unit)} ({unit}) has only {capacity[unit]} unused question(s) with different patterns "
            f"for this class, so {', '.join(moved)}."
        )
    return notes


def _assign_numerical(
    allocation: dict[str, int],
    num_capacity: dict[str, int],
    target: int,
    rng: random.Random,
) -> dict[str, int]:
    """Decide how many NUM questions each unit gives, about `target` in total, weighted by slots."""
    num = {u: 0 for u in allocation}
    for _ in range(target):
        open_units = [u for u in allocation if num[u] < min(num_capacity[u], allocation[u])]
        if not open_units:
            break
        pick = _weighted_sample(open_units, [allocation[u] - num[u] for u in open_units], 1, rng)[0]
        num[pick] += 1
    return num


def _has_type(questions: list[Question], question_type: QuestionType) -> bool:
    """True if any question in the list is of the given type."""
    return any(q.type is question_type for q in questions)


def _pick_for_unit(
    patterns: dict[PatternKey, list[Question]],
    slots: int,
    num_slots: int,
    rng: random.Random,
) -> list[Question]:
    """Pick `slots` questions with distinct patterns, `num_slots` of them NUM, preferring MCQ for the rest."""
    keys = sorted(patterns)
    num_keys = [k for k in keys if _has_type(patterns[k], QuestionType.NUM)]
    chosen_num = rng.sample(num_keys, num_slots)
    rest = [k for k in keys if k not in chosen_num]
    mcq_keys = [k for k in rest if _has_type(patterns[k], QuestionType.MCQ)]
    other_keys = [k for k in rest if k not in mcq_keys]
    take_mcq = min(len(mcq_keys), slots - num_slots)
    chosen_mcq = rng.sample(mcq_keys, take_mcq) + rng.sample(other_keys, slots - num_slots - take_mcq)

    picked = [rng.choice([q for q in patterns[k] if q.type is QuestionType.NUM]) for k in chosen_num]
    for key in chosen_mcq:
        mcq = [q for q in patterns[key] if q.type is QuestionType.MCQ]
        picked.append(rng.choice(mcq or patterns[key]))
    return picked


def make_paper(
    blueprint: Blueprint,
    bank: Sequence[Question],
    unit_ids: Iterable[str],
    n: int = DEFAULT_QUESTION_COUNT,
    class_id: str = DEFAULT_CLASS_ID,
    seen_question_ids: Collection[str] = frozenset(),
    seed: int | None = None,
    paper_id: str | None = None,
) -> Paper:
    """Build a paper of `n` questions from the ticked units, following the blueprint.

    Args:
        blueprint: chapter weights come from here.
        bank: every question available.
        unit_ids: units the teacher has taught (U1-U20).
        n: number of questions.
        class_id: the class this paper is for.
        seen_question_ids: questions this class has already had; never reused.
        seed: random seed; a new one is drawn and stored when None.
        paper_id: id to use; a new one is made when None.

    Raises:
        InvalidRequestError: bad unit ids, n < 1, or ticked units with no blueprint weight.
        ConflictError: not enough unused questions to fill the paper.
    """
    units = _normalise_units(list(unit_ids))
    if n < 1:
        raise InvalidRequestError("n must be at least 1")
    weights = {u: (c.weight if (c := blueprint.chapter(u)) else 0.0) for u in units}
    if sum(weights.values()) == 0:
        raise InvalidRequestError("the ticked units have zero weight in the blueprint")

    seed = seed if seed is not None else random.SystemRandom().randint(0, MAX_SEED)
    rng = random.Random(seed)

    unseen = (q for q in bank if q.unit_id in weights and q.id not in seen_question_ids)
    pools = _group_by_pattern(unseen)
    capacity = {u: len(pools.get(u, {})) for u in units}
    num_capacity = {u: sum(_has_type(qs, QuestionType.NUM) for qs in pools.get(u, {}).values()) for u in units}

    allocation = allocate_slots(weights, n, rng)
    notes = _reassign_shortfalls(allocation, capacity, weights, class_id)
    num_target = round(blueprint.paper_format.share_of(QuestionType.NUM) * n)
    num_slots = _assign_numerical(allocation, num_capacity, num_target, rng)

    picked: list[Question] = []
    for unit in units:
        if allocation[unit]:
            picked.extend(_pick_for_unit(pools[unit], allocation[unit], num_slots[unit], rng))

    mcq = [q for q in picked if q.type is QuestionType.MCQ]
    num = [q for q in picked if q.type is QuestionType.NUM]
    rng.shuffle(mcq)
    rng.shuffle(num)

    return Paper(
        paper_id=paper_id or new_paper_id(),
        class_id=class_id,
        blueprint_id=blueprint.blueprint_id,
        unit_ids=units,
        question_ids=[q.id for q in mcq + num],
        seed=seed,
        allocation=allocation,
        notes=notes,
    )
