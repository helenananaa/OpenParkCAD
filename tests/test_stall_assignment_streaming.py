"""Assignment search preserves selection and receipts without retaining losers."""

from dataclasses import replace
from itertools import product
import weakref

import pytest

import openparkcad.generator as generator
import openparkcad.through_corridor as corridor
from tests.road_traversal_support import through_layout


def _prepare(monkeypatch, count=3):
    template = through_layout(enabled=False)
    specs = tuple(replace(template.site.stall, id=f"type-{index}") for index in range(count))
    site = replace(template.site, stall=specs[0], stall_candidates=specs)
    monkeypatch.setattr(generator, "attach_candidate_snapshot", lambda layout: layout)
    monkeypatch.setattr(generator, "_with_engineering_validation", lambda layout: layout)
    return template, site, specs


@pytest.mark.parametrize(
    "scores,valid_indices,winner",
    [
        ([1000, 10, 3, 4, 10, 6, 7, 8, 9], {1, 4}, 1),
        ([0, 1, 2, 3, 9, 5, 6, 7, 8], set(), 4),
        ([9, 9, 2, 3, 4, 5, 6, 7, 8], set(), 0),
        ([float("nan"), 9, 2, 3, 4, 5, 6, 7, 8], set(), 0),
    ],
)
def test_assignment_selection_keeps_valid_priority_and_first_ties(monkeypatch, scores, valid_indices, winner):
    template, site, specs = _prepare(monkeypatch)
    order = []

    def build(assigned, **kwargs):
        index = len(order)
        order.append((assigned.main_stall.id, assigned.branch_stall.id))
        return replace(template, site=assigned, score={"total": scores[index]},
                       graph_validation={"valid": index in valid_indices, "errors": []})

    monkeypatch.setattr(generator, "_generate_layout_for_site", build)
    result = generator.generate_layout_legacy(site)
    expected_order = [(main.id, branch.id) for main, branch in product(specs, specs)]
    assert order == expected_order
    assert (result.site.main_stall.id, result.site.branch_stall.id) == expected_order[winner]
    assert len(result.stall_assignment_attempts) == 9
    assert len(result.stall_type_attempts) == 3
    assert [(row["main_stall_type_id"], row["branch_stall_type_id"])
            for row in result.stall_assignment_attempts] == expected_order
    selected = [index for index, row in enumerate(result.stall_assignment_attempts) if row["selected"]]
    assert selected == ([winner] if valid_indices else [])


def test_many_assignments_release_full_losing_layouts_and_keep_audit_rows(monkeypatch):
    template, site, specs = _prepare(monkeypatch, count=32)
    references = []
    maximum_live = 0

    def build(assigned, **kwargs):
        nonlocal maximum_live
        layout = replace(template, site=assigned, score={"total": len(references)})
        references.append(weakref.ref(layout))
        maximum_live = max(maximum_live, sum(reference() is not None for reference in references))
        return layout

    def eager_helper_must_not_run(_site):
        raise AssertionError("production must consume the lazy assignment iterator")

    monkeypatch.setattr(generator, "_generate_layout_for_site", build)
    monkeypatch.setattr(generator, "_candidate_stall_assignments", eager_helper_must_not_run)
    result = generator.generate_layout_legacy(site)
    assert len(result.stall_assignment_attempts) == len(specs) ** 2 == 1024
    assert len(result.stall_type_attempts) == 32
    assert maximum_live <= 3
    assert sum(reference() is not None for reference in references) == 1
    assert result.selected_stall_assignment["main"] == specs[-1].id
    assert result.selected_stall_assignment["branch"] == specs[-1].id


def test_corridor_replacement_keeps_original_assignment_attempt_counts(monkeypatch):
    template, site, _ = _prepare(monkeypatch, count=2)
    monkeypatch.setattr(generator, "_generate_layout_for_site",
                        lambda assigned, **kwargs: replace(template, site=assigned, score={"total": 1}))
    monkeypatch.setattr(corridor, "maybe_through_corridor",
                        lambda site, current, *args: replace(current, stalls=current.stalls * 2))
    result = generator.generate_layout_legacy(site)
    assert result.stall_count == 2
    assert [row["stall_count"] for row in result.stall_assignment_attempts] == [1] * 4
    assert [row["selected"] for row in result.stall_assignment_attempts] == [True, False, False, False]


def test_legacy_tuple_assignment_helper_keeps_order_and_objects(monkeypatch):
    _, site, specs = _prepare(monkeypatch)
    assignments = generator._candidate_stall_assignments(site)
    assert isinstance(assignments, tuple)
    assert assignments == tuple(product(specs, specs))
    assert assignments[0][0] is specs[0]
