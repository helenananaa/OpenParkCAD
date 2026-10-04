"""Viewer output must contain JSON the browser can parse, or fail before writing."""
import json
import re

import pytest

from openparkcad.cli import main
from openparkcad.viewer import write_review_html


@pytest.mark.parametrize("number", [float("nan"), float("inf"), float("-inf")])
def test_direct_viewer_rejects_nonfinite_nested_numbers_without_outputs(tmp_path, number):
    bundle = {"version": "review-bundle-1", "site": {"name": "test"}, "candidates": [{"geometry": [[number, 0]]}]}
    target = tmp_path / "new" / "review.html"
    with pytest.raises(ValueError, match="JSON"):
        write_review_html(bundle, target)
    assert not target.parent.exists()


@pytest.mark.parametrize("number", ["NaN", "Infinity", "-Infinity", "1e999", "-1e999"])
def test_view_command_rejects_nonfinite_json_preserving_existing_outputs(tmp_path, number, capsys):
    source = tmp_path / "bundle.json"
    source.write_text('{"version":"review-bundle-1","official":{"score":{"total":' + number + '}}}', encoding="utf8")
    original_input = source.read_bytes()
    directory = tmp_path / "viewer"
    directory.mkdir()
    targets = [directory / name for name in ("review.html", "review.js", "review.css")]
    for target in targets:
        target.write_bytes(b"previous output")
    assert main(["view", str(source), "--out", str(targets[0])]) == 4
    assert "JSON" in capsys.readouterr().err
    assert source.read_bytes() == original_input
    assert all(target.read_bytes() == b"previous output" for target in targets)


def test_finite_viewer_embedded_json_roundtrips_without_script_termination(tmp_path):
    bundle = {"version": "review-bundle-1", "site": {"name": "<test>"},
              "official": {"score": {"total": 1e300}}, "candidates": [{"label": "</script>"}]}
    target = tmp_path / "viewer" / "review.html"
    write_review_html(bundle, target)
    text = target.read_text(encoding="utf8")
    embedded = re.search(r'<script type="application/json" id="review-bundle">(.*?)</script>', text, re.S).group(1)
    assert "</script>" not in embedded
    assert json.loads(embedded) == bundle
