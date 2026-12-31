# (c) 2009-2026 Martin Wendt and contributors; see WsgiDAV https://github.com/mar10/wsgidav
# Licensed under the MIT license:
# http://www.opensource.org/licenses/mit-license.php
"""Unit test for property_manager.py"""

import os
import unittest
from tempfile import TemporaryDirectory

from wsgidav.prop_man import property_manager

# ========================================================================
# BasicTest
# ========================================================================


class BasicTest(unittest.TestCase):
    """Test property_manager.PropertyManager()."""

    respath = "/dav/res"

    #     @classmethod
    #     def suite(cls):
    #         """Return test case suite (so we can control the order)."""
    #         suite = TestSuite()
    #         suite.addTest(cls("testPreconditions"))
    #         suite.addTest(cls("testOpen"))
    #         suite.addTest(cls("testValidation"))
    #         suite.addTest(cls("testReadWrite"))
    #         return suite

    def setUp(self):
        self.pm = property_manager.PropertyManager()
        self.pm._verbose = 2

    def tearDown(self):
        self.pm._close()
        self.pm = None

    def testPreconditions(self):
        """Environment must be set."""
        self.assertTrue(
            __debug__, "__debug__ must be True, otherwise asserts are ignored"
        )

    def testOpen(self):
        """Property manager should be lazy opening on first access."""
        pm = self.pm
        assert not pm._loaded, "PM must be closed until first access"
        print(pm, self.respath)
        try:
            pm.get_properties(self.respath)
        except Exception:
            print(f"NOTE: if this fails, try to delete the temp files: {pm}")
            raise
        assert pm._loaded, "PM must be opened after first access"

    def testValidation(self):
        """Property manager should raise errors on bad args."""
        pm = self.pm
        self.assertRaises(
            AssertionError, pm.write_property, None, "{ns1:}foo", "hurz", False
        )
        # name must have a namespace
        #        self.assertRaises(AssertionError,
        #                          pm.write_property, "/dav/res", "foo", "hurz", False)
        self.assertRaises(
            AssertionError, pm.write_property, "/dav/res", None, "hurz", False
        )
        self.assertRaises(
            AssertionError, pm.write_property, "/dav/res", "{ns1:}foo", None, False
        )

        assert pm._dict is None, "No properties should have been created by this test"

    def testReadWrite(self):
        """Property manager should raise errors on bad args."""
        pm = self.pm
        url = "/dav/res"
        pm.write_property(url, "foo", "my name is joe")
        assert pm.get_property(url, "foo") == "my name is joe"

    def testMoveRepeatedFolderName(self):
        pm = self.pm
        pm.write_property("/a/b/a/c", "foo", "child")
        pm.write_property("/ab/c", "foo", "sibling")

        pm.move_properties("/a/", "/z/", with_children=True)

        assert pm.get_property("/z/b/a/c", "foo") == "child"
        assert pm.get_property("/a/b/a/c", "foo") is None
        assert pm.get_property("/z/b/z/c", "foo") is None
        assert pm.get_property("/ab/c", "foo") == "sibling"


# ========================================================================
# ShelveTest
# ========================================================================
class ShelveTest(BasicTest):
    """Test property_manager.ShelvePropertyManager()."""

    def setUp(self):
        temp_dir = TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        path = os.path.join(temp_dir.name, "props")
        self.pm = property_manager.ShelvePropertyManager(path)
        self.pm._verbose = 2


# ========================================================================


def test_shelve_clear_unopened(tmp_path):
    """clear() must also work if the storage was not opened before."""
    path = str(tmp_path / "props")
    pm = property_manager.ShelvePropertyManager(path)
    pm.write_property("/res", "{ns1:}foo", "bar")
    pm._close()

    pm = property_manager.ShelvePropertyManager(path)
    pm.clear()
    assert pm.get_properties("/res") == []


if __name__ == "__main__":
    unittest.main()
