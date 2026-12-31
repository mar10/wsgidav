# (c) 2009-2026 Martin Wendt and contributors; see WsgiDAV https://github.com/mar10/wsgidav
# Licensed under the MIT license:
# http://www.opensource.org/licenses/mit-license.php
"""Test removing the locks of other users (option `force_unlock_role`, #414)."""

import logging

import pytest
import webtest

from wsgidav.dc.simple_dc import SimpleDomainController
from wsgidav.wsgidav_app import WsgiDAVApp

LOCK_BODY = """<?xml version="1.0" encoding="utf-8"?>
<D:lockinfo xmlns:D="DAV:">
  <D:lockscope><D:{scope}/></D:lockscope>
  <D:locktype><D:write/></D:locktype>
</D:lockinfo>"""

ENABLED = {"force_unlock_role": "admin"}


class AnonymousAdminDC(SimpleDomainController):
    """Allow requests without credentials, and assign the role to them."""

    def require_authentication(self, realm, environ):
        if environ is None or "HTTP_AUTHORIZATION" in environ:
            return True
        environ["wsgidav.auth.roles"] = ("admin",)
        return False


@pytest.fixture
def make_client(tmp_path):
    (tmp_path / "pub" / "sub").mkdir(parents=True)
    (tmp_path / "f.txt").write_text("content")
    (tmp_path / "pub" / "sub" / "f.txt").write_text("content")

    def _make(*, roles=("admin",), auth=None, shares=None, **config):
        """`roles` are assigned to bob. Alice, who creates the locks, has none."""
        users = {"alice": {"password": "a"}, "bob": {"password": "b"}}
        if roles is not None:
            users["bob"]["roles"] = roles
        app = WsgiDAVApp(
            {
                "provider_mapping": {"/": str(tmp_path)},
                "http_authenticator": {
                    "accept_digest": False,
                    "default_to_digest": False,
                    **(auth or {}),
                },
                "simple_dc": {"user_mapping": {"*": users, **(shares or {})}},
                "logging": {"enable_loggers": []},
                **config,
            }
        )
        return webtest.TestApp(app)

    return _make


def _request(client, method, path, *, user=None, status, headers=None, body=""):
    client.authorization = ("Basic", (user, user[0])) if user else None
    return client.request(
        path, method=method, headers=headers or {}, body=body.encode(), status=status
    )


def _lock(client, path="/f.txt", *, user="alice", scope="exclusive"):
    body = LOCK_BODY.format(scope=scope)
    res = _request(client, "LOCK", path, user=user, status=200, body=body)
    return res.headers["Lock-Token"]


def _unlock(client, token, path="/f.txt", *, user="bob", status, headers=None):
    headers = {"Lock-Token": token, **(headers or {})}
    return _request(client, "UNLOCK", path, user=user, status=status, headers=headers)


def _assert_locked(client, token, path="/f.txt", *, locked=True):
    """Check if the resource is still locked with this token."""
    res = _request(client, "PROPFIND", path, user="alice", status=207)
    assert (token.strip("<>") in res.text) is locked


@pytest.mark.parametrize("config", [{}, ENABLED])
def test_owner(make_client, config):
    client = make_client(**config)
    token = _lock(client)
    _unlock(client, token, user="alice", status=204)
    _assert_locked(client, token, locked=False)


@pytest.mark.parametrize("roles", [["editor", "admin"], ("admin",), "admin"])
def test_user_with_role(make_client, roles):
    client = make_client(roles=roles, **ENABLED)
    token = _lock(client)
    _unlock(client, token, status=204)
    _assert_locked(client, token, locked=False)
    _lock(client, user="bob")


@pytest.mark.parametrize(
    "roles",
    [
        None,
        [],
        "",
        ["editor"],
        ["administrators"],
        ["Admin"],
        "administrators",
        "editor,admin",
        {"admin": False},
        True,
    ],
)
def test_user_without_role(make_client, roles):
    client = make_client(roles=roles, **ENABLED)
    token = _lock(client)
    _unlock(client, token, status=403)
    _assert_locked(client, token)


