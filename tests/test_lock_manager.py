# (c) 2009-2026 Martin Wendt and contributors; see WsgiDAV https://github.com/mar10/wsgidav
# Licensed under the MIT license:
# http://www.opensource.org/licenses/mit-license.php
"""Unit test for lock_manager.py"""

import os
import sys
import unittest
from tempfile import gettempdir
from time import sleep, time
from unittest.mock import patch
from uuid import UUID

import pytest

from tests.docker_tools import DockerContainer, require_docker, skip_or_fail
from wsgidav.dav_error import DAVError
from wsgidav.lock_man import lock_manager, lock_storage

try:
    from wsgidav.lock_man.lock_storage_redis import LockStorageRedis
except ImportError:
    LockStorageRedis = None

REDIS_IMAGE = "redis:7-alpine"

# ========================================================================
# BasicTest
# ========================================================================


class BasicTest(unittest.TestCase):
    """Test lock_manager.LockManager()."""

    principal = "Joe Tester"
    owner = b"joe.tester@example.com"
    root = "/dav/res"
    timeout = 10 * 60  # Default lock timeout 10 minutes

    #     @classmethod
    #     def suite(cls):
    #         """Return test case suite (so we can control the order)."""
    #         suite = TestSuite()
    #         suite.addTest(cls("testPreconditions"))
    # #        suite.addTest(cls("testOpen"))
    #         suite.addTest(cls("testValidation"))
    #         suite.addTest(cls("testLock"))
    #         suite.addTest(cls("testTimeout"))
    #         suite.addTest(cls("testConflict"))
    #         return suite

    def setUp(self):
        storage = lock_storage.LockStorageDict()
        self.lm = lock_manager.LockManager(storage)
        self.lm._verbose = 1

    def tearDown(self):
        del self.lm

    def _acquire(
        self,
        url,
        lock_type,
        lock_scope,
        lock_depth,
        lock_owner,
        timeout,
        principal,
        token_list,
    ):
        """Wrapper for lm.acquire, that returns None instead of raising DAVError."""
        try:
            return self.lm.acquire(
                url=url,
                lock_type=lock_type,
                lock_scope=lock_scope,
                lock_depth=lock_depth,
                lock_owner=lock_owner,
                timeout=timeout,
                principal=principal,
                token_list=token_list,
            )
        except DAVError:
            return None

    def _isLockDict(self, o):
        try:
            _ = o["root"]  # noqa F841
        except Exception:
            return False
        return True

    def _isLockResultOK(self, resultTupleList):
        """Return True, if result is [ (lock_dict, None) ]."""
        try:
            return (
                len(resultTupleList) == 1
                and len(resultTupleList) == 2
                and self._isLockDict(resultTupleList[0][0])
                and resultTupleList[0][1] is None
            )
        except Exception:
            return False

    def _isLockResultFault(self, lock, conflictList, status=None):
        """Return True, if it is a valid result tuple containing a DAVError."""
        try:
            if lock is not None:
                return False
            if len(conflictList) < 1:
                return False
            resultTuple = conflictList[0]
            if (
                len(resultTuple) != 2
                or not self._isLockDict(resultTuple[0])
                or not isinstance(resultTuple[1], DAVError)
            ):
                return False
            elif status and status != DAVError.value:
                return False
            return True
        except Exception:
            return False

    def testPreconditions(self):
        """Environment must be set."""
        self.assertTrue(
            __debug__, "__debug__ must be True, otherwise asserts are ignored"
        )

    #    def testOpen(self):
    #        """Lock manager should be lazy opening on first access."""
    #        lm = self.lm
    # #        assert not lm._loaded, "LM must only be opened after first access"
    #        lm._generate_lock(self.principal, "write", "exclusive", "infinity",
    #                        self.owner,
    #                        "/dav",
    #                        10)
    #        assert lm._loaded, "LM must be opened after first access"

    def testValidation(self):
        """Lock manager should raise errors on bad args."""
        lm = self.lm
        self.assertRaises(
            AssertionError,
            lm._generate_lock,
            lm,
            "writeX",
            "exclusive",
            "infinity",
            self.owner,
            self.root,
            self.timeout,
        )
        self.assertRaises(
            AssertionError,
            lm._generate_lock,
            lm,
            "write",
            "exclusiveX",
            "infinity",
            self.owner,
            self.root,
            self.timeout,
        )
        self.assertRaises(
            AssertionError,
            lm._generate_lock,
            lm,
            "write",
            "exclusive",
            "infinityX",
            self.owner,
            self.root,
            self.timeout,
        )
        self.assertRaises(
            AssertionError,
            lm._generate_lock,
            lm,
            "write",
            "exclusive",
            "infinity",
            None,
            self.root,
            self.timeout,
        )
        self.assertRaises(
            AssertionError,
            lm._generate_lock,
            lm,
            "write",
            "exclusive",
            "infinity",
            self.owner,
            None,
            self.timeout,
        )

    #        assert lm._dict is None, "No locks should have been created by this test"

    def testLock(self):
        """Lock manager should create and find locks."""
        lm = self.lm
        url = "/dav/res"
        # Create a new lock
        lock_dict = lm._generate_lock(
            self.principal,
            "write",
            "exclusive",
            "infinity",
            self.owner,
            url,
            self.timeout,
        )
        # Check returned dictionary
        assert lock_dict is not None
        assert lock_dict["root"] == url
        assert lock_dict["type"] == "write"
        assert lock_dict["scope"] == "exclusive"
        assert lock_dict["depth"] == "infinity"
        assert lock_dict["owner"] == self.owner
        assert lock_dict["principal"] == self.principal

        tok = lock_dict["token"]
        assert len(tok.encode("ascii")) == 52
        scheme, token_id = tok.split(":", 1)
        assert scheme == "opaquelocktoken"
        token_uuid = UUID(token_id)
        assert token_uuid.version == 4
        assert str(token_uuid) == token_id
        assert lock_manager.lock_string(lock_dict).startswith(
            f"Lock(<{token_id[:4]}..>,"
        )

        # Test lookup
        assert lm.get_lock(tok, key="root") == url

        lock_dict = lm.get_lock(tok)

        assert lock_dict is not None
        assert lock_dict["root"] == url
        assert lock_dict["type"] == "write"
        assert lock_dict["scope"] == "exclusive"
        assert lock_dict["depth"] == "infinity"
        assert lock_dict["owner"] == self.owner
        assert lock_dict["principal"] == self.principal

        # We locked "/dav/res", did we?
        assert lm.is_token_locked_by_user(tok, self.principal)

        #        res = lm.get_url_lock_list(url, self.principal)
        res = lm.get_url_lock_list(url)
        self.assertEqual(len(res), 1)

        #        res = lm.get_url_lock_list(url, "another user")
        #        assert len(res) == 0

        assert lm.is_url_locked_by_token("/dav/res", tok), (
            "url not directly locked by lock_token."
        )
        assert lm.is_url_locked_by_token("/dav/res/", tok), (
            "url not directly locked by lock_token."
        )
        assert lm.is_url_locked_by_token("/dav/res/sub", tok), (
            "child url not indirectly locked"
        )

        assert not lm.is_url_locked_by_token("/dav/ressub", tok), (
            "non-child url reported as locked"
        )
        assert not lm.is_url_locked_by_token("/dav", tok), (
            "parent url reported as locked"
        )
        assert not lm.is_url_locked_by_token("/dav/", tok), (
            "parent url reported as locked"
        )

    def testLegacyTokenRefreshAndRelease(self):
        """An existing hexadecimal token still identifies the same lock."""
        lm = self.lm
        token = "opaquelocktoken:0x" + "123456789abcdef0" * 4
        with patch(
            f"{type(lm.storage).__module__}.generate_lock_token", return_value=token
        ):
            lock = lm.acquire(
                url=self.root,
                lock_type="write",
                lock_scope="exclusive",
                lock_depth="0",
                lock_owner=self.owner,
                timeout=self.timeout,
                principal=self.principal,
                token_list=[],
            )

        assert lm.is_url_locked_by_token(self.root, token)
        assert not lm.is_url_locked_by_token(self.root, token[:-1])
        assert lock_manager.lock_string(lock).startswith("Lock(<1234..>,")

        previous_expire = lock["expire"]
        refreshed_lock = lm.refresh(token, timeout=self.timeout * 2)
        assert refreshed_lock["token"] == token
        assert refreshed_lock["expire"] > previous_expire
        assert lm.get_lock(token) == refreshed_lock

        lm.release(token)
        assert lm.get_lock(token) is None
        assert not lm.is_url_locked(self.root)

    def testTimeout(self):
        """Locks should be purged after expiration date."""
        lm = self.lm
        timeout = 1
        lock_dict = lm._generate_lock(
            self.principal,
            "write",
            "exclusive",
            "infinity",
            self.owner,
            self.root,
            timeout,
        )

        assert lock_dict is not None
        tok = lock_dict.get("token")
        assert lm.get_lock(tok, key="root") == self.root

        sleep(timeout - 0.5)
        lock_dict = lm.get_lock(tok)
        assert lock_dict is not None, "Lock expired too early"

        sleep(1)
        lock_dict = lm.get_lock(tok)
        assert lock_dict is None, "Lock has not expired"

    def testExpiredChildLocksArePurged(self):
        """Depth-infinity LOCK must succeed if there are expired child locks."""
        lm = self.lm
        for name in ("a", "b", "c"):
            assert self._acquire(
                f"/dav/{name}", "write", "exclusive", "0", self.owner, 1, "joe", []
            )
        sleep(1.5)
        # Used to raise `RuntimeError: dictionary changed size during iteration`
        lock = lm.acquire(
            url="/dav",
            lock_type="write",
            lock_scope="exclusive",
            lock_depth="infinity",
            lock_owner=self.owner,
            timeout=self.timeout,
            principal="joe",
            token_list=[],
        )
        assert [lk["token"] for lk in lm.get_url_lock_list("/dav")] == [lock["token"]]
        assert lm.get_url_lock_list("/dav/a", recursive=True) == []

    def testConflict(self):
        """Locks should prevent conflicts."""
        token_list = []

        # Create a lock for '/dav/res/'
        lock = self._acquire(
            "/dav/res/",
            "write",
            "exclusive",
            "infinity",
            self.owner,
            self.timeout,
            self.principal,
            token_list,
        )
        assert lock, "Could not acquire lock"

        # Try to lock with a slightly different URL (without trailing '/')
        lock = self._acquire(
            "/dav/res",
            "write",
            "exclusive",
            "infinity",
            self.owner,
            self.timeout,
            "another principal",
            token_list,
        )
        assert lock is None, "Could acquire a conflicting lock"

        # Try to lock with another principal
        lock = self._acquire(
            "/dav/res/",
            "write",
            "exclusive",
            "infinity",
            self.owner,
            self.timeout,
            "another principal",
            token_list,
        )
        assert lock is None, "Could acquire a conflicting lock"

        # Try to lock child with another principal
        lock = self._acquire(
            "/dav/res/sub",
            "write",
            "exclusive",
            "infinity",
            self.owner,
            self.timeout,
            "another principal",
            token_list,
        )
        assert lock is None, "Could acquire a conflicting child lock"

        # Try to lock parent with same principal
        lock = self._acquire(
            "/dav/",
            "write",
            "exclusive",
            "infinity",
            self.owner,
            self.timeout,
            self.principal,
            token_list,
        )
        assert lock is None, "Could acquire a conflicting parent lock"

        # Try to lock child with same principal
        lock = self._acquire(
            "/dav/res/sub",
            "write",
            "exclusive",
            "infinity",
            self.owner,
            self.timeout,
            self.principal,
            token_list,
        )
        assert lock is None, "Could acquire a conflicting child lock (same principal)"

    def testWriteTransactionBlocksLock(self):
        """A pending write transaction must block a conflicting LOCK request.

        Regression test for a TOCTOU race (CWE-367): without this guard, a
        LOCK could be granted to another principal in the window between the
        write-permission check and the completion of a PUT's request body.
        """
        lm = self.lm
        url = "/dav/res"

        lm._begin_write_transaction(url=url, token_list=[], principal=self.principal)
        try:
            self.assertRaises(
                DAVError,
                lm.acquire,
                url=url,
                lock_type="write",
                lock_scope="exclusive",
                lock_depth="0",
                lock_owner=self.owner,
                timeout=self.timeout,
                principal="another principal",
                token_list=[],
            )
        finally:
            lm._end_write_transaction(url)

        # Once the write transaction ends, locking succeeds again.
        lock = self._acquire(
            url,
            "write",
            "exclusive",
            "0",
            self.owner,
            self.timeout,
            "another principal",
            [],
        )
        assert lock is not None, "Lock should succeed after write transaction ends"

    def testLockBlocksWriteTransaction(self):
        """An existing lock must prevent a conflicting write transaction."""
        lm = self.lm
        url = "/dav/res"
        token_list = []

        lock = self._acquire(
            url,
            "write",
            "exclusive",
            "0",
            self.owner,
            self.timeout,
            self.principal,
            token_list,
        )
        assert lock is not None

        self.assertRaises(
            DAVError,
            lm._begin_write_transaction,
            url=url,
            token_list=[],
            principal="another principal",
        )

    def testWriteTransactionContextReleasesMarker(self):
        """A write transaction context must release its marker on failure."""
        lm = self.lm
        url = "/dav/res"

        with self.assertRaises(RuntimeError):
            with lm.write_transaction(url=url, token_list=[], principal=self.principal):
                raise RuntimeError("write failed")

        lock = self._acquire(
            url,
            "write",
            "exclusive",
            "0",
            self.owner,
            self.timeout,
            "another principal",
            [],
        )
        assert lock is not None, "Lock should succeed after context exits"


