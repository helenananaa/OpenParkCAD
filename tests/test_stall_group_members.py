"""New multi-stall locks preserve every member while old records still load."""

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from jsonschema import Draft202012Validator

import openparkcad.ladder_repair as ladder_repair
from openparkcad.layout_locks import (
    LayoutLock,
    lock_from_stalls,
    lock_site_conflicts,
    locks_satisfied,
    overlay_locked_stalls,
    parse_lock,
    site_with_generation_locks,
)
from openparkcad.models import ParkingAisle, ParkingStall, site_from_dict
from openparkcad.project_model import current_locks, load_project, save_project
from openparkcad.project_service import ProjectService, TaskResult
from openparkcad.road_network_config import RepairConfig
from tests.road_traversal_support import through_layout
from tests.test_layout_search import _layout


def _group_layout():
    layout = _layout(score=10, stalls=2)
    accessible = replace(layout.site.stall, id="accessible-90")
    stalls = [
        replace(layout.stalls[0], polygon=[(1, 1), (3.5, 1), (3.5, 6), (1, 6)],
                stall_type_id=layout.site.stall.id, aisle_side="left"),
        replace(layout.stalls[1], polygon=[(1, 9), (3.5, 9), (3.5, 14), (1, 14)],
                stall_type_id=accessible.id, aisle_side="right"),
    ]
    return replace(layout, site=replace(layout.site, stall_candidates=(layout.site.stall, accessible)), stalls=stalls)


def _group_lock(layout):
    return lock_from_stalls(layout.stalls, lock_id="group", project_object_id="stable-group")


def test_complete_group_record_roundtrips_and_detaches_member_geometry():
    layout = _group_layout()
    lock = _group_lock(layout)
    assert [member.object_id for member in lock.members] == [stall.id for stall in layout.stalls]
    assert [member.stall_type_id for member in lock.members] == [stall.stall_type_id for stall in layout.stalls]
    record = lock.to_record()
    before = deepcopy(record)
    parsed = parse_lock(record)
    assert parsed == lock
    layout.stalls[1].polygon[0] = (999, 999)
    record["members"][1]["geometry"][0][0] = 999
    assert lock.to_record() == before
    assert parsed.to_record() == before
    parsed.to_record()["members"][1]["geometry"][0][0] = 999
    assert parsed.to_record() == before


def test_save_load_keeps_one_group_lock_and_unlocks_all_members(tmp_path):
    layout = _group_layout()
    service = ProjectService()
    service.accept_layout(layout)
    lock = service.lock_stall_group([stall.id for stall in layout.stalls], lock_id="group")
    assert len(service.state.revisions[-1].locks) == 1
    assert len(service.state.revisions[-1].locks[0]["members"]) == 2
    schema = json.loads((Path(__file__).resolve().parents[1] / "schema/openparkcad-project.schema.json").read_text())
    Draft202012Validator(schema).validate(service.state.to_record())
    path = tmp_path / "project.json"
    save_project(service.state, path)
    reopened = ProjectService(load_project(path))
    assert current_locks(reopened.state) == [lock]
    assert locks_satisfied(reopened.last_accepted, [lock]) == (True, [])
    reopened.unlock(lock.lock_id)
    assert current_locks(reopened.state) == []
    reopened.undo()
    assert current_locks(reopened.state) == [lock]
    reopened.redo()
    assert current_locks(reopened.state) == []


@pytest.mark.parametrize("failure", ["moved", "deleted", "type"])
def test_nonfirst_member_movement_deletion_and_type_changes_fail(failure):
    layout = _group_layout()
    lock = _group_lock(layout)
    if failure == "deleted":
        changed = replace(layout, stalls=layout.stalls[:1])
    else:
        second = layout.stalls[1]
        if failure == "moved":
            second = replace(second, polygon=[(x + 8, y) for x, y in second.polygon])
        else:
            second = replace(second, stall_type_id=layout.stalls[0].stall_type_id)
        changed = replace(layout, stalls=[layout.stalls[0], second])
    ok, conflicts = locks_satisfied(changed, [lock])
    assert not ok
    assert [item["member_id"] for item in conflicts] == [layout.stalls[1].id]
    assert conflicts[0]["reason"] == (
        "locked_stall_group_type_changed" if failure == "type" else "locked_stall_group_moved_or_missing"
    )


