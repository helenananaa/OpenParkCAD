"""Budget-window ordering preserves shortlisted alternatives, not raw acceptance."""
import json
from pathlib import Path

import pytest

from openparkcad.models import site_from_dict
from openparkcad.road_network_config import parse_road_network_mapping
from openparkcad.topology_generators.ladder_spacing import WINDOW_SCHEDULE, expand_spacing_candidates
from openparkcad.topology_generators.parallel_ladder import generate_parallel_ladder_skeletons

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('limit', [2, 3, 4, 8])
def test_budget_window_preserves_shortlist_and_prioritizes_dual_exit_phase(limit):
    # Neither the second dense seed nor a phase is a verified layout here.
    raw = json.loads((ROOT / 'tests/fixtures/dedicated_exit/separate_entry_exit.json').read_text(encoding='utf-8'))
    site = site_from_dict(raw)
    config = parse_road_network_mapping(site.optimization['road_network'])
    generated = generate_parallel_ladder_skeletons(site, config=site.optimization['road_network'])
    old, _ = expand_spacing_candidates(site, generated, config.spacing_search)
    new, report = expand_spacing_candidates(site, generated, config.spacing_search, evaluation_limit=limit)
    def ids(candidates):
        return [c.candidate_id or c.skeleton.skeleton_id for c in candidates]
    assert ids(new.candidates[:2]) == ids(old.candidates[:2])
    assert set(ids(new.candidates[:limit])) == set(ids(old.candidates[:limit]))
    assert set(ids(new.candidates)) == set(ids(old.candidates))
    if limit <= 3:
        assert ids(new.candidates) == ids(old.candidates)
        assert 'evaluation_window' not in report['candidate_priority']
    else:
        assert report['candidate_schedule'] == WINDOW_SCHEDULE
        window = report['candidate_priority']['evaluation_window']
        counts = [window['raw_counts'][key] for key in window['shortlist_after'][2:]]
        assert counts == sorted(counts, reverse=True)
        assert window['acceptance'] == 'complete_existing_validation_required'
