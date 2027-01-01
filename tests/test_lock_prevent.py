"""LOCK of a collection reports members that cannot be locked (RFC 4918 9.10.9)."""

import os

import pytest
import webtest

from wsgidav.dav_error import HTTP_FORBIDDEN, get_http_status_string
from wsgidav.fs_dav_provider import FileResource, FilesystemProvider, FolderResource
from wsgidav.util import etree
from wsgidav.wsgidav_app import WsgiDAVApp

LOCK_BODY = b"""<?xml version="1.0" encoding="utf-8"?>
<D:lockinfo xmlns:D="DAV:">
  <D:lockscope><D:exclusive/></D:lockscope>
  <D:locktype><D:write/></D:locktype>
  <D:owner><D:href>http://example.com/owner</D:href></D:owner>
</D:lockinfo>
"""


class NonLockableFileResource(FileResource):
    def prevent_locking(self):
        return True


class NonLockableFolderResource(FolderResource):
    def prevent_locking(self):
        return True


class LockPreventProvider(FilesystemProvider):
    def get_resource_inst(self, path, environ):
        norm_path = path.rstrip("/")
        if norm_path in ("/col/blocked.txt", "/locked"):
            file_path = self._loc_to_file_path(path, environ)
            if os.path.exists(file_path):
                if norm_path == "/locked":
                    return NonLockableFolderResource(path, environ, file_path)
                return NonLockableFileResource(path, environ, file_path)
        return super().get_resource_inst(path, environ)


@pytest.fixture
def root(tmp_path):
    root = tmp_path / "share"
    (root / "col" / "sub").mkdir(parents=True)
    (root / "col" / "blocked.txt").write_text("blocked")
    (root / "col" / "sub" / "normal.txt").write_text("normal")
    (root / "locked").mkdir()
    (root / "normal").mkdir()
    return root


@pytest.fixture
def provider(root):
    return LockPreventProvider(str(root), fs_opts={"follow_symlinks": False})


@pytest.fixture
def client(provider):
    config = {
        "provider_mapping": {"/": provider},
        "simple_dc": {"user_mapping": {"*": True}},
        "logging": {"enable_loggers": []},
    }
    return webtest.TestApp(WsgiDAVApp(config))


def _lock(client, path, depth="infinity", status=200):
    return client.request(
        path,
        method="LOCK",
        headers={"Depth": depth, "Content-Type": "application/xml"},
        body=LOCK_BODY,
        status=status,
    )


def _assert_member_error(res, href, status=HTTP_FORBIDDEN):
    multistatus = etree.fromstring(res.body)
    (response,) = multistatus.findall("{DAV:}response")
    assert response.findtext("{DAV:}href") == href
    assert (
        response.findtext("{DAV:}status")
        == f"HTTP/1.1 {get_http_status_string(status)}"
    )


def test_lock_infinity_reports_non_lockable_member(client, provider):
    res = _lock(client, "/col/", status=207)
    _assert_member_error(res, "/col/blocked.txt")
    assert not provider.lock_manager.storage.get_lock_list(
        "/", include_root=True, include_children=True, token_only=False
    )


def test_lock_depth_zero_ignores_non_lockable_member(client, provider):
    _lock(client, "/col/", depth="0", status=200)
    assert provider.lock_manager.is_url_locked("/col/")


def test_lock_infinity_on_normal_collection_succeeds(client, provider):
    _lock(client, "/normal/", depth="infinity", status=200)
    assert provider.lock_manager.is_url_locked("/normal/")


def test_lock_on_non_lockable_root_returns_forbidden(client):
    client.request(
        "/locked/",
        method="LOCK",
        headers={"Depth": "infinity", "Content-Type": "application/xml"},
        body=LOCK_BODY,
        status=403,
    )
