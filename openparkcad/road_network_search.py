"""Road-network dispatch, common vehicle evaluation and audited candidate reporting."""

from __future__ import annotations

import time
from dataclasses import dataclass, replace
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

REPORT_VERSION = "road-network-search-1"
OFFICIAL_GENERATION_MODE = "parallel_ladder"
ADAPTIVE_SCHEDULE_VERSION = "observed-unreachable-road-deferred-1"


def build_and_select_ladder_modules(*args, **kwargs):
    """Keep the legacy selection hook out of the graph planner's imports."""
    from openparkcad.topology_generators.ladder_modules import build_and_select_ladder_modules as select

    return select(*args, **kwargs)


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


def _complete_journeys(layout: LayoutResult) -> bool:
    """The capacity objective counts only bays with individual passing evidence."""
    road = layout.road_traversal_validation or {}
    journeys = road.get("journeys") or []
    if (not layout.stalls or road.get("requested") is not True or road.get("executed") is not True
            or road.get("status") != "passed" or road.get("valid") is not True
            or road.get("stall_count") != layout.stall_count or road.get("stall_coverage") != layout.stall_count
            or not isinstance(journeys, list) or len(journeys) != layout.stall_count):
        return False
    passed = {j.get("stall_id") for j in journeys
              if isinstance(j, dict) and j.get("status") == "passed" and j.get("valid") is True}
    return len(passed) == layout.stall_count and passed == {stall.id for stall in layout.stalls}


def road_network_requested(site: SiteSpec) -> bool:
    raw = (site.optimization or {}).get("road_network")
    if not isinstance(raw, dict):
        return False
    return parse_road_network_mapping(raw).enabled is True


def apply_road_network_search(site: SiteSpec, baseline: LayoutResult, *, maximize: bool = False,
                              joint_search: bool = False) -> LayoutResult:
    raw = (site.optimization or {}).get("road_network")
    if not isinstance(raw, dict):
        return baseline
    config = parse_road_network_mapping(raw)
    if config.enabled is not True:
        return baseline
    families = list(config.families)
    if "road_graph" in families or joint_search:
        if not maximize or baseline.stalls or not config.repair.enabled or not config.spacing_search.enabled:
            raise ValueError("road graph search requires the verified capacity profile and empty baseline")
        if "road_graph" not in families:
            raise ValueError("joint search requires the road_graph family")
        return _search_graph(site, config, baseline)
    if "parallel_ladder" not in families:
        report = _empty_report(requested=True, executed=True, families=families)
        report["notes"] = ["families exclude parallel_ladder"]
        return _with_report(baseline, report)

    from openparkcad.topology_generators.parallel_ladder import generate_parallel_ladder_skeletons

    promotion = bool((site.optimization or {}).get("promote_candidate_layout_preview"))
    ladder = generate_parallel_ladder_skeletons(site, config=raw)
    from openparkcad.generator import _layout_valid

    budget_seconds = _refinement_budget_seconds(site, config)
    max_full = config.max_full_evaluations
    backend = str((site.optimization or {}).get("selector_backend") or "greedy")
    evaluated = []
    official = baseline
    started = time.perf_counter()
    deadline = started + budget_seconds
    from openparkcad.planning.portfolio import prepare_portfolio

    ladder, candidates, spacing, packing = prepare_portfolio(site, ladder, config, deadline, maximize=maximize)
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
    from functools import partial

    evaluate = partial(_evaluate_candidate, site=site, config=config, backend=backend, maximize=maximize)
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
        trial = evaluate(candidate, deadline)
        row, layout = trial.row, trial.layout
        evaluated.append(row)
        exhaustion_reasons.update(row["budget_reasons"])
        if layout is None or trial.expired:
            row["selected_reason"] = "budget_exhausted"
            continue
        valid, candidate_score = row["valid"], trial.score
        improved = valid and (best_verified_score is None or candidate_score > best_verified_score + 1e-6)
        if improved:
            best_verified_score = candidate_score
        if not promotion:
            row["selected_reason"] = "promotion_off"
        elif not valid:
            row["selected_reason"] = "candidate_invalid"
        elif not official_valid:
            official = layout
            official_valid = True
            official_score = candidate_score
            row["selected_reason"] = "recovered_feasible"
        elif ((maximize and layout.stall_count > official.stall_count)
              or ((not maximize or layout.stall_count == official.stall_count)
                  and candidate_score > official_score + 1e-6)):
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
    if packing is not None:
        report["aisle_packing"] = packing
    if maximize:
        report["objective"] = "verified_stalls_then_score"
    return _with_report(official, report)


