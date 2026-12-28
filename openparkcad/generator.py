from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from itertools import product
import math

from openparkcad.candidate_snapshot import attach_candidate_snapshot
from openparkcad.constraint_geometry_cache import _constraint_geometry_scope
from openparkcad.phase1_extent_reuse import _configure_phase1_extent_candidates, _phase1_extent_scope
from openparkcad.engineering_validation import build_engineering_validation
from openparkcad.maneuver_validation import apply_maneuver_filter
from openparkcad.models import AngleAttempt, LayoutResult, SiteSpec, StallSpec
from openparkcad.operational_quality import operational_quality_report
from openparkcad.layout_candidates import LayoutCandidateContext
from openparkcad.phase1_candidates import (
    FinalizeLayout,
    LayoutScoreTotal,
    LayoutValid,
    Phase1Candidate,
    collect_phase1_candidate_contexts,
    stream_phase1_candidates,
)
from openparkcad.phase1_support import phase1_unsupported_inputs
from openparkcad.scoring import score_layout, score_total
from openparkcad.publication import official_layout_valid
from openparkcad.search_budget import RefinementDeadlineExceeded, check_refinement_deadline
from openparkcad.contact_retarget import apply_contact_retarget
from openparkcad.site_constraints import apply_contact_filter, validate_site_constraints
from openparkcad.road_traversal import apply_road_traversal, road_traversal_satisfied
from openparkcad.traffic_graph import build_traffic_graph, validate_traffic_graph


@_constraint_geometry_scope()
@_phase1_extent_scope(enabled=False)
def collect_layout_candidate_contexts(site: SiteSpec) -> list[LayoutCandidateContext]:
    """Collect complete per-spine contexts, including stall-family variants.

    Does not change the legacy ``generate_layout`` ranking path.
    """
    contexts: list[LayoutCandidateContext] = []
    for main_stall, branch_stall in _iter_candidate_stall_assignments(site):
        assigned = _site_with_stall_assignment(site, main_stall, branch_stall)
        contexts.extend(
            collect_phase1_candidate_contexts(assigned, _finalize_candidate, _layout_valid, score_total)
        )
    return contexts


@_constraint_geometry_scope()
@_phase1_extent_scope(enabled=False)
def generate_layout(site: SiteSpec, locks: list | None = None) -> LayoutResult:
    from openparkcad.layout_locks import generate_with_locks, prepare_site_locks
    from openparkcad.road_network_config import parse_road_network_mapping

    network = parse_road_network_mapping((site.optimization or {}).get("road_network"))
    if network.enabled and "road_graph" in network.families:
        return generate_capacity_layout(site, locks, joint_search=network.graph_feedback)

    prepared, merged = prepare_site_locks(site, locks)
    if merged:
        layout = generate_with_locks(prepared, merged, _unconstrained_generate, _finalize_candidate)
        return attach_candidate_snapshot(_with_engineering_validation(layout))
    return _unconstrained_generate(prepared)


