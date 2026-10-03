"""Gate choices must not consume the unequal-wing geometric seed's cap."""
from dataclasses import replace
import json
from pathlib import Path

import pytest

from openparkcad.models import site_from_dict
from openparkcad.road_network_config import parse_road_network_mapping, SpacingSearchConfig
from openparkcad.topology_generators.ladder_spacing import expand_spacing_candidates
from openparkcad.topology_generators.parallel_ladder import (
    ASYMMETRIC_WING_LOOP_VERSION, _generate_parallel_ladder_skeletons, generate_parallel_ladder_skeletons,
)

ROOT = Path(__file__).resolve().parents[1]

@pytest.mark.parametrize('name',['narrow_wing_shared_low','wide_wing_shared_two'])
def test_entire_incumbent_geometric_seed_set_survives_optional_shared_gates(name):
    site = site_from_dict(json.loads((ROOT/'tests/fixtures/shared_gate'/(name+'.json')).read_text(encoding='utf-8')))
    original = _generate_parallel_ladder_skeletons(site,config=site.optimization['road_network'],
                                                include_shared_connections=False)
    actual = generate_parallel_ladder_skeletons(site)
    assert [c.skeleton.skeleton_id for c in actual.candidates] == [c.skeleton.skeleton_id for c in original.candidates]
    assert any(c.skeleton.source.get('topology_variant') == ASYMMETRIC_WING_LOOP_VERSION for c in actual.candidates)
    config = parse_road_network_mapping(site.optimization['road_network'])
    # Disable optional choice construction through the gate permissions only;
    # existing skeletons, spacing priorities and geometry remain the same.
    no_optional = replace(site,entrances=[site.entrances[0],
        *[replace(g,allowed_movements=('enter',)) for g in site.entrances[1:]]])
    preceding,_ = expand_spacing_candidates(no_optional,original,config.spacing_search,evaluation_limit=4)
    expanded,report = expand_spacing_candidates(site,actual,config.spacing_search,evaluation_limit=4)
    assert [c.candidate_id or c.skeleton.skeleton_id for c in expanded.candidates[:4]] == [
        c.candidate_id or c.skeleton.skeleton_id for c in preceding.candidates[:4]]
    assert report['shared_gate_choice_attempts']
    for base in actual.candidates:
        pool = [c for c in expanded.candidates if c.skeleton.skeleton_id == base.skeleton.skeleton_id
                or c.skeleton.source.get('base_skeleton_id') == base.skeleton.skeleton_id]
        assert len(pool) <= config.spacing_search.max_variants

def test_entry_only_primary_keeps_entire_connected_geometric_pool():
    site = site_from_dict(json.loads((ROOT/'tests/fixtures/shared_gate/wide_wing_shared_two.json').read_text(encoding='utf-8')))
    site = replace(site,entrances=[replace(site.entrances[0],mode='entry_only',allowed_movements=('enter',)),
                                  *site.entrances[1:]])
    original = _generate_parallel_ladder_skeletons(site,config=site.optimization['road_network'],
                                                include_shared_connections=True)
    actual = generate_parallel_ladder_skeletons(site)
    assert [c.skeleton.skeleton_id for c in actual.candidates] == [c.skeleton.skeleton_id for c in original.candidates]
    assert len(actual.candidates) == 2
    assert all(c.skeleton.source.get('connected_shared_gate_ids') for c in actual.candidates)

def test_existing_dedicated_exit_keeps_incumbent_geometry_with_entry_only_primary():
    path = ROOT/'tests/fixtures/dedicated_exit/separate_entry_exit.json'
    site = site_from_dict(json.loads(path.read_text(encoding='utf-8')))
    shared = replace(site.entrances[1],id='north-shared',mode='shared',center=(32.0,48.0),
                     heading_degrees=270.0,allowed_movements=('enter','exit'))
    site = replace(site,entrances=[*site.entrances,shared])
    original = _generate_parallel_ladder_skeletons(site,config=site.optimization['road_network'],
                                                include_shared_connections=False)
    assert any(c.skeleton.source.get('connected_exit_ids') for c in original.candidates)
    actual = generate_parallel_ladder_skeletons(site)
    assert [c.skeleton.skeleton_id for c in actual.candidates] == [c.skeleton.skeleton_id for c in original.candidates]
    assert all('north-shared' not in c.skeleton.entrance_ids for c in actual.candidates)

@pytest.mark.parametrize('cap',[1,2,3])
def test_shared_refinements_cannot_replace_protected_base_when_variant_cap_is_full(cap):
    site = site_from_dict(json.loads((ROOT/'tests/fixtures/shared_gate/wide_wing_shared_two.json').read_text(encoding='utf-8')))
    generated = generate_parallel_ladder_skeletons(site)
    expanded,report = expand_spacing_candidates(site,generated,SpacingSearchConfig(enabled=True,max_variants=1),
                                               evaluation_limit=cap)
    assert expanded.candidates == generated.candidates
    assert all(row['status']=='omitted_to_preserve_evaluation_window' for row in report['shared_gate_choice_attempts'])
