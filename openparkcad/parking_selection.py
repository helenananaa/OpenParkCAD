"""Conflict graph selection for parking modules and motion repair."""
from __future__ import annotations

import time
from typing import Any


def select_stalls(ids: list[str], edges: set[tuple[str, str]], pinned: set[str], backend: str, deadline: float):
    meta: dict[str, Any] = {"requested": backend, "actual": "greedy", "status": "heuristic",
                            "objective": None, "objective_bound": None}
    if backend == "cpsat":
        try:
            from ortools.sat.python import cp_model
        except ImportError:
            meta["fallback_reason"] = "ortools_missing"
        else:
            remaining = deadline - time.perf_counter()
            if remaining <= 0:
                return set(), {**meta, "actual": "cpsat", "status": "incomplete"}
            model = cp_model.CpModel()
            variables = {key: model.NewBoolVar(key) for key in ids}
            for a, b in sorted(edges):
                model.Add(variables[a] + variables[b] <= 1)
            for key in sorted(pinned):
                model.Add(variables[key] == 1)
            model.Maximize(sum(variables.values()))
            solver = cp_model.CpSolver()
            solver.parameters.num_search_workers = 1
            solver.parameters.random_seed = 17
            solver.parameters.max_time_in_seconds = remaining
            status = solver.Solve(model)
            meta.update(actual="cpsat", status={cp_model.OPTIMAL: "optimal", cp_model.FEASIBLE: "feasible",
                                               cp_model.INFEASIBLE: "infeasible", cp_model.UNKNOWN: "incomplete"}.get(status, "model_invalid"))
            if status == cp_model.MODEL_INVALID:
                raise RuntimeError("repair CP-SAT model is invalid")
            if status not in {cp_model.OPTIMAL, cp_model.FEASIBLE}:
                return set(), meta
            chosen = {key for key in ids if solver.Value(variables[key])}
            meta.update(objective=solver.ObjectiveValue(), objective_bound=solver.BestObjectiveBound())
            return chosen, meta
    elif backend != "greedy":
        raise ValueError(f"unsupported repair selector backend {backend!r}")
    adjacency = {key: set() for key in ids}
    for a, b in edges:
        adjacency[a].add(b)
        adjacency[b].add(a)
    if any(adjacency[key] & pinned for key in pinned):
        return set(), {**meta, "status": "infeasible_locked_conflicts"}
    chosen = set(pinned)
    available = set(ids) - pinned
    for key in pinned:
        available -= adjacency[key]
    while available:
        if time.perf_counter() >= deadline:
            return set(), {**meta, "status": "incomplete"}
        key = min(available, key=lambda item: (len(adjacency[item] & available), item))
        chosen.add(key)
        available -= adjacency[key] | {key}
    meta["objective"] = len(chosen)
    return chosen, meta