@_constraint_geometry_scope()
def generate_capacity_layout(site: SiteSpec, locks: list | None = None, *, joint_search: bool = False) -> LayoutResult:
    """Maximize verified stall count within the road search budget.

    Never use the unverified legacy preview as a fallback. An empty result
    retains the candidate diagnostics and is rejected by official publication.
    """
    from openparkcad.layout_locks import prepare_site_locks
    from openparkcad.phase1_support import module_angle_allowed
    from openparkcad.road_network_search import apply_road_network_search
    from openparkcad.road_traversal_models import parse_traversal_policy, vehicle_support_reason

    site, _ = prepare_site_locks(site, locks)
    reason = vehicle_support_reason(site.vehicle)
    if reason:
        raise ValueError(f"verified parking requires a supported design vehicle: {reason}")
    if not site.entrances or not any(g.mode != "exit_only" and "enter" in g.allowed_movements
                                    for g in site.entrances):
        raise ValueError("verified parking requires an entry-capable gate")
    if site.stall.family != "perpendicular" or not module_angle_allowed(90, site.stall.allowed_angles):
        raise ValueError("verified parking requires a perpendicular 90-degree stall type")
    if site.aisle_classes:
        selected = next((cls for cls in site.aisle_classes
                         if cls.enabled and cls.directionality == "two_way"
                         and abs(cls.width - site.aisle_width) < 1e-7
                         and (not site.fixed_aisle_class or cls.id == site.fixed_aisle_class)), None)
        if selected is None:
            raise ValueError("verified parking requires a two-way aisle class")
        # All maneuver checks must see the class that actually supplied the
        # two-way road, including its centerline rule.
        site = replace(site, fixed_aisle_class=selected.id)
    traversal = {"time_budget_seconds": 60, **(site.constraints.get("road_traversal") or {}), "enabled": True}
    network = {"max_skeletons": 4,
               "refinement_budget_seconds": 120, **(site.optimization.get("road_network") or {})}
    if "max_parallel_aisles" not in network:
        # A parcel diagonal bounds every cross section in any gate frame.
        # Retain explicit limits, without a fixed road-count ceiling on
        # large sites that never requested a limit.
        xs, ys = zip(*site.boundary)
        diameter = math.hypot(max(xs) - min(xs), max(ys) - min(ys))
        network["max_parallel_aisles"] = max(1, math.ceil(diameter / site.aisle_width))
    network.update(enabled=True, families=["road_graph"], graph_feedback=joint_search,
                   repair={"time_budget_seconds": 60, **network.get("repair", {}), "enabled": True},
                   spacing_search={**network.get("spacing_search", {}), "enabled": True,
                                   "stop_after_improvement": False})
    prepared = replace(
        site, constraints={**site.constraints, "road_traversal": traversal},
        optimization={**site.optimization, "road_network": network, "promote_candidate_layout_preview": True},
    )
    parse_traversal_policy(prepared)
    return apply_road_network_search(prepared, LayoutResult(site=prepared, stalls=[]),
                                     maximize=True, joint_search=joint_search)


def _unconstrained_generate(site: SiteSpec) -> LayoutResult:
    from openparkcad.layout_search import read_layout_search, search_multi_spine

    config = read_layout_search(site)
    if config.mode == "multi_spine":
        layout = search_multi_spine(site, config)
    else:
        layout = generate_layout_legacy(site)
    from openparkcad.road_network_search import apply_road_network_search

    return apply_road_network_search(site, layout)


