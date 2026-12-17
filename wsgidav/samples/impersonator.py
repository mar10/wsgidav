# (c) 2009-2024 Martin Wendt and contributors; see WsgiDAV https://github.com/mar10/wsgidav
# Licensed under the MIT license:
# http://www.opensource.org/licenses/mit-license.php
"""
WSGI middleware to impersonate a Unix user based on the HTTP username.
This middleware changes the effective user ID (euid) and group ID (egid) of the
current process to match the Unix user corresponding to the HTTP username.
This is useful for applications that need to access files or resources with the
permissions of a specific Unix user.

.. note::
    This module is **sample code**. It is not maintained, not covered by the
    project's security policy and not intended for production use.
    Use it at your own risk.

NOTE: **Experimental**:
This middleware is not thread-safe and should not be used in a
multithreaded environment. It is designed to be used in a single-threaded
context where the effective user ID and group ID can be safely changed and
restored.

----------------------------------------------------------------------------
Sample configuration for wsgidav.yaml::

    # User/Group Impersonating
    # (Requires `wsgidav.samples.impersonator.Impersonator`, which is disabled by default.)
    impersonator:
        # enabling impersonating
        enable: false

        # custom map WebDAV (HTTP) usernames to Unix usernames
        # custom_user_mapping:
        #     leonlee: leo
        #     jenifer: jenny

        # or, use WebDAV (HTTP) usernames as is
        custom_user_mapping: null
"""

import os
import pwd
from contextlib import AbstractContextManager
from typing import List, Optional
from wsgidav import util
from wsgidav.mw.base_mw import BaseMiddleware

_logger = util.get_module_logger(__name__)
_init_uid = os.geteuid()
_init_gid = os.getegid()
_init_grps = os.getgroups()
_logger.debug(f"impersonator: initial uid:gid:groups = {_init_uid}:{_init_gid}:{_init_grps}")


class ImpersonateContext(AbstractContextManager):
    def __init__(self, pw: Optional[pwd.struct_passwd]) -> None:
        if pw is None:
            self._enabled = False
            return

        self._enabled = True
        self._pwd = pw

        if os.geteuid() != _init_uid or os.getegid() != _init_gid:
            raise Exception(
                "current ids mismatched with init ids: "
                f"{os.geteuid()}:{os.getegid()} versus {_init_uid}:{_init_gid}, "
                "multithreading MUST be disabled for impersonator to function correctly"
            )

    def __enter__(self):
        if not self._enabled:
            return
        self._switch_id(
            uid=self._pwd.pw_uid,
            gid=self._pwd.pw_gid,
            groups=os.getgrouplist(self._pwd.pw_name, self._pwd.pw_gid)
        )
        _logger.debug(f"impersonator: set uid:gid = {os.geteuid()}:{os.getegid()}")
        _logger.debug(f"impersonator: set groups = {os.getgroups()}")

    def __exit__(self, exc_type, exc_value, traceback, /):
        if not self._enabled:
            return
        self._switch_id(_init_uid, _init_gid, _init_grps)
        _logger.debug(f"impersonator: reset uid:gid = {os.geteuid()}:{os.getegid()}")
        _logger.debug(f"impersonator: reset groups = {os.getgroups()}")

    @staticmethod
    def _switch_id(uid: int, gid: int, groups: List[int]) -> None:
        try:
            os.setgroups(groups)
            os.setegid(gid)
            os.seteuid(uid)
        except BaseException as e:
            try:
                _logger.critical(f'failed switching user id context: {e}')
            finally:
                os._exit(1)


class Impersonator(BaseMiddleware):
    def __init__(self, wsgidav_app, next_app, config):
        super().__init__(wsgidav_app, next_app, config)

    def __call__(self, environ, start_response):
        if environ.get('wsgi.multithread', True) is True:
            raise Exception(
                'Impersonator middleware can not tolerate multithreading which causes race condition'
            )
        username = environ.get("wsgidav.auth.user_name", "")
        ids = self._map_id(username)
        if ids and ids.pw_uid == 0:
            raise Exception('Impersonator can not switch to user=root for security reasons')
        with ImpersonateContext(ids):
            yield from self.next_app(environ, start_response)

    def is_disabled(self):  # type: ignore
        return not self.get_config("impersonator.enable", False)  # type: ignore

    def _map_id(self, username: str) -> Optional[pwd.struct_passwd]:
        if self.is_disabled():
            return None

        unix_username = None

        if not username:
            unix_username = "nobody"
        elif self.get_config("impersonator.custom_user_mapping", None) is None:  # type: ignore
            unix_username = username
        else:
            unix_username = self.get_config("impersonator.custom_user_mapping").get(
                username, None
            )  # type: ignore

        if unix_username is None:
            raise RuntimeError(
                f"Failed mapping HTTP username '{username}' to Unix username"
            )

        _logger.debug(
            f"impersonator: HTTP user {username or '(anonymous)'} -> Unix user {unix_username}"
        )

        try:
            passwd = pwd.getpwnam(unix_username)
        except Exception:
            raise RuntimeError(
                f"Unix username '{unix_username}' does not exist"
            ) from None
        else:
            return passwd