"""Revision digests and undo snapshots refer to detached input payloads."""

from copy import deepcopy

import pytest

from openparkcad.layout_locks import lock_from_aisle
from openparkcad.project_model import input_digest, load_project, save_project, site_dict_from_layout
from openparkcad.project_service import ProjectService
from tests.test_layout_search import _layout


def _assert_revision_digests(state):
    for revision in state.revisions:
        assert revision.input_digest == input_digest(revision.site, revision.locks)


def _mutable_ids(value):
    if isinstance(value, dict):
        return {id(value)} | set().union(*(_mutable_ids(item) for item in value.values()))
    if isinstance(value, list | tuple):
        own = {id(value)} if isinstance(value, list) else set()
        return own | set().union(*(_mutable_ids(item) for item in value))
    return set()


@pytest.mark.parametrize("mutation", ["append", "clear", "record", "geometry"])
def test_accept_layout_detaches_caller_locks_and_explicit_site(mutation):
    layout = _layout(score=10)
    site = site_dict_from_layout(layout)
    locks = [lock_from_aisle(layout.aisles[0]).to_record()]
    service = ProjectService()
    service.accept_layout(layout, site=site, locks=locks)
    before = deepcopy(service.state.to_record())
    assert not (_mutable_ids([site, locks]) & _mutable_ids(service.state.revisions[0].site))
    assert not (_mutable_ids(locks) & _mutable_ids(service.state.revisions[0].locks))
    site["site"]["boundary"]["points"][0][0] = 999
    if mutation == "append":
        locks.append({"lock_id": "external", "kind": "entrance", "object_id": "other"})
    elif mutation == "clear":
        locks.clear()
    elif mutation == "record":
        locks[0]["heading_degrees"] = 999
    else:
        locks[0]["geometry"][0][0] = 999
    assert service.state.to_record() == before
    assert service.state.undo_stack[-1] == before
    _assert_revision_digests(service.state)


def test_second_acceptance_detaches_inherited_locks_from_previous_revision():
    layout = _layout(score=10)
    service = ProjectService()
    service.accept_layout(layout, locks=[lock_from_aisle(layout.aisles[0]).to_record()])
    service.accept_layout(layout)
    first, second = service.state.revisions
    second_before = deepcopy(second)
    snapshot_before = deepcopy(service.state.undo_stack[-1])
    assert not (_mutable_ids([first.site, first.locks]) & _mutable_ids([second.site, second.locks]))
    first.locks[0]["geometry"][0][0] = 999
    first.locks.clear()
    assert second == second_before
    assert service.state.undo_stack[-1] == snapshot_before
    assert second.input_digest == input_digest(second.site, second.locks)


@pytest.mark.parametrize("mutation", ["point", "append", "clear"])
def test_obstacle_input_mutation_preserves_revision_and_undo_redo(mutation):
    service = ProjectService()
    service.accept_layout(_layout(score=10))
    polygon = [[18, 18], [19, 18], [19, 19], [18, 19]]
    service.add_obstacle(polygon)
    expected = deepcopy(service.state.to_record())
    if mutation == "point":
        polygon[0][0] = 999
    elif mutation == "append":
        polygon.append([999, 999])
    else:
        polygon.clear()
    assert service.state.to_record() == expected
    assert service.state.undo_stack[-1] == expected
    _assert_revision_digests(service.state)
    service.lock_main_aisle("A-MAIN")
    edited = deepcopy(service.state.to_record())
    service.undo()
    assert service.state.to_record() == expected
    _assert_revision_digests(service.state)
    service.redo()
    assert service.state.to_record() == edited
    _assert_revision_digests(service.state)


def test_new_revisions_detach_shared_site_and_existing_lock_records():
    service = ProjectService()
    service.accept_layout(_layout(score=10))
    lock = service.lock_main_aisle("A-MAIN")
    service.add_obstacle([[18, 18], [19, 18], [19, 19], [18, 19]])
    service.unlock(lock.lock_id)
    service.lock_main_aisle("A-MAIN")
    revisions = service.state.revisions
    for index, revision in enumerate(revisions):
        mutable = _mutable_ids([revision.site, revision.locks])
        for previous in revisions[:index]:
            assert not (mutable & _mutable_ids([previous.site, previous.locks]))
    latest_before = deepcopy(revisions[-1])
    undo_before = deepcopy(service.state.undo_stack)
    revisions[1].site["site"]["boundary"]["points"][0][0] = 999
    revisions[1].locks[0]["geometry"][0][0] = 999
    revisions[1].locks.clear()
    assert revisions[-1] == latest_before
    assert service.state.undo_stack == undo_before
    assert revisions[-1].input_digest == input_digest(revisions[-1].site, revisions[-1].locks)


def _locked_service():
    service = ProjectService()
    service.accept_layout(_layout(score=10, stalls=2))
    lock = service.lock_main_aisle("A-MAIN")
    return service, lock.lock_id


def _reopened_service(tmp_path):
    service, lock_id = _locked_service()
    path = tmp_path / "project.json"
    save_project(service.state, path)
    loaded = ProjectService(load_project(path))
    assert loaded.state.to_record() == service.state.to_record()
    assert loaded.state.undo_stack == [] and loaded.state.redo_stack == []
    return loaded, lock_id