@_constraint_geometry_scope()
@_phase1_extent_scope(enabled=False)
def generate_layout_legacy(site: SiteSpec, *, context_sink: list | None = None) -> LayoutResult:
    candidates = _candidate_stalls(site)
    if len(candidates) <= 1:
        selected_site = _site_with_stall_assignment(site, candidates[0], candidates[0])
        layout = _generate_layout_for_site(selected_site, context_sink=context_sink)
        selected = _layout_valid(layout)
        # Preserve layout.site mutations (e.g. synthesized passing-bay site_features).
        object.__setattr__(
            layout,
            "site",
            replace(
                layout.site,
                stall=selected_site.stall,
                main_stall=selected_site.main_stall,
                branch_stall=selected_site.branch_stall,
                angle_degrees=selected_site.angle_degrees,
                stall_candidates=candidates,
            ),
        )
        object.__setattr__(layout, "selected_stall_type_id", candidates[0].id if selected else None)
        object.__setattr__(
            layout,
            "selected_stall_assignment",
            _assignment_dict(candidates[0], candidates[0]) if selected else {},
        )
        object.__setattr__(layout, "stall_type_attempts", [_stall_type_attempt(layout, selected=selected)])
        object.__setattr__(layout, "stall_assignment_attempts", [_stall_assignment_attempt(layout, selected=selected)])
        from openparkcad.through_corridor import maybe_through_corridor

        layout = maybe_through_corridor(selected_site, layout, _finalize_candidate, _layout_valid)
        return attach_candidate_snapshot(_with_engineering_validation(layout))

    # Retain compact audit attempts and only the best full geometry. All
    # assignments still run in their original order; ties keep the first.
    best = None
    best_valid = False
    best_score = None
    best_index = 0
    type_attempts = []
    assignment_attempts = []
    assignment_ids = []
    for index, (main_stall, branch_stall) in enumerate(_iter_candidate_stall_assignments(site)):
        layout = _generate_layout_for_site(
            _site_with_stall_assignment(site, main_stall, branch_stall),
            context_sink=context_sink,
        )
        valid = _layout_valid(layout)
        total = score_total(layout)
        if best is None or (valid and not best_valid) or (valid == best_valid and total > best_score):
            best, best_valid, best_score, best_index = layout, valid, total, index
        assigned_main = layout.site.main_stall or layout.site.stall
        assigned_branch = layout.site.branch_stall or layout.site.stall
        assignment_ids.append((assigned_main.id, assigned_branch.id))
        type_attempts.append(_stall_type_attempt(layout, selected=False)
                             if assigned_main.id == assigned_branch.id else None)
        assignment_attempts.append(_stall_assignment_attempt(layout, selected=False))
    assert best is not None
    selected_layout = best
    from openparkcad.through_corridor import maybe_through_corridor

    best = maybe_through_corridor(best.site, best, _finalize_candidate, _layout_valid)
    best_is_valid = _layout_valid(best)
    selected_main = best.site.main_stall or best.site.stall
    selected_branch = best.site.branch_stall or selected_main
    object.__setattr__(
        best,
        "site",
        replace(
            best.site,
            stall=selected_main,
            main_stall=selected_main,
            branch_stall=selected_branch,
            angle_degrees=selected_main.allowed_angles[0],
            stall_candidates=candidates,
        ),
    )
    object.__setattr__(
        best,
        "selected_stall_type_id",
        selected_main.id if best_is_valid and selected_main.id == selected_branch.id else None,
    )
    object.__setattr__(
        best,
        "selected_stall_assignment",
        _assignment_dict(selected_main, selected_branch) if best_is_valid else {},
    )
    # The original selected object receives normalized site metadata before
    # attempts are reported. A replacement corridor leaves the original
    # assignment attempts untouched, as in the eager implementation.
    if best is selected_layout:
        assignment_attempts[best_index] = _stall_assignment_attempt(best, selected=False)
        assignment_ids[best_index] = (selected_main.id, selected_branch.id)
        type_attempts[best_index] = _stall_type_attempt(best, selected=False) \
            if selected_main.id == selected_branch.id else None
    for index, attempt in enumerate(assignment_attempts):
        selected = best_is_valid and assignment_ids[index] == (selected_main.id, selected_branch.id)
        attempt["selected"] = selected
        if type_attempts[index] is not None:
            type_attempts[index]["selected"] = selected
    object.__setattr__(
        best,
        "stall_type_attempts",
        [attempt for attempt in type_attempts if attempt is not None],
    )
    object.__setattr__(
        best,
        "stall_assignment_attempts",
        assignment_attempts,
    )
    object.__setattr__(best, "unsupported_phase1_inputs", phase1_unsupported_inputs(best.site))
    return attach_candidate_snapshot(_with_engineering_validation(best))


def iter_phase1_candidates(
    site: SiteSpec,
    finalize_layout: FinalizeLayout,
    layout_valid: LayoutValid,
    score_total: LayoutScoreTotal,
    context_sink: list | None = None,
) -> Iterator[Phase1Candidate]:
    """Stream production candidates through the established injection point.

    The phase1_candidates module retains its eager list API. This generator
    facade remains independently replaceable by callers and test doubles.
    """
    return stream_phase1_candidates(site, finalize_layout, layout_valid, score_total, context_sink)


