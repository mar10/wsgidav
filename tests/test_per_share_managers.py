"""Per-share configuration of lock storage and dead properties (#416)."""

from copy import deepcopy

import pytest
import webtest

from wsgidav.lock_man.lock_storage import LockStorageDict
from wsgidav.prop_man.property_manager import PropertyManager
from wsgidav.wsgidav_app import WsgiDAVApp

LOCKINFO = (
    b'<D:lockinfo xmlns:D="DAV:"><D:lockscope><D:exclusive/></D:lockscope>'
    b"<D:locktype><D:write/></D:locktype></D:lockinfo>"
)
PROPPATCH = (
    b'<D:propertyupdate xmlns:D="DAV:" xmlns:T="urn:test"><D:set><D:prop>'
    b"<T:color>blue</T:color></D:prop></D:set></D:propertyupdate>"
)


@pytest.fixture
def config(tmp_path):
    shares = {}
    for name in ("first", "second"):
        root = tmp_path / name
        root.mkdir()
        (root / "file.txt").write_text(name, encoding="utf-8")
        shares[f"/{name}"] = {"root": str(root)}

    return {
        "provider_mapping": shares,
        "simple_dc": {"user_mapping": {"*": True}},
        "logging": {"enable": False},
    }


def _assert_locking(client, share, *, enabled):
    path = f"{share}/file.txt"
    response = client.request(path, method="OPTIONS", status=200)
    assert response.headers["DAV"] == ("1,2" if enabled else "1")

    response = client.request(
        path, method="LOCK", body=LOCKINFO, status=200 if enabled else 405
    )
    if enabled:
        assert response.headers["Lock-Token"]


def _proppatch(client, share, *, status):
    response = client.request(
        f"{share}/file.txt", method="PROPPATCH", body=PROPPATCH, status=207
    )
    assert f" {status} " in response.xml.findtext(".//{DAV:}status")


def _property_value(client, share):
    response = client.request(
        f"{share}/file.txt", method="PROPFIND", headers={"Depth": "0"}, status=207
    )
    return response.xml.findtext(".//{urn:test}color")


def test_shares_use_global_managers_by_default(config):
    config["property_manager"] = True
    app = WsgiDAVApp(config)

    assert app.lock_manager is not None
    assert app.prop_manager is not None
    for provider in app.provider_map.values():
        assert provider.lock_manager is app.lock_manager
        assert provider.prop_manager is app.prop_manager


def test_locking_disabled_for_one_share(config):
    config["provider_mapping"]["/first"]["lock_storage"] = None
    client = webtest.TestApp(WsgiDAVApp(config))

    _assert_locking(client, "/first", enabled=False)
    _assert_locking(client, "/second", enabled=True)


def test_locking_enabled_for_one_share(config):
    config["lock_storage"] = False
    config["provider_mapping"]["/first"]["lock_storage"] = True
    app = WsgiDAVApp(config)
    client = webtest.TestApp(app)

    assert app.lock_manager is None
    _assert_locking(client, "/first", enabled=True)
    _assert_locking(client, "/second", enabled=False)


def test_dead_properties_disabled_for_one_share(config):
    config["property_manager"] = True
    config["provider_mapping"]["/first"]["property_manager"] = False
    client = webtest.TestApp(WsgiDAVApp(config))

    _proppatch(client, "/first", status=403)
    _proppatch(client, "/second", status=200)
    assert _property_value(client, "/first") is None
    assert _property_value(client, "/second") == "blue"


def test_shelve_properties_survive_restart(config, tmp_path):
    config["property_manager"] = True
    config["provider_mapping"]["/first"]["property_manager"] = {
        "class": "wsgidav.prop_man.property_manager.ShelvePropertyManager",
        "kwargs": {"storage_path": str(tmp_path / "properties.shelve")},
    }
    app = WsgiDAVApp(config)
    try:
        client = webtest.TestApp(app)
        _proppatch(client, "/first", status=200)
        _proppatch(client, "/second", status=200)
        assert _property_value(client, "/first") == "blue"
        assert _property_value(client, "/second") == "blue"
    finally:
        app.provider_map["/first"].prop_manager._close()

    app = WsgiDAVApp(config)
    try:
        client = webtest.TestApp(app)
        assert _property_value(client, "/first") == "blue"
        assert _property_value(client, "/second") is None
    finally:
        app.provider_map["/first"].prop_manager._close()


