from __future__ import annotations

from dataclasses import replace

from shapely.geometry import Polygon as ShapelyPolygon
from shapely.ops import unary_union
from shapely.strtree import STRtree as STRtree

from openparkcad.candidate_catalog import (
    PROMOTION_VERSION,
    SNAPSHOT_VERSION,
    SPINE_AISLE_ROLES,
    STALL_MODULE_KIND as STALL_MODULE_KIND,
    STALL_MODULE_ROLE as STALL_MODULE_ROLE,
    catalog_class,
    stall_module_segment_stalls as stall_module_segment_stalls,
)
from openparkcad.candidate_layout_preview import build_candidate_layout_preview, candidate_layout_preview_layout
from openparkcad.candidate_network_preview import build_candidate_network_preview
from openparkcad.candidate_selector import select_candidate_objects
from openparkcad.engineering_validation import build_engineering_validation
from openparkcad.layout_geometry import (
    available_area,
    normalized_local_box_to_world as normalized_local_box_to_world,
    polygon_points as polygon_points,
)
from openparkcad.phase1_candidates import (
    ConnectorGeometry as ConnectorGeometry,
    _offset_entrance,
    _world_to_local as _world_to_local,
    place_branch_family_stalls,
    place_connector_family_stalls,
    place_main_family_stalls,
)
from openparkcad.phase1_support import supports_phase1_stall
from openparkcad.maneuver_validation import validate_maneuvers
from openparkcad.models import CandidateObject, LayoutResult, ParkingAisle as ParkingAisle, ParkingStall, Polygon as Polygon
from openparkcad.operational_quality import operational_quality_report
from openparkcad.scoring import score_layout
from openparkcad.publication import official_layout_valid
from openparkcad.site_constraints import validate_site_constraints
from openparkcad.traffic_graph import build_traffic_graph, validate_traffic_graph


from openparkcad.candidate_construction import (
    _aisle_candidate as _aisle_candidate,
    _aisle_local_span as _aisle_local_span,
    _angle_allowed as _angle_allowed,
    _append_stall_modules as _append_stall_modules,
    _area as _area,
    _attempt_candidate as _attempt_candidate,
    _best_shadow_branches_by_source as _best_shadow_branches_by_source,
    _branch_and_connector_attempt_candidates as _branch_and_connector_attempt_candidates,
    _branch_attempt_selected as _branch_attempt_selected,
    _branch_candidate_score as _branch_candidate_score,
    _branch_length as _branch_length,
    _branch_metadata_complete as _branch_metadata_complete,
    _close as _close,
    _connector_attempt_selected as _connector_attempt_selected,
    _connector_geometry_from_metadata as _connector_geometry_from_metadata,
    _connector_inset_depths as _connector_inset_depths,
    _connector_outer_stall_depth as _connector_outer_stall_depth,
    _deduplicate as _deduplicate,
    _diagnostic_geometry as _diagnostic_geometry,
    _existing_connector_keys as _existing_connector_keys,
    _flatten_attempt_diagnostics as _flatten_attempt_diagnostics,
    _generated_stall_sort_key as _generated_stall_sort_key,
    _iter_stall_segments as _iter_stall_segments,
    _main_attempt_candidates as _main_attempt_candidates,
    _max_connector_inset_depth as _max_connector_inset_depth,
    _normalized_inset_depths as _normalized_inset_depths,
    _official_stall_dict as _official_stall_dict,
    _same_main_attempt as _same_main_attempt,
    _selected_aisle_candidates as _selected_aisle_candidates,
    _selected_stall_candidates as _selected_stall_candidates,
    _side as _side,
    _stall_candidate as _stall_candidate,
    _stall_family_for_type as _stall_family_for_type,
    _stall_module as _stall_module,
    _start_u as _start_u,
    _synthetic_connector_geometry as _synthetic_connector_geometry,
    _synthetic_connector_pairs as _synthetic_connector_pairs,
    _union_polygons as _union_polygons,
)

from openparkcad.candidate_conflicts import (
    _allowed_overlap as _allowed_overlap,
    _conflict_matrix as _conflict_matrix,
    _connected_source_ids as _connected_source_ids,
    _geometry_conflict as _geometry_conflict,
    _is_aisle_like as _is_aisle_like,
    _module_parent_overlap as _module_parent_overlap,
    _source_id as _source_id,
    _with_conflicts as _with_conflicts,
)


