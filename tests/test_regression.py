
from types import SimpleNamespace

from app.hardware.regression import detect_regression


def R(model, tps):
    return SimpleNamespace(model=model, tokens_per_second=tps)


def test_insufficient_history():
    r = detect_regression([R("m", 10), R("m", 9)])
    assert r.status == "INSUFFICIENT"


def test_regression_detected():
    history = [R("m", 20), R("m", 20), R("m", 20), R("m", 14)]
    r = detect_regression(history)
    assert r.status == "REGRESSION"
    assert r.delta_percent < -20


def test_warning_detected():
    history = [R("m", 20), R("m", 20), R("m", 20), R("m", 17)]
    r = detect_regression(history)
    assert r.status in {"WARNING", "REGRESSION"}


def test_ok_detected():
    history = [R("m", 20), R("m", 20), R("m", 20), R("m", 21)]
    r = detect_regression(history)
    assert r.status == "OK"
