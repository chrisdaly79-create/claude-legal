from forge.reasoning.intent import heuristic_intent


def test_intent_splits_surface_and_objective():
    result = heuristic_intent("Please help me summarize this article.")
    assert result.surface_request.startswith("Please help me")
    assert result.actual_objective


def test_valid_environment_constraint_is_preserved_not_flagged():
    result = heuristic_intent(
        "The production server cannot have Python installed. How do I automate this deployment step?"
    )
    assert any("production server" in c.lower() for c in result.constraints)
    assert result.proposed_method_defective is False


def test_success_conditions_present():
    result = heuristic_intent("Build me a script that dedupes files.")
    assert result.success_conditions
