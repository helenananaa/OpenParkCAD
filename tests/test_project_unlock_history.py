"""Unlock is an input edit with its own reversible project revision."""

from copy import deepcopy

import pytest

from openparkcad.project_service import ProjectService, TaskResult
from tests.test_layout_search import _layout


def test_unlock_then_edit_undo_restores_the_unlocked_revision_and_lock_set():
    service = ProjectService()
    service.accept_layout(_layout(score=10))
    lock = service.lock_main_aisle("A-MAIN")
    locked = deepcopy(service.state.to_record())
    assert service.unlock(lock.lock_id) is None
    unlocked = deepcopy(service.state.to_record())
    assert unlocked["current_revision"] == locked["current_revision"] + 1
    assert unlocked["revisions"][-1]["locks"] == []
    assert unlocked["revisions"][-2]["locks"] == locked["revisions"][-1]["locks"]
    assert unlocked["revisions"][-1]["input_digest"] != locked["revisions"][-1]["input_digest"]
    service.add_obstacle([[18, 18], [19, 18], [19, 19], [18, 19]])
    edited = deepcopy(service.state.to_record())
    for operation, expected in (
        ("undo", unlocked), ("undo", locked), ("redo", unlocked), ("redo", edited),
    ):
        getattr(service, operation)()
        assert service.state.to_record() == expected


def test_unknown_unlock_does_not_change_revision_history_or_redo_branch():
    service = ProjectService()
    service.accept_layout(_layout(score=10))
    service.lock_main_aisle("A-MAIN")
    service.add_obstacle([[18, 18], [19, 18], [19, 19], [18, 19]])
    service.undo()
    before = deepcopy(service.state.to_record())
    undo_before = deepcopy(service.state.undo_stack)
    redo_before = deepcopy(service.state.redo_stack)
    assert service.unlock("does-not-exist") is None
    assert service.state.to_record() == before
    assert service.state.undo_stack == undo_before
    assert service.state.redo_stack == redo_before


def test_unlock_after_undo_creates_a_new_branch_and_keeps_previous_lock_snapshot():
    service = ProjectService()
    service.accept_layout(_layout(score=10))
    lock = service.lock_main_aisle("A-MAIN")
    locked = deepcopy(service.state.to_record())
    service.add_obstacle([[18, 18], [19, 18], [19, 19], [18, 19]])
    service.undo()
    service.unlock(lock.lock_id)
    unlocked = deepcopy(service.state.to_record())
    assert not service.state.redo_stack
    service.redo()
    assert service.state.to_record() == unlocked
    service.undo()
    assert service.state.to_record() == locked


@pytest.mark.parametrize("generation_id", [None, "foreign:1"])
def test_empty_project_rejects_late_result_without_indexing_missing_revision(generation_id):
    service = ProjectService()
    before = deepcopy(service.state.to_record())
    result = TaskResult(0, "", "accepted", _layout(score=10), generation_id=generation_id)
    assert service.apply_late_result(result) is False
    assert service.state.to_record() == before
    assert not service.state.undo_stack and not service.state.redo_stack


def test_empty_project_unknown_unlock_is_noop():
    service = ProjectService()
    before = deepcopy(service.state.to_record())
    assert service.unlock("missing") is None
    assert service.state.to_record() == before
