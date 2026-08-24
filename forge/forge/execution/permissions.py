"""Permission profiles: what class of action a given FORGE session is allowed to take."""
from __future__ import annotations

from enum import Enum

from ..schemas import ActionClass


class PermissionProfile(str, Enum):
    OBSERVE = "OBSERVE"
    BUILD = "BUILD"
    AUTONOMOUS = "AUTONOMOUS"
    HOST = "HOST"


# Which ActionClasses each profile permits without additional confirmation.
_ALLOWED: dict[PermissionProfile, set[ActionClass]] = {
    PermissionProfile.OBSERVE: {
        ActionClass.READ_ONLY,
    },
    PermissionProfile.BUILD: {
        ActionClass.READ_ONLY,
        ActionClass.REVERSIBLE_WRITE,
        ActionClass.MUTATING,
    },
    PermissionProfile.AUTONOMOUS: {
        ActionClass.READ_ONLY,
        ActionClass.REVERSIBLE_WRITE,
        ActionClass.MUTATING,
        ActionClass.EXTERNAL_SIDE_EFFECT,
    },
    PermissionProfile.HOST: {
        ActionClass.READ_ONLY,
        ActionClass.REVERSIBLE_WRITE,
        ActionClass.MUTATING,
        ActionClass.EXTERNAL_SIDE_EFFECT,
        ActionClass.PRIVILEGED,
    },
}

# DESTRUCTIVE is never in the auto-allow set for ANY profile — it always
# requires explicit per-call confirmation, regardless of profile. This is a
# deliberate floor, not a default that a profile switch can silently raise.
_NEVER_AUTO_ALLOWED = {ActionClass.DESTRUCTIVE}


class PermissionDenied(RuntimeError):
    def __init__(self, action_class: ActionClass, profile: PermissionProfile, reason: str = ""):
        self.action_class = action_class
        self.profile = profile
        msg = f"{action_class.value} action denied under {profile.value} profile"
        if reason:
            msg += f": {reason}"
        super().__init__(msg)


class PermissionGate:
    def __init__(self, profile: PermissionProfile):
        self.profile = profile

    def is_allowed(self, action_class: ActionClass) -> bool:
        if action_class in _NEVER_AUTO_ALLOWED:
            return False
        return action_class in _ALLOWED.get(self.profile, set())

    def requires_confirmation(self, action_class: ActionClass) -> bool:
        """DESTRUCTIVE and PRIVILEGED (outside HOST) always need explicit confirmation
        even if the caller is willing to force them."""
        if action_class == ActionClass.DESTRUCTIVE:
            return True
        if action_class == ActionClass.PRIVILEGED and self.profile != PermissionProfile.HOST:
            return True
        return False

    def check(self, action_class: ActionClass, *, confirmed: bool = False) -> None:
        if self.is_allowed(action_class):
            return
        if self.requires_confirmation(action_class) and confirmed:
            return
        raise PermissionDenied(action_class, self.profile)

    def label(self) -> str:
        marker = " [HOST MODE — broad machine access]" if self.profile == PermissionProfile.HOST else ""
        return f"{self.profile.value}{marker}"