@pytest.mark.parametrize(
    "config", [{}, {"force_unlock_role": None}, {"force_unlock_role": ""}]
)
@pytest.mark.parametrize("roles", [["admin"], [""], [None], "", None])
def test_disabled(make_client, config, roles):
    client = make_client(roles=roles, **config)
    token = _lock(client)
    _unlock(client, token, status=403)
    _assert_locked(client, token)


@pytest.mark.parametrize("value", [True, 1, ["admin"], {"admin": True}, " "])
def test_invalid_option(make_client, value):
    with pytest.raises(ValueError, match="force_unlock_role"):
        make_client(force_unlock_role=value)


def test_roles_none(make_client):
    """A user name that is passed by a trusted server has no roles."""
    client = make_client(auth={"trusted_auth_header": "HTTP_X_USER"}, **ENABLED)
    token = _lock(client)
    _unlock(client, token, user=None, headers={"X-User": "bob"}, status=403)
    _assert_locked(client, token)


def test_anonymous(make_client):
    """Anonymous users are rejected, even if the domain controller adds the role."""
    client = make_client(auth={"domain_controller": AnonymousAdminDC}, **ENABLED)
    token = _lock(client)
    _unlock(client, token, user=None, status=403)
    _assert_locked(client, token)
    _unlock(client, token, status=204)


def test_role_in_request_header(make_client):
    client = make_client(roles=[], **ENABLED)
    token = _lock(client)
    headers = {
        "wsgidav.auth.roles": "admin",
        "Wsgidav-Auth-Roles": "admin",
        "Roles": "admin",
    }
    _unlock(client, token, headers=headers, status=403)
    _assert_locked(client, token)


def test_token_is_checked(make_client):
    """The role does not replace the lock token or the `If` header."""
    client = make_client(**ENABLED)
    token = _lock(client)
    other_token = _lock(client, "/pub/sub/f.txt")

    _request(client, "UNLOCK", "/f.txt", user="bob", status=400)
    _unlock(client, "<opaquelocktoken:unknown>", status=409)
    _unlock(client, other_token, status=409)
    _unlock(client, token, headers={"If": "(<opaquelocktoken:unknown>)"}, status=412)
    # A lock token in the `If` header must be owned by the user
    _unlock(client, token, headers={"If": f"({token})"}, status=412)
    _assert_locked(client, token)
    _assert_locked(client, other_token, "/pub/sub/f.txt")

    _unlock(client, token, status=204)


def test_shared_lock(make_client):
    """Only the lock with the given token is removed."""
    client = make_client(**ENABLED)
    token_1 = _lock(client, scope="shared")
    token_2 = _lock(client, scope="shared")
    _unlock(client, token_1, status=204)
    _assert_locked(client, token_1, locked=False)
    _assert_locked(client, token_2)


def test_lock_of_other_share(make_client, tmp_path):
    """A role that is assigned for '/pub' does not apply to a lock of '/'."""
    client = make_client(
        roles=[],
        shares={"/pub": {"bob": {"password": "b", "roles": ["admin"]}}},
        provider_mapping={"/": str(tmp_path), "/pub": str(tmp_path / "pub")},
        **ENABLED,
    )
    token = _lock(client, "/")
    _unlock(client, token, "/pub/sub/f.txt", status=403)
    _assert_locked(client, token, "/")
    _unlock(client, token, "/", user="alice", status=204)


def test_parent_folder_of_same_share(make_client, tmp_path):
    client = make_client(
        provider_mapping={"/": str(tmp_path), "/pub": str(tmp_path / "pub")},
        **ENABLED,
    )
    for path in ("/pub/", "/pub/sub/"):
        token = _lock(client, path)
        _unlock(client, token, "/pub/sub/f.txt", status=204)
        _assert_locked(client, token, path, locked=False)


def test_logging(make_client, caplog):
    client = make_client(**ENABLED)
    logger = logging.getLogger("wsgidav")
    logger.addHandler(caplog.handler)
    try:
        with caplog.at_level(logging.INFO, "wsgidav"):
            _unlock(client, _lock(client), user="alice", status=204)
            assert "another user" not in caplog.text
            token = _lock(client)
            _unlock(client, token, status=204)
    finally:
        logger.removeHandler(caplog.handler)
    assert "User 'bob' removed a lock of another user: " in caplog.text
    assert "'/f.txt', alice" in caplog.text
    assert token.strip("<>") not in caplog.text
