from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from collections.abc import Callable
from typing import Any

from openparkcad import __version__
from openparkcad.candidate_layout_preview import candidate_layout_preview_report
from openparkcad.candidate_network_preview import candidate_network_preview_report
from openparkcad.candidate_snapshot import candidate_snapshot_report
from openparkcad.diagnostics import build_input_diagnostics
from openparkcad.exporter_dxf import write_dxf
from openparkcad.publication import official_layout_errors
from openparkcad.exporter_svg import write_svg
from openparkcad.generator import generate_layout
from openparkcad.layout_search import layout_search_report
from openparkcad.models import site_from_dict
from openparkcad.traffic_graph import traffic_graph_report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="openparkcad")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    solve_parser = subparsers.add_parser("solve", help="Generate a parking layout for a site JSON file.")
    solve_parser.add_argument("site", help="Path to site JSON")
    solve_parser.add_argument(
        "--maximize-parking", action="store_true",
        help="Evaluate road-graph seeds by verified 90-degree stall count, without feedback edits.",
    )
    solve_parser.add_argument(
        "--joint-search", action="store_true",
        help="Jointly edit road-graph connectivity and curb parking. Require complete interior journeys.",
    )
    solve_parser.add_argument("--out", default="output/layout.dxf", help="DXF output path")
    solve_parser.add_argument("--preview", default="output/layout.svg", help="SVG preview path")
    solve_parser.add_argument("--report", default="output/report.json", help="JSON report path")
    solve_parser.add_argument(
        "--compact-report",
        action="store_true",
        help="Write the complete JSON report without indentation; the default is pretty-printed.",
    )
    solve_parser.add_argument(
        "--diagnostics",
        default=None,
        help="Optional independent rejection diagnostics path used only when no official layout is published.",
    )

    import_parser = subparsers.add_parser("import-dxf", help="Convert a support-range DXF into SiteSpec JSON without solving.")
    import_parser.add_argument("dxf", help="Source DXF path")
    import_parser.add_argument("--mapping", required=True, help="Layer and entrance-handle mapping JSON")
    import_parser.add_argument("--defaults", required=True, help="Project defaults JSON (metres)")
    import_parser.add_argument("--out", required=True, help="Output site JSON path")
    import_parser.add_argument("--diagnostics", required=True, help="Import diagnostics JSON path")

    solve_parser.add_argument(
        "--source-coordinates",
        action="store_true",
        help="Write the DXF in recorded source CAD coordinates and units.",
    )
    solve_parser.add_argument(
        "--review-bundle",
        default=None,
        help="Optional review-bundle-1 JSON written with the official output set.",
    )
    solve_parser.add_argument(
        "--delivery-manifest",
        default=None,
        help="Optional delivery-manifest-1 JSON written with the official output set.",
    )

    view_parser = subparsers.add_parser("view", help="Write an offline HTML viewer for a review bundle.")
    view_parser.add_argument("bundle", help="Path to a review-bundle-1 JSON file")
    view_parser.add_argument("--out", required=True, help="Output HTML path")

    args = parser.parse_args(argv)
    if args.command == "solve":
        return _solve(args)
    if args.command == "import-dxf":
        return _import_dxf(args)
    if args.command == "view":
        return _view(args)
    raise ValueError(f"Unknown command: {args.command}")


