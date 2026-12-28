"""Bounded conflict-driven repair of a fixed road network's occupied parking stalls.

Learn actual swept-motion conflicts, select a compatible subset, then recheck
every retained stall's complete journey. No vehicle, pavement, stall geometry,
hard constraint or requested check is relaxed.
"""

from __future__ import annotations

from copy import deepcopy
from collections.abc import Callable
from dataclasses import dataclass, replace
import time
from typing import Any

from openparkcad.layout_locks import (
    generation_locks_from_site, locks_satisfied, lock_site_conflicts, _polygon_mismatch, _stall_group_members,
)
from openparkcad.models import LayoutResult
from openparkcad.parking_selection import select_stalls as _select_stalls
from openparkcad.parking_motion_adapter import parking_motion_for_stall
from openparkcad.road_network_config import RepairConfig
from openparkcad.road_transitions import build_occupancy
from openparkcad.road_traversal_models import layout_traversal_identity, parse_traversal_policy, vehicle_support_reason
from openparkcad.search_budget import RefinementDeadlineExceeded

from openparkcad.swept_path import _swept_envelope_scope

VERSION = "ladder-conflict-repair-4"


@dataclass(frozen=True)
class RepairChecks:
    clock: Callable = time.perf_counter
    policy: Callable = parse_traversal_policy
    motion: Callable = parking_motion_for_stall
    locks: Callable = locks_satisfied
    conflicts: Callable = lock_site_conflicts


