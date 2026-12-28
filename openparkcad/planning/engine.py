"""Deterministic, budgeted search. No CAD, geometry, or solver dependencies."""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from math import isfinite
from typing import Any, Generic, TypeVar

P = TypeVar("P")  # immutable design proposal
L = TypeVar("L")  # materialized solution
F = TypeVar("F")  # read-only validation feedback


@dataclass(frozen=True)
class Proposal(Generic[P]):
    key: str
    design: P
    operator: str = "seed"
    parent: str | None = None


@dataclass(frozen=True)
class Merit:
    stalls: int
    score: float

    def __post_init__(self):
        if self.stalls <= 0 or not isfinite(self.score):
            raise ValueError("invalid feasible objective")

    def improves(self, other: Merit | None) -> bool:
        if other is None or self.stalls != other.stalls:
            return other is None or self.stalls > other.stalls
        return self.score > other.score + 1e-6


@dataclass(frozen=True)
class Verified(Generic[L, F]):
    layout: L
    merit: Merit
    feedback: F


@dataclass(frozen=True)
class Evaluation(Generic[L, F]):
    verified: Verified[L, F] | None
    diagnostics: dict[str, Any]
    incomplete: bool = False

    def __post_init__(self):
        if self.incomplete and self.verified is not None:
            raise ValueError("incomplete trials cannot carry verified solutions")


@dataclass
class Outcome(Generic[P, L, F]):
    incumbent: Verified[L, F] | None = None
    winner: Proposal[P] | None = None
    trials: list[dict[str, Any]] = field(default_factory=list)
    trace: list[dict[str, Any]] = field(default_factory=list)
    pending: list[Proposal[P]] = field(default_factory=list)
    limits: list[str] = field(default_factory=list)


def optimize(
    seeds: Iterable[Proposal[P]],
    *,
    evaluate: Callable[[P, float], Evaluation[L, F]],
    expand: Callable[[Proposal[P], F, float], Iterable[Proposal[P]]] | None,
    deadline: float,
    clock: Callable[[], float],
    max_evaluations: int,
    seed_prefix: int,
) -> Outcome[P, L, F]:
    """Try the seed portfolio, then interleave feedback moves and untouched seeds.

    One clock and one attempt cap cover every operator. Operators see only the
    winning design and compact feedback. They cannot mutate the saved layout.
    """
    result: Outcome[P, L, F] = Outcome()
    queue: list[Proposal[P]] = []
    seen: set[str] = set()
    for proposal in seeds:
        if proposal.key not in seen:
            queue.append(proposal)
            seen.add(proposal.key)
    moves: list[Proposal[P]] = []
    expand_winner = False
    last_was_move = False
    while queue or moves or expand_winner:
        if len(result.trials) >= max_evaluations:
            result.limits.append("full_evaluation_limit")
        if clock() >= deadline:
            result.limits.append("refinement_time_limit")
        if result.limits:
            break
        if expand_winner and (not queue or len(result.trials) >= seed_prefix):
            assert expand and result.winner and result.incumbent
            expand_winner = False
            for child in expand(result.winner, result.incumbent.feedback, deadline):
                if clock() >= deadline:
                    break
                if child.parent != result.winner.key or child.operator == "seed":
                    raise ValueError("invalid neighborhood provenance")
                if child.key not in seen:
                    moves.append(child)
                    seen.add(child.key)
            if clock() >= deadline:
                result.limits.append("refinement_time_limit")
                break
        if not moves and not queue:
            break
        last_was_move = bool(moves and (not queue or not last_was_move))
        current = (moves if last_was_move else queue).pop(0)
        evaluation = evaluate(current.design, deadline)
        late = clock() >= deadline
        verified = None if late else evaluation.verified
        row = evaluation.diagnostics
        if late:
            row.update(valid=False, incomplete=True, failure_class="budget_exhausted")
            reasons = row.setdefault("budget_reasons", [])
            if "refinement_time_limit" not in reasons:
                reasons.append("refinement_time_limit")
        old = result.incumbent.merit if result.incumbent else None
        if verified is None:
            decision = "budget_exhausted" if late or evaluation.incomplete else "candidate_invalid"
        elif verified.merit.improves(old):
            decision = "promoted" if old else "recovered_feasible"
            result.winner, result.incumbent = current, verified
            expand_winner = expand is not None
            # Chain productive topology edits while verified capacity grows.
            # A plateau or failed edit returns the next turn to the seed queue.
            if old and verified.merit.stalls > old.stalls:
                last_was_move = False
            # Old moves are still valid alternatives, but no longer local to
            # this incumbent. Preserve them after unexplored seed designs.
            queue.extend(moves)
            moves = []
        else:
            decision = "valid_not_better"
        row.update(selected_reason=decision, operator=current.operator, parent_candidate_id=current.parent)
        result.trials.append(row)
        result.trace.append({
            "step": len(result.trials), "candidate_id": current.key, "operator": current.operator,
            "parent_candidate_id": current.parent, "decision": decision,
            "verified_stalls": verified.merit.stalls if verified else None,
            "incumbent_stalls": result.incumbent.merit.stalls if result.incumbent else None,
            "incumbent_id": result.winner.key if result.winner else None,
        })
    result.pending = moves + queue
    return result
