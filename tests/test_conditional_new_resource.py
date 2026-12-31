"""Conditional headers of PUT and MKCOL requests for new resources (#410)."""

import pytest
import webtest

from wsgidav.wsgidav_app import WsgiDAVApp

LOCKINFO = (
    b'<D:lockinfo xmlns:D="DAV:"><D:lockscope><D:exclusive/></D:lockscope>'
    b"<D:locktype><D:write/></D:locktype></D:lockinfo>"
)


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "root"
    (root / "box").mkdir(parents=True)
    (root / "a.txt").write_text("a")
    return root


@pytest.fixture(params=["/", "/share"])
def share(request):
    return request.param.rstrip("/")


@pytest.fixture
def client(root, share):
    config = {
        "provider_mapping": {share or "/": str(root)},
        "simple_dc": {"user_mapping": {"*": True}},
        "logging": {"enable_loggers": []},
    }
    return webtest.TestApp(WsgiDAVApp(config))


def _create(client, method, path, headers, status):
    body = b"new" if method == "PUT" else b""
    client.request(path, method=method, body=body, headers=headers, status=status)


@pytest.mark.parametrize("method", ["PUT", "MKCOL"])
@pytest.mark.parametrize(
    "headers",
    [
        {"If-Match": "*"},
        {"If-Match": '"some-etag"'},
        {"If": '(["some-etag"])'},
        {"If": "(<urn:uuid:00000000-0000-0000-0000-000000000000>)"},
        {"If": '(Not ["some-etag"] <DAV:no-lock>)'},
        {"If": '<{share}/new%20one> (["some-etag"])'},
    ],
)
def test_condition_fails(client, root, share, method, headers):
    headers = {k: v.format(share=share) for k, v in headers.items()}
    _create(client, method, f"{share}/new%20one", headers, 412)
    assert not (root / "new one").exists()


@pytest.mark.parametrize("method", ["PUT", "MKCOL"])
@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"If-None-Match": "*"},
        {"If-None-Match": '"some-etag"'},
        {"If-Unmodified-Since": "Sat, 29 Oct 1994 19:43:31 GMT"},
        {"If": "(Not <DAV:no-lock>)"},
        {"If": '(["some-etag"]) (Not ["some-etag"])'},
        # Conditions for other resources do not apply
        {"If": '<{share}/a.txt> (["some-etag"])'},
    ],
)
def test_condition_is_true(client, root, share, method, headers):
    headers = {k: v.format(share=share) for k, v in headers.items()}
    _create(client, method, f"{share}/new%20one", headers, 201)
    assert (root / "new one").exists()


def test_mkcol_with_trailing_slash(client, root, share):
    headers = {"If": f'<{share}/new/> (["some-etag"])'}
    _create(client, "MKCOL", f"{share}/new/", headers, 412)
    assert not (root / "new").exists()


@pytest.mark.parametrize("method", ["PUT", "MKCOL"])
@pytest.mark.parametrize("depth", ["0", "infinity"])
@pytest.mark.parametrize("tag", ["", "<{share}/box/> ", "<{share}/box/new> "])
def test_locked_parent(client, root, share, method, depth, tag):
    """The token of the locked parent allows to add members."""
    res = client.request(
        f"{share}/box",
        method="LOCK",
        body=LOCKINFO,
        headers={"Depth": depth},
        status=200,
    )
    _create(client, method, f"{share}/box/new", {}, 423)
    headers = {"If": f"{tag.format(share=share)}({res.headers['Lock-Token']})"}
    _create(client, method, f"{share}/box/new", headers, 201)
    assert (root / "box" / "new").exists()


def test_put_deleted_file(client, root, share):
    """If-Match prevents that an update re-creates a deleted file."""
    etag = client.get(f"{share}/a.txt").headers["ETag"]
    _create(client, "PUT", f"{share}/a.txt", {"If-Match": etag}, 204)
    etag = client.get(f"{share}/a.txt").headers["ETag"]
    client.delete(f"{share}/a.txt", status=204)
    _create(client, "PUT", f"{share}/a.txt", {"If-Match": etag}, 412)
    assert not (root / "a.txt").exists()


def test_put_locked_file_removed_on_disk(client, root, share):
    """A lock owner can save a file that was removed behind the server's back."""
    res = client.request(f"{share}/a.txt", method="LOCK", body=LOCKINFO, status=200)
    (root / "a.txt").unlink()
    headers = {"If": f"({res.headers['Lock-Token']})"}
    _create(client, "PUT", f"{share}/a.txt", headers, 201)
