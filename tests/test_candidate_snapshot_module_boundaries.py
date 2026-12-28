"""Candidate snapshot leaves keep original imports and coordinator injections."""

from dataclasses import replace
import itertools
import subprocess
import sys
from types import FunctionType

import pytest

from openparkcad import candidate_conflicts, candidate_construction, candidate_snapshot
from openparkcad.models import CandidateObject, StallSpec
from tests.road_traversal_support import through_layout


@pytest.mark.parametrize("leaf", [candidate_construction, candidate_conflicts])
def test_old_helper_imports_keep_all_extracted_function_identities(leaf):
    helpers = {name: value for name, value in vars(leaf).items()
               if isinstance(value, FunctionType) and value.__module__ == leaf.__name__}

    assert helpers
    for name, value in helpers.items():
        assert getattr(candidate_snapshot, name) is value, name


@pytest.mark.parametrize(
    "order", list(itertools.permutations(("candidate_construction", "candidate_conflicts", "candidate_snapshot"))),
)
def test_candidate_leaves_import_in_every_fresh_module_order(order):
    source = "\n".join(f"import openparkcad.{name}" for name in order)
    result = subprocess.run([sys.executable, "-c", source], capture_output=True, text=True, check=False)

    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("leaf", ["candidate_construction", "candidate_conflicts"])
def test_candidate_leaf_import_does_not_load_snapshot_coordinator(leaf):
    source = f"import sys; import openparkcad.{leaf}; assert 'openparkcad.candidate_snapshot' not in sys.modules"
    result = subprocess.run([sys.executable, "-c", source], capture_output=True, text=True, check=False)

    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("role", ["spine", "branch", "connector"])
def test_alternative_family_builders_keep_coordinator_geometry_providers(monkeypatch, role):
    layout = through_layout(enabled=False)
    alternate = StallSpec(id="alternate-90", family="perpendicular", width=2.5, length=5.0, allowed_angles=(90.0,))
    site = replace(layout.site, stall_candidates=(layout.site.stall, alternate))
    layout = replace(layout, site=site, main_entrance_id="entry-gate", selected_heading_degrees=0.0)
    usable = object()
    area_calls = []
    provider_calls = []

    def area(active_site):
        area_calls.append(active_site)
        return usable

    def place(*args, **kwargs):
        provider_calls.append((args, kwargs))
        return []

    monkeypatch.setattr(candidate_snapshot, "available_area", area)
    if role == "spine":
        monkeypatch.setattr(candidate_snapshot, "place_main_family_stalls", place)
        result = candidate_snapshot._alternative_spine_family_modules(layout, {})
    else:
        metadata = {"source_id": "A-SHADOW", "side": "left", "start_u": 12.0, "length": 18.0,
                    "u_min": 8.0, "u_max": 26.0, "center_v": 14.0}
        candidate = CandidateObject(id="C-SHADOW", kind="aisle_skeleton", role=role, status="rejected", metadata=metadata)
        monkeypatch.setattr(candidate_snapshot, f"place_{role}_family_stalls", place)
        build = getattr(candidate_snapshot, f"_alternative_{role}_family_modules")
        result = build(layout, [candidate])

    assert result == []
    assert area_calls == [site]
    assert provider_calls
    assert all(args[0] is site and args[2] is usable for args, _ in provider_calls)


def test_snapshot_attachment_keeps_selector_callback_on_coordinator(monkeypatch):
    layout = through_layout(enabled=False)
    objects = [CandidateObject(id="C-HOOK", kind="aisle_skeleton", role="branch", status="rejected")]
    selection = {"selected_ids": ["C-HOOK"], "status": "selected"}
    calls = []

    def select(active_objects, active_site):
        calls.append((active_objects, active_site))
        return selection

    monkeypatch.setattr(candidate_snapshot, "build_candidate_objects", lambda active_layout: objects)
    monkeypatch.setattr(candidate_snapshot, "select_candidate_objects", select)
    monkeypatch.setattr(candidate_snapshot, "build_candidate_network_preview", lambda active_layout: {})
    monkeypatch.setattr(candidate_snapshot, "build_candidate_layout_preview", lambda active_layout: {})
    attached = candidate_snapshot.attach_candidate_snapshot(layout)

    assert calls == [(objects, layout.site)]
    assert attached.candidate_objects is objects
    assert attached.candidate_selection is selection
    assert attached.candidate_layout_promotion["status"] == "not_requested"