def _generate_layout_for_site(site: SiteSpec, *, context_sink: list | None = None) -> LayoutResult:
    """Generate the current Phase 1 layout.

    Phase 1 deliberately supports one conservative pattern:

    entrance -> straight wide two-way main aisle -> end turnaround -> stalls on both sides
    """
    attempts: list[AngleAttempt] = []
    best: LayoutResult | None = None
    best_structural_rejection: LayoutResult | None = None
    best_vehicle_rejection: LayoutResult | None = None
    best_operational_rejection: LayoutResult | None = None
    unsupported = phase1_unsupported_inputs(site)

    for candidate in iter_phase1_candidates(
        site, _finalize_candidate, _layout_valid, score_total, context_sink=context_sink
    ):
        layout = candidate.layout
        attempts.append(
            AngleAttempt(
                angle_degrees=candidate.heading_degrees,
                stall_count=layout.stall_count,
                entrance_id=candidate.entrance_id,
                heading_delta_degrees=candidate.heading_delta_degrees,
                entrance_offset=candidate.entrance_offset,
                branch_side=layout.selected_branch_side,
                branch_start_u=layout.selected_branch_start_u,
                branch_length=layout.selected_branch_length,
                branch_candidates=candidate.branch_candidates,
                graph_valid=_graph_valid(layout),
                graph_errors=list(layout.graph_validation.get("errors", [])),
            )
        )
        if (
            _graph_valid(layout)
            and _maneuver_valid(layout)
            and _site_constraints_valid(layout)
            and _operational_valid(layout)
            and not _has_minimum_layout_content(layout)
            and (
                best_structural_rejection is None
                or score_total(layout) > score_total(best_structural_rejection)
            )
        ):
            best_structural_rejection = layout
        if (
            _vehicle_validation_failed(layout)
            and (
                best_vehicle_rejection is None
                or score_total(layout) > score_total(best_vehicle_rejection)
            )
        ):
            best_vehicle_rejection = layout
        if (
            _graph_valid(layout)
            and _maneuver_valid(layout)
            and _site_constraints_valid(layout)
            and not _operational_valid(layout)
            and (
                best_operational_rejection is None
                or score_total(layout) > score_total(best_operational_rejection)
            )
        ):
            best_operational_rejection = layout
        if _layout_valid(layout) and (best is None or score_total(layout) > score_total(best)):
            best = layout

    if best is None:
        empty = _with_site_constraint_validation(
            _with_graph_validation(
                apply_maneuver_filter(
                    LayoutResult(
                        site=site,
                        stalls=[],
                        generation_mode="phase1_main_aisle",
                        attempts=attempts,
                        unsupported_phase1_inputs=unsupported,
                    )
                )
            )
        )
        if best_vehicle_rejection is not None:
            report = dict(best_vehicle_rejection.maneuver_validation)
            report["result_scope"] = "best_vehicle_rejected_candidate"
            object.__setattr__(empty, "maneuver_validation", report)
        elif best_structural_rejection is not None:
            object.__setattr__(empty, "maneuver_validation", dict(best_structural_rejection.maneuver_validation))
        if best_operational_rejection is None:
            empty = _with_operational_quality(empty)
        else:
            report = dict(best_operational_rejection.operational_quality)
            report["result_scope"] = "best_rejected_candidate"
            report["rejected_candidate_stall_count"] = best_operational_rejection.stall_count
            object.__setattr__(empty, "operational_quality", report)
        return _with_score(_with_engineering_validation(apply_road_traversal(empty)))

    result = LayoutResult(
        # Prefer the candidate site so synthesized site_features (e.g. passing bays)
        # survive promotion into the official layout.
        site=best.site,
        stalls=best.stalls,
        aisles=best.aisles,
        selected_angle_degrees=best.selected_angle_degrees,
        attempts=attempts,
        generation_mode=best.generation_mode or "phase1_main_aisle",
        main_entrance_id=best.main_entrance_id,
        selected_heading_degrees=best.selected_heading_degrees,
        selected_heading_delta_degrees=best.selected_heading_delta_degrees,
        selected_entrance_offset=best.selected_entrance_offset,
        selected_branch_side=best.selected_branch_side,
        selected_branch_start_u=best.selected_branch_start_u,
        selected_branch_length=best.selected_branch_length,
        selected_branches=list(best.selected_branches),
        selected_connectors=list(best.selected_connectors),
        selected_stall_type_id=best.site.stall.id,
        graph_validation=best.graph_validation,
        maneuver_validation=best.maneuver_validation,
        site_constraint_validation=best.site_constraint_validation,
        operational_quality=best.operational_quality,
        road_traversal_validation=best.road_traversal_validation,
        unsupported_phase1_inputs=unsupported,
    )
    return _with_score(_with_engineering_validation(apply_road_traversal(result)))


