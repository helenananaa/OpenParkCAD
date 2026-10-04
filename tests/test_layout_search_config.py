"""Configuration imports must not pull in search or generator orchestration."""

from dataclasses import FrozenInstanceError
import json
from pathlib import Path
import subprocess
import sys

import pytest

from openparkcad.layout_search import (
    LayoutSearchConfig as LegacyConfig,
    parse_layout_search_mapping as legacy_parse,
    read_layout_search,
)
from openparkcad.layout_search_config import LayoutSearchConfig, parse_layout_search_mapping
from openparkcad.models import SiteSpec


def test_old_module_reexports_the_identical_class_and_parser():
    assert LegacyConfig is LayoutSearchConfig
    assert legacy_parse is parse_layout_search_mapping
    config = LayoutSearchConfig()
    with pytest.raises(FrozenInstanceError):
        config.top_k = 9


@pytest.mark.parametrize("optimization,expected", [
    (None, ("legacy", 4, 10.0)),
    ([], ("legacy", 4, 10.0)),
    ({}, ("legacy", 4, 10.0)),
    ({"layout_search": None}, ("legacy", 4, 10.0)),
    ({"layout_search": {}}, ("legacy", 4, 10.0)),
    ({"layout_search": {"mode": None}}, ("legacy", 4, 10.0)),
    ({"layout_search": {"mode": "multi_spine"}}, ("multi_spine", 4, 10.0)),
    ({"layout_search": {"mode": "legacy", "top_k": 1, "refinement_budget_seconds": "0.001"}},
     ("legacy", 1, 0.001)),
    ({"layout_search": {"mode": "multi_spine", "top_k": 7, "refinement_budget_seconds": 120,
                        "future_unused_key": True}}, ("multi_spine", 7, 120.0)),
])
def test_valid_defaults_and_values_are_unchanged(optimization, expected):
    actual = parse_layout_search_mapping(optimization)
    assert (actual.mode, actual.top_k, actual.refinement_budget_seconds) == expected
    assert legacy_parse(optimization) == actual
    assert read_layout_search(SiteSpec(name="config", boundary=[], optimization=optimization)) == actual


@pytest.mark.parametrize("mapping,field", [
    (False, "object"), ([], "object"),
    ({"mode": False}, "mode"), ({"mode": "other"}, "mode"),
    ({"top_k": True}, "top_k"), ({"top_k": 0}, "top_k"),
    ({"top_k": -1}, "top_k"), ({"top_k": 1.0}, "top_k"), ({"top_k": "1"}, "top_k"),
    ({"refinement_budget_seconds": True}, "refinement_budget_seconds"),
    ({"refinement_budget_seconds": 0}, "refinement_budget_seconds"),
    ({"refinement_budget_seconds": -1}, "refinement_budget_seconds"),
    ({"refinement_budget_seconds": "NaN"}, "refinement_budget_seconds"),
    ({"refinement_budget_seconds": "Infinity"}, "refinement_budget_seconds"),
    ({"refinement_budget_seconds": None}, "refinement_budget_seconds"),
    ({"refinement_budget_seconds": []}, "refinement_budget_seconds"),
])
def test_invalid_values_preserve_exact_errors(mapping, field):
    messages = {
        "object": "optimization.layout_search must be an object",
        "mode": "optimization.layout_search.mode must be 'legacy' or 'multi_spine'",
        "top_k": "optimization.layout_search.top_k must be a positive integer",
        "refinement_budget_seconds": "optimization.layout_search.refinement_budget_seconds must be a positive finite number",
    }
    for parser in (parse_layout_search_mapping, legacy_parse):
        with pytest.raises(ValueError) as caught:
            parser({"layout_search": mapping})
        assert str(caught.value) == messages[field]


def fresh_python(source, stdin=""):
    completed = subprocess.run(
        [sys.executable, "-c", source], input=stdin, capture_output=True, text=True,
        cwd=Path(__file__).resolve().parents[1], timeout=30,
    )
    assert completed.returncode == 0, completed.stderr
    return json.loads(completed.stdout)


def test_pure_config_import_in_fresh_process_loads_no_models_search_or_geometry():
    modules = fresh_python(
        "import sys,json\nfrom openparkcad.layout_search_config import parse_layout_search_mapping\n"
        "parse_layout_search_mapping({'layout_search':{'mode':'multi_spine'}})\n"
        "print(json.dumps(sorted(sys.modules)))\n"
    )
    forbidden = ("openparkcad.models", "openparkcad.layout_search", "openparkcad.generator", "shapely")
    assert not [name for name in modules if any(name == prefix or name.startswith(prefix + ".")
                                               for prefix in forbidden)]


def test_optimization_parse_in_fresh_process_does_not_load_search_or_generator():
    payload = json.loads(Path("tests/fixtures/benchmark/tiny_valid.json").read_text(encoding="utf-8"))
    payload["optimization"]["layout_search"] = {"mode": "multi_spine", "top_k": 3}
    modules = fresh_python(
        "import sys,json\nfrom openparkcad.models import site_from_dict\n"
        "site=site_from_dict(json.load(sys.stdin))\n"
        "assert site.optimization['layout_search']['top_k']==3\n"
        "print(json.dumps(sorted(sys.modules)))\n", json.dumps(payload),
    )
    assert "openparkcad.layout_search_config" in modules
    assert "openparkcad.layout_search" not in modules
    assert "openparkcad.generator" not in modules
