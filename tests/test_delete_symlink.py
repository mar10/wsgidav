"""Deleting a symlink must not delete the files in its target folder."""

import pytest
import webtest

from wsgidav.wsgidav_app import WsgiDAVApp


@pytest.fixture
def root(tmp_path):
    """'/link' and '/box/inner/link' lead to '/target'."""
    root = tmp_path / "root"
    (root / "target" / "deep").mkdir(parents=True)
    (root / "target" / "a.txt").write_text("a")
    (root / "target" / "deep" / "x.txt").write_text("x")
    (root / "box" / "inner").mkdir(parents=True)
    (root / "box" / "b.txt").write_text("b")
    (root / "other").mkdir()
    (root / "other" / "o.txt").write_text("o")
    try:
        (root / "link").symlink_to(root / "target", target_is_directory=True)
    except OSError:
        pytest.skip("Needs symlink support")
    (root / "box" / "inner" / "link").symlink_to(
        root / "target", target_is_directory=True
    )
    return root


@pytest.fixture
def client(root):
    config = {
        "provider_mapping": {"/": str(root)},
        "simple_dc": {"user_mapping": {"*": True}},
        "fs_dav_provider": {"follow_symlinks": True},
        "property_manager": True,
        "logging": {"enable_loggers": []},
    }
    return webtest.TestApp(WsgiDAVApp(config))


def _assert_target_exists(root):
    assert (root / "target" / "a.txt").read_text() == "a"
    assert (root / "target" / "deep" / "x.txt").read_text() == "x"


@pytest.mark.parametrize("path", ["/link", "/link/", "/box", "/box/inner/"])
def test_delete(client, root, path):
    client.delete(path, status=204)
    client.get(path, status=404)
    _assert_target_exists(root)


def test_delete_file_below_link(client, root):
    """The members of the target can still be deleted explicitly."""
    client.delete("/link/deep", status=204)
    assert [p.name for p in (root / "target").iterdir()] == ["a.txt"]


def test_delete_link_to_parent(client, root):
    (root / "box" / "inner" / "link").unlink()
    (root / "box" / "inner" / "link").symlink_to(root, target_is_directory=True)
    (root / "box" / "b.txt").unlink()
    client.delete("/box/inner/link", status=204)
    assert (root / "box" / "inner").is_dir()
    _assert_target_exists(root)


@pytest.mark.parametrize("method", ["COPY", "MOVE"])
@pytest.mark.parametrize("dest", ["/link", "/box"])
def test_destination_is_replaced(client, root, method, dest):
    client.request("/other", method=method, headers={"Destination": dest}, status=204)
    assert [p.name for p in (root / dest[1:]).iterdir()] == ["o.txt"]
    assert not (root / dest[1:]).is_symlink()
    _assert_target_exists(root)


def test_move_partially_locked_tree(client, root):
    """Links are moved as such, if the tree is moved file-by-file."""
    lockinfo = (
        b'<D:lockinfo xmlns:D="DAV:"><D:lockscope><D:exclusive/></D:lockscope>'
        b"<D:locktype><D:write/></D:locktype></D:lockinfo>"
    )
    res = client.request("/box", method="LOCK", body=lockinfo, status=200)
    # The condition does not match the members, so a recursive move is not used
    client.request(
        "/box",
        method="MOVE",
        headers={
            "Destination": "/moved",
            "If": f"</box> ({res.headers['Lock-Token']})",
        },
    )
    _assert_target_exists(root)
