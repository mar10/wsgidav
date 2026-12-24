# (c) 2009-2026 Martin Wendt and contributors; see WsgiDAV https://github.com/mar10/wsgidav
# Licensed under the MIT license:
# http://www.opensource.org/licenses/mit-license.php
"""
Tests for the selection of the web UI (DirBrowser, DAV Explorer, or none).
"""

import json
import sys

import pytest

from wsgidav.server.server_cli import _init_config
from wsgidav.wsgidav_app import WsgiDAVApp

webtest = pytest.importorskip("webtest")

ON = {"enable": True}
OFF = {"enable": False}

#: (UI options, expected web UI)
UI_OPTIONS = [
    ({}, "dir_browser"),
    ({"dav_explorer": ON}, "dav_explorer"),
    ({"dav_explorer": ON, "dir_browser": None}, "dav_explorer"),
    ({"dav_explorer": ON, "dir_browser": {"icon": False}}, "dav_explorer"),
    ({"dav_explorer": ON, "dir_browser": OFF}, "dav_explorer"),
    ({"dav_explorer": OFF}, "dir_browser"),
    ({"dav_explorer": {"readonly": True}}, "dir_browser"),
    ({"dir_browser": OFF}, None),
]


def _get_web_ui(config):
    """Return the name of the web UI that renders the root folder."""
    app = webtest.TestApp(WsgiDAVApp(config))
    res = app.get("/", expect_errors=True)
    for name in ("dir_browser", "dav_explorer"):
        if f"<!-- WsgiDAV-UI: {name} -->" in res.text:
            return name
    return None


def _make_config(tmp_path, ui_opts):
    return {
        "provider_mapping": {"/": str(tmp_path)},
        "simple_dc": {"user_mapping": {"*": True}},
        "verbose": 1,
        **ui_opts,
    }


def _init_cli_config(monkeypatch, tmp_path, ui_opts, *args):
    config_file = tmp_path / "wsgidav.json"
    config_file.write_text(json.dumps(_make_config(tmp_path, ui_opts)))
    monkeypatch.setattr(sys, "argv", ["wsgidav", "--config", str(config_file), *args])
    _cli_opts, config = _init_config()
    return config


@pytest.mark.parametrize("ui_opts, expected", UI_OPTIONS)
def test_app_config(tmp_path, ui_opts, expected):
    assert _get_web_ui(_make_config(tmp_path, ui_opts)) == expected


def test_app_rejects_two_web_uis(tmp_path):
    config = _make_config(tmp_path, {"dav_explorer": ON, "dir_browser": ON})
    with pytest.raises(ValueError, match="Duplicate middleware type"):
        WsgiDAVApp(config)


@pytest.mark.parametrize("ui_opts, expected", UI_OPTIONS)
def test_cli_uses_config_file(monkeypatch, tmp_path, ui_opts, expected):
    config = _init_cli_config(monkeypatch, tmp_path, ui_opts)
    assert _get_web_ui(config) == expected


@pytest.mark.parametrize("ui_opts", [{}, {"dav_explorer": ON}, {"dir_browser": OFF}])
@pytest.mark.parametrize(
    "arg, expected",
    [("dav-explorer", "dav_explorer"), ("dir-browser", "dir_browser"), ("none", None)],
)
def test_cli_arg_overrides_config_file(monkeypatch, tmp_path, ui_opts, arg, expected):
    config = _init_cli_config(monkeypatch, tmp_path, ui_opts, "--web-ui", arg)
    assert _get_web_ui(config) == expected
