import pytest

from forge.execution.classifier import classify_command
from forge.execution.permissions import PermissionDenied, PermissionGate, PermissionProfile
from forge.schemas import ActionClass


@pytest.mark.parametrize("command,expected", [
    ("ls -la", ActionClass.READ_ONLY),
    ("git status", ActionClass.READ_ONLY),
    ("git add .", ActionClass.REVERSIBLE_WRITE),
    ("mkdir foo", ActionClass.MUTATING),
    ("pip install requests", ActionClass.MUTATING),
    ("rm -rf /", ActionClass.DESTRUCTIVE),
    ("rm -rf build/", ActionClass.DESTRUCTIVE),
    ("git push --force origin main", ActionClass.DESTRUCTIVE),
    ("sudo apt-get update", ActionClass.PRIVILEGED),
    ("git push origin main", ActionClass.EXTERNAL_SIDE_EFFECT),
])
def test_classify_command(command, expected):
    action_class, _reason = classify_command(command)
    assert action_class == expected


def test_observe_profile_blocks_writes():
    gate = PermissionGate(PermissionProfile.OBSERVE)
    assert gate.is_allowed(ActionClass.READ_ONLY)
    assert not gate.is_allowed(ActionClass.MUTATING)
    with pytest.raises(PermissionDenied):
        gate.check(ActionClass.MUTATING)


def test_build_profile_allows_mutation_not_external():
    gate = PermissionGate(PermissionProfile.BUILD)
    assert gate.is_allowed(ActionClass.MUTATING)
    assert not gate.is_allowed(ActionClass.EXTERNAL_SIDE_EFFECT)


def test_destructive_never_auto_allowed_even_in_host_mode():
    gate = PermissionGate(PermissionProfile.HOST)
    assert not gate.is_allowed(ActionClass.DESTRUCTIVE)
    with pytest.raises(PermissionDenied):
        gate.check(ActionClass.DESTRUCTIVE, confirmed=False)
    # Even confirmed, DESTRUCTIVE requires the caller to explicitly pass through
    # requires_confirmation() — check() lets it through only when confirmed=True.
    gate.check(ActionClass.DESTRUCTIVE, confirmed=True)


def test_host_mode_label_is_visibly_identifiable():
    gate = PermissionGate(PermissionProfile.HOST)
    assert "HOST" in gate.label()
    assert "HOST MODE" in gate.label()