def attach_candidate_snapshot(layout: LayoutResult) -> LayoutResult:
    objects = build_candidate_objects(layout)
    selection = select_candidate_objects(objects, layout.site)
    enriched = replace(layout, candidate_objects=objects, candidate_selection=selection)
    enriched = replace(enriched, candidate_network_preview=build_candidate_network_preview(enriched))
    enriched = replace(enriched, candidate_layout_preview=build_candidate_layout_preview(enriched))
    return _maybe_promote_candidate_layout(enriched)


def build_candidate_objects(layout: LayoutResult) -> list[CandidateObject]:
    objects: list[CandidateObject] = []
    objects.extend(_main_attempt_candidates(layout))
    attempt_candidates = _branch_and_connector_attempt_candidates(layout)
    objects.extend(attempt_candidates)
    objects.extend(_synthetic_connector_candidates(layout, attempt_candidates))
    objects.extend(_selected_aisle_candidates(layout))
    objects.extend(_stall_module_candidates(layout, objects))
    objects.extend(_selected_stall_candidates(layout))
    return _with_conflicts(_deduplicate(objects))


def candidate_snapshot_report(layout: LayoutResult) -> dict[str, object]:
    objects = layout.candidate_objects or build_candidate_objects(layout)
    conflict_matrix = _conflict_matrix(objects)
    selection = layout.candidate_selection if isinstance(layout.candidate_selection, dict) else {}
    if selection:
        reported_selection = dict(selection)
    else:
        reported_selection = {
            "status": "not_recorded",
            "reason": "selection_not_attached_to_layout",
            "selected_ids": [],
            "selected_count": 0,
            "selected_branch_count": 0,
        }
    return {
        "version": SNAPSHOT_VERSION,
        "object_count": len(objects),
        "status_counts": _status_counts(objects),
        "catalog_counts": _catalog_counts(objects),
        "conflict_count": len(conflict_matrix),
        "conflict_matrix": conflict_matrix,
        "selection": reported_selection,
        "objects": [_candidate_report(item) for item in objects],
    }


def attach_official_selection_evidence(source: LayoutResult, official: LayoutResult) -> LayoutResult:
    """Keep the selector decision that produced ``official``; do not re-solve."""
    selection = dict(source.candidate_selection) if isinstance(source.candidate_selection, dict) else {}
    return replace(
        official,
        candidate_objects=list(source.candidate_objects),
        candidate_selection=selection,
        selected_branches=_catalog_selected_branches(source, official),
        selected_connectors=_catalog_selected_connectors(source, official),
        candidate_network_preview=dict(source.candidate_network_preview or {}),
        candidate_layout_preview=dict(source.candidate_layout_preview or {}),
    )


def finalize_official_selection_evidence(layout: LayoutResult) -> LayoutResult:
    """Publish stored selector evidence after a rebuilt candidate wins search."""
    if layout.generation_mode != "candidate_layout_promoted":
        return layout
    promoted = replace(
        layout,
        candidate_network_preview=_promoted_network_preview(layout, layout),
        candidate_layout_preview=_promoted_layout_preview(layout, layout),
    )
    return replace(promoted, candidate_layout_promotion=_promotion_report(promoted, "promoted", selection_source=layout))


def _maybe_promote_candidate_layout(layout: LayoutResult) -> LayoutResult:
    if not layout.site.optimization.get("promote_candidate_layout_preview", False):
        return replace(layout, candidate_layout_promotion=_promotion_report(layout, "not_requested"))

    comparison = layout.candidate_layout_preview.get("comparison", {})
    if not isinstance(comparison, dict) or not comparison.get("promotion_eligible"):
        return replace(layout, candidate_layout_promotion=_promotion_report(layout, "rejected"))

    preview_layout = candidate_layout_preview_layout(layout)
    official_geom = rebuild_official_layout_from_selection(layout, preview_layout)
    promoted = replace(
        layout,
        aisles=official_geom.aisles,
        stalls=official_geom.stalls,
        generation_mode="candidate_layout_promoted",
    )
    promoted = _with_recomputed_validation(promoted)
    if not _promoted_official_valid(promoted):
        rejected = replace(layout, candidate_layout_promotion=_promotion_report(layout, "rejected", extra_blockers=["official_rebuild_revalidation_failed"]))
        return rejected

    # Candidate selection describes the pre-promotion decision, while selected
    # aisle/stall objects must describe the official post-promotion layout.
    official_objects = build_candidate_objects(promoted)
    official_selection = select_candidate_objects(official_objects, promoted.site)
    promoted = replace(
        promoted,
        candidate_objects=official_objects,
        candidate_selection=official_selection,
        selected_branches=_catalog_selected_branches(layout, promoted),
        selected_connectors=_catalog_selected_connectors(layout, promoted),
        candidate_network_preview=_promoted_network_preview(layout, promoted),
        candidate_layout_preview=_promoted_layout_preview(layout, promoted),
    )
    return replace(promoted, candidate_layout_promotion=_promotion_report(promoted, "promoted", selection_source=layout))


