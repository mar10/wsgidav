# (c) 2009-2026 Martin Wendt and contributors; see WsgiDAV https://github.com/mar10/wsgidav
# Licensed under the MIT license:
# http://www.opensource.org/licenses/mit-license.php
"""
Unit tests for the directory browser.
"""

import os
import shutil
import tempfile
import unittest
from html.parser import HTMLParser

import pytest

from wsgidav.fs_dav_provider import FilesystemProvider
from wsgidav.wsgidav_app import WsgiDAVApp

webtest = pytest.importorskip("webtest")


class EditLinkParser(HTMLParser):
    """Collect the attributes of all 'Edit with Libre Office' links."""

    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "a" and ("class", "edit2") in attrs:
            self.links.append(dict(attrs))


class DirBrowserTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="wsgidav-test-")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_edit_link_with_apostrophe(self):
        """The edit link must contain the complete file name."""
        with open(os.path.join(self.root, "Martin's file.docx"), "w"):
            pass
        config = {
            "provider_mapping": {"/": FilesystemProvider(self.root)},
            "http_authenticator": {"domain_controller": None},
            "simple_dc": {"user_mapping": {"*": True}},
            "logging": {"enable_loggers": []},
        }
        app = webtest.TestApp(WsgiDAVApp(config))

        parser = EditLinkParser()
        parser.feed(app.get("/", status=200).text)

        assert parser.links == [
            {
                "class": "edit2",
                "title": "Edit with Libre Office",
                "href": "vnd.libreoffice.command:ofv|u|Martin's%20file.docx",
            }
        ]


if __name__ == "__main__":
    unittest.main()


def test_get_folder_with_body(tmp_path):
    """A request body is not supported, but must not cause a 500."""
    app = webtest.TestApp(
        WsgiDAVApp(
            {
                "provider_mapping": {"/": FilesystemProvider(str(tmp_path))},
                "simple_dc": {"user_mapping": {"*": True}},
                "logging": {"enable_loggers": []},
            }
        )
    )
    app.request("/", method="GET", body=b"abc", status=415)