@pytest.mark.parametrize("renumbering", ["new_ids", "swapped_ids"])
def test_group_matches_renumbered_geometry_and_type(renumbering):
    layout = _group_layout()
    lock = _group_lock(layout)
    if renumbering == "new_ids":
        changed = [replace(stall, id=f"new-{index}") for index, stall in enumerate(layout.stalls)]
    else:
        changed = [replace(stall, id=layout.stalls[1 - index].id) for index, stall in enumerate(layout.stalls)]
    renumbered = replace(layout, stalls=list(reversed(changed)))
    assert locks_satisfied(renumbered, [lock]) == (True, [])
    assert overlay_locked_stalls(renumbered, [lock]) is renumbered
    wrong_type = replace(renumbered, stalls=[replace(stall, stall_type_id="changed") for stall in renumbered.stalls])
    assert not locks_satisfied(wrong_type, [lock])[0]


def test_one_result_stall_cannot_satisfy_two_group_members():
    layout = _group_layout()
    second = replace(layout.stalls[0], id=layout.stalls[1].id)
    locked = replace(layout, stalls=[layout.stalls[0], second])
    lock = _group_lock(locked)
    reduced = replace(locked, stalls=locked.stalls[:1])
    ok, conflicts = locks_satisfied(reduced, [lock])
    assert not ok and [item["member_id"] for item in conflicts] == [second.id]
    overlaid = overlay_locked_stalls(reduced, [lock])
    assert len(overlaid.stalls) == 2
    assert len({stall.id for stall in overlaid.stalls}) == 2
    assert locks_satisfied(overlaid, [lock]) == (True, [])


@pytest.mark.parametrize("served_aisle_exists", [False, True])
def test_overlay_restores_each_member_type_pose_and_existing_aisle(served_aisle_exists):
    layout = _group_layout()
    layout = replace(layout, stalls=[layout.stalls[0], replace(layout.stalls[1], served_by_aisle_id="A-BRANCH")])
    lock = _group_lock(layout)
    aisles = layout.aisles
    if served_aisle_exists:
        aisles = [*aisles, ParkingAisle("A-BRANCH", [(6, 8), (8, 8), (8, 15), (6, 15)], 90, role="branch")]
    empty = replace(layout, stalls=[], aisles=aisles)
    restored = overlay_locked_stalls(empty, [lock])
    assert empty.stalls == []
    assert len(restored.stalls) == 2
    assert locks_satisfied(restored, [lock]) == (True, [])
    for member, stall in zip(lock.members, restored.stalls):
        assert stall.id == member.object_id
        assert stall.polygon == member.geometry
        assert stall.stall_type_id == member.stall_type_id
        assert stall.angle_degrees == member.angle_degrees
        assert stall.aisle_side == member.aisle_side
    assert restored.stalls[1].served_by_aisle_id == ("A-BRANCH" if served_aisle_exists else "A-MAIN")
    restored.stalls[1].polygon[0] = (999, 999)
    assert lock.members[1].geometry[0] != (999, 999)


def test_overlay_replaces_wrong_type_at_locked_geometry_without_duplicate_stall():
    layout = _group_layout()
    lock = _group_lock(layout)
    changed = replace(layout, stalls=[layout.stalls[0], replace(layout.stalls[1], stall_type_id="changed")])
    restored = overlay_locked_stalls(changed, [lock])
    assert len(restored.stalls) == 2
    assert changed.stalls[1].stall_type_id == "changed"
    assert restored.stalls[1].stall_type_id == lock.members[1].stall_type_id
    assert locks_satisfied(restored, [lock]) == (True, [])


def test_overlay_allocates_distinct_ids_when_unrelated_stall_uses_a_member_id():
    layout = _group_layout()
    lock = _group_lock(layout)
    unrelated = replace(layout.stalls[1], polygon=[(15, 9), (17.5, 9), (17.5, 14), (15, 14)])
    incomplete = replace(layout, stalls=[layout.stalls[0], unrelated])
    restored = overlay_locked_stalls(incomplete, [lock])
    assert len(restored.stalls) == 3
    assert len({stall.id for stall in restored.stalls}) == 3
    assert restored.stalls[-1].id.startswith(f"{lock.members[1].object_id}-locked-")
    assert locks_satisfied(restored, [lock]) == (True, [])


