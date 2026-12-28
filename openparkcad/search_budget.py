"""Cooperative absolute deadlines for optional layout refinement."""

from __future__ import annotations

import time


class RefinementDeadlineExceeded(RuntimeError):
    """The refinement must stop before starting another expensive stage."""


def check_refinement_deadline(deadline: float | None) -> None:
    if deadline is not None and time.perf_counter() >= deadline:
        raise RefinementDeadlineExceeded("refinement_time_limit")


def remaining_refinement_seconds(deadline: float | None) -> float | None:
    if deadline is None:
        return None
    remaining = deadline - time.perf_counter()
    if remaining <= 0.0:
        raise RefinementDeadlineExceeded("refinement_time_limit")
    return remaining
