"""The spatial broad phase must preserve exact catalog conflict decisions."""
import random

import pytest

from openparkcad.candidate_snapshot import _conflict_matrix, _geometry_conflict, _with_conflicts
from openparkcad.models import CandidateObject


@pytest.mark.parametrize("seed", [7, 42])
def test_indexed_conflicts_match_all_pair_reference(seed):
    rng = random.Random(seed)
    objects = []
    for index in range(70):
        x, y = rng.uniform(-20, 20), rng.uniform(-20, 20)
        w, h = rng.uniform(0.2, 6), rng.uniform(0.2, 6)
        objects.append(CandidateObject(id=f"C-{index}", kind="stall" if index % 4 else "aisle",
            role="stall" if index % 4 else "main", status="selected",
            geometry=[(x, y), (x+w, y), (x+w, y+h), (x, y+h)]))
    expected = {item.id: set() for item in objects}
    expected_matrix = []
    for index, left in enumerate(objects):
        for right in objects[index+1:]:
            record = _geometry_conflict(left, right)
            if record is not None:
                expected[left.id].add(right.id)
                expected[right.id].add(left.id)
                expected_matrix.append(record)
    actual = _with_conflicts(objects)
    assert {item.id: set(item.conflict_ids) for item in actual} == expected
    assert _conflict_matrix(actual) == sorted(expected_matrix, key=lambda row: (row["left_id"], row["right_id"]))


def test_boundary_contact_and_allowed_parent_overlap_are_not_conflicts():
    parent = CandidateObject(id="parent", kind="aisle", role="main", status="selected",
        geometry=[(0,0),(4,0),(4,4),(0,4)], metadata={"source_id":"A-MAIN"})
    child = CandidateObject(id="child", kind="aisle_skeleton", role="branch", status="selected",
        geometry=[(2,2),(6,2),(6,6),(2,6)], parent_ids=("A-MAIN",))
    touching = CandidateObject(id="touch", kind="stall", role="stall", status="selected",
        geometry=[(-2,0),(0,0),(0,2),(-2,2)])
    assert all(not item.conflict_ids for item in _with_conflicts([parent, child, touching]))
    assert _with_conflicts([]) == []