def test_mixed_typed_and_legacy_overlay_updates_its_member_id_index():
    layout = _group_layout()
    first_group = _group_lock(layout)
    legacy_stall = ParkingStall("legacy", [(15, 1), (17.5, 1), (17.5, 6), (15, 6)], 90,
                               served_by_aisle_id="A-MAIN", stall_type_id=layout.site.stall.id)
    fourth = replace(legacy_stall, id="fourth", polygon=[(15, 9), (17.5, 9), (17.5, 14), (15, 14)])
    legacy = lock_from_stalls([legacy_stall], lock_id="legacy", project_object_id=legacy_stall.id)
    second_group = lock_from_stalls([legacy_stall, fourth], lock_id="second-group", project_object_id="second-group")
    restored = overlay_locked_stalls(replace(layout, stalls=[]), [first_group, legacy, second_group])
    assert len(restored.stalls) == 4
    assert len({stall.id for stall in restored.stalls}) == 4
    assert locks_satisfied(restored, [first_group, legacy, second_group]) == (True, [])


@pytest.mark.parametrize("failure", ["boundary", "obstacle"])
def test_site_conflicts_cover_nonfirst_member(failure):
    layout = _group_layout()
    lock = _group_lock(layout)
    if failure == "boundary":
        site = replace(layout.site, boundary=[(0, 0), (20, 0), (20, 8), (0, 8)])
    else:
        site = replace(layout.site, obstacles=[layout.stalls[1].polygon])
    conflicts = lock_site_conflicts(replace(layout, site=site), [lock])
    assert [item["member_id"] for item in conflicts] == [layout.stalls[1].id]
    assert conflicts[0]["reason"] == "locked_geometry_conflicts_with_site"


def test_members_are_authoritative_when_compatibility_geometry_is_absent():
    layout = _group_layout()
    record = _group_lock(layout).to_record()
    record["geometry"] = None
    lock = parse_lock(record)
    assert locks_satisfied(layout, [lock]) == (True, [])
    assert len(overlay_locked_stalls(replace(layout, stalls=[]), [lock]).stalls) == 2
    assert lock_site_conflicts(layout, [lock]) == []


@pytest.mark.parametrize("path", ["regenerate", "late_result"])
@pytest.mark.parametrize("outcome", ["unchanged", "moved", "deleted", "type", "obstacle"])
def test_project_acceptance_keeps_or_rejects_the_complete_group(path, outcome):
    layout = _group_layout()
    service = ProjectService()
    service.accept_layout(layout)
    service.lock_stall_group([stall.id for stall in layout.stalls], lock_id="group")
    if outcome == "obstacle":
        service.add_obstacle([list(point) for point in layout.stalls[1].polygon])
    latest = service.state.revisions[-1]
    candidate = replace(layout, site=site_from_dict(latest.site))
    if outcome == "deleted":
        candidate = replace(candidate, stalls=candidate.stalls[:1])
    elif outcome in {"moved", "type"}:
        second = candidate.stalls[1]
        if outcome == "moved":
            second = replace(second, polygon=[(x + 8, y) for x, y in second.polygon])
        else:
            second = replace(second, stall_type_id="changed")
        candidate = replace(candidate, stalls=[candidate.stalls[0], second])
    before = deepcopy(service.state.to_record())
    undo_before = deepcopy(service.state.undo_stack)
    if path == "regenerate":
        service._generate = lambda site, **kwargs: replace(candidate, site=site)
        result = service.regenerate()
        accepted = result.status == "accepted"
        if not accepted:
            assert result.status == "conflict" and result.layout is layout
    else:
        accepted = service.apply_late_result(TaskResult(latest.revision, latest.input_digest, "accepted", candidate))
    assert accepted is (outcome == "unchanged")
    if accepted:
        assert len(service.last_accepted.stalls) == 2
        assert locks_satisfied(service.last_accepted, current_locks(service.state)) == (True, [])
    else:
        assert service.last_accepted is layout
        assert service.state.to_record() == before
        assert service.state.undo_stack == undo_before


