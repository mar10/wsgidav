# (c) 2009-2026 Martin Wendt and contributors; see WsgiDAV https://github.com/mar10/wsgidav
# Licensed under the MIT license:
# http://www.opensource.org/licenses/mit-license.php
"""
Unit tests for PROPFIND related hotfixes (see issue #386).
"""

import shutil
import tempfile
import unittest

import pytest

from wsgidav.fs_dav_provider import FilesystemProvider
from wsgidav.wsgidav_app import WsgiDAVApp

webtest = pytest.importorskip("webtest")

# Request similar to the one sent by macOS Finder (WebDAVFS) on mount
MACOS_QUOTA_PROPFIND = b"""<?xml version="1.0" encoding="utf-8"?>
<D:propfind xmlns:D="DAV:">
  <D:prop>
    <D:getlastmodified/>
    <D:quota/>
    <D:quotaused/>
    <D:quota-available-bytes/>
    <D:quota-used-bytes/>
  </D:prop>
</D:propfind>
"""

# Standard RFC 4331 request (no Apple `quotaused`)
RFC4331_QUOTA_PROPFIND = b"""<?xml version="1.0" encoding="utf-8"?>
<D:propfind xmlns:D="DAV:">
  <D:prop>
    <D:getlastmodified/>
    <D:quota-available-bytes/>
    <D:quota-used-bytes/>
  </D:prop>
</D:propfind>
"""


class PropfindHotfixTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="wsgidav-test-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def _make_app(self, omit_quota_props):
        config = {
            "provider_mapping": {"/": FilesystemProvider(self.root)},
            "http_authenticator": {"domain_controller": None},
            "simple_dc": {"user_mapping": {"*": True}},
            # "verbose": 1,  # changing the log level may break subsequent logger tests
            "logging": {"enable_loggers": []},
            "property_manager": None,
            "lock_storage": True,
            "hotfixes": {"macos_omit_quota_props": omit_quota_props},
        }
        return webtest.TestApp(WsgiDAVApp(config))

    def _propfind(self, app, body):
        res = app.request(
            "/",
            method="PROPFIND",
            body=body,
            headers={"Depth": "0", "Content-Type": "application/xml"},
            status=207,
        )
        return res.body.decode("utf-8")

    def test_disabled_by_default(self):
        app = self._make_app(omit_quota_props=False)
        body = self._propfind(app, MACOS_QUOTA_PROPFIND)
        assert "getlastmodified" in body
        assert "quotaused" in body
        assert "quota-used-bytes" in body
        assert "quota-available-bytes" in body

    def test_omit_on_macos_request(self):
        app = self._make_app(omit_quota_props=True)
        body = self._propfind(app, MACOS_QUOTA_PROPFIND)
        assert "getlastmodified" in body
        assert "quota" not in body

    def test_keep_standard_rfc4331_request(self):
        app = self._make_app(omit_quota_props=True)
        body = self._propfind(app, RFC4331_QUOTA_PROPFIND)
        assert "getlastmodified" in body
        assert "quota-used-bytes" in body
        assert "quota-available-bytes" in body

    def test_match_any_namespace(self):
        app = self._make_app(omit_quota_props=True)
        body = self._propfind(
            app,
            b"""<?xml version="1.0" encoding="utf-8"?>
<D:propfind xmlns:D="DAV:" xmlns:A="http://apple.com/ns/">
  <D:prop>
    <D:getlastmodified/>
    <A:quotaused/>
    <D:quota-used-bytes/>
  </D:prop>
</D:propfind>
""",
        )
        assert "getlastmodified" in body
        assert "quota" not in body
