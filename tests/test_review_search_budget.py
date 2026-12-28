"""Reviewers must distinguish an attempted deadline from an unstarted candidate."""
from copy import deepcopy
from dataclasses import replace

import pytest

from openparkcad.review_bundle import build_review_bundle
from tests.road_traversal_support import through_layout

def snapshot(row, *, stale=False):
    layout = through_layout()
    layout = replace(layout, layout_search={'road_network_search':{'skeletons':[row]}})
    before = deepcopy(layout.layout_search)
    bundle = build_review_bundle(layout,stale=stale)
    assert layout.layout_search == before
    return next(c for c in bundle['candidates'] if c['candidate_id'] == row['candidate_id'])

@pytest.mark.parametrize('count,incomplete,road_status',[
    (0,True,'passed'), (12,True,'passed'), (12,True,'incomplete'),
    (12,False,'incomplete'), (12,True,'unsupported'),
])
def test_attempted_deadline_remains_visible_with_its_reason(count,incomplete,road_status):
    row = {'skeleton_id':'attempted','candidate_id':'attempted-candidate',
           'stall_count':count,'incomplete':incomplete,'not_evaluated':False,
           'elapsed_seconds':18.33,'budget_reasons':['repair_time_cap'],
           'failure_class':'incomplete','valid':False,
           'gates':{'road_traversal':{'status':road_status}}}
    item = snapshot(row)
    assert item['status'] == 'over_budget'
    assert item['stall_count'] == count and item['duration_seconds'] == 18.33
    assert item['budget_reasons'] == ['repair_time_cap']
    assert item['not_evaluated'] is False and item['checks_passed'] is False
    assert item['failure_class'] == 'incomplete'

@pytest.mark.parametrize('incomplete,not_evaluated',[(True,False),(False,True)])
def test_unstarted_candidate_is_not_presented_as_a_failed_attempt(incomplete,not_evaluated):
    item = snapshot({'skeleton_id':'unstarted','candidate_id':'unstarted-candidate',
                     'stall_count':None,'incomplete':incomplete,
                     'not_evaluated':not_evaluated,'budget_reasons':['full_evaluation_limit']})
    assert item['status'] == 'not_solved' and item['not_evaluated'] is True
    assert item['stall_count'] is None and item['duration_seconds'] is None
    assert item['budget_reasons'] == ['full_evaluation_limit']

def test_completed_candidate_keeps_its_preview_status():
    item = snapshot({'skeleton_id':'complete','candidate_id':'complete-candidate',
                     'stall_count':12,'valid':True,'incomplete':False,
                     'gates':{'road_traversal':{'status':'passed'}}})
    assert item['status'] == 'preview' and item['checks_passed'] is True
    assert item['not_evaluated'] is False and item['incomplete'] is False
    assert item['budget_reasons'] == []

def test_stale_snapshot_keeps_deadline_evidence_without_promoting_it():
    item = snapshot({'skeleton_id':'stale','candidate_id':'stale-candidate',
                     'stall_count':12,'incomplete':True,'elapsed_seconds':60.3,
                     'budget_reasons':['repair_time_cap'],'valid':False},stale=True)
    assert item['status'] == 'stale' and item['incomplete'] is True
    assert item['budget_reasons'] == ['repair_time_cap'] and item['duration_seconds'] == 60.3
    assert item['official'] is False and item['checks_passed'] is False
