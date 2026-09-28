
from pathlib import Path
import tempfile

from app.onboarding.state import OnboardingState


def test_onboarding_state_roundtrip():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "onboarding.json"
        state = OnboardingState(p)
        assert state.completed() is False
        state.mark_completed()
        assert state.completed() is True
        state.reset()
        assert state.completed() is False
