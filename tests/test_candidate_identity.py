from __future__ import annotations

from dataclasses import replace

import pytest

from openparkcad.layout_candidates import context_from_layout, stable_digest, stall_assignment_payload
from openparkcad.layout_search import _dedupe_contexts, match_baseline_context
from tests.test_layout_search import _layout


@pytest.mark.parametrize("change", [
    {"drive_over": True},
    {"access_sides": ("front", "left")},
    {"blocked_sides": ("back",)},
    {"fixed_features": ({"type": "charging_post", "geometry": {"x": 1, "y": 2}},)},
])
@pytest.mark.parametrize("role", ["main", "branch"])
def test_candidate_identity_distinguishes_semantic_stall_options(change, role):
    layout = _layout(score=50, stalls=5)
    original = context_from_layout(layout)
    changed_spec = replace(layout.site.stall, **change)
    changed_site = replace(layout.site, **{f"{role}_stall": changed_spec})
    changed_layout = replace(layout, site=changed_site)
    changed = context_from_layout(changed_layout)
    assert original.spine_id == changed.spine_id
    assert original.candidate_id != changed.candidate_id
    assert stall_assignment_payload(layout.site) != stall_assignment_payload(changed_site)
    assert _dedupe_contexts([original, changed]) == [original, changed]
    assert match_baseline_context([changed], layout) is None


def test_default_stall_assignment_keeps_historical_digest():
    layout = _layout(score=50, stalls=5)
    spec = layout.site.stall
    historical = {
        "id": spec.id, "family": spec.family, "width": spec.width, "length": spec.length,
        "allowed_angles": list(spec.allowed_angles), "classifications": list(spec.classifications),
    }
    expected = {"main": historical, "branch": historical}
    assert stall_assignment_payload(layout.site) == expected
    assert stable_digest(stall_assignment_payload(layout.site)) == stable_digest(expected)


def test_fixed_feature_identity_is_canonical_and_detached():
    layout = _layout(score=50, stalls=5)
    first_spec = replace(layout.site.stall, fixed_features=({"type": "charging_post", "geometry": {"x": 1, "y": 2}},))
    second_spec = replace(layout.site.stall, fixed_features=({"geometry": {"y": 2, "x": 1}, "type": "charging_post"},))
    first_site = replace(layout.site, stall=first_spec)
    second_site = replace(layout.site, stall=second_spec)
    first = context_from_layout(replace(layout, site=first_site))
    second = context_from_layout(replace(layout, site=second_site))
    assert first.candidate_id == second.candidate_id
    payload = stall_assignment_payload(first_site)
    first_spec.fixed_features[0]["geometry"]["x"] = 9
    assert payload["main"]["fixed_features"][0]["geometry"]["x"] == 1
    assert context_from_layout(replace(layout, site=first_site)).candidate_id != second.candidate_id