def rebuild_official_layout_from_selection(source: LayoutResult, preview: LayoutResult) -> LayoutResult:
    """Rewrite preview aisles onto catalog source ids and official stall numbers."""
    id_map = _preview_to_official_id_map(source)
    aisles = [
        replace(
            aisle,
            id=id_map.get(aisle.id, aisle.id),
            parent_aisle_id=_remap_id(aisle.parent_aisle_id, id_map),
            connected_aisle_ids=tuple(_remap_id(item, id_map) or item for item in aisle.connected_aisle_ids),
            connected_to_entrance_id=aisle.connected_to_entrance_id,
        )
        for aisle in preview.aisles
    ]
    stalls = [
        replace(
            stall,
            served_by_aisle_id=_remap_id(stall.served_by_aisle_id, id_map),
        )
        for stall in preview.stalls
    ]
    return replace(preview, aisles=aisles, stalls=_official_stalls(stalls), generation_mode="candidate_layout_promoted")


def _preview_to_official_id_map(layout: LayoutResult) -> dict[str, str]:
    used: set[str] = set()
    mapping: dict[str, str] = {}
    for item in _preview_aisles(layout):
        preview_id = str(item.get("id") or "")
        source_id = str(item.get("source_id") or "")
        if not preview_id:
            continue
        official_id = _unique_official_id(source_id or preview_id, used)
        used.add(official_id)
        mapping[preview_id] = official_id
    return mapping


def _unique_official_id(preferred: str, used: set[str]) -> str:
    if preferred not in used:
        return preferred
    index = 2
    while f"{preferred}-{index}" in used:
        index += 1
    return f"{preferred}-{index}"


def _remap_id(raw: str | None, id_map: dict[str, str]) -> str | None:
    if raw is None:
        return None
    return id_map.get(raw, raw)


def _promoted_official_valid(layout: LayoutResult) -> bool:
    return official_layout_valid(layout)


def _with_recomputed_validation(layout: LayoutResult) -> LayoutResult:
    from openparkcad.road_traversal import apply_road_traversal

    maneuver = validate_maneuvers(layout)
    preview_validation = layout.candidate_layout_preview.get("validation", {})
    if isinstance(preview_validation, dict):
        preview_maneuver = preview_validation.get("maneuver_validation", {})
        if isinstance(preview_maneuver, dict):
            for key in ("filtered_stall_ids", "filtered_stall_count", "pre_filter_invalid_stalls"):
                if key in preview_maneuver:
                    maneuver[key] = preview_maneuver[key]
    graph = validate_traffic_graph(build_traffic_graph(layout), layout)
    site_constraints = validate_site_constraints(layout)
    operational = operational_quality_report(layout)
    validated = replace(
        layout,
        maneuver_validation=maneuver,
        graph_validation=graph,
        site_constraint_validation=site_constraints,
        operational_quality=operational,
    )
    validated = apply_road_traversal(validated, result_layout_id=_layout_identity_label(validated))
    validated = replace(validated, engineering_validation=build_engineering_validation(validated))
    return replace(validated, score=score_layout(validated))


def _layout_identity_label(layout: LayoutResult) -> str:
    return ",".join([aisle.id for aisle in layout.aisles] + [stall.id for stall in layout.stalls])


def _official_stalls(stalls: list[ParkingStall]) -> list[ParkingStall]:
    return [replace(stall, id=f"P-{index:03d}") for index, stall in enumerate(stalls, start=1)]


