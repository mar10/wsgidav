"""Tests for the SimpleDomainController."""

import logging
from types import SimpleNamespace

import pytest

from wsgidav.dc.simple_dc import SimpleDomainController


@pytest.fixture(autouse=True)
def _propagate_logs(monkeypatch):
    """The 'wsgidav' logger may be configured not to propagate to caplog."""
    monkeypatch.setattr(logging.getLogger("wsgidav"), "propagate", True)


def _make_dc(user_mapping, shares=("/", "/secret")):
    app = SimpleNamespace(provider_map=dict.fromkeys(shares))
    return SimpleDomainController(app, {"simple_dc": {"user_mapping": user_mapping}})


@pytest.mark.parametrize("key", ["/Secret", "/secret/", "secret", "/other"])
def test_warn_about_unknown_share(caplog, key):
    with caplog.at_level(logging.WARNING, logger="wsgidav"):
        _make_dc({"*": True, key: {"alice": {"password": "pw"}}})
    assert f"simple_dc.user_mapping[{key!r}]" in caplog.text


def test_no_warning_for_known_shares(caplog):
    with caplog.at_level(logging.WARNING, logger="wsgidav"):
        _make_dc({"*": True, "/": True, "/secret": {"alice": {"password": "pw"}}})
    assert not caplog.records


@pytest.mark.parametrize(
    ("password", "candidate", "expected"),
    [
        ("pw", "pw", True),
        ("pw", "PW", False),
        ("pw", "", False),
        ("p\u00e4ss\u20ac", "p\u00e4ss\u20ac", True),
        ("p\u00e4ss\u20ac", "pass", False),
        (1234, "1234", False),  # YAML number: never matched
        (None, "", False),
    ],
)
def test_basic_auth_user(password, candidate, expected):
    dc = _make_dc({"*": {"alice": {"password": password, "roles": ["editor"]}}})
    environ = {}
    assert dc.basic_auth_user("/", "alice", candidate, environ) is expected
    assert dc.basic_auth_user("/", "bob", candidate, environ) is False
    assert ("wsgidav.auth.roles" in environ) is expected