# ========================================================================
# ShelveTest
# ========================================================================
class ShelveTest(BasicTest):
    """Test lock_manager.ShelveLockManager()."""

    def setUp(self):
        # shelve formats may be incompatible
        version_info = sys.version_info
        modifier = "-py{}{}".format(*version_info[:2])
        self.path = os.path.join(gettempdir(), f"wsgidav-locks{modifier}.shelve")
        storage = lock_storage.LockStorageShelve(self.path)
        self.lm = lock_manager.LockManager(storage)
        self.lm._verbose = 2

    def tearDown(self):
        self.lm.storage.clear()
        self.lm = None
        # Note: os.remove(self.path) does not work, because Shelve may append
        # a file extension.


#         if os.path.exists(self.path):
#             os.remove(self.path)


# ========================================================================
# RedisTest
# ========================================================================
def _wait_for_redis(port, timeout=30):
    import redis  # type: ignore

    end = time() + timeout
    with redis.Redis(host="127.0.0.1", port=port, socket_timeout=1) as client:
        while True:
            try:
                client.ping()
                return
            except (redis.ConnectionError, redis.TimeoutError):
                if time() > end:
                    raise
            sleep(0.1)


@pytest.fixture(scope="class")
def redis_server(request):
    """Run a temporary Redis container and store its port in the test class."""
    if LockStorageRedis is None:
        skip_or_fail("Test requires the Python package `redis`")
    require_docker(REDIS_IMAGE)
    # Let Docker assign a free port
    with DockerContainer(REDIS_IMAGE, ["--publish", "127.0.0.1::6379"]) as container:
        container.start()
        request.cls.port = container.get_port(6379)
        _wait_for_redis(request.cls.port)
        yield


@pytest.mark.docker
@pytest.mark.usefixtures("redis_server")
class RedisTest(BasicTest):
    """Test lock_manager.LockManager() with a Redis server in a container."""

    port = None  # Set by the `redis_server` fixture

    def setUp(self):
        storage = LockStorageRedis(port=self.port)
        self.lm = lock_manager.LockManager(storage)
        self.lm._verbose = 2

    def tearDown(self):
        self.lm.storage.clear()
        self.lm = None


# ========================================================================
# suite
# ========================================================================
# def suite():
#     """Return suites of all test cases."""
#     return TestSuite([BasicTest.suite(),
#                       ShelveTest.suite(),
#                       ])


if __name__ == "__main__":
    unittest.main()
#     suite = suite()
#     TextTestRunner(descriptions=0, verbosity=2).run(suite)
