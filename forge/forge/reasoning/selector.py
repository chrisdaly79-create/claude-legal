"""StrategySelector: pick the route with greatest expected utility, not the one closest to the wording."""
from __future__ import annotations

from ..schemas import Strategy, StrategyComparison


def score_strategy(strategy: Strategy, weights: dict[str, float]) -> float:
    """Weighted dot product over StrategyScores fields. Cost-type fields (higher = worse)
    carry negative weights by default in Settings.selector_weights, so this is a plain
    dot product — no separate inversion step needed."""
    scores = strategy.scores.model_dump()
    return sum(weights.get(field, 0.0) * value for field, value in scores.items())


def select_strategy(strategies: list[Strategy], weights: dict[str, float]) -> StrategyComparison:
    if not strategies:
        raise ValueError("select_strategy requires at least one strategy")

    for s in strategies:
        s.expected_utility = score_strategy(s, weights)

    ranked = sorted(strategies, key=lambda s: s.expected_utility, reverse=True)
    best = ranked[0]

    rationale_lines = [f"Selected '{best.name}' (utility={best.expected_utility:.3f})."]
    if len(ranked) > 1:
        runner_up = ranked[1]
        rationale_lines.append(
            f"Next best was '{runner_up.name}' (utility={runner_up.expected_utility:.3f}); "
            f"delta={best.expected_utility - runner_up.expected_utility:.3f}."
        )
    for s in ranked:
        rationale_lines.append(f"  - {s.name} [{s.category.value}]: {s.expected_utility:.3f}")

    return StrategyComparison(strategies=ranked, selected_id=best.id, rationale="\n".join(rationale_lines))
