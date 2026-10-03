"""A raw dense grid must not displace an existing clearance-first seed."""
import json
from pathlib import Path

from openparkcad.models import site_from_dict
from openparkcad.road_network_config import parse_road_network_mapping
from openparkcad.topology_generators.ladder_modules import build_and_select_ladder_modules
from openparkcad.topology_generators.ladder_spacing import PHASE_SCHEDULE, expand_spacing_candidates
from openparkcad.topology_generators.parallel_ladder import (
    ASYMMETRIC_WING_LOOP_VERSION, generate_parallel_ladder_skeletons,
)

ROOT = Path(__file__).resolve().parents[1]


def test_dense_raw_count_does_not_displace_asymmetric_clearance_phase():
    path = ROOT/'tests/fixtures/generation_quality/clipped_corner_deadline.json'
    site = site_from_dict(json.loads(path.read_text(encoding='utf-8')))
    config = parse_road_network_mapping(site.optimization['road_network'])
    generated = generate_parallel_ladder_skeletons(site, config=site.optimization['road_network'])
    preceding, _ = expand_spacing_candidates(site, generated, config.spacing_search)
    guarded, report = expand_spacing_candidates(site, generated, config.spacing_search,
                                                evaluation_limit=config.max_full_evaluations)
    clearance, dense = preceding.candidates[2:4]
    assert clearance.skeleton.source['topology_variant'] == ASYMMETRIC_WING_LOOP_VERSION
    assert clearance.skeleton.source['stall_gap_m'] > 0
    assert clearance.skeleton.source['stall_start_phase'] > 0
    assert 'spacing_version' not in dense.skeleton.source
    counts = [len(build_and_select_ladder_modules(site, c.skeleton, backend='greedy').selected_stalls)
              for c in (clearance, dense)]
    assert counts[1] > counts[0]
    assert guarded.candidates == preceding.candidates
    assert report['candidate_schedule'] == PHASE_SCHEDULE
    assert 'evaluation_window' not in report['candidate_priority']
