"""Road-local shape reuse keeps complete records and fresh collision checks."""

from copy import deepcopy

import pytest

import openparkcad.road_traversal as traversal
import openparkcad.swept_path as swept
from tests.road_traversal_support import through_layout


def _without_timing(value):
    if isinstance(value, dict):
        return {key: _without_timing(item) for key, item in value.items()
                if key not in {"elapsed_seconds", "duration_seconds"}}
    if isinstance(value, list):
        return [_without_timing(item) for item in value]
    return value


@pytest.mark.parametrize("blocked", [False, True])
def test_road_scope_preserves_complete_record_and_reduces_shape_builds(monkeypatch, blocked):
    layout = through_layout(
        time_budget_seconds=120,
        extra_obstacle=[(8, 2.2), (12, 2.2), (12, 7.8), (8, 7.8)] if blocked else None,
    )
    builds = []
    original = swept._build_swept_envelope

    def counted(*args, **kwargs):
        builds.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(swept, "_build_swept_envelope", counted)
    uncached = traversal.validate_road_traversal.__wrapped__(layout)
    uncached_builds = len(builds)
    builds.clear()
    reused = traversal.validate_road_traversal(layout)
    assert _without_timing(reused) == _without_timing(uncached)
    assert reused["status"] == ("failed" if blocked else "passed")
    assert len(builds) < uncached_builds
    assert swept._swept_envelope_memo.get() is None


def test_each_road_invocation_owns_a_fresh_bounded_cache(monkeypatch):
    seen = []
    original = traversal.parse_traversal_policy

    def capture(site):
        memo = swept._swept_envelope_memo.get()
        assert memo is not None
        seen.append(memo)
        return original(site)

    monkeypatch.setattr(traversal, "parse_traversal_policy", capture)
    for _ in range(2):
        traversal.validate_road_traversal(through_layout(time_budget_seconds=120))
        assert swept._swept_envelope_memo.get() is None
    assert seen[0] is not seen[1]
    assert all(memo.hits > 0 and len(memo.entries) <= memo.max_entries == 8192 for memo in seen)


def test_road_scope_reuses_outer_shapes_but_rechecks_changed_occupancy():
    layout = through_layout(time_budget_seconds=120)
    blocked = through_layout(
        time_budget_seconds=120,
        extra_obstacle=[(8, 2.2), (12, 2.2), (12, 7.8), (8, 7.8)],
    )
    with swept._swept_envelope_scope(max_entries=256) as outer:
        passed = traversal.validate_road_traversal(layout)
        prior_hits = outer.hits
        failed = traversal.validate_road_traversal(blocked)
        assert swept._swept_envelope_memo.get() is outer
        assert outer.hits > prior_hits
        assert len(outer.entries) <= 256
    assert passed["status"] == "passed"
    assert failed["status"] == "failed"
    uncached_failed = traversal.validate_road_traversal.__wrapped__(blocked)
    assert _without_timing(failed) == _without_timing(uncached_failed)
    assert passed["layout_identity"] != failed["layout_identity"]
    assert swept._swept_envelope_memo.get() is None


@pytest.mark.parametrize("outer_scope", [False, True])
def test_road_exception_resets_owned_scope_and_preserves_outer_scope(monkeypatch, outer_scope):
    def fail(_site):
        assert swept._swept_envelope_memo.get() is not None
        raise RuntimeError("interrupted road check")

    monkeypatch.setattr(traversal, "parse_traversal_policy", fail)
    layout = through_layout()
    if outer_scope:
        with swept._swept_envelope_scope() as outer:
            with pytest.raises(RuntimeError, match="interrupted road check"):
                traversal.validate_road_traversal(layout)
            assert swept._swept_envelope_memo.get() is outer
    else:
        with pytest.raises(RuntimeError, match="interrupted road check"):
            traversal.validate_road_traversal(layout)
    assert swept._swept_envelope_memo.get() is None


def test_road_record_cannot_claim_unrequested_to_override_site_policy():
    layout = through_layout(time_budget_seconds=120)
    record = traversal.validate_road_traversal(layout)
    assert record["status"] == "passed"
    from dataclasses import replace

    assert traversal.road_traversal_satisfied(replace(layout, road_traversal_validation=record))
    for flag in ("requested", "executed"):
        contradictory = deepcopy(record)
        contradictory[flag] = False
        assert not traversal.road_traversal_satisfied(replace(layout, road_traversal_validation=contradictory))
