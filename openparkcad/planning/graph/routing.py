"""Orthogonal visibility routing for gate paths and topology repair."""
from __future__ import annotations

import heapq
from collections import defaultdict
from itertools import combinations, pairwise

from shapely import get_coordinates

from openparkcad.models import Point
from openparkcad.search_budget import check_refinement_deadline

from .domain import Domain, ranges
from .topology import EPS, Link, RoadGraph, merge, point, snap


class Router:
    """Sparse Hanan grid induced by exclusions, boundary and query points.

    Costs are centreline length and a turn penalty in metres. Routing only
    proposes pavement. It never substitutes for motion or clearance checks.
    """

    def __init__(self, domain: Domain):
        self.domain = domain
        self.events = []
        self._lines = {}
        for axis in (0, 1):
            coords = sorted({snap(float(p[axis])) for p in get_coordinates(
                domain.roads.simplify(domain.bay / 16, preserve_topology=True))})
            if len(coords) > 16:
                coords = [coords[round(i * (len(coords) - 1) / 15)] for i in range(16)]
            events = {snap(x + sign * inset) for x in coords for sign in (-1, 1)
                      for inset in (domain.half, domain.half + domain.depth)}
            events.update(domain.dock(p)[axis] for p in domain.ports)
            self.events.append(events)

    def _spans(self, axis, k):
        if (axis, k) not in self._lines:
            self._lines[axis, k] = ranges(self.domain.centers, axis, k)
        return self._lines[axis, k]

    def _visibility(self, marks, deadline, avoid=None):
        neighbors = defaultdict(list)
        for axis in (0, 1):
            for k in marks[1 - axis]:
                check_refinement_deadline(deadline)
                for r in self._spans(axis, k):
                    values = [v for v in marks[axis] if r.lo <= v <= r.hi]
                    for a, b in pairwise(values):
                        if avoid and avoid.axis == axis and k == avoid.offset and a < avoid.hi and b > avoid.lo:
                            continue
                        x, y = point(axis, a, k), point(axis, b, k)
                        neighbors[x].append((y, axis, b - a))
                        neighbors[y].append((x, axis, b - a))
        return neighbors

    def path(self, start: Point, goal: Point, deadline: float, *, avoid: Link | None = None) -> tuple[Link, ...]:
        if start == goal:
            return ()
        marks = [sorted(self.events[i] | {start[i], goal[i]}) for i in (0, 1)]
        neighbors = self._visibility(marks, deadline, avoid)
        queue = [(0.0, start, -1)]
        prev = {}
        dist = {(start, -1): 0.0}
        while queue:
            check_refinement_deadline(deadline)
            cost, u, axis = heapq.heappop(queue)
            if cost > dist[u, axis] + EPS:
                continue
            if u == goal:
                result = []
                while (u, axis) in prev:
                    other, previous = prev[u, axis]
                    result.append(Link.between(other, u))
                    u, axis = other, previous
                return merge(result)
            for v, direction, length in neighbors[u]:
                extra = self.domain.turn if axis >= 0 and axis != direction else 0.0
                new = cost + length + extra
                if new + EPS < dist.get((v, direction), float("inf")):
                    prev[v, direction] = (u, axis)
                    dist[v, direction] = new
                    heapq.heappush(queue, (new, v, direction))
        return ()

    def gate_network(self, deadline: float) -> RoadGraph | None:
        """Connect distinct gates directly or around obstacles without imposing a loop."""
        d = self.domain
        if len(d.ports) < 2:
            return None
        docks = [d.dock(p) for p in d.ports]
        links = [Link.between(p.position, dock) for p, dock in zip(d.ports, docks)]
        tree = [docks.pop(0)]
        while docks:
            _, u, v = min((abs(u[0] - v[0]) + abs(u[1] - v[1]), u, v) for u in tree for v in docks)
            path = self.path(u, v, deadline)
            if not path and u != v:
                return None
            links.extend(path)
            tree.append(v)
            docks.remove(v)
        return RoadGraph.build(links, d.ports)

    def attachments(self, graph: RoadGraph, deadline: float):
        """Multi-source least-cost attachments to unserved curb space.

        Each tree stops at its first contact with the existing network.
        Directional states price bends. A visible strip joining two trees
        adds a cycle, potentially reaching beyond the current road envelope.
        """
        d, runs = self.domain, graph.runs
        marks = []
        for i in (0, 1):
            offsets = {r.offset for r in runs if r.axis != i}
            limits = {p[i] for r in runs for p in r.ends}
            pitch_marks = {snap(v + sign * d.pitch) for v in offsets for sign in (-1, 1)}
            # Polygonal approximations of columns may have hundreds of
            # vertices a few millimeters apart. Only thin proposal stations.
            # The actual clearance geometry is never simplified.
            pinned = offsets | limits
            extra = set()
            for v in sorted(self.events[i] | pitch_marks):
                if not any(abs(v - k) < d.bay / 2 for k in pinned | extra):
                    extra.add(v)
            marks.append(sorted(pinned | extra))
        adj = self._visibility(marks, deadline)
        terminals = {p for p in adj if any(r.contains(p) for r in runs)}
        roots = {p for p in terminals if all(
            p[1 - g.axis] != g.position[1 - g.axis] or
            (p[g.axis] - g.position[g.axis]) * g.sign >= d.lead - EPS for g in graph.ports)}
        paths = {(p, -1): (p,) for p in roots}
        queue = [(0.0, p, -1) for p in roots]
        heapq.heapify(queue)
        dist = {(p, -1): 0.0 for p in roots}
        while queue:
            check_refinement_deadline(deadline)
            cost, u, axis = heapq.heappop(queue)
            if cost > dist[u, axis] + EPS:
                continue
            for v, orientation, length in adj[u]:
                if v in terminals or v in paths[u, axis]:
                    continue
                extra = d.turn if axis >= 0 and axis != orientation else 0.0
                total = cost + length + extra
                if total + EPS < dist.get((v, orientation), float("inf")):
                    dist[v, orientation] = total
                    paths[v, orientation] = paths[u, axis] + (v,)
                    heapq.heappush(queue, (total, v, orientation))

        # Bound the scratch set even on a high-vertex obstacle field.
        candidates = []
        for axis in (0, 1):
            for k in marks[1 - axis]:
                check_refinement_deadline(deadline)
                for span in self._spans(axis, k):
                    nearby = [r for r in runs if r.axis == axis and abs(r.offset - k) < d.width - EPS]
                    options = []
                    for t in marks[axis]:
                        p = point(axis, t, k)
                        path = paths.get((p, 1 - axis))
                        if path and span.lo <= t <= span.hi:
                            options.append((t, path))
                    if len(options) > 24:
                        options = [options[round(i * (len(options) - 1) / 23)] for i in range(24)]
                    for (a, left), (b, right) in combinations(options, 2):
                        if b - a < d.turn or left[0] == right[0] or not set(left).isdisjoint(right):
                            continue
                        if any(r.lo < b and a < r.hi for r in nearby):
                            continue
                        tail = Link(axis, k, a, b)
                        extra = merge(Link.between(p, q) for p, q in pairwise(left + right[::-1]))
                        if any(e.length < d.width - EPS for e in extra):
                            continue
                        value = sum(max(0, e.length - d.turn) for e in extra)
                        if value > 0:
                            heapq.heappush(candidates, (value, tail, extra))
                            if len(candidates) > 4 * len(graph.links):
                                heapq.heappop(candidates)
        for _, target, extension in sorted(candidates, reverse=True):
            check_refinement_deadline(deadline)
            child = graph.edit(add=extension)
            if child and child.cycle_rank > graph.cycle_rank:
                yield target, child
