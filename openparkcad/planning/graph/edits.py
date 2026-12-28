"""Topology moves over noded streets. All proposed roads are recompiled."""
from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from itertools import combinations

from openparkcad.search_budget import check_refinement_deadline

from .domain import Domain, crossing_windows
from .routing import Router
from .topology import EPS, Link, RoadGraph
from .visibility import _stations


@dataclass(frozen=True)
class Move:
    name: str
    graph: RoadGraph
    target: Link

    def record(self, previous: RoadGraph):
        before, after = set(previous.links), set(self.graph.links)
        return {
            "operator": self.name, "local_target": list(self.target.key),
            "removed_links": [list(e.key) for e in sorted(before - after)],
            "added_links": [list(e.key) for e in sorted(after - before)],
            "cycles_before": previous.cycle_rank, "cycles_after": self.graph.cycle_rank,
        }


def reductions(graph: RoadGraph, deadline: float, *, whole_only=False) -> Iterator[Move]:
    """Try removing one run or one atom. The connected core must survive."""
    gates = {p.position for p in graph.ports}
    for target in (*graph.runs, *(() if whole_only else graph.links)):
        check_refinement_deadline(deadline)
        if gates.intersection(target.ends):
            continue
        remove = [e for e in graph.links if target.covers(e)]
        child = graph.edit(remove=remove, trim=True)
        if child is not None and child != graph:
            yield Move("delete_link" if len(remove) == 1 else "delete_run", child, target)


def chords(domain: Domain, graph: RoadGraph, deadline: float) -> Iterator[Move]:
    """Join two existing runs across a free strip. Crossings split all affected links."""
    for a, b in combinations(graph.runs, 2):
        check_refinement_deadline(deadline)
        if a.axis != b.axis or b.offset - a.offset < domain.turn:
            continue
        lo, hi = max(a.lo, b.lo), min(a.hi, b.hi)
        if hi - lo < domain.width:
            continue
        for first, last in crossing_windows(domain.centers, 1 - a.axis, a.offset, b.offset):
            start, end = max(lo, first), min(hi, last)
            if end - start < domain.width:
                continue
            for station in sorted({(start + end) / 2, start + domain.pitch, end - domain.pitch,
                                   start + domain.depth, end - domain.depth}):
                if not start < station < end:
                    continue
                edge = Link(1 - a.axis, station, a.offset, b.offset)
                if any(r.axis == edge.axis and abs(r.offset - edge.offset) < domain.width - EPS
                       and r.hi > edge.lo and r.lo < edge.hi for r in graph.runs):
                    continue
                child = graph.edit(add=[edge])
                if child and child != graph:
                    yield Move("insert_link", child, edge)


def shifts(domain: Domain, graph: RoadGraph, verified: Mapping[str, int],
           limit: int, deadline: float) -> Iterator[Move]:
    """Shift road centerlines into slack, prioritizing underused curbs."""
    ordered = sorted(graph.runs, key=lambda r: (verified.get(r.road_id, 0) / r.length, r))
    marks = [_stations(domain, axis, domain.pitch, limit) for axis in (0, 1)]
    for r in ordered:
        check_refinement_deadline(deadline)
        if any(r.contains(p.position) for p in graph.ports):
            continue
        feasible = crossing_windows(domain.centers, r.axis, r.lo, r.hi)
        neighbors = [other for other in graph.runs if other.axis == r.axis and other != r
                     and min(r.hi, other.hi) > max(r.lo, other.lo)]
        for k in sorted(marks[r.axis], key=lambda x: abs(x - r.offset)):
            if k == r.offset or not any(lo - EPS <= k <= hi + EPS for lo, hi in feasible):
                continue
            if any((r.offset - e.offset) * (k - e.offset) <= 0 or abs(k - e.offset) < domain.width
                   for e in neighbors):
                continue
            child = graph.shifted(r, k)
            if child is not None and child != graph:
                yield Move("move_run", child, r)


def detours(router: Router, graph: RoadGraph, verified: Mapping[str, int],
            deadline: float) -> Iterator[Move]:
    """Forbid a link and reconnect its endpoints via a different visible path."""
    protected = {p.position for p in graph.ports}
    runs = graph.runs
    priorities = {r: verified.get(r.road_id, 0) / r.length for r in runs}
    targets = sorted(graph.links, key=lambda e: (next(priorities[r] for r in runs if r.covers(e)), -e.length))
    for edge in targets:
        check_refinement_deadline(deadline)
        if protected.intersection(edge.ends):
            continue
        path = router.path(*edge.ends, deadline, avoid=edge)
        if not path:
            continue
        child = graph.edit(remove=[edge], add=path, trim=True)
        if child is not None and child != graph:
            yield Move("reconnect", child, edge)
