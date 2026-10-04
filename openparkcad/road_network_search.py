"""Outer search over legacy baseline plus opt-in parallel_ladder skeletons (N7)."""

from __future__ import annotations

import time
from dataclasses import replace
from typing import Any

from openparkcad.models import LayoutResult, SiteSpec
from openparkcad.road_network_config import (
    DEFAULT_REFINEMENT_BUDGET_SECONDS,
    RoadNetworkConfig,
    parse_road_network_mapping,
    positive_finite_number,
)
from openparkcad.scoring import score_total
from openparkcad.search_budget import RefinementDeadlineExceeded
from openparkcad.skeleton_identity import official_skeleton_mapping
from openparkcad.topology_generators.ladder_layout import layout_from_skeleton
from openparkcad.topology_generators.ladder_modules import build_and_select_ladder_modules
from openparkcad.topology_generators.parallel_ladder import generate_parallel_ladder_skeletons

REPORT_VERSION = "road-network-search-1"
OFFICIAL_GENERATION_MODE = "parallel_ladder"
ADAPTIVE_SCHEDULE_VERSION = "observed-unreachable-road-deferred-1"


def _observe_road_connectivity(road: dict[str, Any], skeleton_id: str, unreachable: set[str]) -> None:
    """Use completed observations as ordering hints, never infeasibility proofs."""
    if road.get("requested") is not True or road.get("executed") is not True:
        return
    reachable = (road.get("pose_graph") or {}).get("entry_to_exit_reachable")
    if road.get("status") == "passed" and reachable is True:
        unreachable.discard(skeleton_id)
    elif road.get("status") == "failed" and road.get("valid") is False and reachable is False:
        unreachable.add(skeleton_id)


def _defer_unreachable_road_variants(candidates: list[Any], next_index: int,
                                    unreachable: set[str]) -> dict[str, Any] | None:
    """Stable-partition remaining candidates without dropping any proposal."""
    remaining = candidates[next_index:]
    preferred = [c for c in remaining if c.skeleton.skeleton_id not in unreachable]
    deferred = [c for c in remaining if c.skeleton.skeleton_id in unreachable]
    reordered = preferred + deferred
    if all(a is b for a, b in zip(remaining, reordered)):
        return None
    def candidate_id(candidate: Any) -> str:
        return candidate.candidate_id or f"skeleton-{candidate.skeleton.skeleton_id}"
    candidates[next_index:] = reordered
    return {
        "after_evaluations": next_index,
        "basis": "observed_bounded_entry_exit_failure_not_infeasibility",
        "observed_unreachable_road_ids": sorted(unreachable),
        "remaining_before": [candidate_id(c) for c in remaining],
        "remaining_after": [candidate_id(c) for c in reordered],
    }


def _locks_valid(layout: LayoutResult) -> bool:
    from openparkcad.layout_locks import generation_locks_from_site, lock_site_conflicts, locks_satisfied

    locks = generation_locks_from_site(layout.site)
    return locks_satisfied(layout, locks)[0] and not lock_site_conflicts(layout, locks)


def road_network_requested(site: SiteSpec) -> bool:
    raw = (site.optimization or {}).get("road_network")
    if not isinstance(raw, dict):
        return False
    return parse_road_network_mapping(raw).enabled is True


