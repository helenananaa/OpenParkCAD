"""Malformed catalog rows fail at parsing before CLI output publication."""

import json
from pathlib import Path

import pytest

from openparkcad.cli import main
from openparkcad.models import site_from_dict


def _input(stall_types):
    raw = json.loads(Path("tests/fixtures/benchmark/tiny_valid.json").read_text(encoding="utf-8"))
    raw["parking"]["stall_types"] = stall_types
    return raw


@pytest.mark.parametrize("catalog", [None, {}, "not-a-catalog", 7, True])
def test_catalog_must_be_a_json_array(catalog):
    with pytest.raises(ValueError, match=r"^parking\.stall_types must be an array$"):
        site_from_dict(_input(catalog))


@pytest.mark.parametrize("row", [None, "not-a-spec", [], 7, False])
@pytest.mark.parametrize("index", [0, 1])
def test_each_catalog_row_must_be_an_object_before_selection(row, index):
    rows = [{"id": "first", "enabled": False}] * index + [row]
    with pytest.raises(ValueError, match=rf"^parking\.stall_types\[{index}\] must be an object$"):
        site_from_dict(_input(rows))


@pytest.mark.parametrize("row", [None, "not-a-spec", []])
def test_cli_malformed_rows_report_input_error_without_generation_or_outputs(tmp_path, monkeypatch, capsys, row):
    source = tmp_path / "source.json"
    source.write_text(json.dumps(_input([row])), encoding="utf-8")
    before = source.read_bytes()
    output = tmp_path / "output"

    def unexpected(*args, **kwargs):
        raise AssertionError("invalid catalog must fail before generation")

    monkeypatch.setattr("openparkcad.cli.generate_layout", unexpected)
    assert main(["solve", str(source), "--out", str(output / "layout.dxf"),
                 "--preview", str(output / "layout.svg"), "--report", str(output / "report.json"),
                 "--review-bundle", str(output / "review.json"),
                 "--delivery-manifest", str(output / "delivery.json")]) == 2
    assert "parking.stall_types[0] must be an object" in capsys.readouterr().err
    assert source.read_bytes() == before
    assert list(tmp_path.iterdir()) == [source]


def test_disabled_row_dimensions_remain_ignored_when_enabled_rows_exist():
    site = site_from_dict(_input([{"id": "disabled", "enabled": False, "width": 0, "length": "invalid"},
                                  {"id": "enabled", "width": 2.5, "length": 5.0}]))
    assert [spec.id for spec in site.stall_candidates] == ["enabled"]


def test_all_disabled_catalog_still_uses_first_object_and_empty_catalog_uses_default():
    site = site_from_dict(_input([{"id": "first", "enabled": False}, {"id": "second", "enabled": False}]))
    assert [spec.id for spec in site.stall_candidates] == ["first"]
    assert [spec.id for spec in site_from_dict(_input([])).stall_candidates] == ["standard"]