def _promoted_network_preview(source: LayoutResult, official: LayoutResult) -> dict[str, object]:
    preview = dict(source.candidate_network_preview)
    preview["status"] = "promoted_to_official"
    preview["official_output_replaced"] = True
    preview["official_aisle_ids"] = [aisle.id for aisle in official.aisles]
    preview["notes"] = [
        "This candidate network was validated and promoted to the official layout.",
        "candidate_id and source_id retain the pre-promotion decision provenance.",
    ]
    return preview


def _promoted_layout_preview(source: LayoutResult, official: LayoutResult) -> dict[str, object]:
    preview = dict(source.candidate_layout_preview)
    preview["status"] = "promoted_to_official"
    preview["official_output_replaced"] = True
    preview["official_aisle_ids"] = [aisle.id for aisle in official.aisles]
    preview["official_stall_ids"] = [stall.id for stall in official.stalls]
    preview["score"] = dict(official.score)
    comparison = dict(preview.get("comparison", {})) if isinstance(preview.get("comparison"), dict) else {}
    comparison["status"] = "promoted_to_official"
    comparison["candidate_preview"] = {
        "stall_count": official.stall_count,
        "aisle_count": len(official.aisles),
        "score_total": float(official.score.get("total", 0.0)),
        "validation_valid": True,
    }
    preview["comparison"] = comparison
    validation = dict(preview.get("validation", {})) if isinstance(preview.get("validation"), dict) else {}
    validation.update(
        {
            "status": "official",
            "valid": official_layout_valid(official),
            "traffic_graph": official.graph_validation,
            "maneuver_validation": official.maneuver_validation,
            "site_constraint_validation": official.site_constraint_validation,
            "engineering_validation": official.engineering_validation,
            "operational_quality": official.operational_quality,
        }
    )
    preview["validation"] = validation
    preview["notes"] = [
        "This candidate layout was validated and promoted to the official DXF, SVG, and report output.",
        "source_id values retain the pre-promotion candidate provenance.",
    ]
    return preview


def _preview_aisles(layout: LayoutResult) -> list[dict[str, object]]:
    raw = layout.candidate_network_preview.get("aisles", [])
    if not isinstance(raw, list):
        return []
    return [item for item in raw if isinstance(item, dict) and item.get("id")]


def _catalog_selected_branches(pre_layout: LayoutResult, promoted: LayoutResult) -> list[dict[str, object]]:
    official_ids = {aisle.id for aisle in promoted.aisles}
    selected: list[dict[str, object]] = []
    for candidate in _selected_variable_candidates(pre_layout, role="branch"):
        source_id = str(candidate.metadata.get("source_id") or "")
        official_id = source_id if source_id in official_ids else None
        if official_id is None:
            continue
        selected.append(
            {
                "id": official_id,
                "source_id": source_id,
                "side": candidate.metadata.get("side"),
                "start_u": candidate.metadata.get("start_u"),
                "length": candidate.metadata.get("length"),
                "parent_aisle_id": candidate.metadata.get("parent_aisle_id"),
            }
        )
    return selected


def _catalog_selected_connectors(pre_layout: LayoutResult, promoted: LayoutResult) -> list[dict[str, object]]:
    official_ids = {aisle.id for aisle in promoted.aisles}
    selected: list[dict[str, object]] = []
    for candidate in _selected_variable_candidates(pre_layout, role="connector"):
        source_id = str(candidate.metadata.get("source_id") or "")
        if source_id not in official_ids:
            continue
        source_connects = [str(item) for item in candidate.metadata.get("connects", [])] if isinstance(candidate.metadata.get("connects"), list | tuple) else []
        official_connects = [item for item in source_connects if item in official_ids]
        selected.append(
            {
                "id": source_id,
                "source_id": source_id,
                "source_connects": source_connects,
                "connects": official_connects,
            }
        )
    return selected


def _selected_variable_candidates(layout: LayoutResult, *, role: str) -> list[CandidateObject]:
    selected_ids = {str(item) for item in layout.candidate_selection.get("selected_ids", [])}
    return [
        item
        for item in layout.candidate_objects
        if item.id in selected_ids and item.role == role
    ]


