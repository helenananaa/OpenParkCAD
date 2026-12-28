"""Assign parking to runs subject to a cap on concurrent parallel aisles."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from itertools import pairwise

from .topology import Link


def parallel_count(runs: Iterable[Link]) -> int:
    """Half-open extents allow adjacent continuations to share a slot."""
    lines = set(runs)
    peak = 0
    for axis in (0, 1):
        events = [(t, v) for r in lines if r.axis == axis for t, v in ((r.lo, 1), (r.hi, -1))]
        active = 0
        for _, delta in sorted(events):
            active += delta
            peak = max(peak, active)
    return peak


@dataclass
class _Arc:
    end: int
    reverse: int
    capacity: int
    cost: int


def _assign(weights: Mapping[Link, int], limit: int) -> set[Link]:
    """Max-weight selection of intervals of overlap depth at most limit.

    Send one unit per aisle slot through the sorted events. A run is a
    negative cost shortcut. Shortest residual paths can undo earlier choices.
    This solves the *strip-count surrogate* only, before conflict checks.
    """
    if len(weights) <= limit or parallel_count(weights) <= limit:
        return set(weights)
    events = sorted({v for run in weights for v in (run.lo, run.hi)})
    index = {v: i for i, v in enumerate(events)}
    network: list[list[_Arc]] = [[] for _ in events]

    def arc(a, b, capacity, cost):
        forward = _Arc(b, len(network[b]), capacity, cost)
        network[b].append(_Arc(a, len(network[a]), 0, -cost))
        network[a].append(forward)
        return forward

    for a, b in pairwise(range(len(events))):
        arc(a, b, limit, 0)
    chosen = {r: arc(index[r.lo], index[r.hi], 1, -weights[r]) for r in sorted(weights)}
    for _ in range(limit):
        dist = [float("inf")] * len(events)
        dist[0] = 0
        previous = {}
        for _ in range(len(events) - 1):
            changed = False
            for a, outgoing in enumerate(network):
                for edge in outgoing:
                    if edge.capacity and dist[a] + edge.cost < dist[edge.end]:
                        dist[edge.end] = dist[a] + edge.cost
                        previous[edge.end] = (a, edge)
                        changed = True
            if not changed:
                break
        if dist[-1] >= 0:
            break
        b = len(events) - 1
        while b:
            a, edge = previous[b]
            edge.capacity -= 1
            network[b][edge.reverse].capacity += 1
            b = a
    return {run for run, edge in chosen.items() if not edge.capacity}


def parking_runs(weights: Mapping[Link, int], limit: int) -> set[Link]:
    """Only activated parking runs consume slots. Other links still carry traffic."""
    if limit < 1:
        raise ValueError("a positive aisle limit is required")
    result = set()
    for axis in (0, 1):
        result.update(_assign({r: n for r, n in weights.items() if r.axis == axis and n > 0}, limit))
    return result
