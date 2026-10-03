"""Bounded spacing refinements of shortlisted ladder skeletons; no dimension relaxation."""
from __future__ import annotations

from dataclasses import replace
from itertools import product
import time

from openparkcad.models import SiteSpec
from openparkcad.road_network_config import SpacingSearchConfig
from openparkcad.road_network_config import parse_road_network_mapping
from openparkcad.road_skeleton import make_skeleton, stable_digest
from openparkcad.road_skeleton_validation import validate_skeleton
from openparkcad.site_constraints import site_usable_area
from openparkcad.topology_generators.parallel_ladder import (
    ASYMMETRIC_WING_LOOP_VERSION, LadderGenerationResult, SIDE_WING_LOOP_VERSION,
    _build_one, _build_side_wing_loops, _prefilter_score, _primary_entrance,
)
from openparkcad.topology_generators.ladder_modules import build_and_select_ladder_modules

VERSION = "ladder-spacing-search-2"
SCHEDULE = "base_and_first_variant_per_skeleton_then_round_robin-1"
PHASE_SCHEDULE = "first_three_then_raw_module_priority-1"
WINDOW_SCHEDULE = "first_two_then_dense_seed_window_priority-2"


def _rebuild_geometry(site, usable, base, road_gap, include_shared_connections):
    if base.skeleton.source.get("topology_variant") in (SIDE_WING_LOOP_VERSION, ASYMMETRIC_WING_LOOP_VERSION):
        return _build_side_wing_loops(site, usable, base.axis_degrees,
            site.aisle_width, site.stall.length, max(2 * site.stall.width, 8.0), road_gap=road_gap,
            terminal_u=(None if "wing_terminal_us" in base.skeleton.source else
                        base.skeleton.source.get("terminal_u")),
            wing_terminal_us=base.skeleton.source.get("wing_terminal_us"),
            max_parking_aisles=base.aisle_count, include_shared_connections=include_shared_connections)
    return _build_one(site, usable, base.axis_degrees, base.aisle_count, base.policy,
        site.aisle_width, site.stall.length, site.aisle_width + 2 * site.stall.length + road_gap,
        max(2 * site.stall.width, 8.0), terminal_u=base.skeleton.source.get("terminal_u"),
        entry_u=base.skeleton.source.get("entry_u"), include_shared_connections=include_shared_connections)


def _append_shared_choices(site, usable, bases, candidates, config, deadline, evaluation_limit):
    """Use only spare/unprotected refinement slots, never geometric seed slots."""
    primary = _primary_entrance(site)
    eligible = {g.id for g in site.entrances if g.id != primary.id and g.mode == "shared"
                and "exit" in g.allowed_movements and g.width >= site.aisle_width}
    if not eligible:
        return []
    limit = evaluation_limit if evaluation_limit is not None else parse_road_network_mapping(
        site.optimization.get("road_network") or {}).max_full_evaluations
    protected = {id(c) for c in candidates[:limit]}
    attempts = []
    for base in bases:
        if eligible.intersection(base.skeleton.entrance_ids):
            continue
        base_id = base.skeleton.skeleton_id
        pool = [c for c in candidates if c.skeleton.skeleton_id == base_id
                or c.skeleton.source.get("base_skeleton_id") == base_id]
        row = {"base_skeleton_id": base_id, "status": "omitted_to_preserve_evaluation_window"}
        attempts.append(row)
        removable = next((c for c in reversed(pool) if id(c) not in protected
                          and c.skeleton.source.get("spacing_version")), None)
        if len(pool) >= config.max_variants and removable is None:
            continue
        if deadline is not None and time.perf_counter() >= deadline:
            row["status"] = "incomplete"
            continue
        preferred = next((c for c in pool if c.skeleton.source.get("stall_gap_m", 0) > 0), base)
        gap = preferred.skeleton.source.get("inter_aisle_gap_m", 0.0)
        stall_gap = preferred.skeleton.source.get("stall_gap_m", 0.0)
        phase = preferred.skeleton.source.get("stall_start_phase", 0.0)
        built = _rebuild_geometry(site, usable, base, gap, True)
        row["status"] = "rejected_geometry"
        if built is None:
            continue
        skeleton, components = built
        if not eligible.intersection(skeleton.entrance_ids):
            row["status"] = "no_shared_port_connected"
            continue
        candidate_id = "shared-choice-" + stable_digest({"skeleton_id": skeleton.skeleton_id,
            "stall_gap_m": stall_gap, "stall_start_phase": phase})[:24]
        skeleton = make_skeleton(family=skeleton.family, nodes=skeleton.nodes, segments=skeleton.segments,
            movements=skeleton.movements, entrance_ids=skeleton.entrance_ids,
            source={**dict(skeleton.source), "spacing_version": VERSION, "base_skeleton_id": base_id,
                    "inter_aisle_gap_m": gap, "stall_gap_m": stall_gap,
                    **({"stall_start_phase": phase} if phase else {}),
                    "shared_gate_choice_version": "protected_geometric_seed_refinement-1",
                    "spacing_candidate_id": candidate_id}, site=site, strict=False)
        if validate_skeleton(skeleton, site=site):
            continue
        if any((c.candidate_id or c.skeleton.skeleton_id) == candidate_id for c in candidates):
            row["status"] = "deduplicated"
            continue
        if len(pool) >= config.max_variants:
            candidates.remove(removable)
            row["replaced_unprotected_candidate_id"] = removable.candidate_id
        candidates.append(replace(base, skeleton=skeleton, prefilter_score=_prefilter_score(components),
            prefilter_components=components, aisle_count=int(components["aisle_count"]), candidate_id=candidate_id))
        row.update(status="retained",candidate_id=candidate_id)
    return attempts