@pytest.mark.parametrize("renumbered", [False, True])
def test_ladder_repair_pins_all_members_and_rejects_deleting_a_nonfirst_member(monkeypatch, renumbered):
    second = ParkingStall("P-002", [(29, 8), (31.6, 8), (31.6, 13.4), (29, 13.4)], 90,
                          served_by_aisle_id="A-MAIN", stall_type_id="standard-perpendicular")
    layout = through_layout(extra_stall=second, time_budget_seconds=30)
    layout = replace(layout, generation_mode="parallel_ladder",
                     site=replace(layout.site, boundary=[(-1, -1), (41, -1), (41, 21), (-1, 21)]))
    lock = _group_lock(layout)
    layout = replace(layout, site=site_with_generation_locks(layout.site, [lock]))
    if renumbered:
        layout = replace(layout, stalls=[replace(stall, id=f"new-{index}") for index, stall in enumerate(layout.stalls)])

    def blocked(current, stall, *args):
        other = next(item.id for item in current.stalls if item.id != stall.id)
        return SimpleNamespace(valid=False, reason="swept_path_intersects_obstacle",
                               details={"blocking_stall_ids": [other]})

    monkeypatch.setattr(ladder_repair, "parking_motion_for_stall", blocked)
    result, report = ladder_repair.repair_ladder_layout(
        layout, RepairConfig(enabled=True, max_rounds=1, time_budget_seconds=30, min_retained_stalls=1),
    )
    assert report["pinned_stall_ids"] == sorted(stall.id for stall in layout.stalls)
    assert report["status"] == "failed" and not report["accepted"]
    assert report["rounds"][0]["selector"]["status"] == "infeasible_locked_conflicts"
    assert result.stalls == layout.stalls


@pytest.mark.parametrize("members", [None, [], {}, "legacy", [None], [{}]])
def test_explicit_invalid_or_empty_members_do_not_fall_back_to_legacy(members):
    layout = _group_layout()
    record = lock_from_stalls(layout.stalls[:1], lock_id="old", project_object_id="old-group").to_record()
    record["members"] = members
    with pytest.raises(ValueError):
        parse_lock(record)


@pytest.mark.parametrize("field,value", [
    ("object_id", ""), ("object_id", None), ("object_id", 3),
    ("geometry", None), ("geometry", [[0, 0], [1, 1]]),
    ("geometry", [[0, 0], [1, 1], [2, 2]]),
    ("geometry", [[0, 0], [1, float("nan")], [1, 1]]),
    ("geometry", [[0, 0], [1, float("inf")], [1, 1]]),
    ("geometry", [[0, 0, 1], [1, 0], [1, 1]]),
    ("stall_type_id", 3), ("angle_degrees", float("nan")),
    ("served_by_aisle_id", {}), ("aisle_side", []),
])
def test_invalid_member_fields_are_rejected(field, value):
    record = _group_lock(_group_layout()).to_record()
    record["members"][1][field] = value
    with pytest.raises(ValueError):
        parse_lock(record)


def test_duplicate_member_ids_and_members_on_other_lock_kinds_are_rejected():
    record = _group_lock(_group_layout()).to_record()
    record["members"][1]["object_id"] = record["members"][0]["object_id"]
    with pytest.raises(ValueError, match="distinct"):
        parse_lock(record)
    record = _group_lock(_group_layout()).to_record()
    record["kind"] = "main_aisle"
    with pytest.raises(ValueError):
        parse_lock(record)


def test_singleton_and_legacy_json_keep_existing_renumbering_contract(tmp_path):
    layout = _group_layout()
    lock = lock_from_stalls(layout.stalls[:1], lock_id="old", project_object_id="old-group")
    assert lock.members == () and "members" not in lock.to_record()
    legacy = parse_lock(json.loads(json.dumps(lock.to_record())))
    renumbered = replace(layout, stalls=[replace(layout.stalls[0], id="renumbered", stall_type_id=None)])
    assert locks_satisfied(renumbered, [legacy]) == (True, [])
    assert legacy.to_record() == lock.to_record()
    service = ProjectService()
    service.accept_layout(layout, locks=[legacy.to_record()])
    path = tmp_path / "legacy.json"
    save_project(service.state, path)
    assert current_locks(load_project(path)) == [legacy]
    assert "members" not in current_locks(load_project(path))[0].to_record()
    assert LayoutLock("empty", "stall_group", "group", None).to_record()["geometry"] is None