@_swept_envelope_scope()
def repair_fixed_network(
    layout: LayoutResult, config: RepairConfig, *, backend: str = "greedy", deadline: float | None = None,
    prune_blocked_stalls: bool = False, checks: RepairChecks = RepairChecks(),
) -> tuple[LayoutResult, dict[str, Any]]:
    from openparkcad.generator import _finalize_candidate, _layout_valid

    started = checks.clock()
    stop_at = min(deadline if deadline is not None else float("inf"), started + config.time_budget_seconds)
    policy = checks.policy(layout.site)
    report: dict[str, Any] = {
        "version": "graph-conflict-repair-1" if layout.generation_mode == "road_graph" else VERSION,
        "requested": config.enabled, "executed": False,
        "status": "not_requested", "accepted": False, "scope": "fixed_skeleton_stall_subset",
        "input_layout_identity": layout_traversal_identity(layout, policy),
        "input_stall_count": layout.stall_count, "min_retained_stalls": config.min_retained_stalls,
        "rounds": [], "learned_conflicts": [], "removed_stalls": [], "road_pruning": [],
        "solver_scope": "learned_pair_conflicts_and_bounded_road_pruning_not_site_global_optimum",
    }
    current = layout
    edges: set[tuple[str, str]] = set()
    road_excluded: set[str] = set()
    blocked: set[str] = set()
    original = {stall.id: stall for stall in layout.stalls}

    def finish(status: str, reason: str | None = None):
        report.update(status=status, reason=reason, accepted=status == "passed",
                      elapsed_seconds=checks.clock() - started,
                      output_stall_count=current.stall_count,
                      output_layout_identity=layout_traversal_identity(current, policy),
                      learned_conflicts=[list(pair) for pair in sorted(edges)])
        kept = {stall.id for stall in current.stalls}
        report["removed_stalls"] = [
            {"stall_id": stall_id, "reason": "blocked_by_static_obstacle" if stall_id in blocked
             else "road_journey_unreachable" if stall_id in road_excluded
             else "occupied_stall_motion_conflict",
             "conflicts_with_retained": sorted(b if a == stall_id else a for a, b in edges
                                               if (a == stall_id and b in kept) or (b == stall_id and a in kept))}
            for stall_id in sorted(original.keys() - kept)
        ]
        return current, report

    if not config.enabled:
        return finish("not_requested")
    report["executed"] = True
    if layout.generation_mode not in {"parallel_ladder", "road_graph"} or not policy.requested:
        return finish("unsupported", "requires_graph_and_requested_road_traversal"
                      if layout.generation_mode == "road_graph" else "requires_parallel_ladder_and_requested_road_traversal")
    support = vehicle_support_reason(layout.site.vehicle)
    if support:
        return finish("unsupported", support)
    if len(original) != layout.stall_count or layout.stall_count < config.min_retained_stalls:
        return finish("failed", "invalid_or_insufficient_stall_catalog")
    locks = generation_locks_from_site(layout.site)
    pinned = {stall.id for stall in layout.stalls for lock in locks
              if lock.kind == "stall_group" for member in _stall_group_members(lock)
              if not _polygon_mismatch(member.geometry, stall.polygon)}
    report["pinned_stall_ids"] = sorted(pinned)
    if not checks.locks(layout, locks)[0] or checks.conflicts(layout, locks):
        return finish("failed", "initial_lock_conflict")

    for round_number in range(config.max_rounds):
        if checks.clock() >= stop_at:
            return finish("incomplete", "repair_time_budget_exhausted")
        occupancy = build_occupancy(current)
        failures = []
        for stall in current.stalls:
            if checks.clock() >= stop_at:
                return finish("incomplete", "repair_time_budget_exhausted")
            motion = checks.motion(current, stall, occupancy, policy, current.site.vehicle)
            if not motion.valid:
                blockers = motion.details.get("blocking_stall_ids") or []
                failures.append({"stall_id": stall.id, "reason": motion.reason,
                                 "blocking_stall_ids": list(blockers),
                                 "hard_obstacle_collision": motion.details.get("hard_obstacle_collision", False)})
        step: dict[str, Any] = {"round": round_number, "stall_count": current.stall_count,
                                "parking_passed": current.stall_count - len(failures), "failures": failures}
        report["rounds"].append(step)
        if not failures:
            finalization_expired = False
            try:
                current = _finalize_candidate(deepcopy(current), deadline=stop_at)
            except RefinementDeadlineExceeded as exc:
                current = getattr(exc, "partial_layout", current)
                finalization_expired = True
            road = current.road_traversal_validation or {}
            exact_geometry = (current.aisles == layout.aisles and all(s == original.get(s.id) for s in current.stalls)
                              and len(current.stalls) == step["stall_count"])
            report["final_validation"] = {
                "geometry_preserved": exact_geometry, "road_status": road.get("status"),
                "stall_coverage": road.get("stall_coverage"), "stall_count": current.stall_count,
                "pose_graph_entry_to_exit_reachable": (road.get("pose_graph") or {}).get("entry_to_exit_reachable"),
                "pose_graph_entry_reachable_parking_start_count": (road.get("pose_graph") or {}).get("entry_reachable_parking_start_count"),
                "pose_graph_exit_reachable_parking_exit_count": (road.get("pose_graph") or {}).get("exit_reachable_parking_exit_count"),
                "pose_graph_stall_count_with_both_road_legs": (road.get("pose_graph") or {}).get("stall_count_with_both_road_legs"),
                "engineering_valid": (current.engineering_validation or {}).get("valid"),
            }
            step["road_validation"] = dict(report["final_validation"])
            if finalization_expired or checks.clock() >= stop_at or road.get("status") == "incomplete":
                return finish("incomplete", "repair_time_budget_exhausted")
            final_valid = exact_geometry and current.stall_count >= config.min_retained_stalls and _layout_valid(current)
            if checks.clock() >= stop_at:
                return finish("incomplete", "repair_time_budget_exhausted")
            if final_valid:
                final_valid = checks.locks(current, locks)[0]
                if checks.clock() >= stop_at:
                    return finish("incomplete", "repair_time_budget_exhausted")
            if final_valid:
                final_valid = not checks.conflicts(current, locks)
                if checks.clock() >= stop_at:
                    return finish("incomplete", "repair_time_budget_exhausted")
            if not final_valid:
                failed_road_ids = _road_prune_candidates(current, road, pinned, config.min_retained_stalls)
                rounds_left = config.max_rounds - round_number - 1
                bulk = ((rounds_left == 1 or layout.generation_mode == "road_graph") and len(failed_road_ids) > 1
                        and road["stall_coverage"] >= config.min_retained_stalls)
                prune_ids = failed_road_ids if bulk else failed_road_ids[:1]
                if exact_geometry and prune_ids and checks.locks(current, locks)[0] and not checks.conflicts(current, locks):
                    road_excluded.update(prune_ids)
                    entries = [
                        {"round": round_number, "stall_id": stall_id,
                         "reason": "pose_graph_stall_road_leg_unreachable",
                         "prior_road_coverage": road["stall_coverage"], "prior_stall_count": current.stall_count,
                         **({"strategy": "unreachable_after_approach_search" if layout.generation_mode == "road_graph"
                             else "bulk_when_rounds_insufficient", "batch_size": len(prune_ids)} if bulk else {})}
                        for stall_id in prune_ids
                    ]
                    step["road_prune"] = entries[0] if len(entries) == 1 else entries
                    report["road_pruning"].extend(entries)
                    current = replace(layout, stalls=[s for s in current.stalls if s.id not in prune_ids])
                    continue
                return finish("failed", "full_layout_validation_failed")
            return finish("passed")

        for failure in failures:
            # Drop only the bay whose own swept path hits fixed geometry.
            # The obstacle stays in occupancy on every subsequent check.
            if (prune_blocked_stalls and failure["reason"] == "swept_path_intersects_obstacle"
                    and failure["hard_obstacle_collision"] and failure["stall_id"] not in pinned):
                blocked.add(failure["stall_id"])
                continue
            if (failure["reason"] != "swept_path_intersects_obstacle" or not failure["blocking_stall_ids"]
                    or failure["hard_obstacle_collision"]):
                return finish("failed", "conflict_not_repairable_by_stall_selection")
            for blocker in failure["blocking_stall_ids"]:
                if blocker not in original or blocker == failure["stall_id"]:
                    return finish("failed", "unresolved_collision_identity")
                edges.add(tuple(sorted((failure["stall_id"], blocker))))
        eligible_ids = original.keys() - road_excluded - blocked
        eligible = sorted(eligible_ids)
        eligible_edges = {pair for pair in edges if pair[0] in eligible_ids and pair[1] in eligible_ids}
        selected, selector = _select_stalls(eligible, eligible_edges, pinned, backend, stop_at)
        step["selector"] = selector
        step["proposed_stall_count"] = len(selected)
        if checks.clock() >= stop_at or selector["status"] == "incomplete":
            return finish("incomplete", "repair_time_budget_exhausted")
        if not selected or len(selected) < config.min_retained_stalls:
            return finish("failed", "retention_floor_or_lock_conflict")
        if selected == {s.id for s in current.stalls}:
            return finish("failed", "no_repair_progress")
        # Always use the original catalog; learned constraints accumulate, but
        # a prior greedy deletion does not permanently exclude a better subset.
        current = replace(layout, stalls=[s for s in layout.stalls if s.id in selected])
    return finish("incomplete", "repair_round_budget_exhausted")