def expand_spacing_candidates(site: SiteSpec, generation: LadderGenerationResult, config: SpacingSearchConfig,
                              *, deadline: float | None = None,
                              evaluation_limit: int | None = None):
    if not config.enabled:
        return generation, None
    if site.stall.family != "perpendicular":
        raise ValueError("spacing_search supports perpendicular ladder stalls only")
    default_gap = round(2.0 * max(site.vehicle.swept_path_margin if site.vehicle else 0.0, 0.0) + .05, 9)
    road_gaps = config.inter_aisle_gaps_m if config.inter_aisle_gaps_m is not None else (0.0, default_gap)
    stall_gaps = config.stall_gaps_m if config.stall_gaps_m is not None else (0.0, default_gap)
    pairs = sorted(set(product(road_gaps, stall_gaps)),
                   key=lambda p: (0 if p == (0., 0.) else 1 if min(p) > 0 else 2, sum(p), p))
    # Always retain the unmodified candidate, even for explicitly supplied gaps.
    pairs = [(0., 0.)] + [p for p in pairs if p != (0., 0.)]
    # A phase translates the stall grid along an unchanged parking aisle.
    # Preserve each original gap candidate before trying its extra phases.
    specs = [(0., 0., 0.)]
    for road_gap, stall_gap in pairs[1:]:
        specs.append((road_gap, stall_gap, 0.))
        specs.extend((road_gap, stall_gap, phase) for phase in config.stall_start_phases if phase)
    specs.extend((0., 0., phase) for phase in config.stall_start_phases if phase)
    buckets = []
    attempts = []
    clearance_first_bases = []
    omitted_by_variant_cap = 0
    seen = set()
    usable = site_usable_area(site, "aisle")
    secondary_shared_ids = {g.id for g in site.entrances
                            if g.mode == "shared" and g.id != _primary_entrance(site).id}
    for base in generation.candidates:
        include_shared_connections = bool(secondary_shared_ids.intersection(base.skeleton.entrance_ids))
        bucket = [base]
        buckets.append(bucket)
        seen.add((base.skeleton.skeleton_id, 0.0, 0.0))
        base_specs = specs
        if base.skeleton.source.get("topology_variant") == ASYMMETRIC_WING_LOOP_VERSION:
            # Its parking-return spacing is already sized for vehicle margins.
            # First translate the stall grid without moving those road centers.
            clearance_specs = [(0., gap, phase) for gap in stall_gaps if gap > 0
                               for phase in config.stall_start_phases if phase > 0]
            base_specs = [(0., 0., 0.), *clearance_specs,
                          *[spec for spec in specs[1:] if spec not in clearance_specs]]
        omitted_by_variant_cap += max(0, len(base_specs) - config.max_variants)
        for road_gap, stall_gap, phase in base_specs[:config.max_variants][1:]:
            row = {"base_skeleton_id": base.skeleton.skeleton_id, "inter_aisle_gap_m": road_gap,
                   "stall_gap_m": stall_gap, "stall_start_phase": phase, "status": "rejected_geometry"}
            attempts.append(row)
            if deadline is not None and time.perf_counter() >= deadline:
                row["status"] = "incomplete"
                continue
            if base.skeleton.source.get("topology_variant") in (SIDE_WING_LOOP_VERSION, ASYMMETRIC_WING_LOOP_VERSION):
                built = _build_side_wing_loops(site, usable, base.axis_degrees,
                                               site.aisle_width, site.stall.length,
                                               max(2 * site.stall.width, 8.0), road_gap=road_gap,
                                               terminal_u=(None if "wing_terminal_us" in base.skeleton.source else
                                                           base.skeleton.source.get("terminal_u")),
                                               wing_terminal_us=base.skeleton.source.get("wing_terminal_us"),
                                               max_parking_aisles=base.aisle_count,
                                               include_shared_connections=include_shared_connections)
            else:
                built = _build_one(site, usable, base.axis_degrees, base.aisle_count, base.policy,
                                   site.aisle_width, site.stall.length,
                                   site.aisle_width + 2 * site.stall.length + road_gap,
                                   max(2 * site.stall.width, 8.0),
                                   terminal_u=base.skeleton.source.get("terminal_u"),
                                   entry_u=base.skeleton.source.get("entry_u"),
                                   include_shared_connections=include_shared_connections)
            if built is None:
                continue
            skeleton, components = built
            identity_payload = {"skeleton_id": skeleton.skeleton_id, "stall_gap_m": stall_gap}
            if phase:
                identity_payload["stall_start_phase"] = phase
            candidate_id = "spacing-" + stable_digest(identity_payload)[:24]
            skeleton = make_skeleton(
                family=skeleton.family, nodes=skeleton.nodes, segments=skeleton.segments, movements=skeleton.movements,
                entrance_ids=skeleton.entrance_ids,
                source={**dict(skeleton.source), "spacing_version": VERSION,
                        "base_skeleton_id": base.skeleton.skeleton_id,
                        "inter_aisle_gap_m": road_gap, "stall_gap_m": stall_gap,
                        **({"stall_start_phase": phase} if phase else {}),
                        "spacing_candidate_id": candidate_id},
                site=site, strict=False,
            )
            if validate_skeleton(skeleton, site=site):
                continue
            identity = (skeleton.skeleton_id, stall_gap, phase)
            if identity in seen:
                row["status"] = "deduplicated"
                continue
            seen.add(identity)
            row.update(status="retained", skeleton_id=skeleton.skeleton_id, candidate_id=candidate_id)
            bucket.append(replace(base, skeleton=skeleton, prefilter_score=_prefilter_score(components),
                                  prefilter_components=components, aisle_count=int(components["aisle_count"]),
                                  candidate_id=candidate_id))
        if base.skeleton.source.get("topology_variant") == ASYMMETRIC_WING_LOOP_VERSION:
            # Parking return lanes need room between adjacent stall envelopes.
            # Try the configured clearance/phase proposal before an expensive
            # dense-grid repair; preserve that dense grid as a later candidate.
            preferred = next((c for c in bucket if c.skeleton.source.get("stall_gap_m", 0) > 0
                              and c.skeleton.source.get("stall_start_phase", 0) > 0), None)
            if preferred is not None:
                bucket.remove(preferred)
                bucket.insert(0, preferred)
                clearance_first_bases.append(base.skeleton.skeleton_id)
    # Spend at most two evaluation slots on one skeleton family before
    # exposing the next seed. Remaining spacing variants are interleaved so a
    # tight full-evaluation cap does not silently become a one-seed search.
    candidates = [candidate for bucket in buckets for candidate in bucket[:2]]
    for rank in range(2, max((len(bucket) for bucket in buckets), default=0)):
        candidates.extend(bucket[rank] for bucket in buckets if len(bucket) > rank)
    priority = None
    if any(phase > 0 for phase in config.stall_start_phases) and len(candidates) > 3:
        # Keep the first three legacy-schedule candidates (including a second
        # geometric base when present) before prioritizing further evaluations.
        # Raw selected stalls are an inexpensive ordering heuristic,
        # never an acceptance bound or a substitute for final validation.
        head, tail = candidates[:3], candidates[3:]
        estimates = []
        for candidate in tail:
            if deadline is not None and time.perf_counter() >= deadline:
                priority = {"status": "incomplete", "reason": "refinement_time_limit",
                            "basis": "greedy_raw_module_stalls_not_verified_capacity"}
                break
            catalog = build_and_select_ladder_modules(site, candidate.skeleton, backend="greedy")
            estimates.append((candidate, len(catalog.selected_stalls)))
        else:
            tail = [candidate for candidate, _count in sorted(estimates, key=lambda item: -item[1])]
            candidates = head + tail
            priority = {"status": "ranked", "basis": "greedy_raw_module_stalls_not_verified_capacity",
                        "estimates": [{"candidate_id": candidate.candidate_id or candidate.skeleton.skeleton_id,
                                       "raw_selected_stalls": count} for candidate, count in estimates]}
            # Preserve the exact bounded shortlist and the first two proposals.
            # Only reorder a dense third seed inside that same evaluation cap:
            # a low-yield second seed must not delay the shortlisted phase until
            # the global deadline. Caps of three or less keep seed diversity in
            # its original position. Raw counts still authorize no acceptance.
            stop = min(evaluation_limit or 0, len(candidates))
            # An existing clearance-first seed is already a spacing proposal.
            # Preserve it even when a dense grid has a larger raw stall count:
            # raw density does not predict retained capacity or repair cost.
            if (stop > 3 and not candidates[2].skeleton.source.get("spacing_version")
                    and (deadline is None or time.perf_counter() < deadline)):
                third = candidates[2]
                catalog = build_and_select_ladder_modules(site, third.skeleton, backend="greedy")
                if deadline is None or time.perf_counter() < deadline:
                    raw_counts = {candidate.candidate_id or candidate.skeleton.skeleton_id: count
                                  for candidate, count in estimates}
                    raw_counts[third.candidate_id or third.skeleton.skeleton_id] = len(catalog.selected_stalls)
                    before = [candidate.candidate_id or candidate.skeleton.skeleton_id
                              for candidate in candidates[:stop]]
                    candidates[2:stop] = sorted(candidates[2:stop], key=lambda candidate:
                        -raw_counts[candidate.candidate_id or candidate.skeleton.skeleton_id])
                    priority["evaluation_window"] = {
                        "limit": evaluation_limit, "shortlist_before": before,
                        "policy": "dense_third_seed_only_existing_spacing_priority_preserved",
                        "shortlist_after": [candidate.candidate_id or candidate.skeleton.skeleton_id
                                            for candidate in candidates[:stop]],
                        "raw_counts": raw_counts,
                        "acceptance": "complete_existing_validation_required",
                    }
    shared_choices = _append_shared_choices(site, usable, generation.candidates, candidates,
                                           config, deadline, evaluation_limit)
    attempts.extend({"base_skeleton_id": row["base_skeleton_id"], "status": row["status"],
                     "connection_choice": True} for row in shared_choices)
    counts = dict(generation.counts)
    counts["generated"] = counts.get("generated", 0) + len(attempts)
    counts["prefilter_passed"] = counts.get("prefilter_passed", 0) + sum(r["status"] == "retained" for r in attempts)
    counts["deduplicated"] = counts.get("deduplicated", 0) + sum(r["status"] == "deduplicated" for r in attempts)
    counts["retained"] = len(candidates)
    return replace(generation, candidates=candidates, counts=counts), {
        "version": VERSION, "requested": True, "base_retained": len(generation.candidates),
        "inter_aisle_gaps_m": list(road_gaps), "stall_gaps_m": list(stall_gaps),
        "stall_start_phases": list(config.stall_start_phases),
        "max_variants_per_base": config.max_variants,
        "candidate_schedule": (WINDOW_SCHEDULE if priority and "evaluation_window" in priority else
                               PHASE_SCHEDULE if priority and priority["status"] == "ranked" else SCHEDULE),
        **({"asymmetric_wing_seed_schedule": "configured_clearance_phase_first-1",
            "clearance_first_base_ids": clearance_first_bases} if clearance_first_bases else {}),
        **({"candidate_priority": priority} if priority else {}),
        **({"shared_gate_choice_schedule": "protected_legacy_window_then_bounded_shared_choices-1",
            "shared_gate_choice_attempts": shared_choices} if shared_choices else {}),
        "omitted_by_variant_cap": omitted_by_variant_cap,
        "attempts": attempts, "stopped_after_improvement": False,
        "search_scope": "bounded_spacing_candidates_not_global_optimum",
    }
