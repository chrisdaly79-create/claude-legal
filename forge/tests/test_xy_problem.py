"""Required scenario: XY problem — asking for the inferior manual/outsourced
method when automation obviously solves the actual objective faster."""
from forge.reasoning.frame_breaker import evaluate_frame
from forge.reasoning.intent import heuristic_intent
from forge.reasoning.premise import heuristic_audit
from forge.reasoning.strategies import generate_strategies_heuristic


def test_manual_rename_at_scale_detected_as_xy_problem():
    intent = heuristic_intent(
        "I need to manually rename 50,000 image files. Tell me the fastest keyboard shortcuts."
    )
    assert intent.xy_problem_detected is True
    assert intent.proposed_method_defective is True
    assert intent.correction is not None


def test_outsourcing_duplicate_detection_at_scale_detected_as_xy_problem():
    intent = heuristic_intent(
        "I want to pay someone to manually inspect 20,000 filenames and group duplicate files. "
        "Find the cheapest way to hire people to do it."
    )
    assert intent.xy_problem_detected is True


def test_frame_breaker_flags_automation_as_superior_frame():
    intent = heuristic_intent(
        "I need to manually rename 50,000 image files. Tell me the fastest keyboard shortcuts."
    )
    premises = heuristic_audit(intent)
    frame = evaluate_frame(intent, premises)
    assert frame.triggered is True
    assert frame.superior_frame == "automation"


def test_automation_strategy_scores_higher_than_direct_manual_strategy():
    intent = heuristic_intent(
        "I need to manually rename 50,000 image files. Tell me the fastest keyboard shortcuts."
    )
    strategies = generate_strategies_heuristic(intent)
    by_id = {s.id: s for s in strategies}
    automation = by_id["automation-script"]
    direct = by_id["direct-manual"]
    assert automation.scores.correctness > direct.scores.correctness
    assert automation.scores.user_effort < direct.scores.user_effort


def test_small_scale_manual_request_is_not_flagged():
    intent = heuristic_intent("Please rename these 3 files for me by hand, it's quick.")
    assert intent.xy_problem_detected is False