def _promotion_report(
    layout: LayoutResult,
    status: str,
    extra_blockers: list[str] | None = None,
    *,
    selection_source: LayoutResult | None = None,
) -> dict[str, object]:
    comparison = layout.candidate_layout_preview.get("comparison", {})
    if not isinstance(comparison, dict):
        comparison = {}
    blockers = comparison.get("promotion_blockers", [])
    if not isinstance(blockers, list):
        blockers = []
    blocker_list = [str(item) for item in blockers]
    if extra_blockers:
        blocker_list.extend(extra_blockers)
    decision = selection_source if selection_source is not None else layout
    selection = decision.candidate_selection if isinstance(decision.candidate_selection, dict) else {}
    report: dict[str, object] = {
        "version": PROMOTION_VERSION,
        "requested": bool(layout.site.optimization.get("promote_candidate_layout_preview", False)),
        "status": status,
        "source_preview_version": layout.candidate_layout_preview.get("version"),
        "promotion_eligible": bool(comparison.get("promotion_eligible", False)) and not extra_blockers,
        "reason": extra_blockers[0] if extra_blockers else _promotion_reason(status, comparison),
        "blockers": blocker_list,
        "official_output_replaced": status == "promoted",
        "official_id_scheme": "catalog_source_id" if status == "promoted" else None,
        "pre_promotion_backend": selection.get("backend"),
        "pre_promotion_requested_backend": selection.get("requested_backend"),
        "pre_promotion_selected_ids": list(selection.get("selected_ids", [])),
    }
    if status == "promoted":
        id_map = _preview_to_official_id_map(layout)
        preview_stalls = candidate_layout_preview_layout(layout).stalls
        report.update(
            {
                "official_aisle_ids": [aisle.id for aisle in layout.aisles],
                "official_stall_ids": [stall.id for stall in layout.stalls],
                "candidate_to_official_aisle_ids": {
                    str(item.get("candidate_id")): id_map.get(str(item.get("id")), str(item.get("source_id") or item.get("id")))
                    for item in _preview_aisles(layout)
                    if item.get("candidate_id") is not None
                },
                "preview_to_official_aisle_ids": id_map,
                "preview_to_official_stall_ids": {
                    preview.id: official.id
                    for preview, official in zip(preview_stalls, layout.stalls, strict=True)
                },
                "pre_promotion_solver_provenance": dict(selection.get("solver_provenance") or {}),
            }
        )
    return report


def _promotion_reason(status: str, comparison: dict[str, object]) -> str:
    if status == "not_requested":
        return "promote_candidate_layout_preview_not_enabled"
    if status == "promoted":
        return "candidate_layout_preview_promoted_to_official_output"
    reason = comparison.get("reason")
    return str(reason) if reason else "candidate_layout_preview_not_promotion_eligible"


def _synthetic_connector_candidates(layout: LayoutResult, candidates: list[CandidateObject]) -> list[CandidateObject]:
    if not layout.site.optimization.get("enable_connectors", True):
        return []
    entrance = next((item for item in layout.site.entrances if item.id == layout.main_entrance_id), None)
    if entrance is None:
        return []
    heading = layout.selected_heading_degrees
    if heading is None:
        return []
    branches = _best_shadow_branches_by_source(candidates)
    existing_keys = _existing_connector_keys(candidates)
    synthetic: list[CandidateObject] = []
    usable = None
    for left, right in _synthetic_connector_pairs(branches):
        connects = tuple(sorted((_source_id(left), _source_id(right))))
        if connects in existing_keys:
            continue
        for inset_depth in _connector_inset_depths(layout.site, left, right):
            connector_result = _synthetic_connector_geometry(layout, entrance, heading, left, right, inset_depth)
            if connector_result is None:
                continue
            connector, actual_inset_depth = connector_result
            status = "rejected"
            if usable is None:
                usable = available_area(layout.site)
            if not usable.covers(ShapelyPolygon(connector)):
                status = "invalid"
            sequence = len(synthetic) + 1
            synthetic.append(
                CandidateObject(
                    id=f"C-SHADOW-CONNECTOR-{sequence:03d}",
                    kind="aisle_skeleton",
                    role="connector",
                    status=status,
                    geometry=connector,
                    parent_ids=(connects[0], connects[1]),
                    score_features={
                        "added_stalls": 0.0,
                        "removed_stalls": 0.0,
                        "length": abs(_start_u(left) - _start_u(right)),
                        "connector_inset_depth": actual_inset_depth,
                    },
                    metadata={
                        "source_id": f"A-SHADOW-CONNECTOR-{sequence:03d}",
                        "reason": "shadow_connector_synthesized" if status != "invalid" else "shadow_connector_outside_usable_area",
                        "selection_class": catalog_class(kind="aisle_skeleton", role="connector"),
                        "connects": list(connects),
                        "side": _side(left),
                        "start_u_min": min(_start_u(left), _start_u(right)),
                        "start_u_max": max(_start_u(left), _start_u(right)),
                        "length": abs(_start_u(left) - _start_u(right)),
                        "connector_inset_depth": actual_inset_depth,
                        "removed_turnarounds": [f"{connects[0]}-TURNAROUND", f"{connects[1]}-TURNAROUND"],
                        "generated_stalls": [],
                        "synthetic": True,
                    },
                )
            )
    return synthetic


