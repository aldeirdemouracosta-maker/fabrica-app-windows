
from types import SimpleNamespace
from app.privacy.external_guard import decide_external_call

def test_offline_blocks_external():
    g = SimpleNamespace(mode="offline", confirm_external_calls=True)
    t = SimpleNamespace(external_allowed=True)
    d = decide_external_call(g, t, None)
    assert d.allowed is False

def test_task_block_wins():
    g = SimpleNamespace(mode="hybrid", confirm_external_calls=False)
    t = SimpleNamespace(external_allowed=False)
    d = decide_external_call(g, t, None)
    assert d.allowed is False

def test_project_block_wins():
    g = SimpleNamespace(mode="hybrid", confirm_external_calls=False)
    t = SimpleNamespace(external_allowed=True)
    p = SimpleNamespace(allow_external_ai=False, confirm_each_external_call=False)
    d = decide_external_call(g, t, p)
    assert d.allowed is False

def test_hybrid_can_require_confirmation():
    g = SimpleNamespace(mode="hybrid", confirm_external_calls=False)
    t = SimpleNamespace(external_allowed=True)
    p = SimpleNamespace(allow_external_ai=True, confirm_each_external_call=True)
    d = decide_external_call(g, t, p)
    assert d.allowed is True
    assert d.requires_confirmation is True
