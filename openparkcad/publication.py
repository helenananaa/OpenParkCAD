"""One decision for fully validated official layouts; never runs validators."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from openparkcad.models import LayoutResult
from openparkcad.road_traversal import road_traversal_publication_error
from openparkcad.scoring import layout_score_is_finite


@dataclass(frozen=True)
class PublicationIssue:
    code: str
    message: str


def official_publication_issues(layout: LayoutResult | None) -> list[PublicationIssue]:
    """Read completed evidence without treating missing checks as a pass.

    This decision is separate from evaluation completeness: a finished check
    can fail, and preview-only geometry can carry useful incomplete evidence.
    """
    if layout is None:
        return [PublicationIssue("layout_missing", "layout is missing")]
    issues: list[PublicationIssue] = []
    if not layout_score_is_finite(layout):
        issues.append(PublicationIssue("score_non_finite", "layout score contains non-finite values"))
    if layout.stall_count <= 0:
        issues.append(PublicationIssue("stalls_missing", "layout contains no parking stalls"))
    if not layout.aisles:
        issues.append(PublicationIssue("aisles_missing", "layout contains no parking aisles"))

    graph = _record(layout, "graph_validation")
    if graph.get("valid") is not True:
        raw_errors = graph.get("errors", [])
        details = ", ".join(str(item) for item in raw_errors) if isinstance(raw_errors, list | tuple) else ""
        issues.append(PublicationIssue(
            "graph_invalid", f"traffic graph validation failed{f' ({details})' if details else ''}",
        ))
    maneuver = _record(layout, "maneuver_validation")
    if maneuver.get("valid") is not True:
        invalid = maneuver.get("invalid_stalls", [])
        invalid_count = len(invalid) if isinstance(invalid, list | tuple) else 0
        issues.append(PublicationIssue(
            "maneuver_invalid", f"maneuver validation failed{f' ({invalid_count} invalid stalls)' if invalid_count else ''}",
        ))
    site = _record(layout, "site_constraint_validation")
    if site.get("valid") is not True:
        errors = site.get("errors", [])
        details = f" ({len(errors)} errors)" if isinstance(errors, list) and errors else ""
        issues.append(PublicationIssue("site_invalid", f"site constraint validation failed{details}"))
    engineering = _record(layout, "engineering_validation")
    if engineering.get("valid") is not True:
        rules = engineering.get("rules") if isinstance(engineering.get("rules"), dict) else {}
        failed = rules.get("failed", [])
        details = f" ({len(failed)} failed rules)" if isinstance(failed, list) and failed else ""
        issues.append(PublicationIssue("engineering_invalid", f"engineering validation failed{details}"))
    operational = _record(layout, "operational_quality")
    if operational.get("valid") is not True:
        risk = operational.get("risk_score")
        details = f" (risk score {risk:g})" if isinstance(risk, int | float) else ""
        issues.append(PublicationIssue("operational_invalid", f"operational quality hard rejection{details}"))
    if getattr(layout, "site", None) is None:
        issues.append(PublicationIssue("site_missing", "layout site specification is missing"))
    else:
        try:
            road_error = road_traversal_publication_error(layout)
        except (TypeError, ValueError, AttributeError) as exc:
            road_error = f"road traversal evidence is invalid ({exc})"
        if road_error:
            issues.append(PublicationIssue("road_invalid", road_error))
    return issues


def official_layout_errors(layout: LayoutResult | None) -> list[str]:
    return [issue.message for issue in official_publication_issues(layout)]


def official_layout_valid(layout: LayoutResult | None) -> bool:
    return not official_publication_issues(layout)


def _record(layout: LayoutResult, name: str) -> dict[str, Any]:
    value = getattr(layout, name, None)
    return value if isinstance(value, dict) else {}
