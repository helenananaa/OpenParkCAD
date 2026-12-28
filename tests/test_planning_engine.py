"""The search policy is testable without Shapely or a vehicle simulator."""
import pytest

from openparkcad.planning.engine import Evaluation, Merit, Proposal, Verified, optimize


def run(scores, *, children=(), limit=5, elapsed=0):
    now = [0]
    events = []

    def evaluate(key, deadline):
        assert deadline == 10
        now[0] += elapsed
        spec = scores[key]
        evidence = Verified(key, Merit(*spec), ("feedback", key)) if spec else None
        return Evaluation(evidence, {"candidate_id": key, "valid": bool(spec)})

    def expand(parent, feedback, deadline):
        assert feedback == ("feedback", parent.key)
        events.append(parent.key)
        for key in children:
            yield Proposal(key, key, "local", parent.key)

    result = optimize([Proposal(k, k) for k in scores if not k.startswith("local")],
                      evaluate=evaluate, expand=expand, deadline=10, clock=lambda: now[0],
                      max_evaluations=limit, seed_prefix=2)
    return result, events


def test_only_verified_improvements_feed_back_and_duplicates_do_not_consume_budget():
    result, events = run({"a": (5, 1), "b": (4, 100), "c": None, "local1": (6, -10)},
                         children=["a", "local1", "local1"])
    assert events == ["a", "local1"]
    assert [r["candidate_id"] for r in result.trace] == ["a", "b", "local1", "c"]
    assert [r["incumbent_stalls"] for r in result.trace] == [5, 5, 6, 6]
    assert result.winner.key == "local1" and result.winner.parent == "a"
    assert result.incumbent.layout == "local1"


def test_score_only_breaks_capacity_ties_and_iteration_order_breaks_full_ties():
    result, _ = run({"a": (5, 1), "b": (5, 2), "c": (5, 2), "d": (4, 100)})
    assert result.winner.key == "b"


def test_no_feasible_result_no_expansion():
    result, events = run({"a": None, "b": None})
    assert result.incumbent is None and events == []


def test_budget_is_shared_across_moves_and_seeds():
    result, _ = run({"a": (5, 1), "b": None, "c": (8, 1), "local1": None},
                    children=["local1"], limit=3)
    assert result.incumbent.layout == "a" and result.limits == ["full_evaluation_limit"]
    assert len(result.trials) == 3 and [p.key for p in result.pending] == ["c"]


def test_chain_gains_until_plateau_then_resume_seeds():
    def evaluate(n, deadline):
        merit = Merit(min(n, 3), 0)
        return Evaluation(Verified(n, merit, n), {"candidate_id": str(n)})

    def expand(parent, feedback, deadline):
        yield Proposal(str(feedback + 1), feedback + 1, "edit", parent.key)

    result = optimize([Proposal("1", 1), Proposal("10", 10)], evaluate=evaluate, expand=expand,
                      deadline=1, clock=lambda: 0, max_evaluations=5, seed_prefix=1)
    assert [item["candidate_id"] for item in result.trace] == ["1", "2", "3", "4", "10"]
    assert result.winner.key == "3"


def test_result_overrunning_deadline_cannot_replace_the_winner():
    result, _ = run({"a": (5, 1), "b": (6, 2), "c": (7, 3)}, elapsed=5)
    assert result.incumbent.layout == "a"
    assert result.trials[-1]["incomplete"] and not result.trials[-1]["valid"]
    assert result.limits == ["refinement_time_limit"]


def test_malformed_evidence_is_not_ranked():
    with pytest.raises(ValueError):
        Evaluation(Verified("a", Merit(1, 2), ()), {}, incomplete=True)
    for objective in [(0, 2), (1, float("nan"))]:
        with pytest.raises(ValueError):
            Merit(*objective)


def test_operators_cannot_lie_about_their_parent():
    with pytest.raises(ValueError, match="provenance"):
        optimize([Proposal("a", "a")], evaluate=lambda *_: Evaluation(Verified("a", Merit(1, 2), ()), {}),
                 expand=lambda *_: [Proposal("b", "b", "local", "wrong")],
                 deadline=1, clock=lambda: 0, max_evaluations=3, seed_prefix=1)
