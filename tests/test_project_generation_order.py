"""Generation results and cancellation belong to one project request."""

from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
import threading
from types import SimpleNamespace

import pytest

import openparkcad.project_service as project_service
from openparkcad.project_service import ProjectService, TaskResult
from tests.test_layout_search import _layout


def _wait(event):
    assert event.wait(5), "controlled generation did not reach its event"


class _ControlledGenerator:
    def __init__(self, outcomes):
        self.outcomes = outcomes
        self.entered = [threading.Event() for _ in outcomes]
        self.release = [threading.Event() for _ in outcomes]
        self.dispatch = threading.Lock()
        self.index = 0

    def __call__(self, site, **kwargs):
        with self.dispatch:
            index = self.index
            self.index += 1
        self.entered[index].set()
        _wait(self.release[index])
        outcome = self.outcomes[index]
        if isinstance(outcome, Exception):
            raise outcome
        return replace(outcome, site=site)


@contextmanager
def _workers(service, generator):
    threads = []
    results = {}

    def start(name, **kwargs):
        def run():
            try:
                results[name] = service.regenerate(**kwargs)
            except Exception as exc:
                results[name] = exc
        thread = threading.Thread(target=run, name=name, daemon=True)
        threads.append(thread)
        thread.start()
        return thread

    try:
        yield start, results
    finally:
        for event in generator.release:
            event.set()
        for thread in threads:
            thread.join(5)
            assert not thread.is_alive(), "controlled worker did not stop"


def _join(thread):
    thread.join(5)
    assert not thread.is_alive(), "controlled worker did not finish"


def _service(generator, *, initial=None):
    service = ProjectService(generate_fn=generator)
    service.accept_layout(initial or _layout(score=10, stalls=2))
    return service


@pytest.mark.parametrize("older_outcome", ["valid", "invalid", "error", "conflict", "timeout"])
def test_newer_request_result_survives_every_older_completion(older_outcome, monkeypatch):
    older = _layout(score=20, stalls=1, valid=older_outcome != "invalid")
    if older_outcome == "error":
        older = RuntimeError("older generation failed")
    elif older_outcome == "conflict":
        older = replace(older, aisles=[replace(older.aisles[0], polygon=[(0, 0), (1, 0), (1, 1), (0, 1)])])
    newer = _layout(score=30, stalls=3)
    initial = None
    if older_outcome == "conflict":
        # A locked aisle must also satisfy the real site-boundary gate. The
        # general score fixture touches the default setback at y=0.
        newer = replace(newer, aisles=[replace(newer.aisles[0], polygon=[(8, 1), (12, 1), (12, 16), (8, 16)])])
        initial = replace(_layout(score=10, stalls=2), aisles=newer.aisles)
    generator = _ControlledGenerator([older, newer])
    service = _service(generator, initial=initial)
    if older_outcome == "conflict":
        service.lock_main_aisle("A-MAIN")
    if older_outcome == "timeout":
        calls = {}

        def clock():
            name = threading.current_thread().name
            calls[name] = calls.get(name, 0) + 1
            return 0.0 if calls[name] == 1 else 2.0

        monkeypatch.setattr(project_service, "time", SimpleNamespace(perf_counter=clock))
    with _workers(service, generator) as (start, results):
        older_thread = start("older", timeout_seconds=1 if older_outcome == "timeout" else None)
        _wait(generator.entered[0])
        newer_thread = start("newer")
        _wait(generator.entered[1])
        generator.release[1].set()
        _join(newer_thread)
        assert results["newer"].status == "accepted"
        accepted = deepcopy(service.state.to_record())
        history = deepcopy(service.state.undo_stack)
        generator.release[0].set()
        _join(older_thread)
        assert results["older"].status == "stale"
        assert results["older"].layout is service.last_accepted
        assert results["older"].generation_id != results["newer"].generation_id
        assert service.last_accepted.stall_count == 3
        assert service.state.to_record() == accepted
        assert service.state.undo_stack == history


def test_cancelled_old_request_cannot_cancel_retry_or_be_revived_by_it():
    generator = _ControlledGenerator([_layout(score=20, stalls=1), _layout(score=30, stalls=3)])
    service = _service(generator)
    with _workers(service, generator) as (start, results):
        older = start("older")
        _wait(generator.entered[0])
        service.cancel()
        newer = start("newer")
        _wait(generator.entered[1])
        generator.release[1].set()
        _join(newer)
        assert results["newer"].status == "accepted"
        generator.release[0].set()
        _join(older)
        assert results["older"].status == "stale"
        assert service.last_accepted.stall_count == 3


