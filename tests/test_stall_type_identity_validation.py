"""Stall type directories must have one unambiguous definition per ID."""

from dataclasses import replace
import json
from pathlib import Path

import pytest

from openparkcad.cli import main
from openparkcad.generator import collect_layout_candidate_contexts
from openparkcad.models import SiteSpec, StallSpec, site_from_dict
from openparkcad.site_constraints import validate_parking_quotas


def _spec(stall_id="shared-type", **overrides):
    return {"id": stall_id, "family": "perpendicular", "width": 2.5,
            "length": 5.0, "allowed_angles": [90], **overrides}


def _input(stall_types):
    data = json.loads(Path("tests/fixtures/benchmark/tiny_valid.json").read_text(encoding="utf-8"))
    data["parking"]["stall_types"] = stall_types
    return data


@pytest.mark.parametrize("enabled", [(True, True), (True, False), (False, True), (False, False)])
@pytest.mark.parametrize("difference", [{}, {"fixed_features": [{"type": "charging_post"}]}])
def test_parser_rejects_duplicate_ids_before_enabled_filtering(enabled, difference):
    raw = _input([_spec(enabled=enabled[0]), _spec(enabled=enabled[1], **difference)])
    with pytest.raises(ValueError, match="parking.stall_types contains duplicate stall type id 'shared-type'"):
        site_from_dict(raw)


@pytest.mark.parametrize("count", [2, 3, 7])
def test_parser_rejects_many_entries_with_one_id(count):
    with pytest.raises(ValueError, match="duplicate stall type id 'shared-type'"):
        site_from_dict(_input([_spec(width=2.5 + index / 10) for index in range(count)]))


@pytest.mark.parametrize("entries", [
    [{}, {}], [{}, {"id": "standard"}], [{"id": "standard"}, {}],
    [{"enabled": False}, {"enabled": True}],
])
def test_omitted_ids_use_standard_for_uniqueness(entries):
    with pytest.raises(ValueError, match="duplicate stall type id 'standard'"):
        site_from_dict(_input(entries))


def test_distinct_ids_and_one_implicit_standard_keep_enabled_selection():
    disabled = _spec("disabled", enabled=False, width=0)
    site = site_from_dict(_input([{}, _spec("alternative"), disabled]))
    assert [spec.id for spec in site.stall_candidates] == ["standard", "alternative"]
    assert site.stall is site.stall_candidates[0]


def test_all_disabled_distinct_catalog_keeps_existing_first_fallback():
    site = site_from_dict(_input([_spec("first", enabled=False), _spec("second", enabled=False)]))
    assert [spec.id for spec in site.stall_candidates] == ["first"]


def test_empty_catalog_keeps_single_default_standard():
    site = site_from_dict(_input([]))
    assert [spec.id for spec in site.stall_candidates] == ["standard"]


@pytest.mark.parametrize("candidate_kind", ["same_object", "equal_spec", "different_spec"])
def test_direct_site_rejects_duplicate_candidate_ids(candidate_kind):
    spec = StallSpec(id="shared-type")
    other = {"same_object": spec, "equal_spec": replace(spec),
             "different_spec": replace(spec, fixed_features=({"type": "charging_post"},))}[candidate_kind]
    with pytest.raises(ValueError, match="site.stall_candidates contains duplicate stall type id 'shared-type'"):
        SiteSpec(name="ambiguous", boundary=[], stall=spec, stall_candidates=(spec, other))


def test_role_aliases_and_existing_temporary_probe_replacement_remain_allowed():
    spec = StallSpec(id="standard")
    alternate = StallSpec(id="parallel", family="parallel", length=6, allowed_angles=(0,))
    site = SiteSpec(name="roles", boundary=[], stall=spec, main_stall=spec,
                    branch_stall=spec, stall_candidates=(spec, alternate))
    assert site.stall is site.main_stall is site.branch_stall is site.stall_candidates[0]
    main_probe = replace(site, stall=alternate, main_stall=alternate)
    branch_probe = replace(site, stall=alternate, branch_stall=alternate)
    assert main_probe.main_stall is alternate
    assert branch_probe.branch_stall is alternate
    # Family-specific end-cap/geometry probes can retain the directory while
    # temporarily using an adapted active spec with its source type ID.
    adapted = replace(spec, family="t_end", allowed_angles=(90,))
    assert replace(site, stall=adapted, main_stall=adapted).stall is adapted


def test_replace_site_cannot_introduce_duplicate_candidate_directory():
    spec = StallSpec()
    site = SiteSpec(name="replace", boundary=[], stall=spec, stall_candidates=(spec,))
    with pytest.raises(ValueError, match="duplicate stall type id 'standard'"):
        replace(site, stall_candidates=(spec, spec))


def test_cli_duplicate_ids_fail_before_generation_without_creating_outputs(tmp_path, monkeypatch, capsys):
    raw = _input([_spec(), _spec(fixed_features=[{"type": "charging_post"}])])
    source = tmp_path / "source.json"
    source.write_text(json.dumps(raw), encoding="utf-8")
    before = source.read_bytes()
    target = tmp_path / "new-output"

    def unexpected(*args, **kwargs):
        raise AssertionError("duplicate IDs must fail before generation")

    monkeypatch.setattr("openparkcad.cli.generate_layout", unexpected)
    result = main(["solve", str(source), "--out", str(target / "layout.dxf"),
                   "--preview", str(target / "layout.svg"), "--report", str(target / "report.json"),
                   "--review-bundle", str(target / "review.json"),
                   "--delivery-manifest", str(target / "delivery.json"),
                   "--diagnostics", str(target / "diagnostics.json")])
    assert result == 2
    assert "duplicate stall type id 'shared-type'" in capsys.readouterr().err
    assert source.read_bytes() == before
    assert list(tmp_path.iterdir()) == [source]


def test_unique_stall_ids_preserve_real_ev_candidate_semantics():
    raw = _input([_spec("plain"), _spec("equipped", fixed_features=[{"type": "charging_post"}])])
    raw["site"]["boundary"]["points"] = [[0, 0], [36, 0], [36, 40], [0, 40]]
    raw["entrances"] = [{"id": "main", "mode": "shared", "center": [18, 0],
                         "width": 8, "heading_degrees": 90}]
    raw["aisles"] = {"classes": [{"id": "wide", "width": 6, "capacity": "two_vehicle",
                                  "directionality": "two_way"}], "fixed_class": "wide"}
    raw["constraints"] = {"setbacks": {"site_boundary": 0}}
    raw["optimization"] = {"heading_deltas_degrees": [0], "entrance_offsets": [0],
                           "main_aisle_lateral_offsets": [0], "enable_branches": False,
                           "enable_connectors": False, "enable_t_end_caps": False}
    contexts = collect_layout_candidate_contexts(site_from_dict(raw))
    assert len(contexts) == len({context.candidate_id for context in contexts}) == 4
    homogeneous = {context.site.main_stall.id: context.template_layout for context in contexts
                   if context.site.main_stall.id == context.site.branch_stall.id}
    assert homogeneous["plain"].stall_count == homogeneous["equipped"].stall_count == 22
    assert validate_parking_quotas(homogeneous["plain"])["actual"]["ev"] == 0
    assert validate_parking_quotas(homogeneous["equipped"])["actual"]["ev"] == 22
