"""COPY and MOVE of a collection work the same with and without a trailing slash."""

import pytest
import webtest

from wsgidav.wsgidav_app import WsgiDAVApp

PROPPATCH = (
    b'<D:propertyupdate xmlns:D="DAV:" xmlns:Z="urn:test"><D:set><D:prop>'
    b"<Z:color>blue</Z:color></D:prop></D:set></D:propertyupdate>"
)


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "root"
    (root / "src" / "sub").mkdir(parents=True)
    (root / "src" / "a.txt").write_text("new")
    (root / "src" / "sub" / "b.txt").write_text("new")
    return root


@pytest.fixture
def client(root):
    config = {
        "provider_mapping": {"/": str(root)},
        "simple_dc": {"user_mapping": {"*": True}},
        "property_manager": True,
        "logging": {"enable_loggers": []},
    }
    return webtest.TestApp(WsgiDAVApp(config))


def _has_property(client, path):
    res = client.request(path, method="PROPFIND", headers={"Depth": "0"}, status=207)
    return b"blue" in res.body


@pytest.mark.parametrize("dest", ["/dest", "/dest/"])
@pytest.mark.parametrize("source", ["/src", "/src/"])
def test_copy_keeps_dead_properties(client, source, dest):
    for path in ("/src/a.txt", "/src/sub/", "/src/sub/b.txt"):
        client.request(path, method="PROPPATCH", body=PROPPATCH, status=207)

    client.request(source, method="COPY", headers={"Destination": dest}, status=201)

    for path in ("/dest/a.txt", "/dest/sub/", "/dest/sub/b.txt"):
        assert _has_property(client, path), path


@pytest.mark.parametrize("source", ["/src", "/src/"])
def test_move_file_by_file_keeps_dead_properties(client, root, source):
    """A failed condition of one member prevents a recursive move."""
    client.request("/src/a.txt", method="PROPPATCH", body=PROPPATCH, status=207)

    headers = {"Destination": "/dest", "If": '</src/sub/b.txt> (["other"])'}
    client.request(source, method="MOVE", headers=headers, status=207)

    assert (root / "src" / "sub" / "b.txt").is_file()
    assert _has_property(client, "/dest/a.txt")


@pytest.mark.parametrize("source", ["/src", "/src/"])
def test_copy_keeps_destination_if_member_fails(client, root, source):
    """Only destination members that are not part of the source are removed."""
    (root / "dest").mkdir()
    (root / "dest" / "a.txt").write_text("old")
    (root / "dest" / "extra.txt").write_text("old")

    headers = {"Destination": "/dest", "If": '</src/a.txt> (["other"])'}
    client.request(source, method="COPY", headers=headers, status=207)

    assert (root / "dest" / "a.txt").read_text() == "old"
    assert (root / "dest" / "sub" / "b.txt").read_text() == "new"
    assert not (root / "dest" / "extra.txt").exists()
