"""Stall-group requests select all requested IDs before publishing a revision."""

from copy import deepcopy
from dataclasses import replace

import pytest

from openparkcad.layout_locks import lock_from_stalls
from openparkcad.project_model import current_locks, input_digest, load_project, save_project
from openparkcad.project_service import ProjectService
from tests.test_stall_group_members import _group_layout


def _assert_rejected_without_changes(service, requested, message):
    state = service.state
    revisions = state.revisions
    undo_stack, redo_stack = state.undo_stack, state.redo_stack
    undo_entries, redo_entries = list(undo_stack), list(redo_stack)
    last_accepted = service.last_accepted
    layout_before = deepcopy(last_accepted)
    before = deepcopy((state.to_record(), undo_stack, redo_stack))
    request_before = deepcopy(requested)
    with pytest.raises(ValueError) as error:
        service.lock_stall_group(requested, lock_id="invalid-selection")
    assert str(error.value) == message
    assert requested == request_before
    assert service.state is state and state.revisions is revisions
    assert state.undo_stack is undo_stack and state.redo_stack is redo_stack
    assert (state.to_record(), undo_stack, redo_stack) == before
    assert all(current is previous for current, previous in zip(undo_stack, undo_entries))
    assert all(current is previous for current, previous in zip(redo_stack, redo_entries))
    assert service.last_accepted is last_accepted and service.last_accepted == layout_before


def _accepted_service(tmp_path, history, *, empty_layout=False):
    layout = _group_layout()
    service = ProjectService()
    service.accept_layout(replace(layout, stalls=[]) if empty_layout else layout)
    if history == "loaded":
        path = tmp_path / "loaded-project.json"
        save_project(service.state, path)
        service = ProjectService(load_project(path))
        assert service.state.undo_stack == [] and service.state.redo_stack == []
    elif history == "redo":
        service.add_obstacle([[18, 18], [19, 18], [19, 19], [18, 19]])
        service.undo()
        assert service.state.redo_stack
    else:
        assert history == "fresh"
    assert service.last_accepted is not None
    return service


@pytest.mark.parametrize("requested", [[], ["missing"], ["P-000", "missing"], [[]]])
def test_no_accepted_layout_rejection_precedes_request_validation(requested):
    _assert_rejected_without_changes(ProjectService(), requested, "no accepted layout to lock")


@pytest.mark.parametrize("history", ["fresh", "loaded", "redo"])
@pytest.mark.parametrize("requested,message", [
    ([], "stall_group lock requires at least one stall"),
    (["missing"], "stall missing not in accepted layout"),
    (["missing", "other", "missing"], "stall missing not in accepted layout"),
    (["P-000", "missing"], "stall missing not in accepted layout"),
    (["missing", "P-000"], "stall missing not in accepted layout"),
    (["P-001", "missing", "P-000"], "stall missing not in accepted layout"),
    (["P-000", "P-001", "missing"], "stall missing not in accepted layout"),
    (["z-missing", "P-000", "a-missing", "z-missing"], "stall z-missing not in accepted layout"),
])
def test_empty_or_missing_requests_preserve_project_and_all_history(tmp_path, history, requested, message):
    service = _accepted_service(tmp_path, history)
    assert [stall.id for stall in service.last_accepted.stalls] == ["P-000", "P-001"]
    _assert_rejected_without_changes(service, requested, message)


@pytest.mark.parametrize("history", ["fresh", "loaded"])
@pytest.mark.parametrize("requested,message", [
    ([], "stall_group lock requires at least one stall"),
    (["P-000"], "stall P-000 not in accepted layout"),
    (["other", "missing"], "stall other not in accepted layout"),
])
def test_empty_accepted_layout_rejects_requests_without_publication(tmp_path, history, requested, message):
    service = _accepted_service(tmp_path, history, empty_layout=True)
    assert service.last_accepted.stalls == []
    _assert_rejected_without_changes(service, requested, message)


