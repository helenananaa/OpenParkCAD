"""Keep the frozen characterization corpus meaningful and reproducible."""
import hashlib
import json
from pathlib import Path

from jsonschema import Draft202012Validator
import pytest

from openparkcad.models import site_from_dict
from openparkcad.topology_generators.parallel_ladder import generate_parallel_ladder_skeletons


ROOT = Path(__file__).resolve().parents[1]
MANIFEST = json.loads((ROOT / "tests/fixtures/generation_quality/manifest.json").read_text(encoding="utf-8"))
SHAPE_MANIFEST = json.loads((ROOT / "tests/fixtures/generation_shapes_v3/manifest.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", MANIFEST["cases"] + SHAPE_MANIFEST["cases"], ids=lambda case: case["id"])
def test_frozen_quality_case_has_active_vehicle_checks_and_valid_public_input(case):
    raw = (ROOT / case["path"]).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == case["sha256"]
    data = json.loads(raw)
    schema = json.loads((ROOT / "schema/openparkcad-input.schema.json").read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(data)
    site = site_from_dict(data)
    assert site.vehicle is not None
    assert data["constraints"]["road_traversal"]["enabled"] is True
    assert data["optimization"]["promote_candidate_layout_preview"] is True
    assert data["metadata"]["fixture_provenance"] == "synthetic"
    assert data["metadata"]["human_reference"] == "not_available"
    assert data["metadata"]["quality_split"] == case["split"]
    if case["expectation"] == "reject":
        assert not generate_parallel_ladder_skeletons(site).candidates


def test_corpus_keeps_development_holdout_and_negative_controls_separate():
    counts = {split: sum(c["split"] == split for c in MANIFEST["cases"])
              for split in ("development", "holdout", "negative", "holdout_v2")}
    assert counts == {"development": 4, "holdout": 4, "negative": 2, "holdout_v2": 2}
    assert len({case["id"] for case in MANIFEST["cases"]}) == len(MANIFEST["cases"])
