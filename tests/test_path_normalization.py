import sys

import pytest
import webtest

from wsgidav import util
from wsgidav.dav_error import DAVError
from wsgidav.wsgidav_app import WsgiDAVApp


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/./private/secret.txt", "/private/secret.txt"),
        ("/.//private/secret.txt", "/private/secret.txt"),
        ("/foo/../private/secret.txt", "/private/secret.txt"),
        ("/private/", "/private/"),
        ("//", "/"),
    ],
)
def test_normalize_path(path, expected):
    assert util.normalize_path(path) == expected


def test_normalize_path_rejects_escape():
    with pytest.raises(DAVError) as error:
        util.normalize_path("/../../private/secret.txt")
    assert error.value.value == 400


def test_normalized_path_selects_nested_share(tmp_path):
    (tmp_path / "private").mkdir()
    app = WsgiDAVApp(
        {
            "provider_mapping": {
                "/": str(tmp_path),
                "/private": str(tmp_path / "private"),
            },
            "middleware_stack": [],
        }
    )

    share, _provider = app.resolve_provider(util.normalize_path("/./private/file"))

    assert share == "/private"


@pytest.mark.parametrize("method", ["copy", "move"])
@pytest.mark.parametrize(
    "mount_path,destination",
    [(None, "/private/target.txt"), ("/dav", "/dav/private/target.txt")],
)
def test_copy_move_cannot_write_into_nested_share(
    tmp_path, method, mount_path, destination
):
    root = tmp_path / "root"
    private = root / "private"
    private.mkdir(parents=True)
    (root / "source.txt").write_text("source")
    (private / "target.txt").write_text("protected")
    app = WsgiDAVApp(
        {
            "simple_dc": {"user_mapping": {"*": True}},  # anonymous access
            "provider_mapping": {
                "/": str(root),
                "/private": {"root": str(private), "readonly": True},
            },
            "mount_path": mount_path,
        }
    )
    client = webtest.TestApp(app)

    response = client.request(
        "/source.txt",
        headers={"Destination": destination},
        method=method.upper(),
        status=502,
    )

    assert response.status_int == 502
    assert (private / "target.txt").read_text() == "protected"
    assert not (private / "source.txt").exists()


@pytest.mark.parametrize("mount_path", [None, "/dav"])
def test_copy_within_nested_share_succeeds(tmp_path, mount_path):
    root = tmp_path / "root"
    share = root / "share"
    share.mkdir(parents=True)
    (share / "source.txt").write_text("source")
    app = WsgiDAVApp(
        {
            "simple_dc": {"user_mapping": {"*": True}},
            "provider_mapping": {"/": str(root), "/share": str(share)},
            "mount_path": mount_path,
        }
    )
    client = webtest.TestApp(app)
    prefix = mount_path or ""

    client.request(
        "/share/source.txt",
        headers={"Destination": f"{prefix}/share/copy.txt"},
        method="COPY",
        status=201,
    )
    assert (share / "copy.txt").read_text() == "source"

    # Different share (root) than the source: still a cross-realm copy
    client.request(
        "/share/source.txt",
        headers={"Destination": f"{prefix}/copy2.txt"},
        method="COPY",
        status=502,
    )


not_on_windows = pytest.mark.skipif(
    sys.platform == "win32", reason="Windows does not allow '?' in file names"
)


@pytest.mark.parametrize("method", ["copy", "move"])
@pytest.mark.parametrize("prefix", ["", "http://localhost:80"])
@pytest.mark.parametrize(
    "destination,filename",
    [
        pytest.param("/notes%3F.txt", "notes?.txt", marks=not_on_windows),
        ("/notes%3Bold.txt", "notes;old.txt"),
        ("/notes;old.txt", "notes;old.txt"),
        ("/notes%23old.txt", "notes#old.txt"),
        ("/notes%25.txt", "notes%.txt"),
        ("/notes%253F.txt", "notes%3F.txt"),
        ("/notes.txt?query", "notes.txt"),
    ],
)
def test_copy_move_destination_with_reserved_characters(
    tmp_path, method, prefix, destination, filename
):
    (tmp_path / "source.txt").write_text("source")
    (tmp_path / "notes").write_text("other file")
    app = WsgiDAVApp(
        {
            "simple_dc": {"user_mapping": {"*": True}},
            "provider_mapping": {"/": str(tmp_path)},
        }
    )
    client = webtest.TestApp(app)

    client.request(
        "/source.txt",
        headers={"Destination": prefix + destination},
        method=method.upper(),
        status=201,
    )

    assert (tmp_path / filename).read_text() == "source"
    assert (tmp_path / "notes").read_text() == "other file"
    assert (tmp_path / "source.txt").exists() == (method == "copy")


@pytest.mark.parametrize("method", ["COPY", "MOVE"])
@pytest.mark.parametrize(
    "scheme,host,destination",
    [
        ("http", "example.com", "http://example.com:80/copy.txt"),
        ("http", "example.com:80", "http://example.com/copy.txt"),
        ("https", "example.com", "https://example.com:443/copy.txt"),
        ("https", "example.com:443", "https://example.com/copy.txt"),
    ],
)
def test_copy_move_default_port(tmp_path, method, scheme, host, destination):
    (tmp_path / "source.txt").write_text("source")
    app = WsgiDAVApp(
        {
            "simple_dc": {"user_mapping": {"*": True}},
            "provider_mapping": {"/": str(tmp_path)},
        }
    )
    client = webtest.TestApp(app)

    client.request(
        "/source.txt",
        headers={"Host": host, "Destination": destination},
        method=method,
        status=201,
        environ={"wsgi.url_scheme": scheme},
    )

    assert (tmp_path / "copy.txt").read_text() == "source"
    assert (tmp_path / "source.txt").exists() == (method == "COPY")