def test_older_completion_does_not_consume_the_newer_request_cancellation():
    generator = _ControlledGenerator([_layout(score=20, stalls=1), _layout(score=30, stalls=3), _layout(score=40)])
    service = _service(generator)
    before = deepcopy(service.state.to_record())
    history = deepcopy(service.state.undo_stack)
    with _workers(service, generator) as (start, results):
        older = start("older")
        _wait(generator.entered[0])
        newer = start("newer")
        _wait(generator.entered[1])
        service.cancel()
        generator.release[0].set()
        _join(older)
        assert results["older"].status == "stale"
        generator.release[1].set()
        _join(newer)
        assert results["newer"].status == "cancelled"
        assert service.state.to_record() == before
        assert service.state.undo_stack == history
        generator.release[2].set()
        assert service.regenerate().status == "accepted"


def test_older_completion_does_not_consume_idle_precancel_after_newer_finishes():
    generator = _ControlledGenerator([_layout(score=20, stalls=1), _layout(score=30, stalls=3), _layout(score=40)])
    service = _service(generator)
    with _workers(service, generator) as (start, results):
        older = start("older")
        _wait(generator.entered[0])
        newer = start("newer")
        _wait(generator.entered[1])
        generator.release[1].set()
        _join(newer)
        assert results["newer"].status == "accepted"
        service.cancel()
        generator.release[0].set()
        _join(older)
        assert results["older"].status == "stale"
        assert service.regenerate().status == "cancelled"
        assert not generator.entered[2].is_set()
        generator.release[2].set()
        assert service.regenerate().status == "accepted"


def test_cancellation_at_publication_gate_is_checked_again_inside_accept_lock(monkeypatch):
    generator = _ControlledGenerator([_layout(score=20, stalls=1)])
    service = _service(generator)
    before = deepcopy(service.state.to_record())
    history = deepcopy(service.state.undo_stack)
    gate_entered = threading.Event()
    gate_release = threading.Event()
    original = project_service.official_layout_errors

    def paused_gate(layout):
        errors = original(layout)
        gate_entered.set()
        _wait(gate_release)
        return errors

    monkeypatch.setattr(project_service, "official_layout_errors", paused_gate)
    with _workers(service, generator) as (start, results):
        try:
            thread = start("at-publication")
            generator.release[0].set()
            _wait(gate_entered)
            service.cancel()
            gate_release.set()
            _join(thread)
            assert results["at-publication"].status == "cancelled"
            assert results["at-publication"].generation_id is not None
            assert service.state.to_record() == before
            assert service.state.undo_stack == history
        finally:
            gate_release.set()


@pytest.mark.parametrize("status", ["accepted", "invalid", "error", "conflict", "timeout", "cancelled"])
def test_every_internal_terminal_result_has_a_generation_identity(status):
    layout = _layout(score=20, stalls=1, valid=status != "invalid")
    if status == "conflict":
        layout = replace(layout, aisles=[replace(layout.aisles[0], polygon=[(0, 0), (1, 0), (1, 1), (0, 1)])])

    def generate(site, **kwargs):
        if status == "error":
            raise RuntimeError("generation failed")
        return replace(layout, site=site)

    service = _service(generate)
    if status == "conflict":
        service.lock_main_aisle("A-MAIN")
    before = deepcopy(service.state.to_record())
    history = deepcopy(service.state.undo_stack)
    if status == "cancelled":
        service.cancel()
    result = service.regenerate(timeout_seconds=0 if status == "timeout" else None)
    assert result.status == status
    assert isinstance(result.generation_id, str) and result.generation_id.endswith(":1")
    if status != "accepted":
        assert service.state.to_record() == before
        assert service.state.undo_stack == history


@pytest.mark.parametrize("status", ["invalid", "error", "timeout", "cancelled"])
def test_failed_current_request_preserves_undo_and_redo_snapshots(status):
    def generate(site, **kwargs):
        if status == "error":
            raise RuntimeError("generation failed")
        return replace(_layout(score=20, valid=False), site=site)

    service = _service(generate)
    service.lock_main_aisle("A-MAIN")
    service.undo()
    before = deepcopy(service.state.to_record())
    undo_before = deepcopy(service.state.undo_stack)
    redo_before = deepcopy(service.state.redo_stack)
    if status == "cancelled":
        service.cancel()
    assert service.regenerate(timeout_seconds=0 if status == "timeout" else None).status == status
    assert service.state.to_record() == before
    assert service.state.undo_stack == undo_before
    assert service.state.redo_stack == redo_before


