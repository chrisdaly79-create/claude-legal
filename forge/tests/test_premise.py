"""Required scenarios: false premise rejection, and valid-constraint preservation."""
from forge.reasoning.intent import heuristic_intent
from forge.reasoning.premise import heuristic_audit
from forge.schemas import PremiseStatus


def test_false_premise_python_csv_excel_is_rejected():
    intent = heuristic_intent(
        "Python cannot read CSV files without Excel, so show me how to automate Excel."
    )
    audit = heuristic_audit(intent)
    assert audit.has_material_defect is True
    false_findings = audit.defective_findings
    assert any("csv" in f.premise.lower() for f in false_findings)
    assert false_findings[0].defect_type


def test_valid_constraint_is_verified_not_rejected():
    intent = heuristic_intent(
        "The production server cannot have Python installed. How do I automate this deployment step?"
    )
    audit = heuristic_audit(intent)
    assert audit.has_material_defect is False
    constraint_findings = [f for f in audit.findings if "production server" in f.premise.lower()]
    assert constraint_findings
    assert constraint_findings[0].status == PremiseStatus.VERIFIED


def test_premise_audit_classifies_every_finding():
    intent = heuristic_intent("Git can't handle renamed files, so I always delete and recreate them.")
    audit = heuristic_audit(intent)
    assert all(f.status in set(PremiseStatus) for f in audit.findings)