def _stall_module_candidates(layout: LayoutResult, objects: list[CandidateObject]) -> list[CandidateObject]:
    modules: list[CandidateObject] = []
    spine_ids = {aisle.id for aisle in layout.aisles if aisle.role in SPINE_AISLE_ROLES | {"main"}}
    grouped: dict[tuple[str, str], list[ParkingStall]] = {}
    for stall in layout.stalls:
        served = stall.served_by_aisle_id
        side = stall.aisle_side
        if not served or not side or served not in spine_ids:
            continue
        grouped.setdefault((served, side), []).append(stall)
    for (served, side), stalls in grouped.items():
        stall_type_id = str(stalls[0].stall_type_id or layout.site.stall.id)
        _append_stall_modules(
            modules,
            layout.site,
            [_official_stall_dict(stall) for stall in stalls],
            module_id_prefix=f"C-MODULE-{served}-{side}",
            served_by_aisle_id=served,
            aisle_side=side,
            parent_ids=(f"C-SELECTED-{served}",),
            parent_is_base=True,
            parent_candidate_id=f"C-SELECTED-{served}",
            stall_type_id=stall_type_id,
            stall_family=_stall_family_for_type(layout.site, stall_type_id),
            shadow_family=False,
        )
    modules.extend(_alternative_spine_family_modules(layout, grouped))

    for candidate in objects:
        if candidate.kind != "aisle_skeleton" or candidate.role not in {"branch", "connector"}:
            continue
        generated = candidate.metadata.get("generated_stalls", [])
        if not isinstance(generated, list):
            continue
        by_side: dict[str, list[dict[str, object]]] = {}
        for item in generated:
            if not isinstance(item, dict) or not isinstance(item.get("aisle_side"), str):
                continue
            by_side.setdefault(str(item["aisle_side"]), []).append(item)
        served = str(candidate.metadata.get("source_id") or candidate.id)
        for side, items in by_side.items():
            stall_type_id = str(items[0].get("stall_type_id") or layout.site.stall.id)
            _append_stall_modules(
                modules,
                layout.site,
                items,
                module_id_prefix=f"C-MODULE-{candidate.id}-{side}",
                served_by_aisle_id=served,
                aisle_side=side,
                parent_ids=(candidate.id,),
                parent_is_base=False,
                parent_candidate_id=candidate.id,
                stall_type_id=stall_type_id,
                stall_family=_stall_family_for_type(layout.site, stall_type_id),
                shadow_family=False,
            )
    modules.extend(_alternative_branch_family_modules(layout, objects))
    modules.extend(_alternative_connector_family_modules(layout, objects))
    return modules


