from forge.config import Settings
from forge.reasoning.selector import select_strategy
from forge.schemas import Strategy, StrategyCategory, StrategyScores


def _strategy(id_, **score_overrides) -> Strategy:
    scores = StrategyScores(**score_overrides)
    return Strategy(id=id_, category=StrategyCategory.DIRECT, name=id_, description="", scores=scores)


def test_selector_picks_higher_correctness_lower_cost():
    weights = Settings().selector_weights
    good = _strategy("good", correctness=0.9, success_probability=0.9, goal_value=0.9,
                      implementation_effort=0.1, user_effort=0.1, execution_time=0.1, cost=0.1,
                      reversibility=0.9, reliability=0.9, risk_of_failure=0.1)
    bad = _strategy("bad", correctness=0.3, success_probability=0.4, goal_value=0.4,
                     implementation_effort=0.8, user_effort=0.9, execution_time=0.8, cost=0.7,
                     reversibility=0.3, reliability=0.3, risk_of_failure=0.8)
    comparison = select_strategy([bad, good], weights)
    assert comparison.selected_id == "good"
    assert comparison.strategies[0].expected_utility > comparison.strategies[1].expected_utility


def test_selector_requires_at_least_one_strategy():
    import pytest
    with pytest.raises(ValueError):
        select_strategy([], Settings().selector_weights)


def test_selector_weights_are_configurable():
    s1 = _strategy("a", correctness=1.0, cost=0.0)
    s2 = _strategy("b", correctness=0.0, cost=1.0)
    # Weight cost so heavily negative that a high-cost strategy always loses even with correctness=0.
    weights = {"correctness": 1.0, "cost": -100.0}
    comparison = select_strategy([s1, s2], weights)
    assert comparison.selected_id == "a"
