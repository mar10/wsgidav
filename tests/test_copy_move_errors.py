"""COPY and MOVE report member errors at the affected URL."""

import errno
import os
import shutil

import pytest
import webtest

from wsgidav.dav_error import HTTP_INTERNAL_ERROR, get_http_status_string
from wsgidav.fs_dav_provider import FolderResource
from wsgidav.util import etree
from wsgidav.wsgidav_app import WsgiDAVApp


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "share"
    (root / "src" / "sub").mkdir(parents=True)
    (root / "src" / "sub" / "a b.txt").write_text("new")
    (root / "src" / "b.txt").write_text("other")
    return root


@pytest.fixture
def client(root):
    config = {
        "provider_mapping": {"/": str(root)},
        "simple_dc": {"user_mapping": {"*": True}},
        "fs_dav_provider": {"follow_symlinks": False},
        "logging": {"enable_loggers": []},
    }
    return webtest.TestApp(WsgiDAVApp(config))


def _assert_member_error(res, href, status=HTTP_INTERNAL_ERROR):
    multistatus = etree.fromstring(res.body)
    (response,) = multistatus.findall("{DAV:}response")
    assert response.findtext("{DAV:}href") == href
    assert (
        response.findtext("{DAV:}status")
        == f"HTTP/1.1 {get_http_status_string(status)}"
    )


def test_copy_reports_unwritable_destination_member(client, root):
    dest = root / "dst" / "sub" / "a b.txt"
    dest.parent.mkdir(parents=True)
    dest.write_text("old")
    dest.chmod(0o444)
    try:
        if os.access(dest, os.W_OK):
            pytest.skip("Destination is writable")
        res = client.request(
            "/src/", method="COPY", headers={"Destination": "/dst/"}, status=207
        )
        _assert_member_error(res, "/dst/sub/a%20b.txt")
        assert dest.read_text() == "old"
        assert (root / "dst" / "b.txt").read_text() == "other"
    finally:
        dest.chmod(0o644)


def test_copy_reports_unreadable_source_member(client, root):
    src = root / "src" / "b.txt"
    src.chmod(0)
    try:
        if os.access(src, os.R_OK):
            pytest.skip("Source is readable")
        res = client.request(
            "/src/", method="COPY", headers={"Destination": "/dst/"}, status=207
        )
        _assert_member_error(res, "/src/b.txt")
        assert (root / "dst" / "sub" / "a b.txt").read_text() == "new"
    finally:
        src.chmod(0o644)


@pytest.mark.parametrize(
    ("error_code", "href"),
    [(errno.ENOSPC, "/dst/b.txt"), (errno.EIO, "/src/b.txt")],
)
def test_copy_reports_member_error_with_both_filenames(
    client, root, monkeypatch, error_code, href
):
    copy2 = shutil.copy2

    def copy_member(src, dest):
        if src == str(root / "src" / "b.txt"):
            raise OSError(error_code, os.strerror(error_code), src, None, dest)
        return copy2(src, dest)

    monkeypatch.setattr(shutil, "copy2", copy_member)
    res = client.request(
        "/src/", method="COPY", headers={"Destination": "/dst/"}, status=207
    )
    _assert_member_error(res, href)


def test_copy_reports_destination_collection_creation_error(client, root, monkeypatch):
    mkdir = os.mkdir

    def mkdir_collection(path, *args, **kwargs):
        if path == str(root / "dst" / "sub"):
            raise OSError(errno.EACCES, os.strerror(errno.EACCES), path)
        return mkdir(path, *args, **kwargs)

    monkeypatch.setattr(os, "mkdir", mkdir_collection)
    res = client.request(
        "/src/", method="COPY", headers={"Destination": "/dst/"}, status=207
    )
    _assert_member_error(res, "/dst/sub/")


def test_copy_reports_destination_member_outside_share(client, root):
    outside = root.parent / "outside.txt"
    outside.write_text("outside")
    dest = root / "dst" / "b.txt"
    dest.parent.mkdir()
    try:
        dest.symlink_to(outside)
    except (NotImplementedError, OSError):
        pytest.skip("Needs symlink support")

    res = client.request(
        "/src/", method="COPY", headers={"Destination": "/dst/"}, status=207
    )
    _assert_member_error(res, "/dst/b.txt", status=403)
    assert outside.read_text() == "outside"


def test_copy_returns_plain_error_for_unwritable_root(client, root, monkeypatch):
    dest = root / "dst.txt"
    dest.write_text("old")
    copy2 = shutil.copy2

    def copy_to_unwritable_destination(src_path, dest_path):
        # A single-file COPY removes the existing target before calling copy2.
        dest.write_text("blocked")
        dest.chmod(0o444)
        if os.access(dest, os.W_OK):
            pytest.skip("Destination is writable")
        return copy2(src_path, dest_path)

    monkeypatch.setattr(shutil, "copy2", copy_to_unwritable_destination)
    try:
        client.request(
            "/src/b.txt", method="COPY", headers={"Destination": "/dst.txt"}, status=500
        )
        assert dest.read_text() == "blocked"
    finally:
        dest.chmod(0o644)


def test_move_preserves_ancestor_of_failed_collection(client, root, monkeypatch):
    delete = FolderResource.delete

    def delete_collection(self):
        if self.path.rstrip("/") == "/src/sub":
            raise OSError("Cannot delete source collection")
        return delete(self)

    monkeypatch.setattr(FolderResource, "support_recursive_move", lambda self, _: False)
    monkeypatch.setattr(FolderResource, "delete", delete_collection)
    res = client.request(
        "/src/", method="MOVE", headers={"Destination": "/dst/"}, status=207
    )
    _assert_member_error(res, "/src/sub/")
    assert (root / "src").is_dir()
    assert (root / "src" / "sub").is_dir()
    assert (root / "dst" / "sub" / "a b.txt").read_text() == "new"
