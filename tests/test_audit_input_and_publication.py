"""Regressions for non-progressing inputs and destructive output aliases."""
from dataclasses import replace
import json
import os
from pathlib import Path

import pytest

from openparkcad.cli import _final_layout_errors, main
from openparkcad.generator import _layout_valid, generate_layout
from openparkcad.models import LayoutResult, SiteSpec, StallSpec, site_from_dict
import openparkcad.scoring as scoring


def site_data():
    return json.loads(Path("tests/fixtures/benchmark/tiny_valid.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("dimension", ["width", "length"])
@pytest.mark.parametrize("value", [0, -1, "NaN", "Infinity", True])
def test_nonpositive_or_nonfinite_stall_dimensions_are_rejected(dimension, value):
    raw = site_data()
    raw["parking"]["stall_types"][0][dimension] = value
    with pytest.raises(ValueError, match="positive and finite"):
        site_from_dict(raw)
    with pytest.raises(ValueError, match="positive and finite"):
        StallSpec(**{dimension: value})


@pytest.mark.parametrize("weights", [
    {"stall_count": "NaN"}, {"aisle_area": "Infinity"},
    {"stall_family": {"perpendicular": "NaN"}}, {"segment_family_mix": float("-inf")},
])
def test_nonfinite_scoring_configuration_is_rejected(weights):
    raw = site_data()
    raw["optimization"]["weights"] = weights
    with pytest.raises(ValueError, match="finite number"):
        site_from_dict(raw)
    with pytest.raises(ValueError, match="finite number"):
        scoring.score_metrics(
            replace(site_from_dict(site_data()), optimization={"weights": weights}), {}
        )


def test_cached_zero_score_does_not_trigger_geometry_recalculation(monkeypatch):
    layout = LayoutResult(site=SiteSpec(name="cache", boundary=[]), stalls=[], score={"total": 0.0})
    def unexpected(_layout):
        raise AssertionError("a cached score must not rebuild geometry")
    monkeypatch.setattr(scoring, "score_layout", unexpected)
    assert scoring.score_total(layout) == 0.0


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_nonfinite_official_score_blocks_publication(value):
    layout = generate_layout(site_from_dict(site_data()))
    layout = replace(layout, score={**layout.score, "total": value})
    assert not _layout_valid(layout)
    assert "layout score contains non-finite values" in _final_layout_errors(layout)


@pytest.mark.parametrize("flag", ["--out", "--preview", "--report", "--review-bundle", "--delivery-manifest", "--diagnostics"])
def test_solve_refuses_every_output_alias_of_its_input(tmp_path, monkeypatch, flag):
    source = tmp_path / "site.json"
    source.write_text(json.dumps(site_data()), encoding="utf-8")
    before = source.read_bytes()
    import openparkcad.cli as cli
    def unexpected(_site):
        raise AssertionError("path collisions must be rejected before generation")
    monkeypatch.setattr(cli, "generate_layout", unexpected)
    args = ["solve", str(source), "--out", str(tmp_path / "layout.dxf"),
            "--preview", str(tmp_path / "layout.svg"), "--report", str(tmp_path / "report.json")]
    assert main([*args, flag, str(source)]) == 4
    assert source.read_bytes() == before
    assert sorted(path.name for path in tmp_path.iterdir()) == ["site.json"]


def test_solve_refuses_hardlink_output_alias(tmp_path):
    source = tmp_path / "site.json"
    source.write_text(json.dumps(site_data()), encoding="utf-8")
    alias = tmp_path / "report.json"
    os.link(source, alias)
    before = source.read_bytes()
    assert main(["solve", str(source), "--out", str(tmp_path / "layout.dxf"),
                 "--preview", str(tmp_path / "layout.svg"), "--report", str(alias)]) == 4
    assert source.read_bytes() == alias.read_bytes() == before


@pytest.mark.parametrize("flag", ["--out", "--preview", "--report", "--review-bundle", "--delivery-manifest", "--diagnostics"])
@pytest.mark.parametrize("source_coordinates", [False, True])
def test_solve_protects_original_cad_before_generation(tmp_path, monkeypatch, flag, source_coordinates):
    original = tmp_path / "original.dxf"
    original.write_bytes(b"original CAD receipt")
    raw = site_data()
    raw["metadata"] = {"cad_import": {"source_path": str(original)}}
    source = tmp_path / "site.json"
    source.write_text(json.dumps(raw), encoding="utf-8")
    import openparkcad.cli as cli
    def unexpected(_site):
        raise AssertionError("source CAD alias must be rejected before generation")
    monkeypatch.setattr(cli, "generate_layout", unexpected)
    args = ["solve", str(source), "--out", str(tmp_path / "layout.dxf"),
            "--preview", str(tmp_path / "layout.svg"), "--report", str(tmp_path / "report.json")]
    if source_coordinates:
        args.append("--source-coordinates")
    assert main([*args, flag, str(original)]) == 4
    assert original.read_bytes() == b"original CAD receipt"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["original.dxf", "site.json"]


def test_solve_protects_relative_cad_source_via_hardlink(tmp_path):
    original = tmp_path / "original.dxf"
    original.write_bytes(b"original CAD receipt")
    alias = tmp_path / "report.json"
    os.link(original, alias)
    raw = site_data()
    raw["metadata"] = {"cad_import": {"source_path": original.name}}
    source = tmp_path / "site.json"
    source.write_text(json.dumps(raw), encoding="utf-8")
    assert main(["solve", str(source), "--out", str(tmp_path / "layout.dxf"),
                 "--preview", str(tmp_path / "layout.svg"), "--report", str(alias)]) == 4
    assert original.read_bytes() == alias.read_bytes() == b"original CAD receipt"


def test_view_refuses_overwriting_the_input_bundle(tmp_path):
    source = tmp_path / "bundle.json"
    source.write_text('{"version":"review-bundle-1"}', encoding="utf-8")
    before = source.read_bytes()
    assert main(["view", str(source), "--out", str(source)]) == 2
    assert source.read_bytes() == before
    assert not (tmp_path / "review.js").exists()
