"""Pure configuration parsing shared by input models and search orchestration."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any


@dataclass(frozen=True)
class LayoutSearchConfig:
    mode: str = "legacy"
    top_k: int = 4
    refinement_budget_seconds: float = 10.0


def parse_layout_search_mapping(optimization: dict[str, Any] | None) -> LayoutSearchConfig:
    if not isinstance(optimization, dict) or "layout_search" not in optimization:
        return LayoutSearchConfig()
    raw = optimization.get("layout_search")
    if raw is None:
        return LayoutSearchConfig()
    if not isinstance(raw, dict):
        raise ValueError("optimization.layout_search must be an object")
    mode = raw.get("mode", "legacy")
    if mode is None:
        mode = "legacy"
    if not isinstance(mode, str) or mode not in {"legacy", "multi_spine"}:
        raise ValueError("optimization.layout_search.mode must be 'legacy' or 'multi_spine'")
    top_k = raw.get("top_k", 4)
    if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
        raise ValueError("optimization.layout_search.top_k must be a positive integer")
    budget = raw.get("refinement_budget_seconds", 10.0)
    if isinstance(budget, bool):
        raise ValueError("optimization.layout_search.refinement_budget_seconds must be a positive finite number")
    try:
        budget_value = float(budget)
    except (TypeError, ValueError) as exc:
        raise ValueError("optimization.layout_search.refinement_budget_seconds must be a positive finite number") from exc
    if not math.isfinite(budget_value) or budget_value <= 0:
        raise ValueError("optimization.layout_search.refinement_budget_seconds must be a positive finite number")
    return LayoutSearchConfig(mode=mode, top_k=top_k, refinement_budget_seconds=budget_value)