@pytest.mark.parametrize(
    "scheme,host,destination",
    [
        ("http", "example.com", "http://example.com:8080/copy.txt"),
        ("http", "example.com:8080", "http://example.com/copy.txt"),
        ("https", "example.com", "https://example.com:80/copy.txt"),
        ("https", "example.com:443", "https://example.com:80/copy.txt"),
    ],
)
def test_copy_move_different_port(tmp_path, scheme, host, destination):
    (tmp_path / "source.txt").write_text("source")
    app = WsgiDAVApp(
        {
            "simple_dc": {"user_mapping": {"*": True}},
            "provider_mapping": {"/": str(tmp_path)},
        }
    )
    client = webtest.TestApp(app)

    client.request(
        "/source.txt",
        headers={"Host": host, "Destination": destination},
        method="COPY",
        status=502,
        environ={"wsgi.url_scheme": scheme},
    )

    assert not (tmp_path / "copy.txt").exists()


@pytest.mark.parametrize(
    "headers,destination",
    [
        (
            {"Host": "example.com:443", "X-Forwarded-Proto": "https"},
            "https://example.com/copy.txt",
        ),
        (
            {"Host": "example.com:443", "X-Forwarded-Proto": "https"},
            "https://example.com:443/copy.txt",
        ),
        (
            {"Host": "localhost:8080", "X-Forwarded-Host": "example.com:80"},
            "http://example.com:80/copy.txt",
        ),
        (
            {"Host": "localhost:8080", "X-Forwarded-Host": "example.com:80"},
            "http://example.com/copy.txt",
        ),
    ],
)
def test_copy_move_default_port_behind_proxy(tmp_path, headers, destination):
    (tmp_path / "source.txt").write_text("source")
    app = WsgiDAVApp(
        {
            "simple_dc": {"user_mapping": {"*": True}},
            "provider_mapping": {"/": str(tmp_path)},
        }
    )
    client = webtest.TestApp(app)

    client.request(
        "/source.txt",
        headers={**headers, "Destination": destination},
        method="COPY",
        status=201,
    )

    assert (tmp_path / "copy.txt").read_text() == "source"


@pytest.mark.parametrize("method", ["COPY", "MOVE"])
@pytest.mark.parametrize("destination", ["", "http://[bad/a", "/a%00b", "/%00"])
def test_copy_move_rejects_malformed_destination(tmp_path, method, destination):
    (tmp_path / "source.txt").write_text("source")
    app = WsgiDAVApp(
        {
            "simple_dc": {"user_mapping": {"*": True}},
            "provider_mapping": {"/": str(tmp_path)},
        }
    )

    webtest.TestApp(app).request(
        "/source.txt",
        headers={"Destination": destination},
        method=method,
        status=400,
    )

    assert [p.name for p in tmp_path.iterdir()] == ["source.txt"]
    assert (tmp_path / "source.txt").read_text() == "source"


@pytest.mark.parametrize("method", ["COPY", "MOVE"])
@pytest.mark.parametrize("source", ["/share/source.txt", "/share/folder/"])
@pytest.mark.parametrize(
    "destination", ["/share", "/share/", "http://localhost:80/share/?query"]
)
def test_copy_move_to_share_root_is_forbidden(tmp_path, method, source, destination):
    (tmp_path / "source.txt").write_text("source")
    (tmp_path / "folder").mkdir()
    config = {
        "simple_dc": {"user_mapping": {"*": True}},
        "provider_mapping": {"/share": str(tmp_path)},
    }

    webtest.TestApp(WsgiDAVApp(config)).request(
        source, headers={"Destination": destination}, method=method, status=403
    )

    assert sorted(p.name for p in tmp_path.iterdir()) == ["folder", "source.txt"]


@pytest.mark.parametrize("method", ["COPY", "MOVE"])
@pytest.mark.parametrize("destination", ["/", "http://localhost:80", "?query"])
def test_copy_move_to_server_root_is_forbidden(tmp_path, method, destination):
    (tmp_path / "source.txt").write_text("source")
    config = {
        "simple_dc": {"user_mapping": {"*": True}},
        "provider_mapping": {"/": str(tmp_path)},
    }

    webtest.TestApp(WsgiDAVApp(config)).request(
        "/source.txt", headers={"Destination": destination}, method=method, status=403
    )

    assert (tmp_path / "source.txt").read_text() == "source"


@pytest.mark.parametrize("method", ["GET", "PUT", "DELETE", "MKCOL", "PROPFIND"])
def test_null_character_in_request_path_is_rejected(tmp_path, method):
    app = WsgiDAVApp(
        {
            "simple_dc": {"user_mapping": {"*": True}},
            "provider_mapping": {"/": str(tmp_path)},
        }
    )

    webtest.TestApp(app).request("/a%00b", method=method, status=400)

    assert list(tmp_path.iterdir()) == []