def _alternative_spine_family_modules(
    layout: LayoutResult,
    grouped: dict[tuple[str, str], list[ParkingStall]],
) -> list[CandidateObject]:
    specs = [spec for spec in (layout.site.stall_candidates or ()) if spec.id != layout.site.stall.id]
    if not specs or layout.selected_heading_degrees is None or not layout.main_entrance_id:
        return []
    entrance = next((item for item in layout.site.entrances if item.id == layout.main_entrance_id), None)
    if entrance is None:
        return []
    heading = float(layout.selected_heading_degrees)
    usable = available_area(layout.site)
    official_types = {
        (served, side): str(stalls[0].stall_type_id or layout.site.stall.id)
        for (served, side), stalls in grouped.items()
    }
    modules: list[CandidateObject] = []
    for aisle in layout.aisles:
        if aisle.role not in SPINE_AISLE_ROLES and aisle.role != "main":
            continue
        span = _aisle_local_span(aisle.polygon, entrance, heading)
        if span is None:
            continue
        start_u, end_u, v_center = span
        for spec in specs:
            probe_site = replace(layout.site, stall=spec, main_stall=spec)
            if not supports_phase1_stall(probe_site):
                continue
            placed = place_main_family_stalls(
                layout.site,
                spec,
                usable,
                entrance,
                heading,
                start_u,
                end_u,
                served_by_aisle_id=aisle.id,
                v_center=v_center,
            )
            by_side: dict[str, list] = {}
            for stall in placed:
                if stall.aisle_side:
                    by_side.setdefault(stall.aisle_side, []).append(stall)
            for side, stalls in by_side.items():
                if official_types.get((aisle.id, side)) == spec.id:
                    continue
                generated = [
                    {
                        "source_id": f"{spec.id}-{side}-{index}",
                        "geometry": stall.polygon,
                        "angle_degrees": stall.angle_degrees,
                        "served_by_aisle_id": aisle.id,
                        "aisle_side": side,
                        "stall_type_id": spec.id,
                    }
                    for index, stall in enumerate(stalls, start=1)
                ]
                _append_stall_modules(
                    modules,
                    layout.site,
                    generated,
                    module_id_prefix=f"C-MODULE-{aisle.id}-{side}-{spec.id}",
                    served_by_aisle_id=aisle.id,
                    aisle_side=side,
                    parent_ids=(f"C-SELECTED-{aisle.id}",),
                    parent_is_base=True,
                    parent_candidate_id=f"C-SELECTED-{aisle.id}",
                    stall_type_id=spec.id,
                    stall_family=spec.family,
                    shadow_family=True,
                )
    return modules


def _alternative_branch_family_modules(layout: LayoutResult, objects: list[CandidateObject]) -> list[CandidateObject]:
    specs = list(layout.site.stall_candidates or ())
    if len(specs) <= 1 or layout.selected_heading_degrees is None or not layout.main_entrance_id:
        return []
    entrance = next((item for item in layout.site.entrances if item.id == layout.main_entrance_id), None)
    if entrance is None:
        return []
    if abs(float(layout.selected_entrance_offset or 0.0)) > 1e-9:
        entrance = _offset_entrance(entrance, float(layout.selected_entrance_offset))
    heading = float(layout.selected_heading_degrees)
    usable = available_area(layout.site)
    aisle_parts = [ShapelyPolygon(aisle.polygon) for aisle in layout.aisles if aisle.polygon]
    occupied = unary_union(aisle_parts) if aisle_parts else ShapelyPolygon()
    modules: list[CandidateObject] = []
    for candidate in objects:
        if candidate.kind != "aisle_skeleton" or candidate.role != "branch":
            continue
        metadata = candidate.metadata
        if not isinstance(metadata.get("start_u"), int | float) or not isinstance(metadata.get("length"), int | float):
            continue
        if not isinstance(metadata.get("side"), str):
            continue
        official_types = {
            str(item.get("aisle_side")): str(item.get("stall_type_id") or layout.site.stall.id)
            for item in metadata.get("generated_stalls", [])
            if isinstance(item, dict) and item.get("aisle_side")
        }
        branch_id = str(metadata.get("source_id") or candidate.id)
        branch_u = float(metadata["start_u"])
        length = float(metadata["length"])
        start_t = layout.site.aisle_width
        end_t = length - layout.site.aisle_width
        if end_t <= start_t + 1e-9:
            continue
        for spec in specs:
            if spec.family not in {"perpendicular", "angled", "parallel"}:
                continue
            probe_site = replace(layout.site, stall=spec, branch_stall=spec)
            if not supports_phase1_stall(probe_site):
                continue
            placed = place_branch_family_stalls(
                layout.site,
                spec,
                usable,
                entrance,
                heading,
                branch_u,
                str(metadata["side"]),
                branch_id,
                start_t,
                end_t,
                occupied,
            )
            by_side: dict[str, list] = {}
            for stall in placed:
                if stall.aisle_side:
                    by_side.setdefault(stall.aisle_side, []).append(stall)
            for side, stalls in by_side.items():
                if official_types.get(side) == spec.id:
                    continue
                generated = [
                    {
                        "source_id": f"{spec.id}-{side}-{index}",
                        "geometry": stall.polygon,
                        "angle_degrees": stall.angle_degrees,
                        "served_by_aisle_id": branch_id,
                        "aisle_side": side,
                        "stall_type_id": spec.id,
                    }
                    for index, stall in enumerate(stalls, start=1)
                ]
                _append_stall_modules(
                    modules,
                    layout.site,
                    generated,
                    module_id_prefix=f"C-MODULE-{candidate.id}-{side}-{spec.id}",
                    served_by_aisle_id=branch_id,
                    aisle_side=side,
                    parent_ids=(candidate.id,),
                    parent_is_base=False,
                    parent_candidate_id=candidate.id,
                    stall_type_id=spec.id,
                    stall_family=spec.family,
                    shadow_family=True,
                )
    return modules