def _import_dxf(args: argparse.Namespace) -> int:
    from openparkcad.cad_import import CadImportError, import_dxf_to_site, source_file_sha256

    dxf_path = Path(args.dxf)
    out_path = Path(args.out)
    diagnostics_path = Path(args.diagnostics)
    try:
        _require_distinct_output_paths(
            [out_path, diagnostics_path], input_paths=[dxf_path, Path(args.mapping), Path(args.defaults)]
        )
    except ValueError as exc:
        return _error(str(exc), exit_code=2)
    before_hash = None
    try:
        before_hash = source_file_sha256(dxf_path)
    except OSError as exc:
        return _error(f"could not read DXF {dxf_path}: {exc}")
    try:
        site_json, diagnostics = import_dxf_to_site(dxf_path, args.mapping, args.defaults)
    except FileNotFoundError as exc:
        return _error(str(exc))
    except CadImportError as exc:
        try:
            _write_json(diagnostics_path, exc.diagnostics)
        except Exception as write_exc:
            return _error(f"invalid DXF import: {exc}; could not write diagnostics: {write_exc}")
        after_hash = source_file_sha256(dxf_path)
        if after_hash != before_hash:
            return _error("source DXF changed during a failed import", exit_code=4)
        return _error(f"invalid DXF import: {exc}", exit_code=2)
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        return _error(f"invalid import input: {exc}")
    after_hash = source_file_sha256(dxf_path)
    if after_hash != before_hash:
        return _error("source DXF changed during import", exit_code=4)
    try:
        _write_json(out_path, site_json)
        _write_json(diagnostics_path, diagnostics)
    except Exception as exc:
        return _error(f"could not write import outputs: {exc}", exit_code=4)
    print(f"site: {out_path}")
    print(f"diagnostics: {diagnostics_path}")
    return 0


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, allow_nan=False), encoding="utf-8")


def _write_review_bundle(layout, path: str | Path) -> None:
    from openparkcad.review_bundle import build_review_bundle

    _write_json(Path(path), build_review_bundle(layout, scope="official"))


