# (c) 2009-2024 Martin Wendt and contributors; see WsgiDAV https://github.com/mar10/wsgidav
# Licensed under the MIT license:
# http://www.opensource.org/licenses/mit-license.php
"""
Unit test for wsgidav HTTP request functionality

This test suite uses webtest.TestApp to send fake requests to the WSGI
stack.

See http://webtest.readthedocs.org/en/latest/
    (successor of http://pythonpaste.org/testing-applications.html)
"""

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.parse import quote

import pytest

from tests.util import create_test_folder
from wsgidav import util
from wsgidav.fs_dav_provider import FilesystemProvider
from wsgidav.wsgidav_app import WsgiDAVApp

try:
    import webtest
except ImportError:
    print("*" * 70, file=sys.stderr)
    print("Could not import webtest.TestApp: some tests will fail.", file=sys.stderr)
    print(
        "Try 'pip install WebTest' or use 'python setup.py test' to run these tests.",
        file=sys.stderr,
    )
    print("*" * 70, file=sys.stderr)
    raise pytest.skip(
        "Skip tests that require WebTest", allow_module_level=True
    ) from None

# ========================================================================
# ServerTest
# ========================================================================


class ServerTest(unittest.TestCase):
    """Test wsgidav_app using paste.fixture."""

    def _makeWsgiDAVApp(
        self, share_path, with_authentication, fs_opts=None, config_opts=None
    ):
        provider = FilesystemProvider(share_path, fs_opts=fs_opts or {})

        config = {
            "provider_mapping": {"/": provider},
            # None: dc.simple_dc.SimpleDomainController(user_mapping)
            "http_authenticator": {"domain_controller": None},
            "simple_dc": {"user_mapping": {"*": True}},  # anonymous access
            "verbose": 1,
            "logging": {"enable_loggers": []},
            "property_manager": None,  # None: no property manager
            "lock_storage": True,  # True: use LockManager(lock_storage.LockStorageDict)
        }
        if config_opts:
            config.update(config_opts)

        if with_authentication:
            config["http_authenticator"].update(
                {
                    "accept_basic": True,
                    "accept_digest": False,
                    "default_to_digest": False,
                }
            )
            config["simple_dc"]["user_mapping"] = {
                "/": {"tester": {"password": "secret", "description": "", "roles": []}}
            }

        return WsgiDAVApp(config)

    def setUp(self):
        self.temp_paths = []
        self.root_path = create_test_folder("wsgidav-test")
        wsgi_app = self._makeWsgiDAVApp(self.root_path, False)
        self.app = webtest.TestApp(wsgi_app)

    def tearDown(self):
        del self.app
        shutil.rmtree(self.root_path, ignore_errors=True)
        for path in self.temp_paths:
            shutil.rmtree(path, ignore_errors=True)

    def testPreconditions(self):
        """Environment must be set."""
        self.assertTrue(
            __debug__, "__debug__ must be True, otherwise asserts are ignored"
        )

    def testDirBrowser(self):
        """Server must respond to GET on a collection."""
        app = self.app
        # Access collection (expect '200 Ok' with HTML response)
        res = app.get("/", status=200)
        assert "WsgiDAV - Index of /" in res, "Could not list root share"
        assert "readme.txt" in res, "Fixture content"
        assert "Lotosblütenstengel (蓮花莖).docx" in res, "Encoded fixture content"

        # Access unmapped resource (expect '404 Not Found')
        res = app.get("/not-existing-124/", status=404)

        res = app.get("/subfolder/", status=200)
        # res = app.get("/subfolder", status=301)
        res = app.get("/subfolder")  # seems to follow redirects?

    def testGetPut(self):
        """Read and write file contents."""
        app = self.app

        # Prepare file content
        data1 = b"this is a file\nwith two lines"
        data2 = b"this is another file\nwith three lines\nsee?"
        # Big file with 10 MB
        lines = []
        line = "." * (1000 - 6 - len("\n"))
        for i in range(10 * 1000):
            lines.append("%04i: %s\n" % (i, line))
        data3 = "".join(lines)
        data3 = util.to_bytes(data3)

        # Remove old test files
        app.delete("/file1.txt", expect_errors=True)
        app.delete("/file2.txt", expect_errors=True)
        app.delete("/file3.txt", expect_errors=True)

        # Access unmapped resource (expect '404 Not Found')
        app.delete("/file1.txt", status=404)
        app.get("/file1.txt", status=404)

        # PUT a small file (expect '201 Created')
        app.put("/file1.txt", params=data1, status=201)

        res = app.get("/file1.txt", status=200)
        assert res.body == data1, "GET file content different from PUT"

        # PUT overwrites a small file (expect '204 No Content')
        app.put("/file1.txt", params=data2, status=204)

        res = app.get("/file1.txt", status=200)
        assert res.body == data2, "GET file content different from PUT"

        # PUT writes a big file (expect '201 Created')
        app.put("/file2.txt", params=data3, status=201)

        res = app.get("/file2.txt", status=200)
        assert res.body == data3, "GET file content different from PUT"

        # Request must not contain a body (expect '415 Media Type Not
        # Supported')
        app.request(
            "/file1.txt",
            method="GET",
            headers={"Content-Length": util.to_str(len(data1))},
            body=data1,
            status=415,
        )

        # Delete existing resource (expect '204 No Content')
        app.delete("/file1.txt", status=204)
        # Get deleted resource (expect '404 Not Found')
        app.get("/file1.txt", status=404)

        # PUT a small file (expect '201 Created')
        app.put("/file1.txt", params=data1, status=201)

    def testEncoding(self):
        """Handle special characters."""
        app = self.app
        uniData = (
            "This is a file with special characters:\n"
            + "Umlaute(äöüß)\n"
            + "Euro(\u20ac)\n"
            + "Male(\u2642)"
        )

        data = uniData.encode("utf8")

        # From PEP 3333:
        # enc, esc = sys.getfilesystemencoding(), 'surrogateescape'
        # def unicode_to_wsgi(u):
        #     # Convert an environment variable to a WSGI "bytes-as-unicode" string
        #     return u.encode(enc, esc).decode('iso-8859-1')
        # def wsgi_to_bytes(s):
        #     return s.encode('iso-8859-1')

        def __testrw(filename):
            # print(util.string_repr(filename))
            app.delete(filename, expect_errors=True)
            app.put(filename, params=data, status=201)
            res = app.get(filename, status=200)
            assert res.body == data, "GET file content different from PUT"

        # filenames with umlauts äöüß
        #
        # See https://www.python.org/dev/peps/pep-3333/#unicode-issues
        # NOTE:
        #   Only latin-1 encoded bytestrings are allowed in filenames
        #
        # TODO: Py3: seems that webtest.TestApp
        #   - Py2: only supports latin-1 bytestrings?
        #   - Py3: only supports ascii

        def unicode_to_url(s):
            # TODO: Py3: Is this the correct way?
            return quote(s.encode("utf8"))

        # äöüß: (part of latin1)
        __testrw(unicode_to_url("/file uml(\u00e4\u00f6\u00fc\u00df).txt"))
        # Euro sign (not latin1, but Cp1252)
        __testrw(unicode_to_url("/file euro(\u20ac).txt"))
        # Male sign (only utf8)
        __testrw(unicode_to_url("/file male(\u2642).txt"))

    def testAuthentication(self):
        """Require login."""
        # Prepare file content (currently without authentication)
        data1 = b"this is a file\nwith two lines"
        app = self.app
        app.get("/file1.txt", status=404)  # not found
        app.put("/file1.txt", params=data1, status=201)
        app.get("/file1.txt", status=200)

        # Re-create test app with authentication
        wsgi_app = self._makeWsgiDAVApp(self.root_path, True)
        app = self.app = webtest.TestApp(wsgi_app)

        # Anonymous access must fail (expect 401 Not Authorized)
        # Existing resource
        app.get("/file1.txt", status=401)
        # Non-existing resource
        app.get("/not_existing_file.txt", status=401)
        # Root container
        app.get("/", status=401)

        # Try basic access authentication
        user = "tester"
        password = "secret"
        creds = util.calc_base64(user + ":" + password)
        headers = {"Authorization": "Basic %s" % creds}
        # Existing resource
        app.get("/file1.txt", headers=headers, status=200)
        # Non-existing resource (expect 404 NotFound)
        app.get("/not_existing_file.txt", headers=headers, status=404)

    def testPropfindInfiniteDepth(self):
        """`allow_propfind_infinite` controls 'Depth: infinity' PROPFIND (#390)."""
        body = b'<D:propfind xmlns:D="DAV:"><D:allprop/></D:propfind>'

        def propfind(app, depth, status, path="/"):
            headers = {"Content-Type": "application/xml"}
            if depth is not None:
                headers["Depth"] = depth
            return app.request(
                path, method="PROPFIND", headers=headers, body=body, status=status
            )

        self.app.put("/file1.txt", params=b"data", status=201)

        # Default: infinite depth is rejected for collections,
        # missing Depth means infinity
        app = self.app
        propfind(app, "0", 207)
        propfind(app, "1", 207)
        res = propfind(app, "infinity", 403)
        assert "propfind-finite-depth" in res.text
        propfind(app, "Infinity", 403)
        res = propfind(app, None, 403)
        assert "propfind-finite-depth" in res.text
        # Non-collections are not affected
        propfind(app, "infinity", 207, path="/file1.txt")
        propfind(app, None, 207, path="/file1.txt")
        # Non-existing resources still return 404
        propfind(app, None, 404, path="/not_existing/")

        app = webtest.TestApp(
            self._makeWsgiDAVApp(
                self.root_path, False, config_opts={"allow_propfind_infinite": True}
            )
        )
        res = propfind(app, None, 207)
        assert "/subfolder/" in res.text
        propfind(app, "infinity", 207)

    def testFollowSymlinksRejectsTraversalWithoutSymlink(self):
        """Traversal outside root must fail, even when follow_symlinks is enabled."""
        outside_data = b"outside-root-secret"
        outside_path = self.root_path + "-outside.txt"
        with open(outside_path, "wb") as f:
            f.write(outside_data)
        self.addCleanup(
            lambda: os.path.exists(outside_path) and os.remove(outside_path)
        )

        wsgi_app = self._makeWsgiDAVApp(
            self.root_path, False, fs_opts={"follow_symlinks": True}
        )
        app = webtest.TestApp(wsgi_app)

        # ../ resolves outside the root and must not be exposed unless explicitly
        # mounted through a symlink inside the share.
        res = app.get(f"/../{os.path.basename(outside_path)}", expect_errors=True)
        assert res.status_int != 200, "Traversal outside root must be rejected"
        assert outside_data not in res.body, "Outside file content must not leak"

    def testRejectsSymlinkedParentTraversal(self):
        """`follow_symlinks=False` must block access below symlinked folders."""
        outside_path = tempfile.mkdtemp(prefix="wsgidav-outside-")
        self.temp_paths.append(outside_path)
        Path(outside_path, "secret.txt").write_bytes(b"top secret")

        try:
            os.symlink(outside_path, os.path.join(self.root_path, "linkdir"))
        except (AttributeError, NotImplementedError, OSError) as e:
            self.skipTest(f"Symlinks are not supported in this test environment: {e}")

        res = self.app.get("/", status=200)
        assert "linkdir" not in res.text, "Symlinked folders should not be listed"
        self.app.get("/linkdir", status=403)
        self.app.get("/linkdir/secret.txt", status=403)

        app = webtest.TestApp(
            self._makeWsgiDAVApp(
                self.root_path, False, fs_opts={"follow_symlinks": True}
            )
        )
        res = app.get("/linkdir/secret.txt", status=200)
        assert res.body == b"top secret"


# ========================================================================


if __name__ == "__main__":
    unittest.main()