def _alternative_connector_family_modules(layout: LayoutResult, objects: list[CandidateObject]) -> list[CandidateObject]:
    specs = list(layout.site.stall_candidates or ())
    if len(specs) <= 1 or layout.selected_heading_degrees is None or not layout.main_entrance_id:
        return []
    entrance = next((item for item in layout.site.entrances if item.id == layout.main_entrance_id), None)
    if entrance is None:
        return []
    if abs(float(layout.selected_entrance_offset or 0.0)) > 1e-9:
        entrance = _offset_entrance(entrance, float(layout.selected_entrance_offset))
    heading = float(layout.selected_heading_degrees)
    usable = available_area(layout.site)
    aisle_parts = [ShapelyPolygon(aisle.polygon) for aisle in layout.aisles if aisle.polygon]
    occupied = unary_union(aisle_parts) if aisle_parts else ShapelyPolygon()
    modules: list[CandidateObject] = []
    for candidate in objects:
        if candidate.kind != "aisle_skeleton" or candidate.role != "connector":
            continue
        geometry = _connector_geometry_from_metadata(candidate.metadata)
        if geometry is None:
            continue
        official_types = {
            str(item.get("aisle_side")): str(item.get("stall_type_id") or layout.site.stall.id)
            for item in candidate.metadata.get("generated_stalls", [])
            if isinstance(item, dict) and item.get("aisle_side")
        }
        connector_id = str(candidate.metadata.get("source_id") or candidate.id)
        for spec in specs:
            if spec.family not in {"perpendicular", "angled", "parallel"}:
                continue
            probe_site = replace(layout.site, stall=spec, branch_stall=spec)
            if not supports_phase1_stall(probe_site):
                continue
            placed = place_connector_family_stalls(
                layout.site,
                spec,
                usable,
                entrance,
                heading,
                geometry,
                connector_id,
                occupied,
            )
            by_side: dict[str, list] = {}
            for stall in placed:
                if stall.aisle_side:
                    by_side.setdefault(stall.aisle_side, []).append(stall)
            for side, stalls in by_side.items():
                if official_types.get(side) == spec.id:
                    continue
                generated = [
                    {
                        "source_id": f"{spec.id}-{side}-{index}",
                        "geometry": stall.polygon,
                        "angle_degrees": stall.angle_degrees,
                        "served_by_aisle_id": connector_id,
                        "aisle_side": side,
                        "stall_type_id": spec.id,
                    }
                    for index, stall in enumerate(stalls, start=1)
                ]
                _append_stall_modules(
                    modules,
                    layout.site,
                    generated,
                    module_id_prefix=f"C-MODULE-{candidate.id}-{side}-{spec.id}",
                    served_by_aisle_id=connector_id,
                    aisle_side=side,
                    parent_ids=(candidate.id,),
                    parent_is_base=False,
                    parent_candidate_id=candidate.id,
                    stall_type_id=spec.id,
                    stall_family=spec.family,
                    shadow_family=True,
                )
    return modules


def _candidate_report(candidate: CandidateObject) -> dict[str, object]:
    return {
        "id": candidate.id,
        "kind": candidate.kind,
        "role": candidate.role,
        "status": candidate.status,
        "geometry": candidate.geometry,
        "parent_ids": list(candidate.parent_ids),
        "conflict_ids": list(candidate.conflict_ids),
        "score_features": candidate.score_features,
        "metadata": candidate.metadata,
    }


def _status_counts(objects: list[CandidateObject]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in objects:
        counts[item.status] = counts.get(item.status, 0) + 1
    return counts


def _catalog_counts(objects: list[CandidateObject]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in objects:
        klass = catalog_class(kind=item.kind, role=item.role)
        counts[klass] = counts.get(klass, 0) + 1
    return counts