def _view(args: argparse.Namespace) -> int:
    from openparkcad.viewer import write_review_html

    bundle_path = Path(args.bundle)
    out_path = Path(args.out)
    try:
        _require_distinct_output_paths(
            [out_path, out_path.parent / "review.js", out_path.parent / "review.css"], input_paths=[bundle_path]
        )
    except ValueError as exc:
        return _error(str(exc), exit_code=2)
    try:
        payload = json.loads(bundle_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return _error(f"review bundle not found: {bundle_path}")
    except json.JSONDecodeError as exc:
        return _error(f"invalid review bundle JSON: {exc}")
    if not isinstance(payload, dict) or payload.get("version") != "review-bundle-1":
        return _error("review bundle version must be review-bundle-1")
    try:
        write_review_html(payload, out_path)
    except Exception as exc:
        return _error(f"could not write viewer: {exc}", exit_code=4)
    print(f"viewer: {out_path}")
    return 0


def _solve(args: argparse.Namespace) -> int:
    site_path = Path(args.site)
    official_paths = [Path(args.out), Path(args.preview), Path(args.report)]
    extra_paths = [Path(value) for value in (args.review_bundle, args.delivery_manifest, args.diagnostics) if value]
    try:
        _require_distinct_output_paths([*official_paths, *extra_paths], input_paths=[site_path])
    except ValueError as exc:
        return _error(str(exc), exit_code=4)
    try:
        data = json.loads(site_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return _error(f"site file not found: {site_path}")
    except json.JSONDecodeError as exc:
        return _error(f"invalid JSON in {site_path} at line {exc.lineno}, column {exc.colno}")
    except (OSError, UnicodeError) as exc:
        return _error(f"could not read site file {site_path}: {exc}")

    if not isinstance(data, dict):
        return _error("invalid site input: top-level JSON value must be an object")

    try:
        site = site_from_dict(data)
        from openparkcad.rule_profiles import profile_from_site

        profile_from_site(site)
    except (KeyError, TypeError, ValueError) as exc:
        return _error(f"invalid site input: {exc}")

    cad_import = site.metadata.get("cad_import") if isinstance(site.metadata, dict) else None
    cad_source = cad_import.get("source_path") if isinstance(cad_import, dict) else None
    if isinstance(cad_source, str) and cad_source:
        source_path = Path(cad_source)
        sources = [site_path, source_path]
        if not source_path.is_absolute():
            sources.append(site_path.parent / source_path)
        try:
            _require_distinct_output_paths([*official_paths, *extra_paths], input_paths=sources)
        except ValueError as exc:
            return _error(str(exc), exit_code=4)

    try:
        if getattr(args, "maximize_parking", False) or getattr(args, "joint_search", False):
            from openparkcad.generator import generate_capacity_layout

            layout = generate_capacity_layout(site, joint_search=getattr(args, "joint_search", False))
        else:
            layout = generate_layout(site)
    except ValueError as exc:
        return _error(f"could not generate layout: {exc}")

    validation_errors = _final_layout_errors(layout)
    if validation_errors:
        diagnostics_error = None
        if args.diagnostics:
            try:
                extra_paths = [Path(args.out), Path(args.preview), Path(args.report)]
                if args.review_bundle:
                    extra_paths.append(Path(args.review_bundle))
                _write_rejection_diagnostics(
                    layout,
                    Path(args.diagnostics),
                    validation_errors,
                    official_paths=extra_paths,
                )
            except Exception as exc:
                diagnostics_error = f"could not write diagnostics: {exc}"
        message = f"no valid final layout: {'; '.join(validation_errors)}"
        if diagnostics_error:
            message = f"{message}; {diagnostics_error}"
        return _error(message, exit_code=3)

    official_paths = [Path(args.out), Path(args.preview), Path(args.report)]
    review_bundle_path = Path(args.review_bundle) if args.review_bundle else None
    delivery_manifest_path = Path(args.delivery_manifest) if args.delivery_manifest else None
    extra_paths = [path for path in (review_bundle_path, delivery_manifest_path) if path is not None]
    try:
        _require_distinct_output_paths([*official_paths, *extra_paths])
        _write_output_set(
            layout,
            dxf_path=official_paths[0],
            svg_path=official_paths[1],
            report_path=official_paths[2],
            restore_source_coordinates=bool(getattr(args, "source_coordinates", False)),
            review_bundle_path=review_bundle_path,
            delivery_manifest_path=delivery_manifest_path,
            input_bytes=site_path.read_bytes() if delivery_manifest_path is not None else None,
            compact_report=bool(getattr(args, "compact_report", False)),
        )
    except Exception as exc:
        return _error(f"could not write outputs: {exc}", exit_code=4)

    print(f"site: {site.name}")
    print(f"stalls: {layout.stall_count}")
    print(f"dxf: {args.out}")
    print(f"preview: {args.preview}")
    print(f"report: {args.report}")
    if args.review_bundle:
        print(f"review-bundle: {args.review_bundle}")
    if args.delivery_manifest:
        print(f"delivery-manifest: {args.delivery_manifest}")
    return 0


def _write_report(layout, path: str | Path) -> None:
    _write_report_with_indent(layout, path, indent=2)


def _write_compact_report(layout, path: str | Path) -> None:
    _write_report_with_indent(layout, path, indent=None)


def _write_report_with_indent(layout, path: str | Path, *, indent: int | None) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "report_contract_version": "openparkcad-report-0.3",
        "package_version": __version__,
        "site": layout.site.name,
        "stall_count": layout.stall_count,
        "aisle_count": len(layout.aisles),
        "generation_mode": layout.generation_mode,
        "main_entrance_id": layout.main_entrance_id,
        "exit_entrance_id": next(
            (aisle.connected_to_entrance_id for aisle in layout.aisles if aisle.role == "exit" and aisle.connected_to_entrance_id),
            None,
        ),
        "selected_angle_degrees": layout.selected_angle_degrees,
        "selected_heading_degrees": layout.selected_heading_degrees,
        "selected_heading_delta_degrees": layout.selected_heading_delta_degrees,
        "selected_entrance_offset": layout.selected_entrance_offset,
        "selected_branch": {
            "side": layout.selected_branch_side,
            "start_u": layout.selected_branch_start_u,
            "length": layout.selected_branch_length,
        },
        "selected_branches": layout.selected_branches,
        "selected_connectors": layout.selected_connectors,
        "selected_stall_type_id": layout.selected_stall_type_id,
        "selected_stall_assignment": layout.selected_stall_assignment,
        "stall_type_attempts": layout.stall_type_attempts,
        "stall_assignment_attempts": layout.stall_assignment_attempts,
        "score": layout.score,
        "candidate_snapshot": candidate_snapshot_report(layout),
        "candidate_network_preview": candidate_network_preview_report(layout),
        "candidate_layout_preview": candidate_layout_preview_report(layout),
        "candidate_layout_promotion": layout.candidate_layout_promotion,
        "maneuver_validation": layout.maneuver_validation,
        "site_constraint_validation": getattr(layout, "site_constraint_validation", {}),
        "engineering_validation": getattr(layout, "engineering_validation", {}),
        "road_traversal_validation": getattr(layout, "road_traversal_validation", {}),
        "operational_quality": layout.operational_quality,
        "unsupported_phase1_inputs": layout.unsupported_phase1_inputs,
        "aisles": [
            {
                "id": aisle.id,
                "role": aisle.role,
                "directionality": aisle.directionality,
                "connected_to_entrance_id": aisle.connected_to_entrance_id,
                "parent_aisle_id": aisle.parent_aisle_id,
                "connected_aisle_ids": list(aisle.connected_aisle_ids),
            }
            for aisle in layout.aisles
        ],
        "aisle_directionality": (
            layout.graph_validation.get("aisle_directionality")
            if isinstance(layout.graph_validation, dict)
            else None
        ),
        "stalls": [
            {
                "id": stall.id,
                "served_by_aisle_id": stall.served_by_aisle_id,
                "aisle_side": stall.aisle_side,
                "stall_type_id": stall.stall_type_id,
            }
            for stall in layout.stalls
        ],
        "attempts": [
            {
                "entrance_id": attempt.entrance_id,
                "heading_degrees": attempt.angle_degrees,
                "heading_delta_degrees": attempt.heading_delta_degrees,
                "entrance_offset": attempt.entrance_offset,
                "branch_side": attempt.branch_side,
                "branch_start_u": attempt.branch_start_u,
                "branch_length": attempt.branch_length,
                "branch_candidates": attempt.branch_candidates,
                "graph_valid": attempt.graph_valid,
                "graph_errors": attempt.graph_errors,
                "stall_count": attempt.stall_count,
            }
            for attempt in layout.attempts
        ],
        "stall": _stall_spec_report(layout.site.stall),
        "stall_types": [
            _stall_spec_report(stall)
            for stall in (layout.site.stall_candidates or (layout.site.stall,))
        ],
        "stall_assignment": {
            "main": _stall_spec_report(layout.site.main_stall or layout.site.stall),
            "branch": _stall_spec_report(layout.site.branch_stall or layout.site.main_stall or layout.site.stall),
            "connector": _stall_spec_report(layout.site.branch_stall or layout.site.main_stall or layout.site.stall),
        },
        "aisle_width": layout.site.aisle_width,
        "traffic_graph": traffic_graph_report(layout),
        "input_diagnostics": build_input_diagnostics(layout.site, layout),
        "layout_search": layout_search_report(layout),
        "rule_profile": _rule_profile_record(layout),
    }
    target.write_text(json.dumps(data, indent=indent, allow_nan=False), encoding="utf-8")


def _final_layout_errors(layout) -> list[str]:
    return official_layout_errors(layout)


def _write_output_set(
    layout,
    dxf_path: Path,
    svg_path: Path,
    report_path: Path,
    *,
    restore_source_coordinates: bool = False,
    review_bundle_path: Path | None = None,
    delivery_manifest_path: Path | None = None,
    input_bytes: bytes | None = None,
    compact_report: bool = False,
) -> None:
    def _dxf(current, path: str | Path) -> None:
        write_dxf(current, path, restore_source_coordinates=restore_source_coordinates)

    outputs: list[tuple[Path, Callable[[Any, str | Path], None]]] = [
        (dxf_path, _dxf),
        (svg_path, write_svg),
        (report_path, _write_compact_report if compact_report else _write_report),
    ]
    if review_bundle_path is not None:
        outputs.append((review_bundle_path, _write_review_bundle))
    hash_targets: dict[str, Path] = {"dxf": dxf_path, "svg": svg_path, "report": report_path}
    if review_bundle_path is not None:
        hash_targets["review_bundle"] = review_bundle_path
    commit_paths = [target for target, _ in outputs]
    if delivery_manifest_path is not None:
        commit_paths.append(delivery_manifest_path)
    _require_distinct_output_paths(commit_paths)

    temporary_paths: dict[Path, Path] = {}
    backup_paths: dict[Path, Path] = {}
    try:
        for target in commit_paths:
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary_paths[target] = _temporary_sibling(target, suffix=".tmp")

        for target, writer in outputs:
            writer(layout, temporary_paths[target])

        if delivery_manifest_path is not None:
            from openparkcad.delivery_manifest import build_delivery_manifest

            hash_from = {name: temporary_paths[path] for name, path in hash_targets.items()}
            _write_json(
                temporary_paths[delivery_manifest_path],
                build_delivery_manifest(
                    layout,
                    input_bytes=input_bytes,
                    output_paths=hash_targets,
                    hash_from=hash_from,
                ),
            )

        for target in commit_paths:
            if target.is_file():
                backup = _temporary_sibling(target, suffix=".bak")
                shutil.copy2(target, backup)
                backup_paths[target] = backup

        committed: list[Path] = []
        try:
            for target in commit_paths:
                os.replace(temporary_paths[target], target)
                committed.append(target)
        except Exception:
            for target in reversed(committed):
                backup = backup_paths.get(target)
                if backup is not None and backup.exists():
                    os.replace(backup, target)
                else:
                    target.unlink(missing_ok=True)
            raise
    finally:
        for temporary in temporary_paths.values():
            temporary.unlink(missing_ok=True)
        for backup in backup_paths.values():
            backup.unlink(missing_ok=True)


def _require_distinct_output_paths(paths: list[Path], *, input_paths: list[Path] | None = None) -> None:
    identities = [os.path.normcase(str(path.resolve())) for path in paths]
    if len(set(identities)) != len(identities):
        raise ValueError("DXF, SVG, and report output paths must be different")
    # resolve handles symlinks and Windows aliases; samefile also detects hard links.
    for index, left in enumerate(paths):
        for right in paths[index + 1 :]:
            if left.exists() and right.exists() and os.path.samefile(left, right):
                raise ValueError("DXF, SVG, and report output paths must be different")
        for source in input_paths or []:
            same_path = identities[index] == os.path.normcase(str(source.resolve()))
            if same_path or (left.exists() and source.exists() and os.path.samefile(left, source)):
                raise ValueError(f"output paths must not overwrite input files: {source}")


def _write_rejection_diagnostics(
    layout,
    path: Path,
    validation_errors: list[str],
    *,
    official_paths: list[Path],
) -> None:
    _require_distinct_output_paths([*official_paths, path])
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "diagnostics_contract_version": "openparkcad-rejection-diagnostics-1",
        "official_layout_published": False,
        "errors": validation_errors,
        "road_traversal_validation": getattr(layout, "road_traversal_validation", {}),
        "engineering_validation": getattr(layout, "engineering_validation", {}),
        "graph_validation": getattr(layout, "graph_validation", {}),
        "maneuver_validation": getattr(layout, "maneuver_validation", {}),
        "site_constraint_validation": getattr(layout, "site_constraint_validation", {}),
        "stall_ids": [stall.id for stall in layout.stalls],
        "aisle_ids": [aisle.id for aisle in layout.aisles],
        "layout_identity": (layout.road_traversal_validation or {}).get("layout_identity")
        if isinstance(getattr(layout, "road_traversal_validation", None), dict)
        else None,
    }
    if getattr(layout, "site", None) is not None:
        from openparkcad.review_bundle import build_review_bundle

        payload["review_bundle"] = build_review_bundle(layout, scope="diagnostics")
    path.write_text(json.dumps(payload, indent=2, allow_nan=False), encoding="utf-8")


def _temporary_sibling(target: Path, suffix: str) -> Path:
    descriptor, raw_path = tempfile.mkstemp(
        prefix=f".{target.name}.",
        suffix=suffix,
        dir=target.parent,
    )
    os.close(descriptor)
    return Path(raw_path)


def _error(message: str, exit_code: int = 2) -> int:
    print(f"error: {message}", file=sys.stderr)
    return exit_code


def _rule_profile_record(layout) -> dict[str, Any]:
    from openparkcad.rule_profiles import profile_from_site

    return profile_from_site(layout.site).to_record()


def _stall_spec_report(stall) -> dict[str, object]:
    return {
        "id": stall.id,
        "family": stall.family,
        "width": stall.width,
        "length": stall.length,
        "allowed_angles": list(stall.allowed_angles),
        "classifications": list(stall.classifications),
        "fixed_features": list(stall.fixed_features),
        "drive_over": stall.drive_over,
        "access_sides": list(stall.access_sides),
        "blocked_sides": list(stall.blocked_sides),
    }


if __name__ == "__main__":
    raise SystemExit(main())
