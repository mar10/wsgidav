# (c) 2009-2026 Martin Wendt and contributors; see WsgiDAV https://github.com/mar10/wsgidav
# Licensed under the MIT license:
# http://www.opensource.org/licenses/mit-license.php
"""Test requests with unusual XML bodies."""

from unittest.mock import patch

import pytest
import webtest

from wsgidav.dav_provider import _DAVResource
from wsgidav.wsgidav_app import WsgiDAVApp

DTD = '<!DOCTYPE a [<!ENTITY x "y">]>'
PROPFIND = '<D:propfind xmlns:D="DAV:"><D:prop>{}<D:displayname/></D:prop></D:propfind>'
PROPPATCH = (
    '<D:propertyupdate xmlns:D="DAV:" xmlns:Z="urn:z">{0}<D:set>{0}<D:prop>{0}'
    "<Z:p>value</Z:p></D:prop></D:set></D:propertyupdate>"
)
LOCK = (
    '<D:lockinfo xmlns:D="DAV:">{0}<D:lockscope>{0}<D:exclusive/></D:lockscope>'
    "<D:locktype>{0}<D:write/></D:locktype><D:owner>{0}joe</D:owner></D:lockinfo>"
)
METHODS = [
    ("PROPFIND", PROPFIND, 207),
    ("PROPPATCH", PROPPATCH, 207),
    ("LOCK", LOCK, 200),
]


@pytest.fixture
def client(tmp_path):
    (tmp_path / "f.txt").write_text("content")
    app = WsgiDAVApp(
        {
            "provider_mapping": {"/": str(tmp_path)},
            "simple_dc": {"user_mapping": {"*": True}},
            "property_manager": True,
            "logging": {"enable_loggers": []},
        }
    )
    return webtest.TestApp(app)


def _request(client, method, body, *, status, path="/f.txt"):
    return client.request(
        path,
        method=method,
        headers={"Depth": "0", "Content-Type": "text/xml"},
        body=body.encode(),
        status=status,
    )


@pytest.mark.parametrize("node", ["<!-- comment -->", "<?pi data?>"])
@pytest.mark.parametrize("method, body, status", METHODS)
def test_comments_are_ignored(client, method, body, status, node):
    res = _request(client, method, body.format(node), status=status)
    assert "HTTP/1.1 500" not in res.text


@pytest.mark.parametrize(
    "method, body",
    [
        ("PROPFIND", PROPFIND.format("&x;")),
        ("PROPPATCH", PROPPATCH.format("").replace("value", "&x;")),
        ("LOCK", LOCK.format("").replace("joe", "&x;")),
    ],
)
def test_entities_are_rejected(client, method, body):
    _request(client, method, DTD + body, status=400)


def test_rejected_lock_does_not_block_writing(client):
    body = DTD + LOCK.format("").replace("joe", "&x;")
    _request(client, "LOCK", body, status=400, path="/")
    client.put("/f.txt", b"new", status=204)


def test_lock_is_released_if_response_fails(client):
    with patch.object(
        _DAVResource, "get_property_value", side_effect=RuntimeError("test")
    ):
        _request(client, "LOCK", LOCK.format(""), status=500)
    client.put("/f.txt", b"new", status=204)


def test_propfind_propname(tmp_path):
    """`propname` returns the names of all properties, but no values."""
    (tmp_path / "f.txt").write_text("x")
    app = webtest.TestApp(
        WsgiDAVApp(
            {
                "provider_mapping": {"/": str(tmp_path)},
                "simple_dc": {"user_mapping": {"*": True}},
                "logging": {"enable_loggers": []},
            }
        )
    )
    res = app.request(
        "/f.txt",
        method="PROPFIND",
        headers={"Depth": "0"},
        body=b'<D:propfind xmlns:D="DAV:"><D:propname/></D:propfind>',
        status=207,
    )
    prop = res.xml.find(".//{DAV:}prop")
    assert prop is not None
    assert prop.find("{DAV:}getetag") is not None
    assert not any(el.text for el in prop)