def _road_prune_candidates(layout: LayoutResult, road: dict[str, Any], pinned: set[str], minimum: int) -> tuple[str, ...]:
    """Offer removable failed stalls only when road access is the sole failed gate."""
    if layout.stall_count <= minimum or road.get("status") != "failed" or road.get("stall_count") != layout.stall_count:
        return ()
    coverage = road.get("stall_coverage")
    if not isinstance(coverage, int) or not 0 < coverage < layout.stall_count:
        return ()
    for gate in (layout.graph_validation, layout.maneuver_validation, layout.site_constraint_validation,
                 layout.operational_quality):
        if not isinstance(gate, dict) or gate.get("valid") is not True:
            return ()
    engineering = layout.engineering_validation or {}
    failed_rules = (engineering.get("rules") or {}).get("failed")
    if (not isinstance(failed_rules, list) or any(not isinstance(rule, dict) for rule in failed_rules)
            or {rule.get("id") for rule in failed_rules} != {"road.traversal"}):
        return ()
    journeys = road.get("journeys")
    stall_ids = {stall.id for stall in layout.stalls}
    if not isinstance(journeys, list) or {row.get("stall_id") for row in journeys} != stall_ids:
        return ()
    if len(journeys) != layout.stall_count:
        return ()
    passed = [row for row in journeys if row.get("status") == "passed" and row.get("valid") is True]
    if len(passed) != coverage:
        return ()
    failed = [row for row in journeys if row.get("status") == "failed" and row.get("valid") is False]
    if len(passed) + len(failed) != len(journeys):
        return ()
    candidates = [row["stall_id"] for row in failed
                  if row.get("reason") == "no_supported_route_found"
                  and (row.get("details") or {}).get("prefilter") == "pose_graph_stall_road_leg_unreachable"
                  and row["stall_id"] not in pinned]
    return tuple(sorted(candidates)) if len(candidates) == len(failed) and candidates else ()