@pytest.mark.parametrize("reverse_layout", [False, True])
@pytest.mark.parametrize("requested", [
    ["P-000", "P-001"], ["P-001", "P-000"],
    ["P-000", "P-000"], ["P-001", "P-000", "P-001", "P-000"],
    ["P-000"], ["P-001"],
])
def test_valid_selection_matches_complete_native_leaf_and_layout_member_order(reverse_layout, requested):
    layout = _group_layout()
    if reverse_layout:
        layout = replace(layout, stalls=list(reversed(layout.stalls)))
    service = ProjectService()
    service.accept_layout(layout)
    before = deepcopy(service.state.to_record())
    request_before = list(requested)
    selected = [stall for stall in layout.stalls if stall.id in requested]
    project_id = service.state.object_ids[requested[0]]
    expected = lock_from_stalls(selected, lock_id="selection", project_object_id=project_id)

    actual = service.lock_stall_group(requested, lock_id="selection")

    assert requested == request_before
    assert actual.to_record() == expected.to_record()
    assert actual.object_id == actual.project_object_id == project_id
    assert [member.object_id for member in actual.members] == (
        [stall.id for stall in selected] if len(selected) > 1 else []
    )
    assert len(selected) == len(set(requested))
    assert current_locks(service.state) == [expected]
    assert service.state.current_revision == before["current_revision"] + 1
    assert service.state.revisions[-1].locks == [expected.to_record()]
    assert service.state.undo_stack[-2] == before
    assert service.state.undo_stack[-1] == service.state.to_record()
    assert service.last_accepted is layout
    for revision in service.state.revisions:
        assert revision.input_digest == input_digest(revision.site, revision.locks)


def test_valid_selection_keeps_first_request_identity_fallback():
    layout = _group_layout()
    service = ProjectService()
    service.accept_layout(layout)
    requested = [layout.stalls[1].id, layout.stalls[0].id]
    del service.state.object_ids[requested[0]]
    expected = lock_from_stalls(layout.stalls, lock_id="fallback", project_object_id=requested[0])
    actual = service.lock_stall_group(requested, lock_id="fallback")
    assert actual.to_record() == expected.to_record()
    assert actual.object_id == actual.project_object_id == requested[0]
    assert current_locks(service.state) == [expected]


@pytest.mark.parametrize("requested", [
    ["P-000", "P-001"], ["P-001", "P-000"], ["P-001", "P-000", "P-001"],
])
def test_loaded_first_group_edit_undo_redo_and_reopen_keep_complete_members(tmp_path, requested):
    service = _accepted_service(tmp_path, "loaded")
    before = deepcopy(service.state.to_record())
    selected = service.last_accepted.stalls
    expected = lock_from_stalls(
        selected, lock_id="loaded-group", project_object_id=service.state.object_ids[requested[0]],
    )
    service.lock_stall_group(requested, lock_id="loaded-group")
    edited = deepcopy(service.state.to_record())
    assert current_locks(service.state) == [expected]
    assert len(service.state.undo_stack) == 2
    assert service.state.undo_stack == [before, edited]
    assert service.state.redo_stack == []

    service.undo()
    assert service.state.to_record() == before
    assert current_locks(service.state) == []
    assert [stall.id for stall in service.last_accepted.stalls] == [stall.id for stall in selected]
    service.redo()
    assert service.state.to_record() == edited
    assert current_locks(service.state) == [expected]
    assert [member.object_id for member in current_locks(service.state)[0].members] == [
        stall.id for stall in selected
    ]
    for revision in service.state.revisions:
        assert revision.input_digest == input_digest(revision.site, revision.locks)

    path = tmp_path / "edited-project.json"
    save_project(service.state, path)
    reopened = ProjectService(load_project(path))
    assert reopened.state.to_record() == edited
    assert current_locks(reopened.state) == [expected]