def apply_road_network_search(site: SiteSpec, baseline: LayoutResult) -> LayoutResult:
    raw = (site.optimization or {}).get("road_network")
    if not isinstance(raw, dict):
        return baseline
    config = parse_road_network_mapping(raw)
    if config.enabled is not True:
        return baseline
    families = list(config.families)
    if "parallel_ladder" not in families:
        report = _empty_report(requested=True, executed=True, families=families)
        report["notes"] = ["families exclude parallel_ladder"]
        return _with_report(baseline, report)

    promotion = bool((site.optimization or {}).get("promote_candidate_layout_preview"))
    ladder = generate_parallel_ladder_skeletons(site, config=raw)
    from openparkcad.generator import _finalize_candidate, _layout_valid

    budget_seconds = _refinement_budget_seconds(site, config)
    max_full = config.max_full_evaluations
    backend = str((site.optimization or {}).get("selector_backend") or "greedy")
    evaluated = []
    official = baseline
    started = time.perf_counter()
    deadline = started + budget_seconds
    from openparkcad.topology_generators.ladder_spacing import expand_spacing_candidates

    ladder, spacing = expand_spacing_candidates(site, ladder, config.spacing_search,
                                               deadline=deadline, evaluation_limit=max_full)
    candidates = list(ladder.candidates)
    unreachable_road_ids: set[str] = set()
    schedule_adjustments = []
    baseline_valid = False
    if time.perf_counter() < deadline:
        baseline_valid = _layout_valid(baseline)
        if time.perf_counter() >= deadline:
            baseline_valid = False
        elif baseline_valid:
            baseline_valid = _locks_valid(baseline)
            if time.perf_counter() >= deadline:
                baseline_valid = False
    official_valid = baseline_valid
    official_score = score_total(baseline) if baseline_valid else None
    best_verified_score = official_score
    exhausted = False
    exhaustion_reasons: set[str] = set()
    attempted_evaluations = 0
    if spacing is not None and any(item["status"] == "incomplete" for item in spacing["attempts"]):
        exhaustion_reasons.add("refinement_time_limit")
    for index, candidate in enumerate(candidates):
        limits = []
        if attempted_evaluations >= max_full:
            limits.append("full_evaluation_limit")
        if time.perf_counter() >= deadline:
            limits.append("refinement_time_limit")
        if limits:
            exhausted = True
            exhaustion_reasons.update(limits)
            leftover = candidates[index:]
            for rest in leftover:
                evaluated.append(_incomplete_skeleton_row(rest, budget_reasons=limits))
            break
        attempted_evaluations += 1
        item_started = time.perf_counter()
        try:
            catalog = build_and_select_ladder_modules(site, candidate.skeleton, backend=backend, deadline=deadline)
            if time.perf_counter() >= deadline:
                raise RefinementDeadlineExceeded("refinement_time_limit")
            layout = layout_from_skeleton(site, candidate.skeleton, catalog.selected_stalls)
            if time.perf_counter() >= deadline:
                raise RefinementDeadlineExceeded("refinement_time_limit")
            repair = None
            if config.repair.enabled:
                from openparkcad.ladder_repair import repair_ladder_layout

                layout, repair = repair_ladder_layout(layout, config.repair, backend=backend, deadline=deadline)
            else:
                layout = _finalize_candidate(layout, deadline=deadline)
        except RefinementDeadlineExceeded as exc:
            partial = getattr(exc, "partial_layout", None)
            if partial is None:
                row = _incomplete_skeleton_row(candidate, budget_reasons=["refinement_time_limit"])
                row.update(attempted=True, elapsed_seconds=time.perf_counter() - item_started)
            else:
                row = _evaluated_skeleton_row(
                    candidate, partial, catalog, False, time.perf_counter() - item_started, locks_valid=None,
                )
                row.update(incomplete=True, failure_class="budget_exhausted", selected_reason="budget_exhausted")
                row["budget_reasons"].append("refinement_time_limit")
            evaluated.append(row)
            exhaustion_reasons.add("refinement_time_limit")
            exhaustion_reasons.update(row["budget_reasons"])
            continue
        deadline_hit = time.perf_counter() >= deadline
        layout_valid = False
        locks_valid = None
        if not deadline_hit:
            layout_valid = _layout_valid(layout)
            deadline_hit = time.perf_counter() >= deadline
        if layout_valid and not deadline_hit:
            locks_valid = _locks_valid(layout)
            deadline_hit = time.perf_counter() >= deadline
        valid = not deadline_hit and layout_valid and locks_valid is True and (repair is None or repair["accepted"])
        row = _evaluated_skeleton_row(
            candidate, layout, catalog, valid, time.perf_counter() - item_started, locks_valid=locks_valid,
        )
        if repair is not None:
            row["repair"] = repair
            row["incomplete"] = row["incomplete"] or repair["status"] == "incomplete"
            if repair["status"] == "incomplete":
                row["budget_reasons"].append({
                    "repair_time_budget_exhausted": "repair_time_limit",
                    "repair_round_budget_exhausted": "repair_round_limit",
                }.get(repair.get("reason"), "repair_incomplete"))
            row["modules"]["selected_stall_count_before_repair"] = len(catalog.selected_stalls)
            row["modules"]["official_stall_count"] = layout.stall_count
            if not repair["accepted"]:
                row["failure_class"] = "repair_incomplete" if row["incomplete"] else "repair_failed"
        # Gates and the review snapshot can themselves use the remaining budget.
        # Recheck after them, before certifying or promoting the result.
        deadline_hit = deadline_hit or time.perf_counter() >= deadline
        candidate_score = score_total(layout) if valid and not deadline_hit else None
        deadline_hit = deadline_hit or time.perf_counter() >= deadline
        if deadline_hit:
            row.update(incomplete=True, failure_class="budget_exhausted")
            row["budget_reasons"].append("refinement_time_limit")
        exhaustion_reasons.update(row["budget_reasons"])
        if row["incomplete"]:
            valid = False
            row["valid"] = False
        evaluated.append(row)
        if not deadline_hit and time.perf_counter() >= deadline:
            deadline_hit = True
            valid = False
            row.update(valid=False, incomplete=True, failure_class="budget_exhausted")
            row["budget_reasons"].append("refinement_time_limit")
            exhaustion_reasons.add("refinement_time_limit")
        improved = valid and (best_verified_score is None or candidate_score > best_verified_score + 1e-6)
        if improved:
            best_verified_score = candidate_score
        if not promotion:
            row["selected_reason"] = "promotion_off"
        elif deadline_hit:
            row["selected_reason"] = "budget_exhausted"
        elif not valid:
            row["selected_reason"] = "candidate_invalid"
        elif not official_valid:
            official = layout
            official_valid = True
            official_score = candidate_score
            row["selected_reason"] = "recovered_feasible"
        elif candidate_score > official_score + 1e-6:
            official = layout
            official_score = candidate_score
            row["selected_reason"] = "promoted"
        else:
            row["selected_reason"] = "valid_not_better"
        if (spacing is not None and config.spacing_search.stop_after_improvement and improved
                and candidate.skeleton.source.get("spacing_version")):
            spacing["stopped_after_improvement"] = True
            for rest in candidates[index + 1:]:
                skipped = _incomplete_skeleton_row(rest)
                skipped.update(incomplete=False, not_evaluated=True, selected_reason="spacing_first_improvement_stop",
                               failure_class=None)
                evaluated.append(skipped)
            break
        _observe_road_connectivity(layout.road_traversal_validation or {},
                                   candidate.skeleton.skeleton_id, unreachable_road_ids)
        adjustment = _defer_unreachable_road_variants(candidates, index + 1, unreachable_road_ids)
        if adjustment is not None:
            schedule_adjustments.append(adjustment)

    fully_evaluated = sum(1 for item in evaluated if not item.get("incomplete") and not item.get("not_evaluated"))
    report = {
        "version": REPORT_VERSION,
        "requested": True,
        "executed": True,
        "families": families,
        "counts": {
            "generated": ladder.counts.get("generated", 0),
            "deduplicated": ladder.counts.get("deduplicated", 0),
            "prefilter_passed": ladder.counts.get("prefilter_passed", 0),
            "retained": ladder.counts.get("retained", 0),
            "terminal_attempts": ladder.counts.get("terminal_attempts", 0),
            "terminal_fallback_retained": ladder.counts.get("terminal_fallback_retained", 0),
            "entry_station_attempts": ladder.counts.get("entry_station_attempts", 0),
            "entry_station_retained": ladder.counts.get("entry_station_retained", 0),
            "fully_evaluated": fully_evaluated,
            "attempted_evaluations": attempted_evaluations,
            "verified": sum(1 for item in evaluated if item["valid"]),
            "incomplete": sum(1 for item in evaluated if item.get("incomplete")),
        },
        "budget": {
            "exhausted": exhausted or bool(exhaustion_reasons) or any(item.get("incomplete") for item in evaluated),
            "exhaustion_reasons": sorted(exhaustion_reasons),
            "configured_seconds": budget_seconds,
            "elapsed_seconds": time.perf_counter() - started,
            "max_full_evaluations": max_full,
        },
        "skeletons": evaluated,
        "promotion_requested": promotion,
        "baseline_retained": official is baseline or official.generation_mode != OFFICIAL_GENERATION_MODE,
        "official_mapping": official_skeleton_mapping(official) if official.generation_mode == OFFICIAL_GENERATION_MODE else None,
    }
    if schedule_adjustments:
        report["adaptive_candidate_schedule"] = {
            "version": ADAPTIVE_SCHEDULE_VERSION,
            "scope": "candidate_order_only_original_budget_and_validation",
            "adjustments": schedule_adjustments,
        }
    if spacing is not None:
        report["spacing_search"] = spacing
        report["counts"]["not_evaluated"] = sum(1 for row in evaluated if row.get("not_evaluated"))
    return _with_report(official, report)


