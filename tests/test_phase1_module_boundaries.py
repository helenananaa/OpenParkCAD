"""The phase-1 split preserves legacy imports and coordinator injection points."""

from dataclasses import replace
import importlib
import itertools
import subprocess
import sys
from types import FunctionType

import pytest

from openparkcad import phase1_candidates, phase1_connector_geometry, phase1_stall_placement
from openparkcad.models import EntranceSpec, LayoutResult, SiteSpec


@pytest.mark.parametrize("leaf", [phase1_stall_placement, phase1_connector_geometry])
def test_legacy_imports_keep_every_extracted_definition(leaf):
    definitions = {
        name: value
        for name, value in vars(leaf).items()
        if isinstance(value, (FunctionType, type)) and value.__module__ == leaf.__name__
    }

    assert definitions
    for name, value in definitions.items():
        assert getattr(phase1_candidates, name) is value, name


@pytest.mark.parametrize(
    "order",
    list(itertools.permutations(("phase1_stall_placement", "phase1_connector_geometry", "phase1_candidates"))),
)
def test_leaf_modules_import_without_a_coordinator_cycle(order):
    # Each order starts in a fresh interpreter; preloaded coordinator imports
    # would otherwise hide a partial-module initialization error.
    source = "\n".join(f"import openparkcad.{name}" for name in order)
    result = subprocess.run([sys.executable, "-c", source], capture_output=True, text=True, check=False)

    assert result.returncode == 0, result.stderr


def test_connector_selection_uses_legacy_coordinator_injection_points(monkeypatch):
    entrance = EntranceSpec("main", "shared", (0.0, 0.0), 8.0, 90.0)
    site = SiteSpec(name="split-boundary", boundary=[(-20, 0), (20, 0), (20, 40), (-20, 40)], entrances=[entrance])
    baseline = LayoutResult(site=site, stalls=[])
    candidate = replace(baseline, selected_connectors=[{"id": "injected"}])
    branches = ({"id": "left"}, {"id": "right"})
    calls = []

    def pairs(layout, *, parent_aisle_id=None):
        calls.append(("pairs", layout, parent_aisle_id))
        return [branches]

    def insets(active_site, branch_a, branch_b):
        calls.append(("insets", active_site, branch_a, branch_b))
        return (2.5,)

    def build(*args):
        calls.append(("build", args[4], args[5], args[6], args[7]))
        return candidate, {"reason": "injected"}

    monkeypatch.setattr(phase1_candidates, "_connector_pairs", pairs)
    monkeypatch.setattr(phase1_candidates, "_connector_inset_depths", insets)
    monkeypatch.setattr(phase1_candidates, "_connector_layout", build)
    diagnostics = []
    selected = phase1_candidates._with_best_connectors(
        site,
        None,
        entrance,
        entrance.heading_degrees,
        baseline,
        lambda layout: layout,
        lambda layout: True,
        lambda layout: 2.0 if layout is candidate else 1.0,
        diagnostics,
        parent_aisle_id="spine",
    )

    assert selected is candidate
    assert calls == [
        ("pairs", baseline, "spine"),
        ("insets", site, *branches),
        ("build", baseline, *branches, 2.5),
    ]
    assert diagnostics == [{"reason": "injected"}]


def test_stall_builder_imports_remain_available_for_candidate_snapshots():
    client = importlib.import_module("openparkcad.candidate_snapshot")

    assert client.ConnectorGeometry is phase1_candidates.ConnectorGeometry
    assert client.place_main_family_stalls is phase1_candidates.place_main_family_stalls
    assert client.place_branch_family_stalls is phase1_candidates.place_branch_family_stalls
    assert client.place_connector_family_stalls is phase1_candidates.place_connector_family_stalls


@pytest.mark.parametrize("client_name", ["through_corridor", "topology_generators.ladder_modules"])
def test_other_topologies_keep_the_legacy_main_stall_import(client_name):
    client = importlib.import_module(f"openparkcad.{client_name}")

    assert client.place_main_family_stalls is phase1_candidates.place_main_family_stalls
