"""Malformed requests must be answered with 4xx instead of 500."""

import base64

import pytest
import webtest

from wsgidav import util
from wsgidav.wsgidav_app import WsgiDAVApp

DIGEST = (
    'Digest username="alice", realm="/", nonce="x", uri="{uri}", '
    'response="{response}", qop=auth, nc=00000001, cnonce="c"'
)


@pytest.fixture
def make_client(tmp_path):
    (tmp_path / "f.txt").write_text("x")

    def _make(user_mapping):
        config = {
            "provider_mapping": {"/": str(tmp_path)},
            "simple_dc": {"user_mapping": {"*": user_mapping}},
            "logging": {"enable_loggers": []},
        }
        return webtest.TestApp(WsgiDAVApp(config))

    return _make


@pytest.mark.parametrize(
    "credentials",
    [
        "!!!",
        "YWJj",  # 'abc': no colon
        "YWJ",  # invalid padding
        base64.b64encode(b"\xff:x").decode(),  # not UTF-8
    ],
)
def test_malformed_basic_header(make_client, credentials):
    client = make_client({"alice": {"password": "pw"}})
    res = client.get(
        "/f.txt", headers={"Authorization": f"Basic {credentials}"}, status=401
    )
    assert res.headers["WWW-Authenticate"].startswith("Basic ")


@pytest.mark.parametrize(
    ("uri", "response"),
    [
        ("/f.txt", "\xe9"),  # not ASCII
        ("http://[x", "a"),  # not a valid URL
    ],
)
def test_malformed_digest_header(make_client, uri, response):
    client = make_client({"alice": {"password": "pw"}})
    header = DIGEST.format(uri=uri, response=response)
    client.get("/f.txt", headers={"Authorization": header}, status=401)


def _call_asterisk(client, method):
    """Send a request in asterisk-form (webtest only accepts absolute paths)."""
    environ = webtest.TestRequest.blank("/").environ
    environ.update({"REQUEST_METHOD": method, "PATH_INFO": "*"})
    started = []
    app = client.app
    body = b"".join(app(environ, lambda *args: started.append(args)))
    return started[0][0], body


def test_asterisk_form(make_client):
    client = make_client(True)
    assert _call_asterisk(client, "OPTIONS")[0].startswith("200 ")
    for method in ("GET", "PUT", "DELETE", "PROPFIND"):
        assert _call_asterisk(client, method)[0].startswith("400 "), method


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Second-60", 60),
        ("Second-0060", 60),
        ("Infinite, Second-60", -1),
        ("Second-" + "9" * 5000, -1),
        ("Second-" + "0" * 5000, None),
    ],
)
def test_timeout_header(value, expected):
    assert util.read_timeout_value_header(value) == expected


def test_invalid_middleware_class(tmp_path):
    config = {
        "provider_mapping": {"/": str(tmp_path)},
        "simple_dc": {"user_mapping": {"*": True}},
        "middleware_stack": [dict],
        "logging": {"enable_loggers": []},
    }
    with pytest.raises(ValueError, match="Invalid middleware"):
        WsgiDAVApp(config)