def _refinement_budget_seconds(site: SiteSpec, config: RoadNetworkConfig) -> float:
    if config.refinement_budget_seconds is not None:
        return config.refinement_budget_seconds
    search = site.optimization.get("layout_search") if isinstance(site.optimization, dict) else None
    if isinstance(search, dict) and search.get("refinement_budget_seconds") is not None:
        return positive_finite_number(
            search["refinement_budget_seconds"],
            field="optimization.layout_search.refinement_budget_seconds",
        )
    return DEFAULT_REFINEMENT_BUDGET_SECONDS


def _incomplete_skeleton_row(candidate: Any, *, budget_reasons: list[str] | None = None) -> dict[str, Any]:
    return {
        **({"topology_variant": candidate.skeleton.source["topology_variant"]}
           if candidate.skeleton.source.get("topology_variant") else {}),
        **({"wing_terminal_us": list(candidate.skeleton.source["wing_terminal_us"]),
            "return_lane_offsets_m": list(candidate.skeleton.source["return_lane_offsets_m"]),
            "parking_return_ids": list(candidate.skeleton.source["parking_return_ids"])}
           if "wing_terminal_us" in candidate.skeleton.source else {}),
        "terminal_u": candidate.skeleton.source.get("terminal_u"),
        **({"exit_connection_version": candidate.skeleton.source["exit_connection_version"],
            "connected_exit_ids": list(candidate.skeleton.source["connected_exit_ids"])}
           if "connected_exit_ids" in candidate.skeleton.source else {}),
        **({"connected_shared_gate_ids": list(candidate.skeleton.source["connected_shared_gate_ids"])}
           if "connected_shared_gate_ids" in candidate.skeleton.source else {}),
        **({"entry_u": candidate.skeleton.source["entry_u"],
            "entry_station_version": candidate.skeleton.source["entry_station_version"]}
           if "entry_u" in candidate.skeleton.source else {}),
        "candidate_id": candidate.candidate_id or f"skeleton-{candidate.skeleton.skeleton_id}",
        "skeleton_id": candidate.skeleton.skeleton_id,
        "family": candidate.skeleton.family,
        "source": "parallel_ladder",
        "prefilter_score": candidate.prefilter_score,
        "stall_count": None,
        "score_total": None,
        "valid": False,
        "incomplete": True,
        "attempted": False,
        "budget_reasons": list(budget_reasons or []),
        "selected_reason": "budget_exhausted",
        "failure_class": "budget_exhausted",
        "elapsed_seconds": 0.0,
        "selector": None,
        "modules": None,
        "gates": None,
    }


