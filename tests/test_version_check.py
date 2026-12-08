import io
import os
import unittest
from unittest import mock

from dr14tmeter import dr14_global


VERSION_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "..", "debian", "version.txt")


class VersionCheckTests(unittest.TestCase):

    def setUp(self):
        self.saved = (dr14_global.l_major, dr14_global.l_minor, dr14_global.l_revision)
        (dr14_global.l_major, dr14_global.l_minor, dr14_global.l_revision) = (0, 0, 0)

    def tearDown(self):
        (dr14_global.l_major, dr14_global.l_minor, dr14_global.l_revision) = self.saved

    def fetch(self, content):
        response = io.BytesIO(content.encode("utf-8"))
        with mock.patch("urllib.request.urlopen", return_value=response) as urlopen:
            dr14_global._dr14_get_latest_version()
        urlopen.assert_called_once()
        self.assertEqual(urlopen.call_args[0][0], dr14_global.VERSION_URL)

    def test_version_file_matches_current_version(self):
        with open(VERSION_FILE, encoding="utf-8") as f:
            ver = dr14_global.parse_version(f.read())
        self.assertEqual("%d.%d.%d" % ver, dr14_global.dr14_version())

    def test_parse_version(self):
        self.assertEqual(dr14_global.parse_version("2.3.0\n"), (2, 3, 0))
        self.assertEqual(dr14_global.parse_version("  10.0.12  "), (10, 0, 12))
        self.assertIsNone(dr14_global.parse_version("2.3"))
        self.assertIsNone(dr14_global.parse_version("<html>2.3.0</html>"))
        self.assertIsNone(dr14_global.parse_version(""))

    def test_newer_version_is_reported(self):
        newer = "%d.0.0\n" % (dr14_global.v_major + 1)
        self.fetch(newer)
        self.assertEqual(dr14_global.get_new_version(), newer.strip())
        self.assertTrue(dr14_global.test_new_version())

    def test_same_version_is_not_reported(self):
        self.fetch(dr14_global.dr14_version() + "\n")
        self.assertFalse(dr14_global.test_new_version())

    def test_invalid_content_is_ignored(self):
        self.fetch("404: Not Found")
        self.assertEqual(dr14_global.get_new_version(), "0.0.0")
        self.assertFalse(dr14_global.test_new_version())

    def test_network_error_is_ignored(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("offline")):
            dr14_global._dr14_get_latest_version()
        self.assertFalse(dr14_global.test_new_version())


if __name__ == "__main__":
    unittest.main()
