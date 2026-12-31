# (c) 2009-2026 Martin Wendt and contributors; see WsgiDAV https://github.com/mar10/wsgidav
# Licensed under the MIT license:
# http://www.opensource.org/licenses/mit-license.php
"""Test conditional request headers (RFC 9110, section 13)."""

import shutil
import unittest

import pytest

from tests.util import create_test_folder
from wsgidav import util
from wsgidav.fs_dav_provider import FilesystemProvider
from wsgidav.wsgidav_app import WsgiDAVApp

webtest = pytest.importorskip("webtest")


class ConditionalRequestTest(unittest.TestCase):
    def setUp(self):
        self.root_path = create_test_folder("wsgidav-test-conditionals")
        config = {
            "provider_mapping": {"/": FilesystemProvider(self.root_path)},
            "http_authenticator": {"domain_controller": None},
            "simple_dc": {"user_mapping": {"*": True}},
            "verbose": 1,
            "logging": {"enable_loggers": []},
        }
        self.app = webtest.TestApp(WsgiDAVApp(config))
        self.app.put("/file.txt", params=b"data", status=201)
        res = self.app.get("/file.txt", status=200)
        self.etag = res.headers["ETag"]
        self.last_modified = res.headers["Last-Modified"]
        timestamp = util.parse_time_string(self.last_modified)
        self.earlier = util.get_rfc1123_time(timestamp - 60)
        self.later = util.get_rfc1123_time(timestamp + 60)

    def tearDown(self):
        shutil.rmtree(self.root_path, ignore_errors=True)

    def _request(self, method, headers, status):
        return self.app.request(
            "/file.txt", method=method, headers=headers, status=status
        )

    def test_if_modified_since(self):
        for method in ("GET", "HEAD"):
            self._request(method, {"If-Modified-Since": self.last_modified}, 304)
            self._request(method, {"If-Modified-Since": self.later}, 304)
            self._request(method, {"If-Modified-Since": self.earlier}, 200)

    def test_if_none_match_overrides_if_modified_since(self):
        for method in ("GET", "HEAD"):
            for date in (self.earlier, self.last_modified, self.later):
                headers = {"If-None-Match": self.etag, "If-Modified-Since": date}
                self._request(method, headers, 304)
                headers = {"If-None-Match": '"other"', "If-Modified-Since": date}
                self._request(method, headers, 200)

    def test_if_modified_since_is_ignored_for_put(self):
        for date in (self.last_modified, self.later):
            self.app.put(
                "/file.txt",
                params=b"data",
                headers={"If-Modified-Since": date},
                status=204,
            )