def _evaluated_skeleton_row(
    candidate: Any, layout: LayoutResult, catalog: Any, valid: bool, elapsed: float,
    *, locks_valid: bool | None = None,
) -> dict[str, Any]:
    from openparkcad.review_bundle import snapshot_candidate_geometry

    road = layout.road_traversal_validation if isinstance(layout.road_traversal_validation, dict) else {}
    graph = layout.graph_validation if isinstance(layout.graph_validation, dict) else {}
    engineering = layout.engineering_validation if isinstance(layout.engineering_validation, dict) else {}
    maneuver = layout.maneuver_validation if isinstance(layout.maneuver_validation, dict) else {}
    selector = (catalog.provenance or {}).get("selector") or {
        "requested": catalog.requested_backend,
        "actual": catalog.actual_backend,
    }
    failure = None
    if not valid:
        if road.get("requested") and road.get("status") == "incomplete":
            failure = "budget_exhausted"
        elif road.get("requested") and road.get("valid") is not True:
            failure = "road_traversal_failed"
        elif graph.get("valid") is False:
            failure = "traffic_graph_invalid"
        else:
            failure = "candidate_invalid"
    return {
        "skeleton_id": candidate.skeleton.skeleton_id,
        **({"topology_variant": candidate.skeleton.source["topology_variant"]}
           if candidate.skeleton.source.get("topology_variant") else {}),
        **({"wing_terminal_us": list(candidate.skeleton.source["wing_terminal_us"]),
            "return_lane_offsets_m": list(candidate.skeleton.source["return_lane_offsets_m"]),
            "parking_return_ids": list(candidate.skeleton.source["parking_return_ids"])}
           if "wing_terminal_us" in candidate.skeleton.source else {}),
        "geometry": snapshot_candidate_geometry(layout),
        "terminal_u": candidate.skeleton.source.get("terminal_u"),
        **({"exit_connection_version": candidate.skeleton.source["exit_connection_version"],
            "connected_exit_ids": list(candidate.skeleton.source["connected_exit_ids"])}
           if "connected_exit_ids" in candidate.skeleton.source else {}),
        **({"connected_shared_gate_ids": list(candidate.skeleton.source["connected_shared_gate_ids"])}
           if "connected_shared_gate_ids" in candidate.skeleton.source else {}),
        **({"entry_u": candidate.skeleton.source["entry_u"],
            "entry_station_version": candidate.skeleton.source["entry_station_version"]}
           if "entry_u" in candidate.skeleton.source else {}),
        "candidate_id": candidate.candidate_id or f"skeleton-{candidate.skeleton.skeleton_id}",
        "spacing": {**{key: candidate.skeleton.source.get(key) for key in
                       ("base_skeleton_id", "inter_aisle_gap_m", "stall_gap_m")},
                    **({"stall_start_phase": candidate.skeleton.source["stall_start_phase"]}
                       if candidate.skeleton.source.get("stall_start_phase") else {})}
        if candidate.skeleton.source.get("spacing_version") else None,
        "generation_mode": layout.generation_mode,
        "family": candidate.skeleton.family,
        "source": "parallel_ladder",
        "prefilter_score": candidate.prefilter_score,
        "stall_count": layout.stall_count,
        "score_total": score_total(layout) if layout.score else None,
        "valid": valid,
        "incomplete": road.get("requested") is True and road.get("status") == "incomplete",
        "attempted": True,
        "budget_reasons": ["road_traversal_incomplete"]
        if road.get("requested") is True and road.get("status") == "incomplete" else [],
        "selected_reason": None,
        "failure_class": failure,
        "elapsed_seconds": elapsed,
        "selector": selector,
        "modules": {
            "module_count": len(catalog.modules),
            "conflict_count": len(catalog.conflicts),
            "selected_count": len(catalog.selected_ids),
            "official_stall_count": len(catalog.selected_stalls),
        },
        "gates": {
            "locks": locks_valid,
            "graph": graph.get("valid"),
            "vehicle": maneuver.get("valid"),
            "site_constraints": (layout.site_constraint_validation or {}).get("valid")
            if isinstance(layout.site_constraint_validation, dict)
            else None,
            "engineering": engineering.get("valid"),
            "operational": (layout.operational_quality or {}).get("valid")
            if isinstance(layout.operational_quality, dict)
            else None,
            "road_traversal": {
                "requested": road.get("requested"),
                "status": road.get("status"),
                "valid": road.get("valid"),
                "pose_graph_entry_to_exit_reachable": (road.get("pose_graph") or {}).get("entry_to_exit_reachable"),
                "pose_graph_entry_reachable_parking_start_count": (road.get("pose_graph") or {}).get("entry_reachable_parking_start_count"),
                "pose_graph_exit_reachable_parking_exit_count": (road.get("pose_graph") or {}).get("exit_reachable_parking_exit_count"),
                "pose_graph_stall_count_with_both_road_legs": (road.get("pose_graph") or {}).get("stall_count_with_both_road_legs"),
            },
        },
    }


def _empty_report(*, requested: bool, executed: bool, families: list[str]) -> dict[str, Any]:
    return {
        "version": REPORT_VERSION,
        "requested": requested,
        "executed": executed,
        "families": families,
        "counts": {
            "generated": 0,
            "deduplicated": 0,
            "prefilter_passed": 0,
            "retained": 0,
            "terminal_attempts": 0,
            "terminal_fallback_retained": 0,
            "entry_station_attempts": 0,
            "entry_station_retained": 0,
            "fully_evaluated": 0,
            "attempted_evaluations": 0,
            "verified": 0,
            "incomplete": 0,
        },
        "skeletons": [],
    }


def _with_report(layout: LayoutResult, report: dict[str, Any]) -> LayoutResult:
    search = dict(layout.layout_search or {})
    search["road_network_search"] = report
    return replace(layout, layout_search=search)
