"""Tests for the built-in ext-wsgiutils server."""

import logging
import socket
import struct
import threading
from http.client import HTTPConnection

import pytest

from wsgidav.server import ext_wsgiutils_server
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

    def _request(method, path, **kwargs):
        conn = HTTPConnection("127.0.0.1", server.server_address[1], timeout=3)
        try:
            conn.request(method, path, **kwargs)
            response = conn.getresponse()
            return response.status, response.read()
        finally:
            conn.close()

    _request.port = server.server_address[1]
    _request.server = server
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


@pytest.mark.parametrize(
    "body", [b"", b"content", b"0123456789" * 100_000], ids=["empty", "small", "large"]
)
def test_put_does_not_wait_for_disconnect(tmp_path, request_server, body):
    """Reading the body must stop at Content-Length, not at end of stream."""
    assert request_server("PUT", "/new.txt", body=body)[0] == 201
    assert (tmp_path / "new.txt").read_bytes() == body

    assert request_server("PUT", "/new.txt", body=b"changed")[0] == 204
    assert (tmp_path / "new.txt").read_bytes() == b"changed"


def test_put_keeps_connection_usable(tmp_path, request_server):
    """The next request on a persistent connection must not be consumed."""
    conn = HTTPConnection("127.0.0.1", request_server.port, timeout=3)
    try:
        for name in ("a.txt", "b.txt"):
            conn.request("PUT", f"/{name}", body=name.encode())
            response = conn.getresponse()
            response.read()
            assert response.status == 201
            assert (tmp_path / name).read_bytes() == name.encode()
    finally:
        conn.close()


def test_rejected_put_keeps_connection_usable(tmp_path, request_server):
    """An unread body must not be taken for the next request."""
    (tmp_path / "file.txt").write_bytes(b"content")
    conn = HTTPConnection("127.0.0.1", request_server.port, timeout=3)
    try:
        conn.request("PUT", "/missing/new.txt", body=b"x" * 100_000)
        response = conn.getresponse()
        response.read()
        assert response.status == 409

        conn.request("GET", "/file.txt")
        response = conn.getresponse()
        assert (response.status, response.read()) == (200, b"content")
    finally:
        conn.close()


def test_chunked_put_is_rejected(tmp_path, request_server):
    """Chunked bodies are not decoded, so they must not be stored as empty file."""
    target = tmp_path / "file.txt"
    target.write_bytes(b"original")

    status, _ = request_server(
        "PUT", "/file.txt", headers={"Transfer-Encoding": "chunked"}
    )
    assert status == 411
    assert target.read_bytes() == b"original"


def test_unsupported_method_is_rejected(request_server):
    assert request_server("FOO", "/")[0] == 501


@pytest.mark.parametrize(
    "error,with_traceback",
    [
        (BrokenPipeError(32, "Broken pipe"), False),
        (ConnectionResetError(104, "Connection reset by peer"), False),
        (ConnectionAbortedError(103, "Connection aborted"), False),
        (ValueError("unexpected"), True),
        (ValueError(), True),
    ],
)
def test_handle_error_logs_exception(
    monkeypatch, caplog, request_server, error, with_traceback
):
    """Disconnects are logged in one line, other errors with a traceback."""
    # The 'wsgidav' logger may be configured not to propagate to caplog
    logger = logging.getLogger("test_ext_wsgiutils_server")
    monkeypatch.setattr(ext_wsgiutils_server, "_logger", logger)

    try:
        raise error
    except Exception:
        request_server.server.handle_error(None, ("127.0.0.1", 12345))

    (record,) = caplog.records
    assert "127.0.0.1" in record.getMessage()
    assert bool(record.exc_info) == with_traceback


def test_client_disconnect_is_handled(monkeypatch, tmp_path, request_server):
    """A client that aborts a download must not crash the error handler."""
    (tmp_path / "large.bin").write_bytes(b"x" * 20_000_000)
    (tmp_path / "small.txt").write_bytes(b"content")
    server = request_server.server
    handle_error = server.handle_error
    handled = threading.Event()
    crashes = []

    def _handle_error(*args):
        try:
            handle_error(*args)
        except Exception as e:
            crashes.append(e)
        finally:
            handled.set()

    monkeypatch.setattr(server, "handle_error", _handle_error)

    with socket.create_connection(server.server_address, timeout=3) as sock:
        sock.sendall(b"GET /large.bin HTTP/1.1\r\nHost: localhost\r\n\r\n")
        assert sock.recv(100)
        # Reset the connection on close, instead of shutting down gracefully
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))

    assert handled.wait(timeout=5)
    assert crashes == []
    assert request_server("GET", "/small.txt") == (200, b"content")
