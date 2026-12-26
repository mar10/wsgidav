"""COPY and MOVE must not delete the source, if it overlaps the destination."""

import os
from urllib.parse import quote

import pytest
import webtest

from wsgidav.wsgidav_app import WsgiDAVApp

NFC_NAME = "\u00e9.txt"
NFD_NAME = "e\u0301.txt"


@pytest.fixture
def root(tmp_path):
    (tmp_path / "sub" / "deep").mkdir(parents=True)
    (tmp_path / "other").mkdir()
    for name in ("f.txt", "sub/a.txt", "sub/deep/x.txt", "other/o.txt"):
        (tmp_path / name).write_text(name)
    return tmp_path


@pytest.fixture
def case_insensitive(root):
    if not (root / "F.TXT").exists():
        pytest.skip("Needs a case-insensitive file system")


@pytest.fixture
def links(root):
    try:
        (root / "dlink").symlink_to(root / "sub", target_is_directory=True)
    except OSError:
        pytest.skip("Needs symlink support")
    (root / "flink").symlink_to(root / "f.txt")


@pytest.fixture
def request_(root):
    """Send a request with a Destination header."""
    config = {
        "provider_mapping": {"/": str(root)},
        "simple_dc": {"user_mapping": {"*": True}},
        "fs_dav_provider": {"follow_symlinks": True},
        "property_manager": True,
        "logging": {"enable_loggers": []},
    }
    client = webtest.TestApp(WsgiDAVApp(config))

    def _request(method, path, dest, status, **headers):
        headers["Destination"] = quote(dest)
        return client.request(
            quote(path), method=method, headers=headers, status=status
        )

    _request.client = client
    return _request


def _tree(root):
    """Return {path: content} of all files, and {path: target} of all links."""
    res = {}
    for folder, dirs, files in os.walk(root):
        for name in dirs + files:
            path = os.path.join(folder, name)
            key = os.path.relpath(path, root).replace(os.sep, "/")
            if os.path.islink(path):
                res[key] = os.readlink(path)
            elif name in files:
                with open(path) as f:
                    res[key] = f.read()
    return res


@pytest.mark.parametrize("overwrite", ["T", "F"])
@pytest.mark.parametrize(
    "path, dest, stored",
    [
        ("/f.txt", "/F.TXT", "F.TXT"),
        ("/F.txt", "/f.TXT", "f.TXT"),
        ("/sub", "/SUB", "SUB"),
        ("/sub/a.txt", "/SUB/A.txt", "sub/A.txt"),
    ],
)
def test_rename_case(request_, root, case_insensitive, path, dest, stored, overwrite):
    before = _tree(root)
    request_("MOVE", path, dest, 201, Overwrite=overwrite)

    folder, _, name = stored.rpartition("/")
    assert name in os.listdir(root / folder)
    after = _tree(root)
    assert sorted(after.values()) == sorted(before.values())
    assert sorted(k.lower() for k in after) == sorted(k.lower() for k in before)


def test_rename_unicode_form(request_, root):
    (root / NFC_NAME).write_text("x")
    if not (root / NFD_NAME).exists():
        pytest.skip("Needs a file system that ignores the Unicode form")
    request_("MOVE", "/" + NFC_NAME, "/" + NFD_NAME, 201)
    assert NFD_NAME in os.listdir(root)
    assert (root / NFD_NAME).read_text() == "x"


def test_rename_keeps_property(request_, case_insensitive):
    body = (
        b'<D:propertyupdate xmlns:D="DAV:"><D:set><D:prop>'
        b'<x xmlns="urn:x">stored</x></D:prop></D:set></D:propertyupdate>'
    )
    request_.client.request("/f.txt", method="PROPPATCH", body=body, status=207)
    request_("MOVE", "/f.txt", "/F.TXT", 201)
    res = request_.client.request(
        "/F.TXT", method="PROPFIND", headers={"Depth": "0"}, status=207
    )
    assert b">stored<" in res.body


def test_rename_link(request_, root, links, case_insensitive):
    before = _tree(root)
    request_("MOVE", "/dlink", "/DLINK", 201)
    before["DLINK"] = before.pop("dlink")
    assert _tree(root) == before


@pytest.mark.parametrize(
    "method, path, dest",
    [
        ("COPY", "/f.txt", "/F.TXT"),
        ("COPY", "/sub", "/SUB"),
        ("MOVE", "/F.TXT", "/f.txt"),
        ("MOVE", "/sub/a.txt", "/SUB/a.txt"),
        ("COPY", "/sub", "/SUB/new"),
        ("MOVE", "/sub", "/SUB/new"),
        ("MOVE", "/sub", "/SUB/deep/new"),
        ("MOVE", "/sub/deep/x.txt", "/SUB"),
    ],
)
def test_other_case_is_refused(request_, root, case_insensitive, method, path, dest):
    before = _tree(root)
    request_(method, path, dest, 403)
    assert _tree(root) == before


@pytest.mark.parametrize("method", ["COPY", "MOVE"])
@pytest.mark.parametrize("path", ["/sub/deep/x.txt", "/sub/deep", "/sub/a.txt"])
def test_parent_as_destination_is_refused(request_, root, method, path):
    before = _tree(root)
    request_(method, path, "/sub", 403)
    assert _tree(root) == before


@pytest.mark.parametrize("method", ["COPY", "MOVE"])
@pytest.mark.parametrize(
    "path, dest",
    [
        ("/flink", "/f.txt"),
        ("/dlink", "/sub"),
        ("/sub", "/dlink"),
        ("/sub/deep", "/dlink"),
        ("/dlink/a.txt", "/sub/a.txt"),
        ("/dlink/deep", "/sub"),
        ("/sub", "/dlink/new"),
    ],
)
def test_link_is_refused(request_, root, links, method, path, dest):
    before = _tree(root)
    request_(method, path, dest, 403)
    assert _tree(root) == before


@pytest.mark.parametrize("method", ["COPY", "MOVE"])
def test_file_replaces_link_to_itself(request_, root, links, method):
    request_(method, "/f.txt", "/flink", 204)
    assert not (root / "flink").is_symlink()
    assert (root / "flink").read_text() == "f.txt"
    assert (root / "f.txt").exists() == (method == "COPY")


@pytest.mark.parametrize("method", ["COPY", "MOVE"])
def test_hard_links_are_distinct(request_, root, method):
    try:
        os.link(root / "f.txt", root / "hard.txt")
    except OSError:
        pytest.skip("Needs hard link support")
    request_(method, "/f.txt", "/hard.txt", 204)
    assert (root / "hard.txt").read_text() == "f.txt"
    assert (root / "f.txt").exists() == (method == "COPY")


@pytest.mark.parametrize("method", ["COPY", "MOVE"])
def test_unrelated_destination(request_, root, method):
    request_(method, "/sub", "/other", 204)
    request_(method, "/f.txt", "/other/a.txt", 204)
    request_(method, "/other/deep", "/new", 201)
    tree = _tree(root)
    assert tree["other/a.txt"] == "f.txt"
    assert tree["new/x.txt"] == "sub/deep/x.txt"
    assert "other/o.txt" not in tree
    assert ("sub/a.txt" in tree) == (method == "COPY")
