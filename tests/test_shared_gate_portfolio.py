"""Keep existing road choices while admitting optional shared connections."""
from dataclasses import replace
import json
from pathlib import Path

import pytest

from openparkcad.models import site_from_dict
from openparkcad.road_network_config import SpacingSearchConfig
from openparkcad.road_skeleton_validation import validate_skeleton
from openparkcad.topology_generators.ladder_spacing import expand_spacing_candidates
from openparkcad.topology_generators.parallel_ladder import generate_parallel_ladder_skeletons

FIXTURE = Path(__file__).parent/'fixtures/shared_gate/shared_side_exit.json'
# Original unconnected seed recorded before the shared-gate implementation.
ORIGINAL_SEED = 'road-skeleton-1:3fafea9b2073ab267acc93b77aa94621d71ce8ba0e7b14ad0fa9befc6d0251be'

def site(primary_mode='shared'):
    current = site_from_dict(json.loads(FIXTURE.read_text(encoding='utf-8')))
    primary = replace(current.entrances[0],mode=primary_mode,
                      allowed_movements=('enter','exit') if primary_mode=='shared' else ('enter',))
    return replace(current,entrances=[primary,current.entrances[1]])

@pytest.mark.parametrize('primary_mode',['shared','entry_only'])
@pytest.mark.parametrize('cap',[1,2,3])
def test_gate_diversity_preserves_primary_choice_and_obeys_original_seed_cap(primary_mode,cap):
    current = site(primary_mode)
    result = generate_parallel_ladder_skeletons(current,config={'max_skeletons':cap})
    assert result.candidates and len(result.candidates) <= cap
    assert result.counts['retained'] == len(result.candidates)
    def connected(candidate):
        return 'east-exit' in candidate.skeleton.entrance_ids
    assert connected(result.candidates[0]) == (primary_mode=='entry_only')
    if primary_mode=='shared':
        assert result.candidates[0].skeleton.skeleton_id == ORIGINAL_SEED
    assert all(connected(c) == (primary_mode=='entry_only') for c in result.candidates)
    assert len({c.skeleton.skeleton_id for c in result.candidates}) == len(result.candidates)
    assert all(not validate_skeleton(c.skeleton,site=current) for c in result.candidates)

def test_spacing_keeps_each_seed_gate_choice_instead_of_forcing_optional_roads():
    current = site()
    generated = generate_parallel_ladder_skeletons(current)
    expanded,_ = expand_spacing_candidates(current,generated,SpacingSearchConfig(enabled=True))
    choices = {c.skeleton.skeleton_id:'east-exit' in c.skeleton.entrance_ids for c in generated.candidates}
    assert set(choices.values()) == {False}
    refined = [c for c in expanded.candidates if 'base_skeleton_id' in c.skeleton.source]
    assert refined
    assert any(c.skeleton.source.get('shared_gate_choice_version') for c in refined)
    for candidate in refined:
        skeleton = candidate.skeleton
        assert ('east-exit' in skeleton.entrance_ids) == (True if skeleton.source.get('shared_gate_choice_version')
            else choices[skeleton.source['base_skeleton_id']])
        assert not validate_skeleton(skeleton,site=current)
    assert {c.skeleton.source['base_skeleton_id'] for c in refined} == set(choices)

def test_narrow_optional_shared_gate_does_not_displace_original_seed():
    current = site()
    current = replace(current,entrances=[current.entrances[0],replace(current.entrances[1],width=5)])
    result = generate_parallel_ladder_skeletons(current)
    assert result.candidates[0].skeleton.skeleton_id == ORIGINAL_SEED
    assert all('east-exit' not in c.skeleton.entrance_ids for c in result.candidates)

def test_shared_exit_only_permission_choice_survives_spacing_rebuild():
    current = site()
    current = replace(current,entrances=[current.entrances[0],
                      replace(current.entrances[1],allowed_movements=('exit',))])
    generated = generate_parallel_ladder_skeletons(current)
    expanded,_ = expand_spacing_candidates(current,generated,SpacingSearchConfig(enabled=True))
    connected = [c for c in expanded.candidates if 'east-exit' in c.skeleton.entrance_ids]
    assert connected and any('base_skeleton_id' in c.skeleton.source for c in connected)
    for candidate in connected:
        port = next(n for n in candidate.skeleton.nodes if n.source_id=='east-exit')
        road = next(s for s in candidate.skeleton.segments if s.source.get('gate_id')=='east-exit')
        assert road.directionality == 'one_way'
        assert {m.movement_kind for m in candidate.skeleton.movements if m.via_node_id==port.id} == {'exit'}
