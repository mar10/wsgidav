# (c) 2009-2024 Martin Wendt and contributors; see WsgiDAV https://github.com/mar10/wsgidav
# Licensed under the MIT license:
# http://www.opensource.org/licenses/mit-license.php
"""Unit tests for the virtual resources in wsgidav.samples"""

import unittest

import webtest

from wsgidav.samples.dav_provider_tools import VirtualTextResource
from wsgidav.samples.virtual_dav_provider import VirtualResourceProvider
from wsgidav.wsgidav_app import WsgiDAVApp


class VirtualTextResourceTest(unittest.TestCase):
    def setUp(self):
        self.environ = {"wsgidav.provider": None}

    def test_display_info_uses_display_type(self):
        res = VirtualTextResource(
            "/readme.txt",
            self.environ,
            "hello",
            display_name="Readme",
            display_type="Release notes",
        )
        assert res.get_display_name() == "Readme"
        assert res.get_display_info() == {"type": "Release notes"}
        assert res.support_etag() is False

    def test_display_info_default(self):
        res = VirtualTextResource("/readme.txt", self.environ, "hello")
        assert res.get_display_name() == "readme.txt"
        assert res.get_display_info() == {"type": "Virtual info file"}


class VirtualResourceProviderTest(unittest.TestCase):
    def setUp(self):
        config = {
            "provider_mapping": {"/": VirtualResourceProvider()},
            "simple_dc": {"user_mapping": {"*": True}},  # anonymous access
            "verbose": 1,
            "logging": {"enable_loggers": []},
        }
        self.app = webtest.TestApp(WsgiDAVApp(config))

    def test_get_virtual_artifact(self):
        res = self.app.get("/by_key/1/.Info.txt", status=200)
        assert res.body.startswith(b"My doc 1\n")
        res = self.app.get("/by_key/1/.Info.html", status=200)
        assert b"<title>My doc 1</title>" in res.body


if __name__ == "__main__":
    unittest.main()
