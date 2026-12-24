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
    app = WsgiDAVApp({
        "provider_mapping": {
            "/": str(tmp_path),
            "/private": str(tmp_path / "private"),
        },
        "middleware_stack": [],
    })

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
    app = WsgiDAVApp({
        "simple_dc": {"user_mapping": {"*": True}},  # anonymous access
        "provider_mapping": {
            "/": str(root),
            "/private": {"root": str(private), "readonly": True},
        },
        "mount_path": mount_path,
    })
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
    app = WsgiDAVApp({
        "simple_dc": {"user_mapping": {"*": True}},
        "provider_mapping": {"/": str(root), "/share": str(share)},
        "mount_path": mount_path,
    })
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
    app = WsgiDAVApp({
        "simple_dc": {"user_mapping": {"*": True}},
        "provider_mapping": {"/": str(tmp_path)},
    })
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
