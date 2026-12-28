"""Search over activated street links and independent curb assignments."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from itertools import islice
from typing import Any

from openparkcad.models import LayoutResult, SiteSpec
from openparkcad.planning.engine import Proposal
from openparkcad.road_network_config import RoadNetworkConfig
from openparkcad.road_skeleton import stable_digest
from openparkcad.search_budget import RefinementDeadlineExceeded, check_refinement_deadline

from .compile import Network, compile_network, restore_graph
from .domain import Domain
from .edits import Move, chords, detours, reductions, shifts
from .parking import Curb, Curbs, Packing, catalog_for, packings
from .routing import Router
from .topology import EPS, RoadGraph, merge
from .visibility import arrangements


@dataclass(frozen=True)
class Design:
    network: Network
    curbs: tuple[Curb, ...]
    packing: Packing
    prefilter_score: float
    candidate_id: str
    move: dict[str, Any] | None = None

    @property
    def skeleton(self):
        return self.network.skeleton

    def placement(self):
        return {"stall_gap_m": self.packing.gap, "curb_alignment": self.packing.alignment,
                "parking_run_ids": sorted({c.run.road_id for c in self.curbs}),
                "overrides": [list(o) for o in self.packing.overrides]}


@dataclass(frozen=True)
class Feedback:
    per_road: tuple[tuple[str, int], ...]
    per_side: tuple[tuple[str, str, int], ...]

    @classmethod
    def collect(cls, layout: LayoutResult):
        counts = Counter(s.served_by_aisle_id for s in layout.stalls)
        sides = Counter((s.served_by_aisle_id, s.aisle_side) for s in layout.stalls)
        return cls(tuple((a.id, counts[a.id]) for a in layout.aisles),
                   tuple((r, side, n) for (r, side), n in sorted(sides.items())))


class GraphSpace:
    """One search owns all projections, caches and work limits for one site."""

    def __init__(self, site: SiteSpec, config: RoadNetworkConfig):
        self.site = site
        self.config = config
        self.domain = Domain.from_site(site)
        self.curbs = Curbs(self.domain)
        self.router = Router(self.domain)
        self.placements = packings(self.domain, config)
        self.counts = Counter()
        self.proposals: set[str] = set()
        self._values: dict[RoadGraph, int] = {}
        self._compiled: dict[RoadGraph, Network | None] = {}

    def value(self, graph: RoadGraph):
        if graph not in self._values:
            # A shifted or rerouted gate link needs the same tangent as a
            # newly generated one. A straight continuation is still usable.
            through = merge(graph.links)
            if any(not any(r.contains(p.position) and r.length >= self.domain.lead - EPS
                           for r in through) for p in graph.ports):
                self._values[graph] = 0
                self.counts["short_gate_approaches"] += 1
            else:
                self._values[graph] = self.curbs.potential(
                    graph, self.placements[0].gap, self.config.max_parallel_aisles, self.placements[0].alignment)
        return self._values[graph]

    def _rank(self, graph):
        return (-self.value(graph), sum(e.length for e in graph.links), graph.links)

    def _compile(self, graph, deadline):
        if graph not in self._compiled:
            net = compile_network(self.site, self.domain, graph, deadline)
            self._compiled[graph] = net
            if net is None:
                self.counts["rejected_geometry"] += 1
        return self._compiled[graph]

    def _proposal(self, network, packing, operator="seed", parent=None, details=None):
        key = "graph-" + stable_digest([network.skeleton.skeleton_id, packing.key])[:24]
        if key in self.proposals:
            self.counts["duplicate_designs"] += 1
            return None
        self.proposals.add(key)
        active = self.curbs.assign(network.graph, packing.gap, self.config.max_parallel_aisles)
        design = Design(network, active, packing,
                        float(self.value(network.graph)), key, details)
        return Proposal(key, design, operator, parent)

    def seeds(self, deadline):
        """Reduce over-connected supply graphs before committing a vehicle solve."""
        check_refinement_deadline(deadline)
        if self.domain.centers.is_empty or self.domain.parking.is_empty:
            return []
        raw = list(arrangements(self.domain, self.config, deadline))
        route = self.router.gate_network(deadline)
        if route and route not in raw:
            raw.append(route)
        self.counts["supply_graphs"] = len(raw)
        for g in raw:
            check_refinement_deadline(deadline)
            self.value(g)
        # Removing redundant links can recover continuous curb length.
        # Try reductions of high-capacity as well as highly connected graphs.
        n = self.config.max_skeletons
        initial = sorted(raw, key=self._rank)[:2 * n] + sorted(raw, key=lambda g: -g.cycle_rank)[:n]
        for g in dict.fromkeys(initial):
            for change in reductions(g, deadline):
                self.value(change.graph)
        self.counts["initial_graphs_scored"] = len(self._values)
        shortlist = []
        prior = self._previous(deadline)
        if prior:
            shortlist.append(prior[0])
        for g in sorted(self._values, key=self._rank):
            check_refinement_deadline(deadline)
            if self.value(g) <= 0 or len(shortlist) >= n:
                break
            if prior and g == prior[0].graph:
                continue
            net = self._compile(g, deadline)
            if net is not None:
                shortlist.append(net)
        self.counts["seed_graphs"] = len(shortlist)
        seeds = []
        for i, packing in enumerate(self.placements):
            for net in shortlist:
                choice = prior[1] if prior and net is prior[0] and i == 0 else packing
                proposal = self._proposal(net, choice)
                if proposal:
                    seeds.append(proposal)
        return seeds

    def _previous(self, deadline):
        """Reconstruct the last accepted graph, including an edited layout, from a project."""
        meta = self.site.metadata
        graph = restore_graph(self.domain, meta.get("road_graph"))
        if not graph or not self.value(graph):
            return None
        net = self._compile(graph, deadline)
        if net is None or net.record != meta["road_graph"]:
            return None
        data = meta.get("graph_placement")
        if not isinstance(data, dict):
            return None
        try:
            packing = Packing(float(data["stall_gap_m"]), float(data["curb_alignment"]),
                              tuple((str(r), str(side), float(p)) for r, side, p in data["overrides"]))
        except (TypeError, ValueError, KeyError):
            return None
        if Packing(packing.gap, packing.alignment) not in self.placements:
            return None
        roads = {r.road_id for r in net.runs}
        if any(r not in roads or side not in ("left", "right")
               or Packing(packing.gap, phase) not in self.placements for r, side, phase in packing.overrides):
            return None
        return net, packing

    def _repack(self, parent, feedback):
        """Prefer changing alignments on curbs with losses after motion checks."""
        base = parent.design
        retained = {(r, s): n for r, s, n in feedback.per_side}
        potential = Counter()
        for c in base.curbs:
            potential[c.run.road_id, c.side] += c.count(self.domain.bay, base.packing.gap)
        losses = {k: v - retained.get(k, 0) for k, v in potential.items() if v > retained.get(k, 0)}
        affected = sorted(losses, key=lambda k: (-losses[k], k))
        if not affected:
            affected = sorted(potential, key=lambda k: (retained.get(k, 0), k))[:1]
        for variant in self.placements:
            if variant.gap != base.packing.gap:
                continue
            changes = {(r, side): value for r, side, value in base.packing.overrides}
            new = [k for k in affected if base.packing.phase(*k) != variant.alignment]
            if not new:
                continue
            for k in new:
                changes[k] = variant.alignment
            packing = Packing(base.packing.gap, base.packing.alignment,
                              tuple((r, side, v) for (r, side), v in sorted(changes.items())
                                    if v != base.packing.alignment))
            proposal = self._proposal(base.network, packing, "repack_curbs", parent.key,
                                      {"realigned": [list(k) for k in new], "alignment": variant.alignment})
            if proposal:
                return proposal
        return None

    def _topology_moves(self, graph, verified, deadline):
        """Rank candidates within each edit class before expensive evaluation."""
        choices = (
            reductions(graph, deadline),
            chords(self.domain, graph, deadline),
            (Move("extend_network", child, link) for link, child in self.router.attachments(graph, deadline)),
            shifts(self.domain, graph, verified, self.config.max_parallel_aisles, deadline),
            detours(self.router, graph, verified, deadline),
        )
        for options in choices:
            distinct: dict[RoadGraph, Move] = {}
            for move in islice(options, max(16, len(graph.links) * 3)):
                check_refinement_deadline(deadline)
                if move.graph == graph:
                    continue
                self.counts["tested_" + move.name] += 1
                if self.value(move.graph) > 0:
                    distinct.setdefault(move.graph, move)
            for g in sorted(distinct, key=self._rank):
                if self._compile(g, deadline):
                    yield distinct[g]
                    break

    def expand(self, parent: Proposal[Design], feedback: Feedback, deadline: float):
        graph = parent.design.network.graph
        try:
            moves = sorted(self._topology_moves(graph, dict(feedback.per_road), deadline),
                           key=lambda m: self._rank(m.graph))
            repack = self._repack(parent, feedback)
            if repack and (not moves or self.value(moves[0].graph) <= self.value(graph)):
                yield repack
                repack = None
            for move in moves:
                net = self._compile(move.graph, deadline)
                # Recompute the whole catalog. Never carry over stale curb
                # allocations or validation from a road that was just split.
                pk = parent.design.packing
                proposal = self._proposal(net, Packing(pk.gap, pk.alignment), move.name,
                                          parent.key, move.record(graph))
                if proposal:
                    yield proposal
            if repack:
                yield repack
        except RefinementDeadlineExceeded:
            return

    def assemble(self, candidate, backend, deadline):
        catalog = catalog_for(self.site, self.domain, candidate.network, candidate.curbs,
                              candidate.packing, backend, deadline)
        layout = candidate.network.materialize(self.site, catalog.selected_stalls, candidate.candidate_id)
        site = replace(layout.site, metadata={**layout.site.metadata, "graph_placement": candidate.placement()})
        layout = replace(layout, site=site)
        return catalog, layout
