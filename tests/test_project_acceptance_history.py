"""Accepted results belong to their input revision's undo snapshot."""

from copy import deepcopy
from dataclasses import replace

import pytest

from openparkcad.models import site_from_dict
from openparkcad.project_model import parse_project
from openparkcad.project_service import ProjectService, TaskResult
from openparkcad.publication import official_layout_errors
from tests.test_layout_search import _layout


def _accept(service, layout, path):
    latest = service.state.revisions[-1]
    layout = replace(layout, site=site_from_dict(latest.site))
    assert not official_layout_errors(layout)
    if path == "regenerate":
        service._generate = lambda site, **kwargs: replace(layout, site=site)
        assert service.regenerate().status == "accepted"
    else:
        assert service.apply_late_result(TaskResult(latest.revision, latest.input_digest, "accepted", layout))


@pytest.mark.parametrize("path", ["regenerate", "late_result"])
def test_next_edit_undo_redo_restores_the_result_accepted_for_each_revision(path):
    service = ProjectService()
    service.accept_layout(_layout(score=10, stalls=2))
    first = deepcopy(service.state.to_record())
    service.add_obstacle([[18, 18], [19, 18], [19, 19], [18, 19]])
    _accept(service, _layout(score=20, stalls=1), path)
    accepted = deepcopy(service.state.to_record())
    assert len(service.state.undo_stack) == 2
    assert service.state.undo_stack[-1] == accepted
    service.lock_main_aisle("A-MAIN")
    edited = deepcopy(service.state.to_record())
    for operation, expected, stall_count in (
        ("undo", accepted, 1), ("redo", edited, 1), ("undo", accepted, 1),
        ("undo", first, 2), ("redo", accepted, 1), ("redo", edited, 1),
    ):
        getattr(service, operation)()
        assert service.state.to_record() == expected
        assert service.last_accepted.stall_count == stall_count


@pytest.mark.parametrize("path", ["regenerate", "late_result"])
def test_repeated_acceptance_replaces_snapshot_without_an_extra_undo_step(path):
    service = ProjectService()
    service.accept_layout(_layout(score=10, stalls=2))
    service.add_obstacle([[18, 18], [19, 18], [19, 19], [18, 19]])
    _accept(service, _layout(score=20, stalls=1), path)
    _accept(service, _layout(score=30, stalls=3), path)
    expected = deepcopy(service.state.to_record())
    assert len(service.state.undo_stack) == 2
    service.lock_main_aisle("A-MAIN")
    service.undo()
    assert service.state.to_record() == expected
    assert service.last_accepted.stall_count == 3
    service.undo()
    assert service.last_accepted.stall_count == 2


@pytest.mark.parametrize("path", ["regenerate", "late_result"])
def test_acceptance_after_undo_supersedes_the_old_redo_branch(path):
    service = ProjectService()
    service.accept_layout(_layout(score=10, stalls=2))
    service.add_obstacle([[18, 18], [19, 18], [19, 19], [18, 19]])
    service.undo()
    assert service.state.redo_stack
    _accept(service, _layout(score=20, stalls=1), path)
    accepted = deepcopy(service.state.to_record())
    assert len(service.state.undo_stack) == 1
    assert not service.state.redo_stack
    service.redo()
    assert service.state.to_record() == accepted
    service.lock_main_aisle("A-MAIN")
    service.undo()
    assert service.state.to_record() == accepted


@pytest.mark.parametrize("failure", ["stale", "digest_mismatch", "invalid", "timeout"])
def test_rejected_acceptance_does_not_replace_history_or_clear_redo(failure):
    service = ProjectService()
    service.accept_layout(_layout(score=10, stalls=2))
    service.lock_main_aisle("A-MAIN")
    service.undo()
    undo_before = deepcopy(service.state.undo_stack)
    redo_before = deepcopy(service.state.redo_stack)
    latest = service.state.revisions[-1]
    if failure == "timeout":
        assert service.regenerate(timeout_seconds=0).status == "timeout"
    else:
        revision = latest.revision - 1 if failure == "stale" else latest.revision
        digest = "wrong" if failure == "digest_mismatch" else latest.input_digest
        layout = _layout(score=20, stalls=1, valid=failure != "invalid")
        assert not service.apply_late_result(TaskResult(revision, digest, "accepted", layout))
    assert service.state.undo_stack == undo_before
    assert service.state.redo_stack == redo_before


@pytest.mark.parametrize("path", ["regenerate", "late_result"])
def test_acceptance_of_loaded_project_establishes_a_detached_current_snapshot(path):
    original = ProjectService()
    original.accept_layout(_layout(score=10, stalls=2))
    service = ProjectService(parse_project(deepcopy(original.state.to_record())))
    assert not service.state.undo_stack
    _accept(service, _layout(score=20, stalls=1), path)
    accepted = deepcopy(service.state.to_record())
    assert len(service.state.undo_stack) == 1
    service.last_accepted.aisles[0].polygon[0] = (999, 999)
    service.last_accepted.layout_search["nested"] = {"rows": [999]}
    assert service.state.undo_stack[-1] == accepted
    service.add_obstacle([[18, 18], [19, 18], [19, 19], [18, 19]])
    service.undo()
    assert service.state.to_record() == accepted
    assert service.last_accepted.aisles[0].polygon[0] != (999, 999)

