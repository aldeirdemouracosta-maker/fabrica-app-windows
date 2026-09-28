
from app.update.checker import UpdateChecker, _version_tuple


def test_version_tuple():
    assert _version_tuple("v1.2.3") > _version_tuple("1.2.2")


def test_update_without_endpoint_is_safe():
    info = UpdateChecker("1.1.0-preview", None).check()
    assert info.available is False
    assert info.error
