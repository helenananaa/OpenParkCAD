"""Historical ladder experiments, retained for reproducing their unit tests.

The active planner uses planning.graph.edits and never imports this module.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from math import cos, radians, sin

from shapely import box
from shapely.affinity import affine_transform

from openparkcad.models import LayoutResult, SiteSpec
from openparkcad.road_network_config import RoadNetworkConfig
from openparkcad.road_skeleton import make_skeleton, stable_digest
from openparkcad.road_skeleton_validation import validate_skeleton
from openparkcad.search_budget import check_refinement_deadline
from openparkcad.site_constraints import site_usable_area
from openparkcad.topology_generators.aisle_packing import _corridors, _samples
from openparkcad.topology_generators.ladder_modules import build_and_select_ladder_modules
from openparkcad.topology_generators.ladder_spacing import _with_outer_rows
from openparkcad.topology_generators.parallel_ladder import (
    LadderCandidate, _build_one, _prefilter_score, _primary_entrance, _to_local,
)

from .engine import Proposal


@dataclass(frozen=True)
class Feedback:
    # Never hand the winning LayoutResult or mutable geometry to operators.
    verified_per_aisle: tuple[tuple[str, int], ...]

    @classmethod
    def from_layout(cls, layout: LayoutResult):
        counts = Counter(stall.served_by_aisle_id for stall in layout.stalls)
        return cls(tuple((a.id, counts[a.id]) for a in layout.aisles))


def _phases(skeleton):
    default = skeleton.source.get("stall_start_phase", 0.0)
    overrides = skeleton.source.get("segment_phases", {})
    return {s.id: overrides.get(s.id, default) for s in skeleton.segments
            if s.role == "parking_aisle" or (s.role == "cross_aisle" and
                                            any(side in ("left", "right") for side in s.parking_sides))}


def design_key(candidate: LadderCandidate) -> str:
    sk = candidate.skeleton
    return stable_digest({"roads": sk.skeleton_id, "phases": _phases(sk),
                          "gap": sk.source.get("stall_gap_m", 0.0)})


def _child(parent, site, design, operator, details):
    sk = design.skeleton
    if validate_skeleton(sk, site=site):
        return None
    key = "joint-" + design_key(design)[:24]
    sk = make_skeleton(family=sk.family, nodes=sk.nodes, segments=sk.segments, movements=sk.movements,
                       entrance_ids=sk.entrance_ids, site=site, strict=False,
                       source={**dict(sk.source), "spacing_candidate_id": key, "move": details})
    return Proposal(key, replace(design, skeleton=sk, candidate_id=key), operator, parent.key)


def repack_rows(site: SiteSpec, config: RoadNetworkConfig, parent: Proposal[LadderCandidate],
                feedback: Feedback, deadline: float):
    """Optimize the longitudinal offset separately for each serving aisle."""
    base = parent.design
    sk = base.skeleton
    phases = config.spacing_search.stall_start_phases
    if len(phases) < 2:
        return None
    if sk.source.get("stall_gap_m", 0) > 0:
        sk = _with_outer_rows(site, sk)
    current = _phases(sk)
    # Evaluate each global offset once. Recombine the selected strips and
    # rerun all conflicts together during full evaluation of the new design.
    best = dict(feedback.verified_per_aisle)
    chosen = dict(current)
    for phase in phases:
        check_refinement_deadline(deadline)
        probe = make_skeleton(
            family=sk.family, nodes=sk.nodes, segments=sk.segments, movements=sk.movements,
            entrance_ids=sk.entrance_ids, site=site, strict=False,
            source={**dict(sk.source), "stall_start_phase": phase, "segment_phases": {}},
        )
        catalog = build_and_select_ladder_modules(site, probe, backend="greedy", deadline=deadline)
        counts = Counter(s.served_by_aisle_id for s in catalog.selected_stalls)
        for aisle, original in current.items():
            if phase != original and counts[aisle] > best.get(aisle, 0):
                chosen[aisle] = phase
                best[aisle] = counts[aisle]
    changes = {k: v for k, v in chosen.items() if current[k] != v}
    old_outer = base.skeleton.source.get("outer_rows")
    if not changes and bool(sk.source.get("outer_rows")) == bool(old_outer):
        return None
    sk = make_skeleton(family=sk.family, nodes=sk.nodes, segments=sk.segments, movements=sk.movements,
                       entrance_ids=sk.entrance_ids, site=site, strict=False,
                       source={**dict(sk.source), "segment_phases": chosen})
    return _child(parent, site, replace(base, skeleton=sk), "repack_rows",
                  {"changed_phases": changes, "added_outer_rows": bool(sk.source.get("outer_rows") and not old_outer)})


def relocate_aisle(site: SiteSpec, config: RoadNetworkConfig, parent: Proposal[LadderCandidate],
                   feedback: Feedback, deadline: float):
    """Move one underused road inside its free interval. Keep all other lane centers."""
    base = parent.design
    sk = base.skeleton
    if base.policy != "both_ends" or sk.source.get("topology_variant"):
        return None
    gate = _primary_entrance(site)
    heading = base.axis_degrees
    lanes = sorted((_to_local(seg.centerline[0], gate.center, heading)[1], seg.id, seg)
                   for seg in sk.segments if seg.role == "parking_aisle")
    if len(lanes) < 2 or len(lanes) > config.max_parallel_aisles:
        return None
    start, end = [_to_local(p, gate.center, heading)[0] for p in lanes[0][2].centerline]
    if end <= start:
        return None
    width, depth = site.aisle_width, site.stall.length
    half = width / 2
    pitch = width + 2 * depth + sk.source.get("inter_aisle_gap_m", 0.0)
    x, y = gate.center
    c, s = cos(radians(heading)), sin(radians(heading))
    frame = [c, s, -s, c, -x * c - y * s, x * s - y * c]
    roads = site_usable_area(site, "aisle")
    space = affine_transform(roads, frame).buffer(-half)
    if space.is_empty:
        return None
    runs = list(_corridors(space, start + 1e-7, end - 1e-7))
    samples = _samples(runs, pitch, depth, len(lanes), site.stall.width / 2)
    parking = affine_transform(site_usable_area(site, "stall"), frame)

    def strip_area(v):
        return sum(parking.intersection(box(start + half, v + sign * half,
                                            end - half, v + sign * (half + depth))).area
                   for sign in (-1, 1))

    verified = dict(feedback.verified_per_aisle)
    alternatives = []
    for i, (old, name, _) in enumerate(lanes):
        previous = strip_area(old)
        for v in samples:
            check_refinement_deadline(deadline)
            if abs(v - old) < 1e-6 or (i and v - lanes[i-1][0] < pitch - 1e-7):
                continue
            if i + 1 < len(lanes) and lanes[i+1][0] - v < pitch - 1e-7:
                continue
            gain = round(strip_area(v) - previous, 5)
            if gain > 0:
                alternatives.append((verified.get(name, 0), -gain, abs(v - old), i, v))
    for count, _, _, index, position in sorted(alternatives):
        check_refinement_deadline(deadline)
        centers = [v for v, _, _ in lanes]
        old = centers[index]
        centers[index] = position
        built = _build_one(site, roads, heading, len(centers), base.policy, width, depth, pitch,
                           max(2 * site.stall.width, 8.0), entry_u=start, terminal_u=end,
                           lane_centers=tuple(centers), include_shared_connections=len(sk.entrance_ids) > 1)
        if built is None:
            continue
        shifted, components = built
        if set(shifted.entrance_ids) != set(sk.entrance_ids):
            continue
        if sk.source.get("outer_rows"):
            shifted = _with_outer_rows(site, shifted)
        inherited = {k: sk.source[k] for k in ("stall_gap_m", "inter_aisle_gap_m", "stall_start_phase",
                                               "segment_phases", "spacing_version") if k in sk.source}
        shifted = make_skeleton(family=shifted.family, nodes=shifted.nodes, segments=shifted.segments,
                                movements=shifted.movements, entrance_ids=shifted.entrance_ids, site=site,
                                strict=False, source={**dict(shifted.source), **inherited,
                                                     "base_skeleton_id": sk.skeleton_id})
        candidate = replace(base, skeleton=shifted, prefilter_score=_prefilter_score(components),
                            prefilter_components=components)
        child = _child(parent, site, candidate, "relocate_aisle",
                       {"aisle": lanes[index][1], "verified_before": count, "from_m": old, "to_m": position})
        if child:
            return child
    return None