def _candidate_stalls(site: SiteSpec) -> tuple[StallSpec, ...]:
    return site.stall_candidates or (site.stall,)


def _candidate_stall_assignments(site: SiteSpec) -> tuple[tuple[StallSpec, StallSpec], ...]:
    """Compatibility helper; generation consumes the lazy iterator directly."""
    return tuple(_iter_candidate_stall_assignments(site))


def _iter_candidate_stall_assignments(site: SiteSpec) -> Iterator[tuple[StallSpec, StallSpec]]:
    candidates = _candidate_stalls(site)
    _configure_phase1_extent_candidates(candidates)
    return product(candidates, candidates)


def _site_with_stall_assignment(site: SiteSpec, main_stall: StallSpec, branch_stall: StallSpec) -> SiteSpec:
    return replace(
        site,
        stall=main_stall,
        main_stall=main_stall,
        branch_stall=branch_stall,
        angle_degrees=main_stall.allowed_angles[0],
        stall_candidates=site.stall_candidates,
    )


def _assignment_dict(main_stall: StallSpec, branch_stall: StallSpec) -> dict[str, str]:
    return {
        "main": main_stall.id,
        "branch": branch_stall.id,
        "connector": branch_stall.id,
    }


def _stall_type_attempt(layout: LayoutResult, selected: bool) -> dict[str, object]:
    return {
        "id": layout.site.stall.id,
        "family": layout.site.stall.family,
        "allowed_angles": list(layout.site.stall.allowed_angles),
        "stall_count": layout.stall_count,
        "score_total": score_total(layout),
        "graph_valid": _graph_valid(layout),
        "graph_errors": list(layout.graph_validation.get("errors", [])),
        "maneuver_valid": bool(layout.maneuver_validation.get("valid", False)),
        "maneuver_invalid_count": len(layout.maneuver_validation.get("invalid_stalls", [])),
        "site_constraints_valid": _site_constraints_valid(layout),
        "site_constraint_error_count": len(layout.site_constraint_validation.get("errors", [])),
        "operational_valid": _operational_valid(layout),
        "operational_blockers": list(layout.operational_quality.get("promotion_blockers", [])),
        "layout_valid": _layout_valid(layout),
        "unsupported_phase1_inputs": list(layout.unsupported_phase1_inputs),
        "selected": selected,
    }


def _stall_assignment_attempt(layout: LayoutResult, selected: bool) -> dict[str, object]:
    main_stall = layout.site.main_stall or layout.site.stall
    branch_stall = layout.site.branch_stall or main_stall
    return {
        "main_stall_type_id": main_stall.id,
        "branch_stall_type_id": branch_stall.id,
        "connector_stall_type_id": branch_stall.id,
        "stall_type_counts": _stall_type_counts(layout),
        "stall_count": layout.stall_count,
        "score_total": score_total(layout),
        "graph_valid": _graph_valid(layout),
        "graph_errors": list(layout.graph_validation.get("errors", [])),
        "maneuver_valid": bool(layout.maneuver_validation.get("valid", False)),
        "maneuver_invalid_count": len(layout.maneuver_validation.get("invalid_stalls", [])),
        "site_constraints_valid": _site_constraints_valid(layout),
        "site_constraint_error_count": len(layout.site_constraint_validation.get("errors", [])),
        "operational_valid": _operational_valid(layout),
        "operational_blockers": list(layout.operational_quality.get("promotion_blockers", [])),
        "layout_valid": _layout_valid(layout),
        "unsupported_phase1_inputs": list(layout.unsupported_phase1_inputs),
        "selected": selected,
    }


