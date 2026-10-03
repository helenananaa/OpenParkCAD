"""Safety contracts for adaptive ordering; no acceptance is authorized here."""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from openparkcad.road_network_search import (
    _defer_unreachable_road_variants,
    _observe_road_connectivity,
)


def candidate(name, road):
    return SimpleNamespace(candidate_id=name, skeleton=SimpleNamespace(skeleton_id=road))


def test_defer_preserves_completed_prefix_and_all_candidate_objects():
    done, phase, other, phase2, other2 = [candidate(n, r) for n, r in
        (("done", "bad"), ("phase", "bad"), ("other", "new"),
         ("phase2", "bad"), ("other2", "new2"))]
    proposals = [done, phase, other, phase2, other2]
    original_objects = {id(c) for c in proposals}
    note = _defer_unreachable_road_variants(proposals, 1, {"bad"})
    assert proposals == [done, other, other2, phase, phase2]
    assert {id(c) for c in proposals} == original_objects
    assert note["remaining_before"] == ["phase", "other", "phase2", "other2"]
    assert note["remaining_after"] == ["other", "other2", "phase", "phase2"]
    assert note["basis"] == "observed_bounded_entry_exit_failure_not_infeasibility"


def test_order_change_during_iteration_neither_skips_nor_repeats_candidates():
    proposals = [candidate("first", "bad"), candidate("phase", "bad"),
                 candidate("other", "new"), candidate("last", "new2")]
    seen = []
    for index, proposal in enumerate(proposals):
        seen.append(proposal.candidate_id)
        if index == 0:
            _defer_unreachable_road_variants(proposals, index + 1, {"bad"})
    assert seen == ["first", "other", "last", "phase"]
    assert len(set(seen)) == 4


@pytest.mark.parametrize("unreachable", [set(), {"unknown"}, {"same"}])
def test_no_alternative_keeps_original_order(unreachable):
    proposals = [candidate("a", "same"), candidate("b", "same")]
    before = list(proposals)
    assert _defer_unreachable_road_variants(proposals, 0, unreachable) is None
    assert proposals == before


@pytest.mark.parametrize("changes", [
    {"status": "incomplete"}, {"executed": False}, {"requested": False},
    {"valid": None}, {"pose_graph": {}}, {"pose_graph": {"entry_to_exit_reachable": None}},
])
def test_unknown_or_incomplete_observation_does_not_defer(changes):
    road = {"requested": True, "executed": True, "status": "failed", "valid": False,
            "pose_graph": {"entry_to_exit_reachable": False}, **changes}
    frozen = deepcopy(road)
    unreachable = set()
    _observe_road_connectivity(road, "road", unreachable)
    assert not unreachable
    assert road == frozen


def test_later_success_clears_failure_hint_without_authorizing_acceptance():
    road = {"requested": True, "executed": True, "status": "failed", "valid": False,
            "pose_graph": {"entry_to_exit_reachable": False}}
    unreachable = set()
    _observe_road_connectivity(road, "road", unreachable)
    assert unreachable == {"road"}
    _observe_road_connectivity({**road, "status": "passed", "valid": True,
                               "pose_graph": {"entry_to_exit_reachable": True}}, "road", unreachable)
    assert not unreachable
