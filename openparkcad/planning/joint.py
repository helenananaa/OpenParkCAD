"""Connect the search controller to graph proposals and the shared vehicle verifier."""
from __future__ import annotations

from openparkcad.search_budget import RefinementDeadlineExceeded

from .engine import Evaluation, Merit, Verified, optimize
from .graph.search import Feedback, GraphSpace


def search_graph(site, config, evaluate, deadline, clock, *, feedback_enabled):
    """Both arms use the same graph supply, proposal budgets and verification."""
    space = GraphSpace(site, config)

    def assess(design, stop):
        trial = evaluate(design, stop, assemble=space.assemble)
        row = trial.row
        if trial.expired or row["incomplete"] or not row["valid"] or trial.score is None:
            return Evaluation(None, row, incomplete=trial.expired or row["incomplete"])
        layout = trial.layout
        feedback = Feedback.collect(layout)
        row["verified_per_aisle"] = dict(feedback.per_road)
        return Evaluation(Verified(layout, Merit(layout.stall_count, trial.score), feedback), row)

    try:
        seeds = space.seeds(deadline)
    except RefinementDeadlineExceeded:
        seeds = []
        space.counts["generation_incomplete"] += 1
    outcome = optimize(seeds, evaluate=assess, expand=space.expand if feedback_enabled else None,
                       deadline=deadline, clock=clock, max_evaluations=config.max_full_evaluations,
                       seed_prefix=min(2, space.counts["seed_graphs"]))
    if space.counts["generation_incomplete"] and "refinement_time_limit" not in outcome.limits:
        outcome.limits.append("refinement_time_limit")
    metrics = {"version": "visibility-subgraph-1", "feedback": feedback_enabled,
               "seed_count": len(seeds), "graphs_scored": len(space._values), **space.counts}
    return outcome, metrics
