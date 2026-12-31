# (c) 2009-2026 Martin Wendt and contributors; see WsgiDAV https://github.com/mar10/wsgidav
# Licensed under the MIT license:
# http://www.opensource.org/licenses/mit-license.php
"""Test the `<include>` element of PROPFIND requests (#413)."""

from unittest.mock import patch

import pytest
import webtest

from wsgidav.fs_dav_provider import FileResource
from wsgidav.wsgidav_app import WsgiDAVApp

ALLPROP = "<D:allprop/>"
CUSTOM = "{urn:z}custom"


@pytest.fixture
def make_client(tmp_path):
    (tmp_path / "f.txt").write_text("content")

    def _make(**config):
        app = WsgiDAVApp(
            {
                "provider_mapping": {"/": str(tmp_path)},
                "simple_dc": {"user_mapping": {"*": True}},
                "logging": {"enable_loggers": []},
                **config,
            }
        )
        return webtest.TestApp(app)

    return _make


@pytest.fixture
def custom_prop():
    """Add a live property that is available, but not part of `allprop`."""
    org = FileResource.get_property_value

    def get_property_value(self, name):
        return "custom value" if name == CUSTOM else org(self, name)

    with patch.object(FileResource, "get_property_value", get_property_value):
        yield


def _propfind(client, body, *, path="/f.txt", depth="0", status=207):
    return client.request(
        path,
        method="PROPFIND",
        headers={"Depth": depth, "Content-Type": "text/xml"},
        body=f'<D:propfind xmlns:D="DAV:" xmlns:Z="urn:z">{body}</D:propfind>'.encode(),
        status=status,
    )


def _props(res, href="/f.txt"):
    """Return a list of (status code, property name, text) for one resource."""
    for response in res.xml.iter("{DAV:}response"):
        if response.findtext("{DAV:}href") == href:
            return [
                (propstat.findtext("{DAV:}status").split()[1], el.tag, el.text)
                for propstat in response.iter("{DAV:}propstat")
                for el in propstat.find("{DAV:}prop")
            ]
    raise AssertionError(f"No response for {href}")


@pytest.mark.parametrize(
    "body",
    [
        ALLPROP + "<D:include><Z:custom/></D:include>",
        "<D:include><Z:custom/></D:include>" + ALLPROP,
        ALLPROP + "<D:include><!-- x --><Z:custom/><Z:custom/></D:include>",
    ],
)
def test_include_adds_properties(make_client, custom_prop, body):
    client = make_client()
    allprop = _props(_propfind(client, ALLPROP))
    assert CUSTOM not in [name for _, name, _ in allprop]

    assert _props(_propfind(client, body)) == [
        *allprop,
        ("200", CUSTOM, "custom value"),
    ]


def test_include_applies_to_members(make_client, custom_prop):
    body = ALLPROP + "<D:include><Z:custom/></D:include>"
    res = _propfind(make_client(), body, path="/", depth="1")
    assert ("404", CUSTOM, None) in _props(res, "/")
    assert ("200", CUSTOM, "custom value") in _props(res)


def test_included_property_is_not_returned_twice(make_client):
    client = make_client()
    body = ALLPROP + "<D:include><D:getetag/></D:include>"
    assert _props(_propfind(client, body)) == _props(_propfind(client, ALLPROP))


def test_unknown_included_property_is_not_found(make_client):
    client = make_client()
    body = ALLPROP + "<D:include><Z:missing/></D:include>"
    assert _props(_propfind(client, body)) == [
        *_props(_propfind(client, ALLPROP)),
        ("404", "{urn:z}missing", None),
    ]


def test_empty_include(make_client):
    client = make_client()
    res = _propfind(client, ALLPROP + "<D:include/>")
    assert _props(res) == _props(_propfind(client, ALLPROP))


@pytest.mark.parametrize(
    "body",
    [
        "<D:include><D:getetag/></D:include>",
        "<D:propname/><D:include><D:getetag/></D:include>",
        "<D:prop><D:getetag/></D:prop><D:include><D:getetag/></D:include>",
    ],
)
def test_include_requires_allprop(make_client, body):
    _propfind(make_client(), body, status=400)


@pytest.mark.parametrize("omit", [False, True])
def test_include_honors_macos_quota_hotfix(make_client, omit):
    client = make_client(hotfixes={"macos_omit_quota_props": omit})
    res = _propfind(client, ALLPROP + "<D:include><D:quotaused/></D:include>")
    found = [item for item in _props(res) if item[1] == "{DAV:}quotaused"]
    assert found == ([] if omit else [("404", "{DAV:}quotaused", None)])
