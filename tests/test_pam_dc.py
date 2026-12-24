# (c) 2009-2024 Martin Wendt and contributors; see WsgiDAV https://github.com/mar10/wsgidav
# Licensed under the MIT license:
# http://www.opensource.org/licenses/mit-license.php
"""Tests for PAMDomainController (using a fake `pam` module)."""

import importlib
import os
import sys
import types

import pytest


class FakePam:
    """Accept every user, so only the `allow_users` check is tested."""

    code = 0
    reason = "Success"

    def authenticate(self, user_name, password, **kwargs):
        return True


@pytest.fixture
def make_dc(monkeypatch):
    """Return a factory for PAMDomainController (`python-pam` is not needed)."""
    module_name = "wsgidav.dc.pam_dc"
    monkeypatch.setitem(sys.modules, "pam", types.SimpleNamespace(pam=FakePam))
    monkeypatch.setattr(os, "getlogin", lambda: "martin")
    org_module = sys.modules.pop(module_name, None)
    pam_dc = importlib.import_module(module_name)

    yield lambda **opts: pam_dc.PAMDomainController(None, {"pam_dc": opts})

    # Don't leave a module behind that uses the fake
    del sys.modules[module_name]
    if org_module is not None:
        sys.modules[module_name] = org_module


@pytest.mark.parametrize(
    "opts, user_name, expected",
    [
        ({}, "rent", True),
        ({"allow_users": "all"}, "rent", True),
        ({"allow_users": "all", "deny_users": ["rent"]}, "rent", False),
        ({"allow_users": "current"}, "martin", True),
        ({"allow_users": "current", "deny_users": ["martin"]}, "martin", False),
        ({"allow_users": "current"}, "other", False),
        # Not a substring match with the option value
        ({"allow_users": "current"}, "rent", False),
        ({"allow_users": "current"}, "current", False),
        ({"allow_users": "current"}, "", False),
        ({"allow_users": ["rent", "joe"]}, "rent", True),
        ({"allow_users": ["current"]}, "rent", False),
        ({"allow_users": ["current"]}, "martin", False),
    ],
)
def test_allow_users(make_dc, opts, user_name, expected):
    dc = make_dc(**opts)
    assert dc.basic_auth_user("realm", user_name, "password", {}) is expected