def _search_graph(site: SiteSpec, config: RoadNetworkConfig, baseline: LayoutResult) -> LayoutResult:
    """Seed-only control and feedback arm share the exact same evaluation path."""
    from functools import partial
    from openparkcad.planning.joint import search_graph

    started = time.perf_counter()
    seconds = _refinement_budget_seconds(site, config)
    backend = str(site.optimization.get("selector_backend") or "greedy")
    evaluate = partial(_evaluate_candidate, site=site, config=config, backend=backend, maximize=True)
    outcome, generation = search_graph(site, config, evaluate, started + seconds, time.perf_counter,
                                       feedback_enabled=config.graph_feedback)
    official = outcome.incumbent.layout if outcome.incumbent is not None else baseline
    evaluated = list(outcome.trials)
    limits = set(outcome.limits)
    for row in evaluated:
        limits.update(row["budget_reasons"])
    for pending in outcome.pending:
        row = _incomplete_skeleton_row(pending.design, budget_reasons=outcome.limits)
        row.update(operator=pending.operator, parent_candidate_id=pending.parent)
        evaluated.append(row)
    report = _empty_report(requested=True, executed=True, families=["road_graph"])
    report["counts"].update(
        generated=len(evaluated) + generation.get("duplicate_designs", 0),
        deduplicated=generation.get("duplicate_designs", 0),
        prefilter_passed=len(evaluated), retained=len(evaluated),
        fully_evaluated=sum(not row["incomplete"] for row in outcome.trials),
        attempted_evaluations=len(outcome.trials), verified=sum(row["valid"] for row in outcome.trials),
        incomplete=sum(row["incomplete"] for row in evaluated), not_evaluated=len(outcome.pending),
    )
    if not evaluated and not limits:
        report["failure_class"] = "no_graph_candidate"
    elapsed = time.perf_counter() - started
    if outcome.incumbent is not None:
        from openparkcad.planning.graph.coverage import space_use

        report["space_use"] = space_use(official)
    report.update(
        objective="verified_stalls_then_score", promotion_requested=True,
        budget={"exhausted": bool(limits), "exhaustion_reasons": sorted(limits),
                "configured_seconds": seconds, "elapsed_seconds": elapsed,
                "max_full_evaluations": config.max_full_evaluations},
        skeletons=evaluated, graph_search=generation,
        joint_search={"version": "street-neighborhood-1", "trace": outcome.trace,
                      "winner_id": outcome.winner.key if outcome.winner else None,
                      "seed_count": generation["seed_count"],
                      "neighborhood_count": sum(row["operator"] != "seed" for row in evaluated)},
        baseline_retained=False,
        official_mapping=official_skeleton_mapping(official) if outcome.incumbent is not None else None,
    )
    return _with_report(official, report)


@dataclass(frozen=True)
class _Trial:
    layout: LayoutResult | None
    row: dict[str, Any]
    score: float | None
    expired: bool


def _evaluate_candidate(candidate, deadline, *, site, config, backend, maximize, assemble=None) -> _Trial:
    """One authoritative evaluation path for seed and neighborhood proposals."""
    from openparkcad.generator import _finalize_candidate, _layout_valid

    item_started = time.perf_counter()
    try:
        if assemble is not None:
            catalog, layout = assemble(candidate, backend, deadline)
        else:
            from openparkcad.topology_generators.ladder_layout import layout_from_skeleton

            catalog = build_and_select_ladder_modules(site, candidate.skeleton, backend=backend, deadline=deadline)
            if time.perf_counter() >= deadline:
                raise RefinementDeadlineExceeded("refinement_time_limit")
            layout = layout_from_skeleton(site, candidate.skeleton, catalog.selected_stalls)
        if time.perf_counter() >= deadline:
            raise RefinementDeadlineExceeded("refinement_time_limit")
        repair = None
        if config.repair.enabled:
            if assemble is not None:
                from openparkcad.network_repair import repair_fixed_network as repair_network
            else:
                from openparkcad.ladder_repair import repair_ladder_layout as repair_network
            layout, repair = repair_network(
                layout, config.repair, backend=backend, deadline=deadline,
                prune_blocked_stalls=maximize or "lane_centers_m" in candidate.skeleton.source,
            )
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
        return _Trial(None, row, None, True)
    deadline_hit = time.perf_counter() >= deadline
    layout_valid = False
    locks_valid = None
    if not deadline_hit:
        layout_valid = _layout_valid(layout) and (not maximize or _complete_journeys(layout))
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
    if row["incomplete"]:
        valid = False
        row["valid"] = False
    return _Trial(layout, row, candidate_score if valid else None, deadline_hit)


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
        **_placement(candidate),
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
        "source": candidate.skeleton.family,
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


def _placement(candidate):
    if candidate.skeleton.family == "road_graph":
        return {"road_graph": candidate.network.record, "placement": candidate.placement(),
                **({"move": candidate.move} if candidate.move else {})}
    centers = candidate.skeleton.source.get("lane_centers_m")
    outer = candidate.skeleton.source.get("outer_rows")
    if centers is None and not outer:
        return {}
    return {"placement": {"axis_degrees": candidate.axis_degrees, "outer_rows": bool(outer),
                          **({"lane_centers_m": list(centers)} if centers is not None else {})}}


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
        **_placement(candidate),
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
        "source": candidate.skeleton.family,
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