def _stall_type_counts(layout: LayoutResult) -> dict[str, int]:
    counts: dict[str, int] = {}
    for stall in layout.stalls:
        stall_type_id = stall.stall_type_id or layout.site.stall.id
        counts[stall_type_id] = counts.get(stall_type_id, 0) + 1
    return counts


def _with_score(layout: LayoutResult) -> LayoutResult:
    object.__setattr__(layout, "score", score_layout(layout))
    return layout


def _with_graph_validation(layout: LayoutResult) -> LayoutResult:
    object.__setattr__(layout, "graph_validation", validate_traffic_graph(build_traffic_graph(layout), layout))
    return layout


def _with_operational_quality(layout: LayoutResult) -> LayoutResult:
    object.__setattr__(layout, "operational_quality", operational_quality_report(layout))
    return layout


def _with_site_constraint_validation(layout: LayoutResult) -> LayoutResult:
    object.__setattr__(layout, "site_constraint_validation", validate_site_constraints(layout))
    return layout


def _with_engineering_validation(layout: LayoutResult) -> LayoutResult:
    object.__setattr__(layout, "engineering_validation", build_engineering_validation(layout))
    return layout


def _finalize_candidate(layout: LayoutResult, *, deadline: float | None = None) -> LayoutResult:
    # A refinement must not inherit completed checks from an earlier geometry
    # when its own validation stops midway. Legacy callers retain their object.
    current = layout if deadline is None else replace(
        layout, maneuver_validation={}, graph_validation={}, site_constraint_validation={},
        operational_quality={}, road_traversal_validation={}, engineering_validation={}, score={},
    )

    def stage(function, **kwargs):
        nonlocal current
        check_refinement_deadline(deadline)
        current = function(current, **kwargs)
        check_refinement_deadline(deadline)

    try:
        stage(apply_maneuver_filter)
        before = [(stall.id, stall.stall_type_id, tuple(stall.polygon)) for stall in current.stalls]
        stage(apply_contact_retarget)
        after = [(stall.id, stall.stall_type_id, tuple(stall.polygon)) for stall in current.stalls]
        if after != before:
            stage(apply_maneuver_filter)
        stage(apply_contact_filter)
        stage(_with_graph_validation)
        stage(_with_site_constraint_validation)
        stage(_with_operational_quality)
        stage(apply_road_traversal, outer_deadline=deadline)
        stage(_with_engineering_validation)
        stage(_with_score)
        return current
    except RefinementDeadlineExceeded as exc:
        exc.partial_layout = current
        raise


def _graph_valid(layout: LayoutResult) -> bool:
    return bool(layout.graph_validation.get("valid", False))


def _layout_valid(layout: LayoutResult) -> bool:
    return official_layout_valid(layout)


def _has_minimum_layout_content(layout: LayoutResult) -> bool:
    return layout.stall_count > 0 and bool(layout.aisles)


def _maneuver_valid(layout: LayoutResult) -> bool:
    return bool(layout.maneuver_validation.get("valid", False))


def _vehicle_validation_failed(layout: LayoutResult) -> bool:
    vehicle_validation = layout.maneuver_validation.get("vehicle_validation")
    return (
        isinstance(vehicle_validation, dict)
        and vehicle_validation.get("valid") is False
        and vehicle_validation.get("result_scope") == "all_generated_stalls_rejected"
    )


def _site_constraints_valid(layout: LayoutResult) -> bool:
    return bool(layout.site_constraint_validation.get("valid", False))


def _engineering_valid(layout: LayoutResult) -> bool:
    return bool(layout.engineering_validation.get("valid", False))


def _operational_valid(layout: LayoutResult) -> bool:
    return bool(layout.operational_quality.get("valid", False))


def _road_traversal_valid(layout: LayoutResult) -> bool:
    return road_traversal_satisfied(layout)
