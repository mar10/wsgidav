"""Tests for the built-in ext-wsgiutils server."""

import threading
from http.client import HTTPConnection

import pytest

from wsgidav.server.ext_wsgiutils_server import ExtServer
from wsgidav.wsgidav_app import WsgiDAVApp


@pytest.fixture
def request_server(tmp_path):
    """Serve `tmp_path` and return a function that sends requests to it."""
    config = {
        "simple_dc": {"user_mapping": {"*": True}},
        "provider_mapping": {"/": str(tmp_path)},
    }
    server = ExtServer(("127.0.0.1", 0), {"": WsgiDAVApp(config)})
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def _request(method, path):
        conn = HTTPConnection("127.0.0.1", server.server_address[1], timeout=3)
        try:
            conn.request(method, path)
            response = conn.getresponse()
            return response.status, response.read()
        finally:
            conn.close()

    yield _request

    server.shutdown()
    thread.join(timeout=10)
    server.server_close()


def test_semicolon_is_part_of_the_path(tmp_path, request_server):
    """A ';' suffix must not be cut off, or another file would be addressed."""
    short = tmp_path / "notes"
    full = tmp_path / "notes;old.txt"
    short.write_bytes(b"other file")
    full.write_bytes(b"content")

    assert request_server("GET", "/notes;old.txt") == (200, b"content")
    # The query is still split off
    assert request_server("GET", "/notes;old.txt?a=b") == (200, b"content")

    status, _ = request_server("DELETE", "/notes;old.txt")
    assert status == 204
    assert not full.exists()
    assert short.read_bytes() == b"other file"