def _input_edit(service, lock_id, operation):
    if operation == "accept_layout":
        service.accept_layout(_layout(score=20, stalls=1))
    elif operation == "add_obstacle":
        service.add_obstacle([[18, 18], [19, 18], [19, 19], [18, 19]])
    elif operation == "lock_main_aisle":
        service.lock_main_aisle("A-MAIN")
    elif operation == "lock_stall_group":
        service.lock_stall_group([stall.id for stall in service.last_accepted.stalls], lock_id="loaded-group")
    else:
        assert operation == "unlock"
        service.unlock(lock_id)


@pytest.mark.parametrize("operation", [
    "accept_layout", "add_obstacle", "lock_main_aisle", "lock_stall_group", "unlock",
])
def test_first_input_edit_of_reopened_project_can_undo_and_redo(tmp_path, operation):
    service, lock_id = _reopened_service(tmp_path)
    before = deepcopy(service.state.to_record())
    _input_edit(service, lock_id, operation)
    edited = deepcopy(service.state.to_record())
    assert edited["current_revision"] == before["current_revision"] + 1
    assert len(service.state.undo_stack) == 2
    assert service.state.undo_stack[0] == before
    assert service.state.undo_stack[1] == edited
    assert not (_mutable_ids(service.state.undo_stack[0]) & _mutable_ids(service.state.to_record()))
    _assert_revision_digests(service.state)
    service.undo()
    assert service.state.to_record() == before
    assert service.last_accepted.stall_count == len(before["accepted_layout"]["stalls"])
    _assert_revision_digests(service.state)
    service.redo()
    assert service.state.to_record() == edited
    assert service.last_accepted.stall_count == len(edited["accepted_layout"]["stalls"])
    _assert_revision_digests(service.state)


def test_reopened_pre_edit_history_is_detached_from_later_state_mutations(tmp_path):
    service, _ = _reopened_service(tmp_path)
    before = deepcopy(service.state.to_record())
    service.add_obstacle([[18, 18], [19, 18], [19, 19], [18, 19]])
    service.state.revisions[0].site["site"]["boundary"]["points"][0][0] = 999
    service.state.revisions[-1].locks[0]["geometry"][0][0] = 999
    service.state.accepted_layout["stalls"][0]["polygon"][0][0] = 999
    assert service.state.undo_stack[0] == before
    service.undo()
    assert service.state.to_record() == before
    _assert_revision_digests(service.state)


@pytest.mark.parametrize("loaded", [False, True])
def test_unknown_unlock_keeps_empty_or_populated_history_unchanged(tmp_path, loaded):
    if loaded:
        service, _ = _reopened_service(tmp_path)
    else:
        service, _ = _locked_service()
        service.add_obstacle([[18, 18], [19, 18], [19, 19], [18, 19]])
        service.undo()
    before = deepcopy(service.state.to_record())
    undo_stack, redo_stack = service.state.undo_stack, service.state.redo_stack
    undo_records, redo_records = list(undo_stack), list(redo_stack)
    undo_before, redo_before = deepcopy(undo_stack), deepcopy(redo_stack)
    assert service.unlock("missing") is None
    assert service.state.to_record() == before
    assert service.state.undo_stack is undo_stack and service.state.redo_stack is redo_stack
    assert undo_stack == undo_before and redo_stack == redo_before
    assert all(current is previous for current, previous in zip(undo_stack, undo_records))
    assert all(current is previous for current, previous in zip(redo_stack, redo_records))


@pytest.mark.parametrize("operation", ["accept_layout", "add_obstacle"])
def test_failed_digest_does_not_seed_reopened_history_or_publish_revision(tmp_path, operation):
    service, _ = _reopened_service(tmp_path)
    before = deepcopy(service.state.to_record())
    with pytest.raises(TypeError, match="not JSON serializable"):
        if operation == "accept_layout":
            site = site_dict_from_layout(_layout(score=20))
            site["metadata"]["invalid"] = {1, 2}
            service.accept_layout(_layout(score=20), site=site)
        else:
            service.add_obstacle([[18, 18], [19, 18], [{1, 2}, 19]])
    assert service.state.to_record() == before
    assert service.state.undo_stack == [] and service.state.redo_stack == []
    _assert_revision_digests(service.state)


@pytest.mark.parametrize("operation", [
    "accept_layout", "add_obstacle", "lock_main_aisle", "lock_stall_group", "unlock",
])
def test_input_edit_preserves_populated_history_and_supersedes_redo_branch(operation):
    service, lock_id = _locked_service()
    service.add_obstacle([[18, 18], [19, 18], [19, 19], [18, 19]])
    service.undo()
    before = deepcopy(service.state.to_record())
    undo_stack, redo_stack = service.state.undo_stack, service.state.redo_stack
    undo_records = list(undo_stack)
    assert redo_stack
    _input_edit(service, lock_id, operation)
    edited = deepcopy(service.state.to_record())
    assert service.state.undo_stack is undo_stack and service.state.redo_stack is redo_stack
    assert len(undo_stack) == len(undo_records) + 1
    assert all(current is previous for current, previous in zip(undo_stack, undo_records))
    assert not redo_stack
    service.redo()
    assert service.state.to_record() == edited
    service.undo()
    assert service.state.to_record() == before
    _assert_revision_digests(service.state)
    service.redo()
    assert service.state.to_record() == edited
    _assert_revision_digests(service.state)