def test_idle_precancel_remains_one_shot_after_a_completed_request():
    service = _service(lambda site, **kwargs: replace(_layout(score=20), site=site))
    first = service.regenerate()
    service.cancel()
    skipped = service.regenerate()
    next_result = service.regenerate()
    assert first.status == next_result.status == "accepted"
    assert skipped.status == "cancelled"
    assert len({first.generation_id, skipped.generation_id, next_result.generation_id}) == 3


def test_replayed_and_untagged_results_cannot_replace_the_latest_session_result():
    jobs = iter([_layout(score=20, stalls=1), _layout(score=30, stalls=3)])
    service = _service(lambda site, **kwargs: replace(next(jobs), site=site))
    older = service.regenerate()
    newer = service.regenerate()
    before = deepcopy(service.state.to_record())
    history = deepcopy(service.state.undo_stack)
    assert not service.apply_late_result(older)
    assert not service.apply_late_result(replace(newer, generation_id=None))
    assert not service.apply_late_result(replace(newer, input_digest="wrong"))
    assert not service.apply_late_result(replace(newer, revision=newer.revision - 1))
    assert not service.apply_late_result(replace(newer, layout=_layout(score=0, valid=False)))
    assert service.state.accepted_layout == before["accepted_layout"]
    assert service.state.undo_stack == history
    assert service.apply_late_result(newer)
    assert service.last_accepted.stall_count == 3


def test_untagged_results_are_compatible_only_before_the_first_generation_session():
    service = _service(lambda site, **kwargs: replace(_layout(score=20), site=site))
    latest = service.state.revisions[-1]
    legacy = TaskResult(latest.revision, latest.input_digest, "accepted", _layout(score=15, stalls=1))
    assert service.apply_late_result(legacy)
    assert service.regenerate().status == "accepted"
    service.add_obstacle([[18, 18], [19, 18], [19, 19], [18, 19]])
    latest = service.state.revisions[-1]
    untagged = TaskResult(latest.revision, latest.input_digest, "accepted", _layout(score=25, stalls=3))
    assert not service.apply_late_result(untagged)


def test_result_identity_cannot_collide_between_independent_services():
    first = _service(lambda site, **kwargs: replace(_layout(score=20, stalls=1), site=site))
    second = _service(lambda site, **kwargs: replace(_layout(score=30, stalls=3), site=site))
    first_result = first.regenerate()
    second_result = second.regenerate()
    assert first_result.revision == second_result.revision
    assert first_result.input_digest == second_result.input_digest
    assert first_result.generation_id != second_result.generation_id
    before = deepcopy(second.state.to_record())
    assert not second.apply_late_result(first_result)
    assert second.state.to_record() == before


def test_cancelled_session_cannot_be_resurrected_through_late_result():
    service = _service(lambda site, **kwargs: replace(_layout(score=20), site=site))
    service.cancel()
    cancelled = service.regenerate()
    before = deepcopy(service.state.to_record())
    resurrected = replace(cancelled, status="accepted", layout=_layout(score=30, stalls=3))
    assert not service.apply_late_result(resurrected)
    assert service.state.to_record() == before


def test_project_edit_while_generation_runs_makes_its_result_stale():
    generator = _ControlledGenerator([_layout(score=20, stalls=1)])
    service = _service(generator)
    with _workers(service, generator) as (start, results):
        thread = start("old-input")
        _wait(generator.entered[0])
        service.add_obstacle([[18, 18], [19, 18], [19, 19], [18, 19]])
        edited = deepcopy(service.state.to_record())
        generator.release[0].set()
        _join(thread)
        assert results["old-input"].status == "stale"
        assert service.state.to_record() == edited


def test_generator_cannot_mutate_the_saved_input_through_its_site_metadata():
    layout = _layout(score=10)
    layout = replace(layout, site=replace(layout.site, metadata={"nested": {"rows": [1]}}))

    def generate(site, **kwargs):
        site.metadata["nested"]["rows"].append(2)
        return replace(_layout(score=20), site=site)

    service = ProjectService(generate_fn=generate)
    service.accept_layout(layout)
    stored_site = deepcopy(service.state.revisions[-1].site)
    assert service.regenerate().status == "accepted"
    assert service.state.revisions[-1].site == stored_site
