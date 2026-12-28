"""Operational report clients keep the original helper and provider boundaries."""

import itertools
import subprocess
import sys
from types import FunctionType

import pytest

from openparkcad import operational_geometry, operational_metrics, operational_quality
from openparkcad.models import EntranceSpec, LayoutResult, SiteSpec
from openparkcad.traffic_graph import TrafficGraph


@pytest.mark.parametrize("leaf", [operational_geometry, operational_metrics])
def test_original_private_imports_keep_all_extracted_helpers(leaf):
    helpers = {name: value for name, value in vars(leaf).items()
               if isinstance(value, FunctionType) and value.__module__ == leaf.__name__}

    assert helpers
    for name, value in helpers.items():
        assert getattr(operational_quality, name) is value, name
    assert operational_quality._PASSING_BAY_FEATURE_TYPES is operational_geometry._PASSING_BAY_FEATURE_TYPES


@pytest.mark.parametrize(
    "order", list(itertools.permutations(("operational_geometry", "operational_metrics", "operational_quality"))),
)
def test_geometry_and_metrics_import_in_any_fresh_module_order(order):
    source = "\n".join(f"import openparkcad.{name}" for name in order)
    result = subprocess.run([sys.executable, "-c", source], capture_output=True, text=True, check=False)

    assert result.returncode == 0, result.stderr


def test_report_keeps_graph_and_constraint_provider_injection_on_coordinator(monkeypatch):
    site = SiteSpec(name="provider-boundary", boundary=[(0, 0), (20, 0), (20, 20), (0, 20)],
                    entrances=[EntranceSpec("main", "shared", (0, 7), 8.0, 0.0)])
    layout = LayoutResult(site=site, stalls=[])
    graph_calls = []
    geometry_calls = []

    def graph(active_layout):
        graph_calls.append(active_layout)
        return TrafficGraph()

    def constraints(active_site, *, include_advisory):
        geometry_calls.append((active_site, include_advisory))
        return []

    monkeypatch.setattr(operational_quality, "build_traffic_graph", graph)
    monkeypatch.setattr(operational_quality, "declared_constraint_geometries", constraints)
    report = operational_quality.operational_quality_report(layout)

    assert graph_calls == [layout, layout]
    assert geometry_calls == [(site, True)]
    assert report["mode"] == "score_only"
    assert report["valid"] is True
    assert report["risk_score"] == 0.0


def test_public_risk_score_keeps_coordinator_report_callback_and_cached_value(monkeypatch):
    site = SiteSpec(name="risk-cache", boundary=[(0, 0), (20, 0), (20, 20), (0, 20)])
    layout = LayoutResult(site=site, stalls=[])
    calls = []

    def report(active_layout):
        calls.append(active_layout)
        return {"risk_score": 3.5}

    monkeypatch.setattr(operational_quality, "operational_quality_report", report)

    assert operational_quality.operational_risk_score(layout) == 3.5
    layout.operational_quality["risk_score"] = 2.25
    assert operational_quality.operational_risk_score(layout) == 2.25
    assert calls == [layout]