def test_class_provider_options_preserve_config(config):
    root = config["provider_mapping"]["/first"]["root"]
    config["provider_mapping"]["/first"] = {
        "class": "wsgidav.fs_dav_provider.FilesystemProvider",
        "args": [root],
        "lock_storage": {"class": "wsgidav.lock_man.lock_storage.LockStorageDict"},
        "property_manager": "wsgidav.prop_man.property_manager.PropertyManager",
    }
    original = deepcopy(config)

    app = WsgiDAVApp(config)
    provider = app.provider_map["/first"]
    assert isinstance(provider.lock_manager.storage, LockStorageDict)
    assert provider.lock_manager is not app.lock_manager
    assert isinstance(provider.prop_manager, PropertyManager)
    assert app.prop_manager is None
    assert config == original
    assert app.config["provider_mapping"] == original["provider_mapping"]


def test_share_accepts_manager_instances(config):
    storage = LockStorageDict()
    properties = PropertyManager()
    config["provider_mapping"]["/first"].update(
        lock_storage=storage, property_manager=properties
    )

    app = WsgiDAVApp(config)
    provider = app.provider_map["/first"]
    assert provider.lock_manager.storage is storage
    assert provider.prop_manager is properties


@pytest.mark.parametrize("use_global", [False, True])
def test_shares_can_use_the_same_lock_storage_instance(config, use_global):
    storage = LockStorageDict()
    shares = config["provider_mapping"]
    shares["/first"]["lock_storage"] = storage
    if use_global:
        config["lock_storage"] = storage
    else:
        shares["/second"]["lock_storage"] = storage

    app = WsgiDAVApp(config)
    providers = app.provider_map
    assert providers["/first"].lock_manager is providers["/second"].lock_manager
    client = webtest.TestApp(app)
    _assert_locking(client, "/first", enabled=True)
    _assert_locking(client, "/second", enabled=True)


def test_storage_is_not_opened_if_the_share_is_invalid(config, tmp_path):
    app = WsgiDAVApp(config)
    share = {"root": str(tmp_path / "later"), "lock_storage": LockStorageDict()}
    with pytest.raises(ValueError):
        app.add_provider("/later", share)

    (tmp_path / "later").mkdir()
    assert app.add_provider("/later", share).lock_manager is not None


@pytest.mark.parametrize("separate", [False, True])
@pytest.mark.parametrize(
    "locked, method, changed",
    [
        ("/docs", "PUT", "/docs/pub/file.txt"),
        ("/docs/pub/file.txt", "DELETE", "/docs/"),
    ],
)
def test_locks_of_nested_shares(tmp_path, config, separate, locked, method, changed):
    """Nested shares only see each other's locks if they use the same storage."""
    pub = tmp_path / "docs" / "pub"
    pub.mkdir(parents=True)
    (pub / "file.txt").write_text("locked", encoding="utf-8")
    nested = {"root": str(pub)}
    if separate:
        nested["lock_storage"] = True
    config["provider_mapping"] = {"/": str(tmp_path), "/docs/pub": nested}
    client = webtest.TestApp(WsgiDAVApp(config))

    headers = {"Depth": "infinity"}
    client.request(locked, method="LOCK", body=LOCKINFO, headers=headers, status=200)
    response = client.request(changed, method=method, status="*")
    assert (response.status_int == 204) is separate


def test_invalid_share_lock_storage(config):
    config["provider_mapping"]["/first"]["lock_storage"] = 42
    with pytest.raises(ValueError, match="Invalid lock_storage: 42"):
        WsgiDAVApp(config)
